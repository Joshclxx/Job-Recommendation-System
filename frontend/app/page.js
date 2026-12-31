"use client";

import { useEffect, useMemo, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

const WORK_AUTH_OPTIONS = [
  "Unspecified",
  "US Citizen / Green Card",
  "US H-1B Visa",
  "India Work Authorization",
];

const ADZUNA_COUNTRIES = [
  ["in", "India"],
  ["us", "United States"],
  ["gb", "United Kingdom"],
  ["de", "Germany"],
  ["fr", "France"],
  ["ca", "Canada"],
  ["au", "Australia"],
  ["nl", "Netherlands"],
  ["sg", "Singapore"],
  ["es", "Spain"],
  ["it", "Italy"],
  ["ch", "Switzerland"],
  ["at", "Austria"],
  ["be", "Belgium"],
  ["br", "Brazil"],
  ["mx", "Mexico"],
  ["nz", "New Zealand"],
  ["pl", "Poland"],
  ["za", "South Africa"],
];

const SAMPLE_RESUMES = {
  synonym_swe: `Priya Nair
Senior Distributed Systems Engineer | Seattle, WA | US Citizen / Green Card
9 years of experience building fault-tolerant backend platforms.
Core Capabilities: Golang, Confluent Kafka, Protocol Buffers, K8s, Amazon Web Services, Infrastructure as Code
Experience:
Senior Backend Engineer | CloudScale Labs (2021 - Present)
- Architected multi-region Confluent Kafka pipelines and Go microservices handling 40k req/sec
- Led Kubernetes operator management and Protocol Buffers schema governance
Backend Engineer | DataFlow Systems (2017 - 2021)
- Designed PostgreSQL sharding and Terraform modules for AWS clusters
Education: B.S. Computer Science`,

  ineligible_nurse: `Jordan Smith
Clinical Coordinator | Boston, MA | US H-1B Visa
1 year of experience in hospital workflow coordination and EHR support.
Core Capabilities: Patient Care, Clinical Documentation, HL7 FHIR
Education: B.S. Biology`,
};

function ScoreBar({ label, value, inverse = false }) {
  const pct = Math.round((value || 0) * 100);
  const color = inverse
    ? pct > 50
      ? "#b91c1c"
      : "#15803d"
    : pct >= 70
    ? "#15803d"
    : pct >= 40
    ? "#1d4ed8"
    : "#b45309";
  return (
    <div className="score-cell">
      <div className="lbl">{label}</div>
      <div className="num" style={{ color }}>
        {pct}%
      </div>
      <div className="bar-track">
        <div className="bar-fill" style={{ width: `${pct}%`, background: color }} />
      </div>
    </div>
  );
}

function makeProfileDraft(candidate) {
  return {
    name: candidate.name || "",
    current_title: candidate.current_title || "",
    total_experience_years: candidate.total_experience_years ?? 0,
    work_authorization: candidate.work_authorization || "Unspecified",
    location: candidate.location || "",
    country: candidate.country || "",
    education: candidate.education || "",
    certifications: [...(candidate.certifications || [])],
    canonical_skill_ids: [...(candidate.canonical_skill_ids || [])],
  };
}

export default function HomePage() {
  const [tab, setTab] = useState("upload");
  const [stats, setStats] = useState(null);
  const [backendConnecting, setBackendConnecting] = useState(true);
  const [error, setError] = useState("");
  const [matchError, setMatchError] = useState("");
  const [loading, setLoading] = useState(false);

  // Upload / Text inputs
  const [selectedFile, setSelectedFile] = useState(null);
  const [rawText, setRawText] = useState("");
  const [topK, setTopK] = useState(12);
  const [domainFilter, setDomainFilter] = useState("all");
  const [includeIneligible, setIncludeIneligible] = useState(true);
  const [weights, setWeights] = useState({
    w_e: 0.1,
    w_s: 0.35,
    w_x: 0.25,
    w_t: 0.2,
    w_p: 0.1,
  });

  // Results
  const [result, setResult] = useState(null);
  const [storedResumes, setStoredResumes] = useState([]);
  const [skills, setSkills] = useState([]);
  const [selectedSkill, setSelectedSkill] = useState("");
  const [skillDetail, setSkillDetail] = useState(null);

  // Editable parsed-profile confirmation step
  const [profileDraft, setProfileDraft] = useState(null);
  const [skillToAdd, setSkillToAdd] = useState("");
  const [profileSaving, setProfileSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState("");

  const [liveWhat, setLiveWhat] = useState("");
  const [liveWhere, setLiveWhere] = useState("");
  const [liveCountry, setLiveCountry] = useState("in");
  const [liveResultsPerPage, setLiveResultsPerPage] = useState(20);
  const [liveResult, setLiveResult] = useState(null);
  const [liveLoading, setLiveLoading] = useState(false);
  const [liveError, setLiveError] = useState("");
  const [liveCandidateId, setLiveCandidateId] = useState("");
  const [liveResumePrompt, setLiveResumePrompt] = useState("");

  // Blood Browser (headless non-Chromium URL job puller)
  const [browserSources, setBrowserSources] = useState([]);
  const [browserEngine, setBrowserEngine] = useState(null);
  const [selectedPresetIds, setSelectedPresetIds] = useState([]);
  const [customUrlsText, setCustomUrlsText] = useState("");
  const [browserKeyword, setBrowserKeyword] = useState("");
  const [browserMaxJobs, setBrowserMaxJobs] = useState(8);
  const [browserCandidateId, setBrowserCandidateId] = useState("");
  const [browserResumePrompt, setBrowserResumePrompt] = useState("");
  const [browserLoading, setBrowserLoading] = useState(false);
  const [browserError, setBrowserError] = useState("");
  const [browserResult, setBrowserResult] = useState(null);

  const skillNames = useMemo(() => {
    const map = {};
    skills.forEach((s) => {
      map[s.canonical_id] = s.canonical_name;
    });
    return map;
  }, [skills]);

  const availableSkills = useMemo(() => {
    const chosen = new Set(profileDraft?.canonical_skill_ids || []);
    return skills.filter((s) => !chosen.has(s.canonical_id));
  }, [skills, profileDraft]);

  async function refreshStats() {
    setBackendConnecting(true);
    try {
      const res = await fetch(`${API_BASE}/stats`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setStats(await res.json());
      setError("");
    } catch (e) {
      setError(
        `Cannot connect to local FastAPI backend at ${API_BASE}. Start it with: uvicorn api.main:app --reload`
      );
    } finally {
      setBackendConnecting(false);
    }
  }

  async function loadResumes() {
    try {
      const res = await fetch(`${API_BASE}/resumes?limit=50`);
      if (res.ok) setStoredResumes(await res.json());
    } catch {}
  }

  async function loadSkills() {
    try {
      const res = await fetch(`${API_BASE}/graph/skills`);
      if (res.ok) {
        const list = await res.json();
        setSkills(list);
        if (list.length > 0 && !selectedSkill) {
          setSelectedSkill(list[0].canonical_id);
        }
      }
    } catch {}
  }

  async function loadBrowserSources() {
    try {
      const res = await fetch(`${API_BASE}/jobs/browser/sources`);
      if (res.ok) {
        const data = await res.json();
        setBrowserEngine(data.engine || null);
        const list = data.sources || [];
        setBrowserSources(list);
        setSelectedPresetIds((prev) =>
          prev.length > 0 ? prev : list.filter((s) => s.default).map((s) => s.id)
        );
      }
    } catch {}
  }

  useEffect(() => {
    refreshStats();
    loadResumes();
    loadSkills();
    loadBrowserSources();
  }, []);

  useEffect(() => {
    if (!selectedSkill) return;
    fetch(`${API_BASE}/graph/skill/${selectedSkill}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setSkillDetail(d))
      .catch(() => {});
  }, [selectedSkill]);

  useEffect(() => {
    if (result?.candidate) {
      setProfileDraft(makeProfileDraft(result.candidate));
      setSkillToAdd("");
    }
    // Reset only when a different parsed profile is loaded (not on every re-match).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [result?.candidate?.candidate_id]);

  async function handleFileSubmit() {
    if (!selectedFile) return;
    setLoading(true);
    setError("");
    setMatchError("");
    setStatusMessage(
      `Parsing ${selectedFile.name} locally, storing it in all 3 DBs, then running 3-channel retrieval...`
    );
    try {
      const fd = new FormData();
      fd.append("file", selectedFile);
      fd.append("top_k", String(topK));
      fd.append("include_ineligible", String(includeIneligible));
      fd.append("domain_filter", domainFilter);
      Object.entries(weights).forEach(([k, v]) => fd.append(k, String(v)));

      const res = await fetch(`${API_BASE}/recommend/upload`, {
        method: "POST",
        body: fd,
      });
      if (!res.ok) throw new Error(await res.text());
      const data = await res.json();
      setResult(data);
      setStatusMessage(
        `Matched ${data.matches.length} jobs from ${data.total_jobs_searched.toLocaleString()} searchable jobs in ${data.latency_ms.total_ms} ms. Review and confirm the parsed profile below.`
      );
      refreshStats();
      loadResumes();
    } catch (e) {
      setMatchError(`Upload failed: ${e.message}`);
      setStatusMessage("");
    } finally {
      setLoading(false);
    }
  }

  async function handleTextSubmit(overrideText) {
    const txt = (overrideText ?? rawText).trim();
    if (!txt) return;
    setLoading(true);
    setError("");
    setMatchError("");
    setStatusMessage("Parsing pasted resume locally and running 3-channel retrieval...");
    try {
      const res = await fetch(`${API_BASE}/recommend/text`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          raw_text: txt,
          top_k: Number(topK),
          include_ineligible: includeIneligible,
          domain_filter: domainFilter,
          ...weights,
        }),
      });
      if (!res.ok) throw new Error(await res.text());
      const data = await res.json();
      setResult(data);
      setStatusMessage(
        `Matched ${data.matches.length} jobs in ${data.latency_ms.total_ms} ms. Review and confirm the parsed profile below.`
      );
      refreshStats();
      loadResumes();
    } catch (e) {
      setMatchError(`Match failed: ${e.message}`);
      setStatusMessage("");
    } finally {
      setLoading(false);
    }
  }

  async function runForStoredCandidate(cid) {
    setLoading(true);
    setError("");
    setStatusMessage(`Loading stored profile ${cid} and re-running matching...`);
    try {
      const res = await fetch(
        `${API_BASE}/recommend/candidate/${cid}?top_k=${topK}&include_ineligible=${includeIneligible}&domain_filter=${domainFilter}`
      );
      if (!res.ok) throw new Error(await res.text());
      setResult(await res.json());
      setTab("upload");
      setStatusMessage(`Re-matched stored candidate ${cid}.`);
    } catch (e) {
      setError(`Failed: ${e.message}`);
      setStatusMessage("");
    } finally {
      setLoading(false);
    }
  }

  function updateDraft(field, value) {
    setProfileDraft((prev) => (prev ? { ...prev, [field]: value } : prev));
  }

  function addSkill() {
    if (!skillToAdd) return;
    setProfileDraft((prev) => {
      if (!prev || prev.canonical_skill_ids.includes(skillToAdd)) return prev;
      return { ...prev, canonical_skill_ids: [...prev.canonical_skill_ids, skillToAdd] };
    });
    setSkillToAdd("");
  }

  function removeSkill(skillId) {
    setProfileDraft((prev) =>
      prev
        ? { ...prev, canonical_skill_ids: prev.canonical_skill_ids.filter((s) => s !== skillId) }
        : prev
    );
  }

  async function handleProfileSubmit() {
    if (!result?.candidate || !profileDraft) return;
    setProfileSaving(true);
    setError("");
    setStatusMessage(
      "Saving confirmed profile to SQLite + FTS5 + FAISS, then re-running BM25 / FAISS / Graph retrieval..."
    );
    try {
      const res = await fetch(`${API_BASE}/recommend/profile`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          candidate_id: result.candidate.candidate_id,
          name: profileDraft.name,
          current_title: profileDraft.current_title,
          location: profileDraft.location,
          country: profileDraft.country,
          work_authorization: profileDraft.work_authorization,
          total_experience_years: Number(profileDraft.total_experience_years) || 0,
          education: profileDraft.education,
          certifications: profileDraft.certifications,
          canonical_skill_ids: profileDraft.canonical_skill_ids,
          top_k: Number(topK),
          include_ineligible: includeIneligible,
          domain_filter: domainFilter,
          ...weights,
        }),
      });
      if (!res.ok) throw new Error(await res.text());
      const data = await res.json();
      setResult(data);
      setStatusMessage(
        `Profile confirmed and re-persisted to all 3 DBs. Re-matched ${data.matches.length} jobs in ${data.latency_ms.total_ms} ms.`
      );
      refreshStats();
      loadResumes();
    } catch (e) {
      setError(`Profile update failed: ${e.message}`);
      setStatusMessage("");
    } finally {
      setProfileSaving(false);
    }
  }

  function exportJson() {
    if (!result) return;
    const blob = new Blob([JSON.stringify(result, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${result.candidate.candidate_id}_job_matches.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  async function handleLiveSearch() {
    const what = liveWhat.trim();
    if (!what) return;
    setLiveLoading(true);
    setLiveError("");
    setLiveResumePrompt("");
    setLiveResult(null);
    try {
      // Always verify resume existence against the backend before the final fetch attempt.
      const resumesRes = await fetch(`${API_BASE}/resumes?limit=50`);
      if (!resumesRes.ok) {
        throw new Error(`Could not verify uploaded resumes (HTTP ${resumesRes.status}).`);
      }
      const freshResumes = await resumesRes.json();
      setStoredResumes(freshResumes);

      const availableIds = new Set(freshResumes.map((r) => r.candidate_id));
      const activeId = result?.candidate?.candidate_id;
      let targetCandidateId = "";
      if (liveCandidateId && availableIds.has(liveCandidateId)) {
        targetCandidateId = liveCandidateId;
      } else if (activeId && availableIds.has(activeId)) {
        targetCandidateId = activeId;
      } else if (freshResumes.length > 0) {
        targetCandidateId = freshResumes[0].candidate_id;
      }

      if (!targetCandidateId) {
        setLiveResumePrompt(
          "Please upload or paste a resume first before fetching live jobs from Adzuna. We check for a saved resume so fetched jobs can be stored across the 3 local DBs and matched to your profile."
        );
        return;
      }
      setLiveCandidateId(targetCandidateId);

      const res = await fetch(`${API_BASE}/jobs/live/fetch-and-match`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          what,
          where: liveWhere.trim(),
          country: liveCountry,
          results_per_page: Number(liveResultsPerPage),
          candidate_id: targetCandidateId,
          top_k: Number(topK),
          include_ineligible: includeIneligible,
          domain_filter: domainFilter,
          ...weights,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        const detail = body?.detail || `HTTP ${res.status}`;
        if ((res.status === 400 || res.status === 404) && String(detail).toLowerCase().includes("resume")) {
          setLiveResumePrompt(detail);
          return;
        }
        throw new Error(detail);
      }
      const data = await res.json();
      setLiveResult(data);
      refreshStats();
      loadResumes();
    } catch (e) {
      setLiveError(e.message);
    } finally {
      setLiveLoading(false);
    }
  }

  async function handleBrowserPull() {
    const customUrls = customUrlsText
      .split(/\r?\n/)
      .map((u) => u.trim())
      .filter(Boolean);
    if (selectedPresetIds.length === 0 && customUrls.length === 0) {
      setBrowserError("Select at least one built-in job board or paste a custom URL.");
      return;
    }

    setBrowserLoading(true);
    setBrowserError("");
    setBrowserResumePrompt("");
    setBrowserResult(null);
    try {
      // Check uploaded resumes on backend before launching Blood Browser.
      const resumesRes = await fetch(`${API_BASE}/resumes?limit=50`);
      if (!resumesRes.ok) {
        throw new Error(`Could not verify uploaded resumes (HTTP ${resumesRes.status}).`);
      }
      const freshResumes = await resumesRes.json();
      setStoredResumes(freshResumes);

      const availableIds = new Set(freshResumes.map((r) => r.candidate_id));
      const activeId = result?.candidate?.candidate_id;
      let targetCid = "";
      if (browserCandidateId && availableIds.has(browserCandidateId)) {
        targetCid = browserCandidateId;
      } else if (activeId && availableIds.has(activeId)) {
        targetCid = activeId;
      } else if (freshResumes.length > 0) {
        targetCid = freshResumes[0].candidate_id;
      }

      if (!targetCid) {
        setBrowserResumePrompt(
          "Please upload or paste a resume first before pulling jobs with Blood Browser. We verify your resume before fetching so pulled jobs are saved to the 3 local DBs and matched to you."
        );
        return;
      }
      setBrowserCandidateId(targetCid);

      const res = await fetch(`${API_BASE}/jobs/browser/pull-and-match`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          preset_ids: selectedPresetIds,
          custom_urls: customUrls,
          keyword: browserKeyword.trim(),
          max_jobs_per_url: Number(browserMaxJobs),
          candidate_id: targetCid,
          top_k: Number(topK),
          include_ineligible: includeIneligible,
          domain_filter: domainFilter,
          ...weights,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        const detail = body?.detail || `HTTP ${res.status}`;
        if ((res.status === 400 || res.status === 404) && String(detail).toLowerCase().includes("resume")) {
          setBrowserResumePrompt(detail);
          return;
        }
        throw new Error(detail);
      }
      const data = await res.json();
      setBrowserResult(data);
      refreshStats();
      loadResumes();
    } catch (e) {
      setBrowserError(e.message);
    } finally {
      setBrowserLoading(false);
    }
  }

  const counts = stats?.counts || {};
  const busy = loading || profileSaving;

  return (
    <div className="container">
      <div className="header">
        <div>
          <h1>Local Recruitment AI Platform</h1>
          <p className="subtitle">
            100% Local • Zero Cloud • Zero LLM APIs • Symmetric 3-DB (SQLite JSON + FTS5 BM25 + FAISS
            all-MiniLM-L6-v2) + rustworkx Skill Graph
          </p>
        </div>
        <button className="btn" onClick={refreshStats}>
          Refresh 3-DB Stats
        </button>
      </div>

      {error && (
        <div className="error-box" role="alert">
          <span>{error}</span>
          <button className="error-close" onClick={() => setError("")} aria-label="Dismiss error">
            ×
          </button>
        </div>
      )}

      {busy && (
        <div className="status-box" role="status" aria-live="polite">
          <span className="spinner" aria-hidden="true" />
          <span>{statusMessage || "Working..."}</span>
        </div>
      )}

      {!busy && statusMessage && (
        <div className="status-box status-ok" role="status">
          <span>{statusMessage}</span>
          <button className="status-close" onClick={() => setStatusMessage("")} aria-label="Dismiss status">
            ×
          </button>
        </div>
      )}

      {!stats && !error && backendConnecting && (
        <div className="status-box">
          Connecting to local FastAPI backend at <code>{API_BASE}</code>...
        </div>
      )}

      {!stats && !error && !backendConnecting && (
        <div className="status-box">
          Not connected to local FastAPI backend at <code>{API_BASE}</code>. Click{" "}
          <strong>Refresh 3-DB Stats</strong> to retry.
        </div>
      )}

      <div className="stats-strip">
        <div className="stat-card">
          <div className="stat-label">Jobs (Structured JSON)</div>
          <div className="stat-val">{(counts.jobs_structured ?? 0).toLocaleString()}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Jobs (FTS5 BM25 Tokens)</div>
          <div className="stat-val">{(counts.jobs_fts_tokens ?? 0).toLocaleString()}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Jobs (FAISS Embeddings)</div>
          <div className="stat-val">{(counts.jobs_embeddings ?? 0).toLocaleString()}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Stored Resumes (3-DB)</div>
          <div className="stat-val">{(counts.resumes_structured ?? 0).toLocaleString()}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Skill Graph Nodes</div>
          <div className="stat-val">{(counts.ontology_skills ?? 0).toLocaleString()}</div>
        </div>
      </div>

      <div className="tabs">
        <button className={`tab-btn ${tab === "upload" ? "active" : ""}`} onClick={() => setTab("upload")}>
          1. Fresh Resume Upload → Matched Jobs
        </button>
        <button className={`tab-btn ${tab === "resumes" ? "active" : ""}`} onClick={() => setTab("resumes")}>
          2. Stored Resumes ({storedResumes.length})
        </button>
        <button className={`tab-btn ${tab === "graph" ? "active" : ""}`} onClick={() => setTab("graph")}>
          3. Skill Knowledge Graph
        </button>
        <button className={`tab-btn ${tab === "live" ? "active" : ""}`} onClick={() => setTab("live")}>
          4. Live Jobs (Adzuna API)
        </button>
        <button className={`tab-btn ${tab === "browser" ? "active" : ""}`} onClick={() => setTab("browser")}>
          5. Blood Browser (URLs)
        </button>
      </div>

      {tab === "upload" && (
        <>
          <div className="panel grid-2">
            <div>
              <h3 style={{ marginTop: 0 }}>Upload Fresh Resume (Cold Start)</h3>
              <div className="dropzone">
                <input
                  type="file"
                  accept=".pdf,.docx,.txt"
                  onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
                />
                <div style={{ fontSize: "0.82rem", color: "#475569", marginTop: 8 }}>
                  Supports <strong>PDF, DOCX, or TXT</strong> — parsed 100% locally and persisted to SQLite,
                  FTS5, and FAISS.
                </div>
                <div className="btn-row" style={{ justifyContent: "center" }}>
                  <button
                    className="btn btn-primary"
                    disabled={!selectedFile || busy}
                    onClick={handleFileSubmit}
                  >
                    {loading ? "Matching..." : "Upload & Find Best Jobs"}
                  </button>
                </div>
              </div>

              <label style={{ fontWeight: 600, fontSize: "0.85rem", display: "block", marginBottom: 6 }}>
                Or Paste Resume Text Directly
              </label>
              <textarea
                value={rawText}
                onChange={(e) => setRawText(e.target.value)}
                placeholder="Paste resume text here..."
              />
              <div className="btn-row">
                <button
                  className="btn btn-primary"
                  disabled={!rawText.trim() || busy}
                  onClick={() => handleTextSubmit()}
                >
                  {loading ? "Matching..." : "Match Pasted Resume"}
                </button>
                <button
                  className="btn"
                  disabled={busy}
                  onClick={() => {
                    setRawText(SAMPLE_RESUMES.synonym_swe);
                    handleTextSubmit(SAMPLE_RESUMES.synonym_swe);
                  }}
                >
                  Test: Synonym Backend Engineer
                </button>
                <button
                  className="btn"
                  disabled={busy}
                  onClick={() => {
                    setRawText(SAMPLE_RESUMES.ineligible_nurse);
                    handleTextSubmit(SAMPLE_RESUMES.ineligible_nurse);
                  }}
                >
                  Test: Hard-Rule Ineligible Candidate
                </button>
              </div>
              {matchError && (
                <div className="error-box" role="alert" style={{ marginTop: 12 }}>
                  <span>{matchError}</span>
                  <button
                    className="error-close"
                    onClick={() => setMatchError("")}
                    aria-label="Dismiss match error"
                  >
                    ×
                  </button>
                </div>
              )}
            </div>

            <div>
              <h3 style={{ marginTop: 0 }}>Retrieval & Scoring Controls</h3>
              <div className="controls-grid">
                <div className="control-item">
                  <label>Top K Matched Jobs</label>
                  <input
                    type="number"
                    min={5}
                    max={50}
                    value={topK}
                    onChange={(e) => setTopK(Number(e.target.value))}
                  />
                </div>
                <div className="control-item">
                  <label>Domain Filter</label>
                  <select value={domainFilter} onChange={(e) => setDomainFilter(e.target.value)}>
                    <option value="all">All Domains</option>
                    <option value="software_engineering">Software Engineering</option>
                    <option value="healthcare">Healthcare</option>
                    <option value="finance">Finance</option>
                    <option value="ai_ml">AI & ML</option>
                    <option value="sales">Sales</option>
                    <option value="general">General</option>
                  </select>
                </div>
              </div>

              <label style={{ display: "flex", alignItems: "center", gap: 8, margin: "12px 0", fontSize: "0.86rem" }}>
                <input
                  type="checkbox"
                  checked={includeIneligible}
                  onChange={(e) => setIncludeIneligible(e.target.checked)}
                />
                Show ineligible jobs (explicitly labeled E = 0, ranked below eligible)
              </label>

              <div style={{ marginTop: 10 }}>
                <div style={{ fontSize: "0.82rem", fontWeight: 700, marginBottom: 6 }}>
                  Weighted Formula (never overrides E = 0)
                </div>
                {[
                  ["w_e", "Eligibility (w_e)"],
                  ["w_s", "Core-Skill Fit (w_s)"],
                  ["w_x", "Experience Fit (w_x)"],
                  ["w_t", "Transferable Fit (w_t)"],
                  ["w_p", "Preference Fit (w_p)"],
                ].map(([key, label]) => (
                  <div key={key} style={{ marginBottom: 6 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.78rem" }}>
                      <span>{label}</span>
                      <strong>{weights[key].toFixed(2)}</strong>
                    </div>
                    <input
                      type="range"
                      min="0"
                      max="0.8"
                      step="0.05"
                      value={weights[key]}
                      onChange={(e) => setWeights({ ...weights, [key]: parseFloat(e.target.value) })}
                      style={{ width: "100%" }}
                    />
                  </div>
                ))}
              </div>
            </div>
          </div>

          {result && (
            <>
              <div className="panel">
                <div className="job-top">
                  <div>
                    <h3 style={{ margin: "0 0 4px" }}>
                      Parsed Profile: {result.candidate.name} ({result.candidate.candidate_id})
                    </h3>
                    <div style={{ fontSize: "0.88rem", color: "#475569" }}>
                      <strong>{result.candidate.current_title}</strong> • {result.candidate.total_experience_years} yrs •{" "}
                      {result.candidate.seniority_label} • Auth: {result.candidate.work_authorization || "Unspecified"} •{" "}
                      Location: {result.candidate.location || "Unspecified"}
                    </div>
                  </div>
                  <div className="btn-row" style={{ marginTop: 0 }}>
                    <span className="badge badge-info">
                      Searched {result.total_jobs_searched.toLocaleString()} jobs → Recalled {result.recalled_pool_size}
                    </span>
                    <button className="btn" onClick={exportJson} title="Download the full match result as JSON">
                      Export JSON
                    </button>
                  </div>
                </div>

                <div className="chip-list" style={{ marginTop: 10 }}>
                  {result.candidate.canonical_skill_ids.map((s) => (
                    <span className="chip" key={s}>
                      {s}
                    </span>
                  ))}
                </div>

                <div className="receipt-grid">
                  <div className="receipt-box">
                    <strong>1. Structured JSON DB:</strong>
                    <div>{result.stored_in_dbs.structured_db}</div>
                  </div>
                  <div className="receipt-box">
                    <strong>2. Token / BM25 DB:</strong>
                    <div>{result.stored_in_dbs.tokens_db}</div>
                  </div>
                  <div className="receipt-box">
                    <strong>3. Embeddings DB:</strong>
                    <div>{result.stored_in_dbs.embeddings_db}</div>
                  </div>
                </div>

                <div className="latency-bar">
                  <span className="latency-pill">Parse: {result.latency_ms.parse_ms} ms</span>
                  <span className="latency-pill">3-DB Store: {result.latency_ms.store_3db_ms} ms</span>
                  <span className="latency-pill">BM25 (FTS5): {result.latency_ms.bm25_ms} ms</span>
                  <span className="latency-pill">FAISS Context: {result.latency_ms.faiss_ms} ms</span>
                  <span className="latency-pill">Graph SQL: {result.latency_ms.graph_sql_ms} ms</span>
                  <span className="latency-pill">Rerank & Gate: {result.latency_ms.rerank_ms} ms</span>
                  <span className="latency-pill">Total: {result.latency_ms.total_ms} ms</span>
                </div>
              </div>

              {profileDraft && (
                <div className="panel profile-edit">
                  <div className="job-top">
                    <div>
                      <h3 style={{ margin: "0 0 4px" }}>Confirm Parsed Profile (editable)</h3>
                      <p className="subtitle" style={{ margin: 0 }}>
                        Add/remove canonical skills, fix experience years or work authorization, then re-run
                        matching immediately. The confirmed profile is re-persisted into SQLite, FTS5, and FAISS.
                      </p>
                    </div>
                    <span className="badge badge-warn">100% local • zero LLM</span>
                  </div>

                  <div className="edit-grid">
                    <div className="control-item">
                      <label htmlFor="profile-name">Name</label>
                      <input
                        id="profile-name"
                        type="text"
                        value={profileDraft.name}
                        onChange={(e) => updateDraft("name", e.target.value)}
                      />
                    </div>
                    <div className="control-item">
                      <label htmlFor="profile-title">Current title</label>
                      <input
                        id="profile-title"
                        type="text"
                        value={profileDraft.current_title}
                        onChange={(e) => updateDraft("current_title", e.target.value)}
                      />
                    </div>
                    <div className="control-item">
                      <label htmlFor="profile-exp">Total experience (years)</label>
                      <input
                        id="profile-exp"
                        type="number"
                        min="0"
                        max="60"
                        step="0.5"
                        value={profileDraft.total_experience_years}
                        onChange={(e) =>
                          updateDraft(
                            "total_experience_years",
                            e.target.value === "" ? "" : Number(e.target.value)
                          )
                        }
                      />
                    </div>
                    <div className="control-item">
                      <label htmlFor="profile-auth">Work authorization</label>
                      <input
                        id="profile-auth"
                        type="text"
                        list="work-auth-options"
                        value={profileDraft.work_authorization}
                        onChange={(e) => updateDraft("work_authorization", e.target.value)}
                      />
                      <datalist id="work-auth-options">
                        {WORK_AUTH_OPTIONS.map((opt) => (
                          <option key={opt} value={opt} />
                        ))}
                      </datalist>
                    </div>
                    <div className="control-item">
                      <label htmlFor="profile-location">Location</label>
                      <input
                        id="profile-location"
                        type="text"
                        value={profileDraft.location}
                        onChange={(e) => updateDraft("location", e.target.value)}
                      />
                    </div>
                    <div className="control-item">
                      <label htmlFor="profile-education">Education</label>
                      <input
                        id="profile-education"
                        type="text"
                        value={profileDraft.education}
                        onChange={(e) => updateDraft("education", e.target.value)}
                      />
                    </div>
                  </div>

                  <div style={{ marginTop: 14 }}>
                    <div className="label-row">
                      <strong>Canonical skills ({profileDraft.canonical_skill_ids.length})</strong>
                      <span className="subtitle" style={{ fontSize: "0.78rem" }}>
                        Remove a chip or add a taxonomy skill below.
                      </span>
                    </div>
                    <div className="chip-list">
                      {profileDraft.canonical_skill_ids.length === 0 && (
                        <span className="subtitle" style={{ fontSize: "0.82rem" }}>
                          No canonical skills selected. Add at least one for meaningful matching.
                        </span>
                      )}
                      {profileDraft.canonical_skill_ids.map((sid) => (
                        <span className="chip chip-editable" key={sid}>
                          <span>
                            {skillNames[sid] || sid} <span className="chip-id">({sid})</span>
                          </span>
                          <button
                            type="button"
                            className="chip-remove"
                            onClick={() => removeSkill(sid)}
                            aria-label={`Remove ${skillNames[sid] || sid}`}
                            title="Remove skill"
                          >
                            ×
                          </button>
                        </span>
                      ))}
                    </div>

                    <div className="skill-add-row">
                      <select
                        aria-label="Add canonical skill"
                        value={skillToAdd}
                        onChange={(e) => setSkillToAdd(e.target.value)}
                      >
                        <option value="">Add a canonical skill…</option>
                        {availableSkills.map((s) => (
                          <option key={s.canonical_id} value={s.canonical_id}>
                            {s.canonical_id} — {s.canonical_name} ({s.domain})
                          </option>
                        ))}
                      </select>
                      <button type="button" className="btn" onClick={addSkill} disabled={!skillToAdd}>
                        + Add skill
                      </button>
                    </div>
                  </div>

                  {profileDraft.certifications.length > 0 && (
                    <div style={{ marginTop: 12, fontSize: "0.82rem" }}>
                      <strong>Parsed certifications:</strong> {profileDraft.certifications.join(", ")}
                    </div>
                  )}

                  <div className="btn-row">
                    <button
                      className="btn btn-primary"
                      onClick={handleProfileSubmit}
                      disabled={profileSaving}
                    >
                      {profileSaving ? "Saving & re-matching..." : "Confirm edits & re-run matching"}
                    </button>
                    <button
                      className="btn"
                      onClick={() => {
                        setProfileDraft(makeProfileDraft(result.candidate));
                        setSkillToAdd("");
                      }}
                      disabled={profileSaving}
                    >
                      Reset to parsed values
                    </button>
                  </div>

                  {result.profile_warnings?.length > 0 && (
                    <div className="warning-box">
                      <strong>Profile warnings:</strong>
                      <ul>
                        {result.profile_warnings.map((w, i) => (
                          <li key={i}>{w}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}

              <div className="results-heading">
                <h3 style={{ margin: 0 }}>Top Matched Jobs ({result.matches.length})</h3>
                <button className="btn" onClick={exportJson}>
                  Export JSON
                </button>
              </div>
              {result.matches.map((m, idx) => {
                const sc = m.scores;
                const elig = sc.eligibility === 1.0;
                return (
                  <div key={m.job_id} className={`job-card ${elig ? "eligible" : "ineligible"}`}>
                    <div className="job-top">
                      <div>
                        <div style={{ fontSize: "1.08rem", fontWeight: 700 }}>
                          #{idx + 1} {m.job_title} — {m.company}
                        </div>
                        <div style={{ fontSize: "0.84rem", color: "#475569" }}>
                          {m.job_id} • {m.domain} • {m.seniority_label} • {m.location || "Flexible"} ({m.remote_policy})
                        </div>
                      </div>
                      <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                        <span className={`badge ${elig ? "badge-ok" : "badge-bad"}`}>
                          {elig ? "ELIGIBLE (E=1)" : "INELIGIBLE (E=0)"}
                        </span>
                        <span className="badge badge-info">
                          Final Score: {Math.round(sc.final_rank_score * 100)}%
                        </span>
                      </div>
                    </div>

                    {!elig && (
                      <div className="ineligible-note">
                        Hard eligibility gate failed → MatchScore forced to <strong>0.0 (0%)</strong>; this job can
                        never outrank an eligible job.
                      </div>
                    )}

                    <div className="score-grid">
                      <ScoreBar label="Eligibility (E)" value={sc.eligibility} />
                      <ScoreBar label="Core Skill (S)" value={sc.core_skill_fit} />
                      <ScoreBar label="Experience (X)" value={sc.experience_fit} />
                      <ScoreBar label="Transferable (T)" value={sc.transferable_fit} />
                      <ScoreBar label="Preference (P)" value={sc.preference_fit} />
                      <ScoreBar label="Risk / Gap" value={sc.risk_gap_score} inverse />
                    </div>

                    <div style={{ fontSize: "0.82rem", color: "#475569", marginBottom: 10 }}>
                      <strong>3-Channel Recall:</strong> BM25 `{m.retrieval.bm25_score}` • FAISS Context `
                      {m.retrieval.dense_score}` • Graph `{m.retrieval.graph_score}` • Exact KW `
                      {Math.round(m.retrieval.exact_keyword_overlap * 100)}%` vs Canonical `
                      {Math.round(m.retrieval.canonical_skill_coverage * 100)}%`
                    </div>

                    <div className="skill-match-grid">
                      <div className="skill-match-row">
                        <span className="skill-label ok">Matched core</span>
                        {(m.matched_core_skills || []).length > 0 ? (
                          m.matched_core_skills.map((s) => (
                            <span className="badge badge-ok" key={s}>
                              {s}
                            </span>
                          ))
                        ) : (
                          <span className="subtitle">None direct</span>
                        )}
                      </div>
                      <div className="skill-match-row">
                        <span className="skill-label bad">Core gaps</span>
                        {(m.missing_core_skills || []).length > 0 ? (
                          m.missing_core_skills.map((s) => (
                            <span className="badge badge-bad" key={s}>
                              {s}
                            </span>
                          ))
                        ) : (
                          <span className="subtitle">No gaps</span>
                        )}
                      </div>
                    </div>

                    <ul style={{ margin: "6px 0 10px", paddingLeft: 18, fontSize: "0.86rem" }}>
                      {m.detailed_explanation.map((b, i) => (
                        <li key={i}>{b}</li>
                      ))}
                    </ul>

                    {m.transferable_matches?.length > 0 && (
                      <div style={{ fontSize: "0.84rem", marginBottom: 8 }}>
                        <strong>Graph Transfer Paths: </strong>
                        {m.transferable_matches.map((tm, i) => (
                          <span className="badge badge-info" key={i} style={{ marginRight: 6 }}>
                            {tm.path.join(" → ")} ({Math.round(tm.transfer_weight * 100)}%)
                          </span>
                        ))}
                      </div>
                    )}

                    {m.evidence?.length > 0 && (
                      <div style={{ fontSize: "0.82rem", color: "#334155", marginTop: 6 }}>
                        <strong>Evidence Spans:</strong>
                        {m.evidence.slice(0, 3).map((ev, i) => (
                          <div key={i} style={{ marginTop: 3 }}>
                            • <strong>{ev.skill_or_claim}</strong> [{ev.proficiency_signal}] — &ldquo;{ev.quote}&rdquo;
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </>
          )}
        </>
      )}

      {tab === "resumes" && (
        <div className="panel">
          <h3 style={{ marginTop: 0 }}>Uploaded Resumes Persisted in All 3 Local DBs</h3>
          {storedResumes.length === 0 ? (
            <p className="subtitle">No resumes uploaded yet. Upload one in Tab 1.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Candidate ID</th>
                  <th>Name</th>
                  <th>Title</th>
                  <th>Domain</th>
                  <th>Exp (yrs)</th>
                  <th>Work Auth</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {storedResumes.map((r) => (
                  <tr key={r.candidate_id}>
                    <td>{r.candidate_id}</td>
                    <td>{r.name}</td>
                    <td>{r.current_title}</td>
                    <td>{r.domain}</td>
                    <td>{r.total_experience_years}</td>
                    <td>{r.work_authorization}</td>
                    <td>
                      <button className="btn" onClick={() => runForStoredCandidate(r.candidate_id)}>
                        Re-Match Jobs
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {tab === "graph" && (
        <div className="panel">
          <h3 style={{ marginTop: 0 }}>Canonical Skill Knowledge Graph (rustworkx / ESCO-Aligned)</h3>
          <select
            value={selectedSkill}
            onChange={(e) => setSelectedSkill(e.target.value)}
            style={{ padding: 8, minWidth: 320, marginBottom: 14 }}
          >
            {skills.map((s) => (
              <option key={s.canonical_id} value={s.canonical_id}>
                {s.canonical_id} — {s.canonical_name} ({s.domain})
              </option>
            ))}
          </select>

          {skillDetail && (
            <div>
              <div style={{ fontSize: "0.86rem", marginBottom: 10 }}>
                <strong>ESCO URI:</strong> <code>{skillDetail.esco_uri}</code> •{" "}
                <strong>Synonyms:</strong> {skillDetail.synonyms.join(", ")}
              </div>
              <div className="grid-2">
                <div>
                  <h4>Transfers TO (Outgoing Edges)</h4>
                  <table>
                    <thead>
                      <tr>
                        <th>Target Skill</th>
                        <th>Weight</th>
                      </tr>
                    </thead>
                    <tbody>
                      {skillDetail.transfers_to.map((e) => (
                        <tr key={e.skill_id}>
                          <td>
                            {e.canonical_name} ({e.skill_id})
                          </td>
                          <td>{Math.round(e.weight * 100)}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div>
                  <h4>Transfers FROM (Incoming Edges)</h4>
                  <table>
                    <thead>
                      <tr>
                        <th>Source Skill</th>
                        <th>Weight</th>
                      </tr>
                    </thead>
                    <tbody>
                      {skillDetail.transfers_from.map((e) => (
                        <tr key={e.skill_id}>
                          <td>
                            {e.canonical_name} ({e.skill_id})
                          </td>
                          <td>{Math.round(e.weight * 100)}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {tab === "live" && (
        <div className="panel">
          <div className="job-top">
            <div>
              <h3 style={{ margin: "0 0 4px" }}>Live Job Search (Adzuna → 3 Local DBs → Match)</h3>
              <p className="subtitle" style={{ margin: 0 }}>
                Requires an uploaded resume before fetching. Fetched Adzuna jobs are split and saved
                into all 3 local DBs (SQLite JSON, FTS5 BM25, FAISS), then matched against your resume.
              </p>
            </div>
            <span className="badge badge-info">saved to 3 local DBs • matched to resume</span>
          </div>

          {storedResumes.length === 0 ? (
            <div className="status-box" style={{ marginTop: 14, justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
              <span>
                No uploaded resume found yet. Upload or paste your resume first so we can verify it
                before fetching Adzuna jobs and matching them across the 3 local DBs.
              </span>
              <button className="btn btn-primary" onClick={() => setTab("upload")}>
                Go to Upload Resume →
              </button>
            </div>
          ) : (
            <div className="control-item" style={{ marginTop: 14, maxWidth: 460 }}>
              <label htmlFor="live-candidate">Match Against Uploaded Resume</label>
              <select
                id="live-candidate"
                value={
                  liveCandidateId && storedResumes.some((r) => r.candidate_id === liveCandidateId)
                    ? liveCandidateId
                    : result?.candidate?.candidate_id &&
                      storedResumes.some((r) => r.candidate_id === result.candidate.candidate_id)
                    ? result.candidate.candidate_id
                    : storedResumes[0]?.candidate_id || ""
                }
                onChange={(e) => {
                  setLiveCandidateId(e.target.value);
                  setLiveResumePrompt("");
                }}
              >
                {storedResumes.map((r) => (
                  <option key={r.candidate_id} value={r.candidate_id}>
                    {r.name} — {r.current_title || r.domain} ({r.candidate_id})
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="controls-grid" style={{ marginTop: 14 }}>
            <div className="control-item">
              <label htmlFor="live-what">Keywords</label>
              <input
                id="live-what"
                type="text"
                value={liveWhat}
                placeholder='e.g. "software engineer"'
                onChange={(e) => setLiveWhat(e.target.value)}
              />
            </div>
            <div className="control-item">
              <label htmlFor="live-where">Location (optional)</label>
              <input
                id="live-where"
                type="text"
                value={liveWhere}
                placeholder="e.g. bengaluru"
                onChange={(e) => setLiveWhere(e.target.value)}
              />
            </div>
            <div className="control-item">
              <label htmlFor="live-country">Country</label>
              <select
                id="live-country"
                value={liveCountry}
                onChange={(e) => setLiveCountry(e.target.value)}
              >
                {ADZUNA_COUNTRIES.map(([code, name]) => (
                  <option key={code} value={code}>
                    {name} ({code})
                  </option>
                ))}
              </select>
            </div>
            <div className="control-item">
              <label htmlFor="live-rpp">Results per page</label>
              <select
                id="live-rpp"
                value={liveResultsPerPage}
                onChange={(e) => setLiveResultsPerPage(Number(e.target.value))}
              >
                <option value={10}>10</option>
                <option value={20}>20</option>
                <option value={50}>50</option>
              </select>
            </div>
          </div>

          <div className="btn-row">
            <button
              className="btn btn-primary"
              onClick={handleLiveSearch}
              disabled={!liveWhat.trim() || liveLoading}
            >
              {liveLoading ? "Checking resume, fetching & matching..." : "Search, Save to 3 DBs & Match"}
            </button>
          </div>

          {liveLoading && (
            <div className="status-box" role="status" aria-live="polite">
              <span className="spinner" aria-hidden="true" />
              <span>
                Verifying resume, fetching Adzuna jobs, splitting into 3 local DBs, and matching...
              </span>
            </div>
          )}

          {liveResumePrompt && (
            <div className="error-box" role="alert" style={{ flexWrap: "wrap", gap: 10 }}>
              <span>{liveResumePrompt}</span>
              <button className="btn btn-primary" onClick={() => setTab("upload")}>
                Upload Resume First →
              </button>
            </div>
          )}

          {liveError && (
            <div className="error-box" role="alert">
              <span>Live search failed: {liveError}</span>
            </div>
          )}

          {liveResult && (() => {
            const metaById = {};
            (liveResult.fetched_jobs || []).forEach((fj) => {
              metaById[fj.job_id] = fj;
            });
            const matches = liveResult.match_response?.matches || [];
            const receipts = liveResult.stored_jobs_in_3dbs || {};
            return (
              <>
                <div className="status-box status-ok" role="status" style={{ flexWrap: "wrap", gap: 10, justifyContent: "space-between" }}>
                  <div>
                    <strong>
                      Fetched {liveResult.fetched_count ?? 0} Adzuna jobs → Saved {liveResult.ingested_count ?? 0} to all 3 local DBs
                      ({liveResult.new_jobs_added ?? 0} new) → Matched against{" "}
                      {liveResult.match_response?.candidate?.name || liveResult.candidate_id}
                    </strong>
                    <div style={{ fontSize: "0.78rem", marginTop: 4 }}>
                      {receipts.structured_db} • {receipts.tokens_db} • {receipts.embeddings_db}
                    </div>
                  </div>
                  <button
                    className="btn"
                    onClick={() => {
                      if (liveResult.match_response) {
                        setResult(liveResult.match_response);
                        setTab("upload");
                      }
                    }}
                  >
                    Open Full Breakdown in Tab 1 →
                  </button>
                </div>

                <div className="results-heading">
                  <h3 style={{ margin: 0 }}>Matched Jobs ({matches.length})</h3>
                  <span className="badge badge-info">
                    Adzuna reports {(liveResult.adzuna_total_count || 0).toLocaleString()} total postings • Searched{" "}
                    {(liveResult.match_response?.total_jobs_searched || 0).toLocaleString()} local jobs
                  </span>
                </div>

                {matches.length === 0 && (
                  <p className="subtitle">No matching jobs found. Try broader keywords or another country.</p>
                )}

                {matches.map((m) => {
                  const adz = metaById[m.job_id];
                  const eligible = m.scores?.eligibility === 1;
                  return (
                    <div className={`job-card ${eligible ? "" : "ineligible"}`} key={m.job_id}>
                      <div className="job-top">
                        <div>
                          <div style={{ fontSize: "1.02rem", fontWeight: 700 }}>
                            {m.job_title}{" "}
                            {adz && <span className="badge badge-info" style={{ marginLeft: 6 }}>Adzuna</span>}
                          </div>
                          <div style={{ fontSize: "0.84rem", color: "#475569" }}>
                            {m.company || "Unknown company"} • {m.location || "Location not specified"} • {m.remote_policy}
                          </div>
                        </div>
                        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                          <span className={`badge ${eligible ? "badge-ok" : "badge-bad"}`}>
                            {eligible ? `Eligible • ${Math.round((m.scores?.final_rank_score || 0) * 100)}%` : "Ineligible (E = 0)"}
                          </span>
                          {adz?.salary_min != null && adz?.salary_max != null && (
                            <span className="badge badge-ok">
                              Salary: {adz.salary_min.toLocaleString()} – {adz.salary_max.toLocaleString()}
                            </span>
                          )}
                        </div>
                      </div>
                      {m.explanation_summary && (
                        <p style={{ fontSize: "0.84rem", margin: "6px 0" }}>{m.explanation_summary}</p>
                      )}
                      {adz?.url && (
                        <a className="live-job-link" href={adz.url} target="_blank" rel="noreferrer">
                          View posting on Adzuna →
                        </a>
                      )}
                    </div>
                  );
                })}
              </>
            );
          })()}
        </div>
      )}

      {tab === "browser" && (
        <div className="panel">
          <div className="job-top">
            <div>
              <h3 style={{ margin: "0 0 4px" }}>Blood Browser — Built-in & Custom URL Job Puller</h3>
              <p className="subtitle" style={{ margin: 0 }}>
                Uses lightweight non-Chromium <strong>Blood Browser</strong> to pull jobs from
                built-in portals or your own links, splits and saves them into all 3 local DBs
                (SQLite JSON, FTS5 BM25, FAISS), and matches them against your uploaded resume.
              </p>
            </div>
            <span className={`badge ${browserEngine?.available === false ? "badge-bad" : "badge-info"}`}>
              {browserEngine?.available === false ? "Blood Browser unavailable" : "Blood Browser • 3-DB sync"}
            </span>
          </div>

          {storedResumes.length === 0 ? (
            <div className="status-box" style={{ marginTop: 14, justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
              <span>
                Upload or paste a resume first before pulling jobs with Blood Browser. We verify a
                saved resume exists before fetching any URL.
              </span>
              <button className="btn btn-primary" onClick={() => setTab("upload")}>
                Go to Upload Resume →
              </button>
            </div>
          ) : (
            <div className="control-item" style={{ marginTop: 14, maxWidth: 480 }}>
              <label htmlFor="browser-candidate">Match Against Uploaded Resume</label>
              <select
                id="browser-candidate"
                value={
                  browserCandidateId && storedResumes.some((r) => r.candidate_id === browserCandidateId)
                    ? browserCandidateId
                    : result?.candidate?.candidate_id &&
                      storedResumes.some((r) => r.candidate_id === result.candidate.candidate_id)
                    ? result.candidate.candidate_id
                    : storedResumes[0]?.candidate_id || ""
                }
                onChange={(e) => {
                  setBrowserCandidateId(e.target.value);
                  setBrowserResumePrompt("");
                }}
              >
                {storedResumes.map((r) => (
                  <option key={r.candidate_id} value={r.candidate_id}>
                    {r.name} — {r.current_title || r.domain} ({r.candidate_id})
                  </option>
                ))}
              </select>
            </div>
          )}

          <div style={{ marginTop: 16 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
              <strong style={{ fontSize: "0.9rem" }}>
                Built-in Job Board Links ({selectedPresetIds.length} / {browserSources.length} selected)
              </strong>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="btn"
                  onClick={() => setSelectedPresetIds(browserSources.filter((s) => s.default).map((s) => s.id))}
                >
                  Recommended
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() => setSelectedPresetIds(browserSources.map((s) => s.id))}
                >
                  Select All
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() => setSelectedPresetIds([])}
                >
                  Clear
                </button>
              </div>
            </div>

            {["Remote & Global", "Startup & Developer", "India-Focused"].map((cat) => {
              const items = browserSources.filter((s) => s.category === cat);
              if (items.length === 0) return null;
              return (
                <div key={cat} style={{ marginTop: 10 }}>
                  <div style={{ fontSize: "0.78rem", fontWeight: 700, color: "#475569", marginBottom: 4 }}>
                    {cat}
                  </div>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                    {items.map((src) => {
                      const active = selectedPresetIds.includes(src.id);
                      return (
                        <label
                          key={src.id}
                          style={{
                            display: "inline-flex",
                            alignItems: "center",
                            gap: 6,
                            padding: "4px 10px",
                            borderRadius: 999,
                            border: active ? "1px solid #2563eb" : "1px solid #cbd5e1",
                            background: active ? "#eff6ff" : "#fff",
                            fontSize: "0.8rem",
                            cursor: "pointer",
                          }}
                          title={src.url}
                        >
                          <input
                            type="checkbox"
                            checked={active}
                            onChange={() =>
                              setSelectedPresetIds((prev) =>
                                prev.includes(src.id)
                                  ? prev.filter((x) => x !== src.id)
                                  : [...prev, src.id]
                              )
                            }
                          />
                          <span>{src.name}</span>
                        </label>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>

          <div className="controls-grid" style={{ marginTop: 16 }}>
            <div className="control-item">
              <label htmlFor="browser-keyword">Keyword Filter (optional)</label>
              <input
                id="browser-keyword"
                type="text"
                value={browserKeyword}
                placeholder="e.g. python backend kubernetes"
                onChange={(e) => setBrowserKeyword(e.target.value)}
              />
            </div>
            <div className="control-item">
              <label htmlFor="browser-max-jobs">Max Jobs per URL</label>
              <select
                id="browser-max-jobs"
                value={browserMaxJobs}
                onChange={(e) => setBrowserMaxJobs(Number(e.target.value))}
              >
                <option value={5}>5</option>
                <option value={8}>8</option>
                <option value={12}>12</option>
                <option value={20}>20</option>
              </select>
            </div>
          </div>

          <div style={{ marginTop: 12 }}>
            <label htmlFor="browser-custom-urls" style={{ fontWeight: 600, fontSize: "0.85rem", display: "block", marginBottom: 6 }}>
              Custom Job or Career Page URLs (optional, one per line)
            </label>
            <textarea
              id="browser-custom-urls"
              value={customUrlsText}
              onChange={(e) => setCustomUrlsText(e.target.value)}
              placeholder={"https://weworkremotely.com/categories/remote-back-end-programming-jobs\nhttps://www.python.org/jobs/"}
              style={{ minHeight: 86 }}
            />
          </div>

          <div className="btn-row">
            <button
              className="btn btn-primary"
              onClick={handleBrowserPull}
              disabled={browserLoading}
            >
              {browserLoading
                ? "Running Blood Browser & Matching..."
                : "Pull Jobs with Blood Browser, Save to 3 DBs & Match"}
            </button>
          </div>

          {browserLoading && (
            <div className="status-box" role="status" aria-live="polite">
              <span className="spinner" aria-hidden="true" />
              <span>
                Checking resume, rendering URLs in Blood Browser, saving to SQLite/FTS5/FAISS, and matching...
              </span>
            </div>
          )}

          {browserResumePrompt && (
            <div className="error-box" role="alert" style={{ flexWrap: "wrap", gap: 10 }}>
              <span>{browserResumePrompt}</span>
              <button className="btn btn-primary" onClick={() => setTab("upload")}>
                Upload Resume First →
              </button>
            </div>
          )}

          {browserError && (
            <div className="error-box" role="alert">
              <span>Blood Browser pull failed: {browserError}</span>
            </div>
          )}

          {browserResult && (() => {
            const metaById = {};
            (browserResult.pulled_jobs || []).forEach((pj) => {
              metaById[pj.job_id] = pj;
            });
            const matches = browserResult.match_response?.matches || [];
            const receipts = browserResult.stored_jobs_in_3dbs || {};
            const reports = browserResult.source_reports || [];
            return (
              <>
                <div className="status-box status-ok" role="status" style={{ flexWrap: "wrap", gap: 10, justifyContent: "space-between" }}>
                  <div>
                    <strong>
                      Pulled {browserResult.fetched_count ?? 0} jobs via Blood Browser → Saved{" "}
                      {browserResult.ingested_count ?? 0} to all 3 local DBs ({browserResult.new_jobs_added ?? 0} new) →
                      Matched against {browserResult.match_response?.candidate?.name || browserResult.candidate_id}
                    </strong>
                    <div style={{ fontSize: "0.78rem", marginTop: 4 }}>
                      {receipts.structured_db} • {receipts.tokens_db} • {receipts.embeddings_db}
                    </div>
                  </div>
                  <button
                    className="btn"
                    onClick={() => {
                      if (browserResult.match_response) {
                        setResult(browserResult.match_response);
                        setTab("upload");
                      }
                    }}
                  >
                    Open Full Breakdown in Tab 1 →
                  </button>
                </div>

                {reports.length > 0 && (
                  <div style={{ marginTop: 12, display: "flex", flexWrap: "wrap", gap: 6 }}>
                    {reports.map((rep, idx) => (
                      <span
                        key={idx}
                        className={`badge ${
                          rep.status === "ok"
                            ? "badge-ok"
                            : rep.status === "blocked" || rep.status === "error"
                            ? "badge-bad"
                            : "badge-warn"
                        }`}
                        title={rep.error || `${rep.mode || ""} (${rep.elapsed_ms || 0} ms)`}
                      >
                        {rep.url}: {rep.status === "ok" ? `${rep.jobs_extracted} jobs` : rep.error || rep.status}
                      </span>
                    ))}
                  </div>
                )}

                <div className="results-heading">
                  <h3 style={{ margin: 0 }}>Matched Jobs ({matches.length})</h3>
                  <span className="badge badge-info">
                    Searched {(browserResult.match_response?.total_jobs_searched || 0).toLocaleString()} local jobs
                  </span>
                </div>

                {matches.map((m) => {
                  const pulled = metaById[m.job_id];
                  const eligible = m.scores?.eligibility === 1;
                  return (
                    <div className={`job-card ${eligible ? "" : "ineligible"}`} key={m.job_id}>
                      <div className="job-top">
                        <div>
                          <div style={{ fontSize: "1.02rem", fontWeight: 700 }}>
                            {m.job_title}{" "}
                            {pulled && (
                              <span className="badge badge-info" style={{ marginLeft: 6 }}>
                                {pulled.source}
                              </span>
                            )}
                          </div>
                          <div style={{ fontSize: "0.84rem", color: "#475569" }}>
                            {m.company || "Unknown company"} • {m.location || "Location not specified"} • {m.remote_policy}
                          </div>
                        </div>
                        <span className={`badge ${eligible ? "badge-ok" : "badge-bad"}`}>
                          {eligible
                            ? `Eligible • ${Math.round((m.scores?.final_rank_score || 0) * 100)}%`
                            : "Ineligible (E = 0)"}
                        </span>
                      </div>
                      {m.explanation_summary && (
                        <p style={{ fontSize: "0.84rem", margin: "6px 0" }}>{m.explanation_summary}</p>
                      )}
                      {pulled?.url && (
                        <a className="live-job-link" href={pulled.url} target="_blank" rel="noreferrer">
                          Open job link →
                        </a>
                      )}
                    </div>
                  );
                })}
              </>
            );
          })()}
        </div>
      )}
    </div>
  );
}
