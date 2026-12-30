from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from src.adzuna import (  # noqa: E402
    ADZUNA_URL,
    map_remote,
    map_seniority,
    make_job_id,
    normalize_adzuna_result,
    strip_html,
)
from src.config import settings  # noqa: E402
from src.manual_parser import ManualRecruitmentParser  # noqa: E402
from src.storage_3db import SymmetricThreeDBStore  # noqa: E402
from src.taxonomy_graph import SkillKnowledgeGraph  # noqa: E402

RAW_CACHE = ROOT / "data" / "adzuna_raw"

# Preserve private aliases for backwards compatibility with any callers.
_strip_html = strip_html
_job_id = make_job_id
_map_seniority = map_seniority
_map_remote = map_remote


def _fetch_page(app_id: str, app_key: str, country: str, page: int, params: Dict[str, Any]) -> Dict[str, Any]:
    RAW_CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.md5(json.dumps([country, page, params], sort_keys=True).encode()).hexdigest()[:16]
    cache = RAW_CACHE / f"{key}.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    resp = requests.get(
        ADZUNA_URL.format(country=country, page=page),
        params={
            **params,
            "app_id": app_id,
            "app_key": app_key,
            "content-type": "application/json",
        },
        timeout=30,
    )
    if resp.status_code in (401, 403):
        raise SystemExit("Adzuna rejected the keys (401/403): check ADZUNA_APP_ID / ADZUNA_APP_KEY in .env")
    if resp.status_code == 429:
        raise SystemExit("Adzuna quota exceeded (429): free tier allows 250 calls/day")
    resp.raise_for_status()
    data = resp.json()
    cache.write_text(json.dumps(data), encoding="utf-8")
    return data


def ingest(country: str, what: str, where: str, pages: int, max_calls: int) -> None:
    app_id = os.getenv("ADZUNA_APP_ID", "")
    app_key = os.getenv("ADZUNA_APP_KEY", "")
    if not app_id or not app_key:
        raise SystemExit("Set ADZUNA_APP_ID and ADZUNA_APP_KEY in .env (see .env.example)")

    store = SymmetricThreeDBStore(settings)
    if store.get_counts()["ontology_skills"] == 0:
        store.ingest_ontology(settings.data_dir / "skill_ontology.json")
    skill_graph = SkillKnowledgeGraph(store.get_skill_ontology())
    parser = ManualRecruitmentParser(skill_graph)

    params: Dict[str, Any] = {"results_per_page": 50, "what": what}
    if where:
        params["where"] = where

    calls = 0
    total = 0
    for page in range(1, pages + 1):
        if calls >= max_calls:
            print(f"Stopped at {max_calls} API calls to protect the daily quota")
            break
        data = _fetch_page(app_id, app_key, country, page, params)
        calls += 1
        results = data.get("results", [])
        if not results:
            break
        page_batch: List[Dict[str, Any]] = [
            normalize_adzuna_result(r, country=country, skill_graph=skill_graph, parser=parser)
            for r in results
        ]
        store.bulk_ingest_jobs(page_batch, rebuild_vectors=True, persist_vectors=False)
        total += len(page_batch)
        print(f"page {page}: ingested {len(page_batch)} jobs (total {total}, Adzuna count {data.get('count')})")
        time.sleep(1.0)

    if total == 0:
        print("No jobs to ingest")
        return
    store.save_vector_indexes()
    print(f"Ingested {total} Adzuna jobs; 3-DB counts: {store.get_counts()}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Ingest live Adzuna jobs into the local 3-DB store")
    ap.add_argument("--country", default="in")
    ap.add_argument("--what", required=True)
    ap.add_argument("--where", default="")
    ap.add_argument("--pages", type=int, default=1)
    ap.add_argument("--max-calls", type=int, default=200)
    args = ap.parse_args()
    ingest(args.country, args.what, args.where, args.pages, args.max_calls)
