"""Blood Browser (non-Chromium 26MB headless browser) job puller and 3-DB normalizer."""
from __future__ import annotations

import hashlib
import html as html_lib
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

from src.manual_parser import ManualRecruitmentParser
from src.taxonomy_graph import SkillKnowledgeGraph
from src.tokenizer import tokenize

PRESET_JOB_SOURCES: List[Dict[str, Any]] = [
    # 1. Remote & Global Job Boards
    {"id": "weworkremotely", "name": "We Work Remotely", "url": "https://weworkremotely.com", "category": "Remote & Global", "default": True},
    {"id": "remoteok", "name": "Remote OK", "url": "https://remoteok.com", "category": "Remote & Global", "default": True},
    {"id": "himalayas", "name": "Himalayas", "url": "https://himalayas.app/jobs", "category": "Remote & Global", "default": False},
    {"id": "remotive", "name": "Remotive", "url": "https://remotive.com", "category": "Remote & Global", "default": True},
    {"id": "workingnomads", "name": "Working Nomads", "url": "https://www.workingnomads.com/jobs", "category": "Remote & Global", "default": False},
    {"id": "jobspresso", "name": "Jobspresso", "url": "https://jobspresso.co", "category": "Remote & Global", "default": False},
    {"id": "dailyremote", "name": "DailyRemote", "url": "https://dailyremote.com", "category": "Remote & Global", "default": False},
    {"id": "justremote", "name": "JustRemote", "url": "https://justremote.co/remote-jobs", "category": "Remote & Global", "default": False},
    {"id": "startupjobs", "name": "Startup Jobs", "url": "https://startup.jobs", "category": "Remote & Global", "default": False},
    {"id": "builtin", "name": "Built In", "url": "https://builtin.com/jobs", "category": "Remote & Global", "default": False},
    {"id": "dice", "name": "Dice (Tech Jobs)", "url": "https://www.dice.com/jobs", "category": "Remote & Global", "default": False},
    {"id": "simplyhired", "name": "SimplyHired", "url": "https://www.simplyhired.com", "category": "Remote & Global", "default": False},
    {"id": "careerjet_global", "name": "Careerjet (Global)", "url": "https://www.careerjet.com", "category": "Remote & Global", "default": False},
    {"id": "careerjet_in", "name": "Careerjet (India)", "url": "https://www.careerjet.co.in", "category": "Remote & Global", "default": False},
    {"id": "jooble", "name": "Jooble", "url": "https://jooble.org", "category": "Remote & Global", "default": False},
    {"id": "adzuna_global", "name": "Adzuna (Global)", "url": "https://www.adzuna.com", "category": "Remote & Global", "default": False},
    {"id": "adzuna_in", "name": "Adzuna (India)", "url": "https://www.adzuna.in", "category": "Remote & Global", "default": False},
    # 2. Startup & Developer Community Boards
    {"id": "yc_workatastartup", "name": "Y Combinator (Work at a Startup)", "url": "https://www.workatastartup.com", "category": "Startup & Developer", "default": False},
    {"id": "hn_jobs", "name": "Hacker News (Who is Hiring / Jobs)", "url": "https://news.ycombinator.com/jobs", "category": "Startup & Developer", "default": False},
    {"id": "python_org", "name": "Python.org Job Board", "url": "https://www.python.org/jobs/", "category": "Startup & Developer", "default": True},
    {"id": "rails_jobs", "name": "Ruby on Rails Jobs", "url": "https://rubyonrails.org", "category": "Startup & Developer", "default": False},
    {"id": "golang_cafe", "name": "Golang Cafe", "url": "https://golang.cafe", "category": "Startup & Developer", "default": False},
    {"id": "ai_jobs", "name": "AI Jobs", "url": "https://ai-jobs.net", "category": "Startup & Developer", "default": True},
    # 3. India-Focused Job Sites
    {"id": "hasjob", "name": "Hasjob (by Hasgeek)", "url": "https://hasjob.co", "category": "India-Focused", "default": True},
    {"id": "freshersworld", "name": "Freshersworld", "url": "https://www.freshersworld.com/jobs", "category": "India-Focused", "default": False},
    {"id": "timesjobs", "name": "TimesJobs", "url": "https://www.timesjobs.com", "category": "India-Focused", "default": False},
    {"id": "shine", "name": "Shine", "url": "https://www.shine.com", "category": "India-Focused", "default": False},
    {"id": "cutshort", "name": "Cutshort (Public Listings)", "url": "https://cutshort.io/jobs", "category": "India-Focused", "default": False},
    {"id": "hirist", "name": "Hirist (Public Tech Listings)", "url": "https://www.hirist.tech", "category": "India-Focused", "default": False},
    {"id": "ncs_gov", "name": "National Career Service (Govt. of India)", "url": "https://www.ncs.gov.in", "category": "India-Focused", "default": False},
]

