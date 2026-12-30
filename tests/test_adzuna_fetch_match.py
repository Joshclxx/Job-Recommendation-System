"""Hermetic tests for resume-gated Adzuna fetch -> 3-DB split storage -> resume matching."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import api.main as api_main  # noqa: E402
from src.config import Settings  # noqa: E402
from src.pipeline import ColdStartPlatformPipeline  # noqa: E402


SAMPLE_ADZUNA_RESPONSE = {
    "count": 2,
    "results": [
        {
            "id": "adz-9001",
            "title": "Senior Backend Engineer (Python / Kubernetes)",
            "description": (
                "Remote role building distributed services with Python, Golang, "
                "Kubernetes, Docker, PostgreSQL, and Apache Kafka. 4+ years experience."
            ),
            "company": {"display_name": "CloudScale Labs"},
            "location": {"display_name": "Bengaluru, India"},
            "redirect_url": "https://www.adzuna.in/details/9001",
            "salary_min": 2400000,
            "salary_max": 3600000,
            "contract_time": "full_time",
        },
        {
            "id": "adz-9002",
            "title": "ICU Registered Nurse",
            "description": "Onsite hospital role. Mandatory Active RN License required. 3+ years ICU.",
            "company": {"display_name": "Metro Health"},
            "location": {"display_name": "Mumbai, India"},
            "redirect_url": "https://www.adzuna.in/details/9002",
            "contract_time": "full_time",
        },
    ],
}


def _make_client(tmp_path: Path) -> tuple[TestClient, ColdStartPlatformPipeline]:
    cfg = Settings(
        data_dir=ROOT / "data",
        artifacts_dir=tmp_path / "artifacts",
        db_path=tmp_path / "artifacts" / "recruitment_adzuna_test.sqlite",
        faiss_dir=tmp_path / "artifacts" / "faiss_store",
    )
    pipe = ColdStartPlatformPipeline(cfg)
    api_main._pipeline = pipe
    return TestClient(api_main.app), pipe


def test_fetch_blocked_when_no_resume_exists() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client, _ = _make_client(Path(tmp))
        try:
            with patch.object(api_main, "fetch_adzuna_jobs") as mock_fetch:
                r_post = client.post(
                    "/jobs/live/fetch-and-match",
                    json={"what": "python engineer", "country": "in"},
                )
                assert r_post.status_code == 400, r_post.text
                assert "resume" in r_post.json()["detail"].lower()

                r_get = client.get("/jobs/live", params={"what": "python engineer", "country": "in"})
                assert r_get.status_code == 400, r_get.text
                assert "resume" in r_get.json()["detail"].lower()

                mock_fetch.assert_not_called()
        finally:
            api_main._pipeline = None


def test_fetch_blocked_for_unknown_candidate_id() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client, _ = _make_client(Path(tmp))
        try:
            with patch.object(api_main, "fetch_adzuna_jobs") as mock_fetch:
                r = client.post(
                    "/jobs/live/fetch-and-match",
                    json={"what": "python engineer", "candidate_id": "DOES_NOT_EXIST"},
                )
                assert r.status_code == 404, r.text
                mock_fetch.assert_not_called()
        finally:
            api_main._pipeline = None


def test_fetch_ingests_into_3dbs_and_matches_uploaded_resume() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        client, pipe = _make_client(Path(tmp))
        try:
            # 1. Upload/store a resume first.
            r_resume = client.post(
                "/recommend/text",
                json={
                    "raw_text": (
                        "Ananya Rao\n"
                        "Senior Backend Engineer | Bengaluru, India | India Work Authorization\n"
                        "6 years of experience with Python, Go, Kubernetes, Docker, PostgreSQL, and Kafka."
                    ),
                    "top_k": 5,
                },
            )
            assert r_resume.status_code == 200, r_resume.text
            cid = r_resume.json()["candidate"]["candidate_id"]
            counts_before = pipe.store.get_counts()

            # 2. Fetch Adzuna jobs (mocked API), save into all 3 DBs, and match with resume.
            with (
                patch.dict("os.environ", {"ADZUNA_APP_ID": "test-id", "ADZUNA_APP_KEY": "test-key"}),
                patch.object(api_main, "fetch_adzuna_jobs", return_value=SAMPLE_ADZUNA_RESPONSE) as mock_fetch,
            ):
                r_fetch = client.post(
                    "/jobs/live/fetch-and-match",
                    json={
                        "what": "backend engineer",
                        "where": "bengaluru",
                        "country": "in",
                        "results_per_page": 20,
                        "candidate_id": cid,
                        "top_k": 10,
                    },
                )
                assert r_fetch.status_code == 200, r_fetch.text
                mock_fetch.assert_called_once()

                body = r_fetch.json()
                assert body["candidate_id"] == cid
                assert body["fetched_count"] == 2
                assert body["ingested_count"] == 2
                assert body["new_jobs_added"] == 2

                counts_after = body["counts"]
                assert counts_after["jobs_structured"] == counts_before["jobs_structured"] + 2
                assert counts_after["jobs_fts_tokens"] == counts_after["jobs_structured"]
                assert counts_after["jobs_embeddings"] == counts_after["jobs_structured"]

                assert "sqlite:jobs" in body["stored_jobs_in_3dbs"]["structured_db"]
                assert "sqlite_fts5:jobs_fts" in body["stored_jobs_in_3dbs"]["tokens_db"]
                assert "jobs" in body["stored_jobs_in_3dbs"]["embeddings_db"]

                assert len(body["fetched_jobs"]) == 2
                match_resp = body["match_response"]
                assert match_resp["candidate"]["candidate_id"] == cid
                assert match_resp["total_jobs_searched"] == counts_after["jobs_structured"]
                assert len(match_resp["matches"]) > 0

                # 3. Re-fetching the same Adzuna IDs should be idempotent (0 net new jobs).
                r_again = client.post(
                    "/jobs/live/fetch-and-match",
                    json={"what": "backend engineer", "country": "in", "candidate_id": cid, "top_k": 5},
                )
                assert r_again.status_code == 200, r_again.text
                body2 = r_again.json()
                assert body2["new_jobs_added"] == 0
                assert body2["counts"]["jobs_structured"] == counts_after["jobs_structured"]
                assert body2["counts"]["jobs_fts_tokens"] == counts_after["jobs_fts_tokens"]
                assert body2["counts"]["jobs_embeddings"] == counts_after["jobs_embeddings"]
        finally:
            api_main._pipeline = None
