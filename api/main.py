"""100% Local FastAPI Backend for Cold-Start Resume Upload -> 3-DB -> 1.3M+ Job Matching."""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

import requests
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from src.adzuna import fetch_adzuna_jobs
from src.blood_browser import PRESET_BY_ID, PRESET_JOB_SOURCES, get_blood_browser_status
from src.pipeline import ColdStartPlatformPipeline
from src.schemas import (
    AdzunaFetchAndMatchRequest,
    BloodBrowserPullRequest,
    ProfileEditRequest,
    RawTextResumeRequest,
    to_dict,
)

load_dotenv()

app = FastAPI(
    title="Local 1.3M-Ready Recruitment AI Engine (Zero Cloud / Zero LLM APIs)",
    description=(
        "Symmetric 3-DB local architecture: SQLite JSON + job_skills inverted index, "
        "SQLite FTS5 BM25 token DB, FAISS all-MiniLM-L6-v2 embeddings DB, rustworkx skill graph, "
        "and deterministic rules engine."
    ),
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_pipeline: Optional[ColdStartPlatformPipeline] = None


def get_pipeline() -> ColdStartPlatformPipeline:
    global _pipeline
    if _pipeline is None:
        _pipeline = ColdStartPlatformPipeline()
    return _pipeline


@app.get("/health")
def health() -> Dict[str, Any]:
    pipe = get_pipeline()
    return {"status": "ok", "counts": pipe.store.get_counts()}


@app.get("/stats")
def stats() -> Dict[str, Any]:
    return get_pipeline().get_system_stats()


@app.post("/recommend/upload")
async def recommend_from_upload(
    file: UploadFile = File(...),
    top_k: int = Form(default=15),
    include_ineligible: bool = Form(default=True),
    domain_filter: Optional[str] = Form(default=None),
    w_e: Optional[float] = Form(default=None),
    w_s: Optional[float] = Form(default=None),
    w_x: Optional[float] = Form(default=None),
    w_t: Optional[float] = Form(default=None),
    w_p: Optional[float] = Form(default=None),
) -> Dict[str, Any]:
    """Upload a fresh PDF, DOCX, or TXT resume -> parse locally -> persist to 3 DBs -> return best matched jobs."""
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    overrides = {
        k: v
        for k, v in {"w_e": w_e, "w_s": w_s, "w_x": w_x, "w_t": w_t, "w_p": w_p}.items()
        if v is not None
    }
    try:
        res = get_pipeline().recommend_from_file_bytes(
            filename=file.filename or "resume.txt",
            content_bytes=content,
            top_k=max(1, min(top_k, 100)),
            include_ineligible=include_ineligible,
            domain_filter=domain_filter if domain_filter and domain_filter != "all" else None,
            weight_overrides=overrides or None,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to process uploaded resume: {exc}")
    return to_dict(res)


@app.post("/recommend/text")
def recommend_from_text(req: RawTextResumeRequest) -> Dict[str, Any]:
    """Paste raw resume text -> parse locally -> persist to 3 DBs -> return best matched jobs."""
    if not req.raw_text.strip():
        raise HTTPException(status_code=400, detail="Resume text cannot be empty.")
    overrides = {
        k: v
        for k, v in {
            "w_e": req.w_e,
            "w_s": req.w_s,
            "w_x": req.w_x,
            "w_t": req.w_t,
            "w_p": req.w_p,
        }.items()
        if v is not None
    }
    res = get_pipeline().recommend_from_raw_text(
        raw_text=req.raw_text,
        candidate_id=req.candidate_id,
        top_k=max(1, min(req.top_k, 100)),
        include_ineligible=req.include_ineligible,
        domain_filter=req.domain_filter if req.domain_filter and req.domain_filter != "all" else None,
        weight_overrides=overrides or None,
    )
    return to_dict(res)


@app.post("/recommend/profile")
def recommend_from_confirmed_profile(req: ProfileEditRequest) -> Dict[str, Any]:
    """Inline editable profile confirmation: apply skill/experience/auth edits, re-store in 3 DBs, re-match."""
    overrides = {
        k: v
        for k, v in {
            "w_e": req.w_e,
            "w_s": req.w_s,
            "w_x": req.w_x,
            "w_t": req.w_t,
            "w_p": req.w_p,
        }.items()
        if v is not None
    }
    edits = {
        "name": req.name,
        "current_title": req.current_title,
        "location": req.location,
        "country": req.country,
        "work_authorization": req.work_authorization,
        "total_experience_years": req.total_experience_years,
        "education": req.education,
        "certifications": req.certifications,
        "canonical_skill_ids": req.canonical_skill_ids,
        "surface_skills": req.surface_skills,
    }
    try:
        res = get_pipeline().recommend_with_profile_edits(
            candidate_id=req.candidate_id,
            edits=edits,
            top_k=max(1, min(req.top_k, 100)),
            include_ineligible=req.include_ineligible,
            domain_filter=req.domain_filter if req.domain_filter and req.domain_filter != "all" else None,
            weight_overrides=overrides or None,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to update profile: {exc}")
    return to_dict(res)


@app.get("/recommend/candidate/{candidate_id}")
def recommend_existing_candidate(
    candidate_id: str,
    top_k: int = Query(default=15, ge=1, le=100),
    include_ineligible: bool = Query(default=True),
    domain_filter: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    try:
        res = get_pipeline().recommend_for_existing_candidate(
            candidate_id=candidate_id,
            top_k=top_k,
            include_ineligible=include_ineligible,
            domain_filter=domain_filter if domain_filter and domain_filter != "all" else None,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return to_dict(res)


@app.get("/resumes")
def list_resumes(limit: int = Query(default=100, ge=1, le=500)) -> List[Dict[str, Any]]:
    return get_pipeline().store.list_resumes(limit=limit)


@app.get("/resume/{candidate_id}")
def get_resume(candidate_id: str) -> Dict[str, Any]:
    resume = get_pipeline().store.get_resume(candidate_id)
    if not resume:
        raise HTTPException(status_code=404, detail=f"Candidate not found: {candidate_id}")
    return resume


@app.get("/graph/skills")
def list_skills(domain: Optional[str] = Query(default=None)) -> List[Dict[str, Any]]:
    ont = get_pipeline().skill_graph.ontology
    items = list(ont.values())
    if domain and domain != "all":
        items = [x for x in items if x.get("domain") == domain]
    items.sort(key=lambda x: (x.get("domain", ""), x.get("canonical_name", "")))
    return items


@app.get("/graph/skill/{skill_id}")
def get_skill_node(skill_id: str) -> Dict[str, Any]:
    info = get_pipeline().skill_graph.get_skill_neighborhood(skill_id)
    if not info:
        raise HTTPException(status_code=404, detail=f"Skill not found: {skill_id}")
    return info


def _require_resume_before_fetch(candidate_id: Optional[str]) -> Dict[str, Any]:
    """Verify an uploaded resume exists before calling Adzuna."""
    try:
        return get_pipeline().resolve_required_resume(candidate_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _fetch_adzuna_or_http_error(
    what: str, where: str, country: str, results_per_page: int
) -> Dict[str, Any]:
    app_id = os.getenv("ADZUNA_APP_ID", "")
    app_key = os.getenv("ADZUNA_APP_KEY", "")
    if not app_id or not app_key:
        raise HTTPException(
            status_code=503,
            detail="Adzuna keys not configured: set ADZUNA_APP_ID and ADZUNA_APP_KEY in .env",
        )
    try:
        return fetch_adzuna_jobs(
            app_id=app_id,
            app_key=app_key,
            what=what,
            where=where,
            country=country,
            results_per_page=results_per_page,
            page=1,
            timeout=15,
        )
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else 0
        raise HTTPException(status_code=502, detail=f"Adzuna API error {status}: check keys or quota")
    except requests.RequestException:
        raise HTTPException(status_code=502, detail="Adzuna API unreachable")


@app.get("/jobs/live")
def live_jobs(
    what: str = Query(..., min_length=1),
    where: str = Query(default=""),
    country: str = Query(default="in"),
    results_per_page: int = Query(default=20, ge=1, le=50),
    candidate_id: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    """Fetch live Adzuna postings after confirming an uploaded resume exists."""
    _require_resume_before_fetch(candidate_id)
    data = _fetch_adzuna_or_http_error(
        what=what, where=where, country=country, results_per_page=results_per_page
    )
    return {
        "count": data.get("count", 0),
        "jobs": [
            {
                "title": r.get("title"),
                "company": (r.get("company") or {}).get("display_name"),
                "location": (r.get("location") or {}).get("display_name"),
                "url": r.get("redirect_url"),
                "salary_min": r.get("salary_min"),
                "salary_max": r.get("salary_max"),
            }
            for r in data.get("results", [])
        ],
    }


@app.post("/jobs/live/fetch-and-match")
def fetch_and_match_live_jobs(req: AdzunaFetchAndMatchRequest) -> Dict[str, Any]:
    """Verify resume exists -> fetch Adzuna jobs -> split/save into 3 local DBs -> match resume."""
    if not req.what.strip():
        raise HTTPException(status_code=400, detail="Search keywords cannot be empty.")

    resume = _require_resume_before_fetch(req.candidate_id)
    data = _fetch_adzuna_or_http_error(
        what=req.what.strip(),
        where=req.where.strip(),
        country=req.country,
        results_per_page=req.results_per_page,
    )
    overrides = {
        k: v
        for k, v in {
            "w_e": req.w_e,
            "w_s": req.w_s,
            "w_x": req.w_x,
            "w_t": req.w_t,
            "w_p": req.w_p,
        }.items()
        if v is not None
    }
    return get_pipeline().ingest_and_match_adzuna_jobs(
        raw_results=data.get("results", []),
        country=req.country,
        adzuna_total_count=int(data.get("count", 0)),
        candidate_id=resume["candidate_id"],
        top_k=max(1, min(req.top_k, 100)),
        include_ineligible=req.include_ineligible,
        domain_filter=req.domain_filter if req.domain_filter and req.domain_filter != "all" else None,
        weight_overrides=overrides or None,
    )


@app.get("/jobs/browser/sources")
def list_blood_browser_sources() -> Dict[str, Any]:
    """Return built-in job board URLs and Blood Browser runtime availability."""
    return {
        "engine": get_blood_browser_status(),
        "sources": PRESET_JOB_SOURCES,
    }


@app.post("/jobs/browser/pull-and-match")
def pull_and_match_via_blood_browser(req: BloodBrowserPullRequest) -> Dict[str, Any]:
    """Verify resume exists -> pull jobs via Blood Browser -> save to 3 DBs -> match resume."""
    pipe = get_pipeline()
    try:
        resume = pipe.resolve_required_resume(req.candidate_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    urls: List[str] = []
    for pid in req.preset_ids:
        preset = PRESET_BY_ID.get(pid)
        if preset:
            urls.append(preset["url"])
    for raw_u in req.custom_urls:
        if raw_u and raw_u.strip():
            urls.append(raw_u.strip())

    if not urls:
        raise HTTPException(
            status_code=400,
            detail="Select at least one built-in source or enter at least one custom URL.",
        )

    overrides = {
        k: v
        for k, v in {
            "w_e": req.w_e,
            "w_s": req.w_s,
            "w_x": req.w_x,
            "w_t": req.w_t,
            "w_p": req.w_p,
        }.items()
        if v is not None
    }
    try:
        return pipe.pull_and_match_blood_browser_jobs(
            urls=urls,
            keyword=req.keyword.strip(),
            max_jobs_per_url=req.max_jobs_per_url,
            candidate_id=resume["candidate_id"],
            top_k=max(1, min(req.top_k, 100)),
            include_ineligible=req.include_ineligible,
            domain_filter=req.domain_filter if req.domain_filter and req.domain_filter != "all" else None,
            weight_overrides=overrides or None,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