PRESET_BY_ID: Dict[str, Dict[str, Any]] = {p["id"]: p for p in PRESET_JOB_SOURCES}

BLOCK_TITLE_MARKERS = (
    "just a moment",
    "attention required",
    "vercel security checkpoint",
    "verify you are human",
    "access denied",
    "robot or human",
    "cloudflare",
    "captcha",
    "ddos-guard",
)

SKIP_LINK_SUBSTRINGS = (
    "login",
    "sign-in",
    "signin",
    "signup",
    "sign-up",
    "register",
    "post-a-job",
    "find-your-plan",
    "/post/",
    "/job/post",
    "/pricing",
    "/privacy",
    "/terms",
    "/about",
    "/contact",
    "/blog",
    "/category/",
    "/categories/",
    "/type/",
    "/tag/",
    "/rss",
    "mailto:",
    "javascript:",
)

JOB_LINK_HINTS = (
    "/remote-jobs/",
    "/jobs/",
    "/job/",
    "/view/",
    "/details/",
    "/position/",
    "/positions/",
    "/careers/",
    "/opening/",
    "/listings/",
    "/company/",
)


@dataclass
class BloodPageResult:
    url: str
    status: int = 0
    title: str = ""
    html: str = ""
    text: str = ""
    error: Optional[str] = None
    blocked_reason: Optional[str] = None
    elapsed_ms: float = 0.0
    timings: Dict[str, Any] = field(default_factory=dict)


def strip_html(raw: str) -> str:
    text = html_lib.unescape(re.sub(r"<[^>]+>", " ", raw or ""))
    return re.sub(r"\s+", " ", text).strip()


def sanitize_urls(urls: List[str]) -> Tuple[List[str], List[Dict[str, Any]]]:
    """Allow only http/https URLs; return (valid_urls, rejected_reports)."""
    valid: List[str] = []
    seen = set()
    rejected: List[Dict[str, Any]] = []
    for raw in urls:
        u = (raw or "").strip()
        if not u:
            continue
        if "://" not in u:
            u = f"https://{u}"
        parsed = urlparse(u)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            rejected.append({"url": raw, "status": "invalid", "error": "Only valid http/https URLs are allowed.", "jobs_extracted": 0})
            continue
        if u not in seen:
            seen.add(u)
            valid.append(u)
    return valid, rejected


def find_blood_browser_command() -> Optional[List[str]]:
    """Locate the Blood Browser binary, preferring an installed native binary over npx."""
    env_bin = os.getenv("BLOOD_BROWSER_BIN", "").strip()
    if env_bin and Path(env_bin).exists():
        return [env_bin]

    which_bin = shutil.which("blood-browser")
    if which_bin:
        return [which_bin]

    # Check local npm/npx caches for pre-downloaded @context-dot-dev/blood-browser binary
    npx_root = Path.home() / ".npm" / "_npx"
    if npx_root.exists():
        candidates = sorted(npx_root.glob("*/node_modules/.bin/blood-browser"))
        if candidates:
            return [str(candidates[-1])]

    local_bin = Path(__file__).resolve().parent.parent / "frontend" / "node_modules" / ".bin" / "blood-browser"
    if local_bin.exists():
        return [str(local_bin)]

    npx_bin = shutil.which("npx")
    if npx_bin:
        return [npx_bin, "-y", "@context-dot-dev/blood-browser"]

    return None


def get_blood_browser_status() -> Dict[str, Any]:
    cmd = find_blood_browser_command()
    return {
        "available": cmd is not None,
        "command": " ".join(cmd) if cmd else None,
        "engine": "blood-browser (@context-dot-dev/blood-browser)",
    }


