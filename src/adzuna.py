"""Shared Adzuna API fetching and 3-DB normalization helpers."""
from __future__ import annotations

import hashlib
import html
import re
from typing import Any, Dict, Tuple

import requests

from src.manual_parser import ManualRecruitmentParser
from src.taxonomy_graph import SkillKnowledgeGraph
from src.tokenizer import tokenize

ADZUNA_URL = "https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"


def strip_html(raw: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw or ""))
    return re.sub(r"\s+", " ", text).strip()


def make_job_id(adzuna_id: Any) -> str:
    return "ADZ_" + hashlib.md5(str(adzuna_id).encode("utf-8")).hexdigest()[:12].upper()


def map_seniority(title: str, contract: str) -> Tuple[int, str]:
    text = f"{title} {contract}".lower()
    if any(k in text for k in ["director", "executive", "vp", "principal"]):
        return 5, "Principal / Director"
    if any(k in text for k in ["staff", "lead", "manager", "architect"]):
        return 4, "Staff / Lead"
    if any(k in text for k in ["senior", "sr.", "mid-senior"]):
        return 3, "Senior / Mid-Senior"
    if any(k in text for k in ["associate", "mid"]):
        return 2, "Mid / Associate"
    return 1, "Entry / Junior"


def map_remote(description: str) -> str:
    t = description.lower()
    if "remote" in t or "work from home" in t:
        return "Remote"
    if "hybrid" in t:
        return "Hybrid"
    return "Onsite"


def normalize_adzuna_result(
    result: Dict[str, Any],
    country: str,
    skill_graph: SkillKnowledgeGraph,
    parser: ManualRecruitmentParser,
) -> Dict[str, Any]:
    """Convert a single Adzuna posting JSON object into the 3-DB job schema."""
    title = (result.get("title") or "Untitled Role").strip()
    company = (result.get("company") or {}).get("display_name") or "Unknown Company"
    location = (result.get("location") or {}).get("display_name") or country.upper()
    desc = strip_html(result.get("description") or "")[:4000]
    contract = " ".join(x for x in [result.get("contract_time"), result.get("contract_type")] if x)
    combined = f"{title} — {company}\nLocation: {location}\n{contract}\n{desc}"
    if result.get("salary_min") and result.get("salary_max"):
        combined += f"\nSalary: {result['salary_min']} - {result['salary_max']}"

    # Extract skills from both title and description so short snippets still capture ontology skills.
    canon_ids, _ = skill_graph.extract_canonical_skills_with_surface(f"{title} {desc[:2000]}")
    core_ids = sorted(canon_ids)
    parsed_hc = parser.parse_job(combined).hard_constraints
    sen_lvl, sen_lbl = map_seniority(title, contract)

    raw_id = result.get("id")
    if raw_id is None or str(raw_id).strip() == "":
        raw_id = f"{title}|{company}|{location}|{result.get('redirect_url') or ''}"

    return {
        "job_id": make_job_id(raw_id),
        "domain": parser._infer_domain(core_ids),
        "sub_track": f"adzuna_{country}",
        "company": company,
        "title": title,
        "seniority_level": sen_lvl,
        "seniority_label": sen_lbl,
        "location": location,
        "remote_policy": map_remote(f"{title} {desc}"),
        "hard_constraints": {
            "min_years_experience": parsed_hc.min_years_experience,
            "required_work_auth": parsed_hc.required_work_auth,
            "required_certification": parsed_hc.required_certification,
            "required_phd": parsed_hc.required_phd,
        },
        "core_skill_ids": core_ids,
        "preferred_skill_ids": [],
        "surface_core_skills": [
            skill_graph.ontology[i]["canonical_name"]
            for i in core_ids
            if i in skill_graph.ontology
        ][:20],
        "surface_preferred_skills": [],
        "tokens": tokenize(combined, max_tokens=256),
        "jd_text": combined[:4500],
    }


def fetch_adzuna_jobs(
    app_id: str,
    app_key: str,
    what: str,
    where: str = "",
    country: str = "in",
    results_per_page: int = 20,
    page: int = 1,
    timeout: int = 15,
) -> Dict[str, Any]:
    """Fetch a page of live job postings from the Adzuna Jobs API."""
    params: Dict[str, Any] = {
        "app_id": app_id,
        "app_key": app_key,
        "what": what,
        "results_per_page": results_per_page,
        "content-type": "application/json",
    }
    if where:
        params["where"] = where
    resp = requests.get(
        ADZUNA_URL.format(country=country, page=page),
        params=params,
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json()
