"""Tests for Blood Browser job pulling, resume gate, 3-DB storage, and matching."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import api.main as api_main  # noqa: E402
import src.blood_browser as bb  # noqa: E402
from src.blood_browser import BloodPageResult  # noqa: E402
from src.config import Settings  # noqa: E402
from src.pipeline import ColdStartPlatformPipeline  # noqa: E402


SAMPLE_LD_JOB = {
    "@context": "https://schema.org",
    "@type": "JobPosting",
    "title": "Senior Python & Kubernetes Engineer",
    "description": (
        "<p>Remote distributed systems role using Python, Golang, Kubernetes, Docker, "
        "PostgreSQL, and Apache Kafka. 4+ years experience required.</p>"
    ),
    "hiringOrganization": {"@type": "Organization", "name": "RemoteScale Corp"},
    "jobLocation": {
        "@type": "Place",
        "address": {"@type": "PostalAddress", "addressLocality": "Bengaluru", "addressCountry": "IN"},
    },
    "employmentType": "FULL_TIME",
    "url": "https://remoteok.com/remote-jobs/senior-python-k8s-999",
}


def _make_client(tmp_path: Path) -> tuple[TestClient, ColdStartPlatformPipeline]:
    cfg = Settings(
        data_dir=ROOT / "data",
        artifacts_dir=tmp_path / "artifacts",
        db_path=tmp_path / "artifacts" / "recruitment_bb_test.sqlite",
        faiss_dir=tmp_path / "artifacts" / "faiss_store",
    )
    pipe = ColdStartPlatformPipeline(cfg)
    api_main._pipeline = pipe
    return TestClient(api_main.app), pipe


def test_browser_sources_endpoint_lists_presets() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client, _ = _make_client(Path(tmp))
        try:
            r = client.get("/jobs/browser/sources")
            assert r.status_code == 200, r.text
            body = r.json()
            assert "engine" in body
            ids = {s["id"] for s in body["sources"]}
            assert {"remoteok", "weworkremotely", "remotive", "python_org", "hasjob", "hirist"}.issubset(ids)
        finally:
            api_main._pipeline = None


def test_browser_pull_blocked_without_uploaded_resume() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client, _ = _make_client(Path(tmp))
        try:
            with patch.object(bb, "run_blood_browser_render") as mock_render:
                r = client.post(
                    "/jobs/browser/pull-and-match",
                    json={"preset_ids": ["remoteok"], "custom_urls": []},
                )
                assert r.status_code == 400, r.text
                assert "resume" in r.json()["detail"].lower()
                mock_render.assert_not_called()
        finally:
            api_main._pipeline = None


def test_browser_pull_ingests_3dbs_reports_blocks_and_matches_resume() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client, pipe = _make_client(Path(tmp))
        try:
            r_res = client.post(
                "/recommend/text",
                json={
                    "raw_text": (
                        "Rohan Kulkarni\n"
                        "Senior Backend Engineer | Bengaluru, India | India Work Authorization\n"
                        "6 years of experience with Python, Go, Kubernetes, Docker, PostgreSQL, Kafka."
                    ),
                    "top_k": 5,
                },
            )
            assert r_res.status_code == 200, r_res.text
            cid = r_res.json()["candidate"]["candidate_id"]
            counts_before = pipe.store.get_counts()

            fake_html_jsonld = (
                "<html><head><title>Remote OK</title></head><body>"
                f'<script type="application/ld+json">{json.dumps(SAMPLE_LD_JOB)}</script>'
                "</body></html>"
            )
            fake_pages = [
                BloodPageResult(
                    url="https://remoteok.com",
                    status=200,
                    title="Remote OK",
                    html=fake_html_jsonld,
                    text="Senior Python & Kubernetes Engineer RemoteScale Corp",
                    elapsed_ms=120.5,
                ),
                BloodPageResult(
                    url="https://himalayas.app/jobs",
                    status=403,
                    title="Just a moment...",
                    html="",
                    text="Just a moment...",
                    blocked_reason="Blocked by site anti-bot or access policy (HTTP 403: Just a moment...)",
                    elapsed_ms=80.0,
                ),
            ]

            with patch.object(bb, "run_blood_browser_render", return_value=fake_pages) as mock_render:
                r = client.post(
                    "/jobs/browser/pull-and-match",
                    json={
                        "preset_ids": ["remoteok", "himalayas"],
                        "custom_urls": ["file:///etc/passwd"],
                        "candidate_id": cid,
                        "top_k": 10,
                    },
                )
                assert r.status_code == 200, r.text
                mock_render.assert_called_once()

                body = r.json()
                assert body["candidate_id"] == cid
                assert body["fetched_count"] == 1
                assert body["ingested_count"] == 1
                assert body["new_jobs_added"] == 1

                counts_after = body["counts"]
                assert counts_after["jobs_structured"] == counts_before["jobs_structured"] + 1
                assert counts_after["jobs_fts_tokens"] == counts_after["jobs_structured"]
                assert counts_after["jobs_embeddings"] == counts_after["jobs_structured"]

                statuses = {rep["url"]: rep["status"] for rep in body["source_reports"]}
                assert statuses["https://remoteok.com"] == "ok"
                assert statuses["https://himalayas.app/jobs"] == "blocked"
                assert statuses["file:///etc/passwd"] == "invalid"

                matches = body["match_response"]["matches"]
                assert len(matches) > 0
                assert any(m["job_id"] == body["pulled_jobs"][0]["job_id"] for m in matches)
        finally:
            api_main._pipeline = None