def _detect_block(status: int, title: str, text: str) -> Optional[str]:
    tl = (title or "").strip().lower()
    tx = (text or "").strip().lower()[:600]
    if status in (401, 403, 429):
        return f"Blocked by site anti-bot or access policy (HTTP {status}: {title or 'Access restricted'})"
    if any(m in tl for m in BLOCK_TITLE_MARKERS):
        return f"Blocked by site anti-bot challenge ({title})"
    if status == 503 and any(m in tx for m in ("cloudflare", "captcha", "verify you are human")):
        return f"Blocked by site anti-bot challenge (HTTP 503)"
    return None


def run_blood_browser_render(
    urls: List[str],
    concurrency: int = 4,
    timeout_ms: int = 18000,
) -> List[BloodPageResult]:
    """Render one or more URLs in parallel via Blood Browser CLI (`render --urls-file -`)."""
    if not urls:
        return []
    cmd_base = find_blood_browser_command()
    if not cmd_base:
        raise RuntimeError(
            "Blood Browser binary not found. Install Node.js 20+ or @context-dot-dev/blood-browser."
        )

    cmd = cmd_base + [
        "render",
        "--urls-file",
        "-",
        "-j",
        str(max(1, min(concurrency, 8))),
        "--outputs",
        "html,text",
        "--block",
        "image,font,media",
        "--block-private-networks",
        "--timings",
        "--timeout",
        str(timeout_ms),
    ]
    env = {**os.environ, "BLOOD_BROWSER_NO_UPDATE_NOTIFIER": "1"}
    proc_timeout = max(30, int((timeout_ms / 1000.0) * max(1, len(urls) / max(1, concurrency))) + 25)
    import time
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        input="\n".join(urls) + "\n",
        text=True,
        capture_output=True,
        timeout=proc_timeout,
        env=env,
    )
    wall_ms = (time.perf_counter() - t0) * 1000.0

    parsed_by_url: List[BloodPageResult] = []
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        data = obj.get("data") or {}
        status = int(obj.get("status") or 0)
        title = str(obj.get("title") or "")
        html_str = str(data.get("html") or "")
        text_str = str(data.get("text") or "")
        timings = obj.get("timings") or {}
        t_ms = timings.get("total_ms")
        elapsed = round(float(t_ms), 1) if isinstance(t_ms, (int, float)) else round(wall_ms / max(1, len(urls)), 1)
        err = obj.get("error")
        blocked = _detect_block(status, title, text_str)
        parsed_by_url.append(
            BloodPageResult(
                url=str(obj.get("url") or ""),
                status=status,
                title=title,
                html=html_str,
                text=text_str,
                error=str(err) if err else None,
                blocked_reason=blocked,
                elapsed_ms=elapsed,
                timings=timings,
            )
        )

    if not parsed_by_url and proc.returncode != 0:
        err_msg = (proc.stderr or proc.stdout or "").strip()[:300]
        return [
            BloodPageResult(url=u, error=f"Blood Browser failed (exit {proc.returncode}): {err_msg}")
            for u in urls
        ]
    return parsed_by_url


def _extract_location_from_ld(loc: Any) -> str:
    if not loc:
        return ""
    if isinstance(loc, list):
        parts = [_extract_location_from_ld(x) for x in loc]
        return ", ".join(p for p in parts if p)
    if isinstance(loc, str):
        return loc.strip()
    if isinstance(loc, dict):
        addr = loc.get("address")
        if isinstance(addr, dict):
            bits = [
                addr.get("addressLocality"),
                addr.get("addressRegion"),
                addr.get("addressCountry"),
            ]
            clean = [
                str(b).strip()
                for b in bits
                if b and str(b).strip().lower() not in ("anywhere", "none", "null")
            ]
            if clean:
                return ", ".join(dict.fromkeys(clean))
        if isinstance(addr, str) and addr.strip():
            return addr.strip()
        if loc.get("name"):
            return str(loc["name"]).strip()
    return ""


def _extract_salary_from_ld(base_salary: Any) -> Tuple[Optional[float], Optional[float]]:
    if not isinstance(base_salary, dict):
        return None, None
    val = base_salary.get("value")
    if isinstance(val, dict):
        mn = val.get("minValue") or val.get("value")
        mx = val.get("maxValue") or mn
        try:
            return (float(mn) if mn is not None else None), (float(mx) if mx is not None else None)
        except (TypeError, ValueError):
            return None, None
    try:
        v = float(val) if val is not None else None
        return v, v
    except (TypeError, ValueError):
        return None, None


def extract_jsonld_job_postings(html_str: str, base_url: str) -> List[Dict[str, Any]]:
    """Extract schema.org/JobPosting JSON-LD records from rendered HTML."""
    blocks = re.findall(
        r"<script[^>]+type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
        html_str or "",
        re.S | re.I,
    )
    out: List[Dict[str, Any]] = []
    for block in blocks:
        try:
            obj = json.loads(html_lib.unescape(block.strip()))
        except Exception:
            continue
        candidates = (
            obj
            if isinstance(obj, list)
            else (obj.get("@graph") if isinstance(obj, dict) and isinstance(obj.get("@graph"), list) else [obj])
        )
        for item in candidates:
            if not isinstance(item, dict):
                continue
            jtype = item.get("@type")
            is_job = jtype == "JobPosting" or (isinstance(jtype, list) and "JobPosting" in jtype)
            if not is_job:
                continue
            title = strip_html(str(item.get("title") or ""))
            if not title:
                continue
            org = item.get("hiringOrganization")
            company = ""
            if isinstance(org, dict):
                company = strip_html(str(org.get("name") or ""))
            elif isinstance(org, str):
                company = strip_html(org)
            loc = _extract_location_from_ld(item.get("jobLocation"))
            if not loc and str(item.get("jobLocationType") or "").upper() == "TELECOMMUTE":
                loc = "Remote"
            desc = strip_html(str(item.get("description") or ""))
            job_url = str(item.get("url") or "").strip()
            if job_url:
                job_url = urljoin(base_url, job_url)
            else:
                job_url = base_url
            emp = item.get("employmentType")
            contract = ", ".join(emp) if isinstance(emp, list) else str(emp or "")
            sal_min, sal_max = _extract_salary_from_ld(item.get("baseSalary"))
            out.append(
                {
                    "title": title,
                    "company": company or urlparse(base_url).netloc,
                    "location": loc or "Remote / Unspecified",
                    "description": desc,
                    "url": job_url,
                    "contract": contract,
                    "salary_min": sal_min,
                    "salary_max": sal_max,
                    "remote_hint": "Remote"
                    if str(item.get("jobLocationType") or "").upper() == "TELECOMMUTE"
                    else "",
                }
            )
    return out


def extract_candidate_job_links(html_str: str, base_url: str, max_links: int = 10) -> List[str]:
    """Find likely job detail URLs from a Blood Browser rendered listing page."""
    base_host = urlparse(base_url).netloc.lower()
    hrefs = re.findall(r"<a[^>]+href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", html_str or "", re.S | re.I)
    scored: List[Tuple[int, str]] = []
    seen = set()

    for href, inner in hrefs:
        abs_url = urljoin(base_url, html_lib.unescape(href.strip()))
        parsed = urlparse(abs_url)
        if parsed.scheme not in ("http", "https"):
            continue
        if abs_url.rstrip("/") == base_url.rstrip("/"):
            continue
        # Stay on the same host (or subdomain) so we don't crawl unrelated external ads.
        host = parsed.netloc.lower()
        if not (host == base_host or host.endswith("." + base_host) or base_host.endswith("." + host)):
            continue
        low_url = abs_url.lower()
        if any(skip in low_url for skip in SKIP_LINK_SUBSTRINGS):
            continue
        if abs_url in seen:
            continue

        anchor_txt = strip_html(inner)
        if len(anchor_txt) < 6 or len(anchor_txt) > 160:
            continue

        score = 0
        path = parsed.path.lower()
        if any(h in path for h in JOB_LINK_HINTS):
            score += 3
        # Numeric job IDs or deep slug paths (e.g. /jobs/1234/ or /company/job-slug)
        if re.search(r"/\d{3,}", path) or re.search(r"-[a-z0-9]{4,}$", path.rstrip("/")):
            score += 2
        if "hasjob.co" in base_host and len(path.strip("/").split("/")) == 2:
            score += 3
        if any(role in anchor_txt.lower() for role in ("engineer", "developer", "scientist", "analyst", "manager", "designer", "intern", "architect", "devops", "nurse", "sales")):
            score += 2

        if score >= 3:
            seen.add(abs_url)
            scored.append((score, abs_url))

    scored.sort(key=lambda x: -x[0])
    return [u for _, u in scored[:max_links]]


def extract_fallback_job_from_page(page: BloodPageResult) -> Optional[Dict[str, Any]]:
    """Fallback parser when a direct job URL has no JSON-LD JobPosting block."""
    if page.blocked_reason or page.error or not page.text:
        return None
    h1_m = re.search(r"<h1[^>]*>(.*?)</h1>", page.html or "", re.S | re.I)
    h1_title = strip_html(h1_m.group(1)) if h1_m else ""
    raw_title = h1_title or strip_html(page.title)
    if not raw_title or len(raw_title) < 4:
        return None

    # Clean trailing site name like "Senior Python Engineer - Company | Python.org"
    title = re.split(r"\s+[|\u2014]\s+", raw_title)[0].strip()[:140]
    host = urlparse(page.url).netloc.replace("www.", "")
    text_body = re.sub(r"\s+", " ", page.text).strip()
    if len(text_body) < 80:
        return None

    return {
        "title": title,
        "company": host,
        "location": "See job posting",
        "description": text_body[:4000],
        "url": page.url,
        "contract": "",
        "salary_min": None,
        "salary_max": None,
        "remote_hint": "",
    }


def _map_seniority(title: str, contract: str) -> Tuple[int, str]:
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


def _map_remote(text: str, remote_hint: str = "") -> str:
    if remote_hint:
        return remote_hint
    t = text.lower()
    if "remote" in t or "work from home" in t or "anywhere" in t:
        return "Remote"
    if "hybrid" in t:
        return "Hybrid"
    return "Onsite"


def normalize_web_job(
    raw: Dict[str, Any],
    skill_graph: SkillKnowledgeGraph,
    parser: ManualRecruitmentParser,
) -> Dict[str, Any]:
    """Normalize a Blood Browser extracted job dict into the 3-DB job schema."""
    title = (raw.get("title") or "Untitled Role").strip()
    company = (raw.get("company") or "Unknown Company").strip()
    location = (raw.get("location") or "Remote / Unspecified").strip()
    desc = (raw.get("description") or "")[:4000]
    url = (raw.get("url") or "").strip()
    contract = (raw.get("contract") or "").strip()

    combined = f"{title} — {company}\nLocation: {location}\n{contract}\n{desc}\nSource: {url}"
    canon_ids, _ = skill_graph.extract_canonical_skills_with_surface(f"{title} {desc[:2500]}")
    core_ids = sorted(canon_ids)
    parsed_hc = parser.parse_job(combined).hard_constraints
    sen_lvl, sen_lbl = _map_seniority(title, contract)

    id_seed = f"{url}|{title}|{company}|{location}"
    job_id = "WEB_" + hashlib.md5(id_seed.encode("utf-8")).hexdigest()[:12].upper()
    host = urlparse(url).netloc.replace("www.", "") if url else "web"

    return {
        "job_id": job_id,
        "domain": parser._infer_domain(core_ids),
        "sub_track": f"blood_browser:{host}",
        "company": company,
        "title": title,
        "seniority_level": sen_lvl,
        "seniority_label": sen_lbl,
        "location": location,
        "remote_policy": _map_remote(f"{title} {location} {desc}", raw.get("remote_hint", "")),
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


def _matches_keyword(raw: Dict[str, Any], keyword: str) -> bool:
    kw = (keyword or "").strip().lower()
    if not kw:
        return True
    haystack = " ".join(
        [
            raw.get("title") or "",
            raw.get("company") or "",
            raw.get("location") or "",
            raw.get("description") or "",
        ]
    ).lower()
    terms = [t for t in kw.split() if len(t) >= 2]
    if not terms:
        return kw in haystack
    return all(t in haystack for t in terms)


def pull_jobs_with_blood_browser(
    urls: List[str],
    skill_graph: SkillKnowledgeGraph,
    parser: ManualRecruitmentParser,
    keyword: str = "",
    max_jobs_per_url: int = 8,
    concurrency: int = 4,
) -> Dict[str, Any]:
    """Use Blood Browser to pull jobs from listing pages or direct job URLs."""
    valid_urls, rejected_reports = sanitize_urls(urls)
    if not valid_urls:
        return {
            "normalized_jobs": [],
            "pulled_meta": [],
            "source_reports": rejected_reports,
        }

    top_pages = run_blood_browser_render(valid_urls, concurrency=concurrency)
    source_reports: List[Dict[str, Any]] = list(rejected_reports)
    raw_jobs: List[Dict[str, Any]] = []
    detail_url_map: Dict[str, str] = {}  # detail_url -> parent_url

    for page in top_pages:
        if page.blocked_reason:
            source_reports.append(
                {
                    "url": page.url,
                    "status": "blocked",
                    "error": page.blocked_reason,
                    "jobs_extracted": 0,
                    "elapsed_ms": round(page.elapsed_ms, 1),
                }
            )
            continue
        if page.error or page.status >= 400:
            source_reports.append(
                {
                    "url": page.url,
                    "status": "error",
                    "error": page.error or f"HTTP {page.status}",
                    "jobs_extracted": 0,
                    "elapsed_ms": round(page.elapsed_ms, 1),
                }
            )
            continue

        ld_jobs = extract_jsonld_job_postings(page.html, page.url)
        if ld_jobs:
            kept = [j for j in ld_jobs if _matches_keyword(j, keyword)][:max_jobs_per_url]
            raw_jobs.extend(kept)
            source_reports.append(
                {
                    "url": page.url,
                    "status": "ok",
                    "mode": "json_ld",
                    "jobs_extracted": len(kept),
                    "elapsed_ms": round(page.elapsed_ms, 1),
                }
            )
            continue

        links = extract_candidate_job_links(page.html, page.url, max_links=max_jobs_per_url)
        if links:
            for lk in links:
                detail_url_map.setdefault(lk, page.url)
            source_reports.append(
                {
                    "url": page.url,
                    "status": "pending_detail",
                    "mode": "links_expanded",
                    "jobs_extracted": 0,
                    "elapsed_ms": round(page.elapsed_ms, 1),
                }
            )
            continue

        fb = extract_fallback_job_from_page(page)
        if fb and _matches_keyword(fb, keyword):
            raw_jobs.append(fb)
            source_reports.append(
                {
                    "url": page.url,
                    "status": "ok",
                    "mode": "single_page",
                    "jobs_extracted": 1,
                    "elapsed_ms": round(page.elapsed_ms, 1),
                }
            )
        else:
            source_reports.append(
                {
                    "url": page.url,
                    "status": "empty",
                    "error": "No structured job postings or job links detected on page.",
                    "jobs_extracted": 0,
                    "elapsed_ms": round(page.elapsed_ms, 1),
                }
            )

    # Hydrate job detail pages discovered from listing pages in a second Blood Browser batch.
    if detail_url_map:
        detail_pages = run_blood_browser_render(list(detail_url_map.keys()), concurrency=concurrency)
        parent_counts: Dict[str, int] = {}
        for dpage in detail_pages:
            parent = detail_url_map.get(dpage.url, dpage.url)
            if dpage.blocked_reason or dpage.error or dpage.status >= 400:
                continue
            ld = extract_jsonld_job_postings(dpage.html, dpage.url)
            extracted = ld if ld else ([fb] if (fb := extract_fallback_job_from_page(dpage)) else [])
            for item in extracted:
                if _matches_keyword(item, keyword):
                    raw_jobs.append(item)
                    parent_counts[parent] = parent_counts.get(parent, 0) + 1

        for rep in source_reports:
            if rep["status"] == "pending_detail":
                cnt = parent_counts.get(rep["url"], 0)
                rep["status"] = "ok" if cnt > 0 else "empty"
                rep["jobs_extracted"] = cnt
                if cnt == 0:
                    rep["error"] = "Visited job links but no matching job details could be extracted."

    normalized_jobs: List[Dict[str, Any]] = []
    pulled_meta: List[Dict[str, Any]] = []
    seen_ids = set()
    for raw in raw_jobs:
        norm = normalize_web_job(raw, skill_graph=skill_graph, parser=parser)
        if norm["job_id"] in seen_ids:
            continue
        seen_ids.add(norm["job_id"])
        normalized_jobs.append(norm)
        pulled_meta.append(
            {
                "job_id": norm["job_id"],
                "title": norm["title"],
                "company": norm["company"],
                "location": norm["location"],
                "url": raw.get("url") or "",
                "salary_min": raw.get("salary_min"),
                "salary_max": raw.get("salary_max"),
                "source": norm["sub_track"],
            }
        )

    return {
        "normalized_jobs": normalized_jobs,
        "pulled_meta": pulled_meta,
        "source_reports": source_reports,
    }
