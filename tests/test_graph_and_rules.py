"""Unit tests for SkillKnowledgeGraph transferability, DeterministicRulesEngine, and tokenizer."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.rules_engine import DeterministicRulesEngine  # noqa: E402
from src.taxonomy_graph import SkillKnowledgeGraph  # noqa: E402
from src.tokenizer import tokenize  # noqa: E402


def _mini_ontology() -> dict:
    return {
        "SWE_GO": {
            "canonical_id": "SWE_GO",
            "canonical_name": "Go",
            "domain": "software_engineering",
            "synonyms": ["golang"],
            "transferable_to": [{"target_id": "SWE_RUST", "weight": 0.70}],
        },
        "SWE_RUST": {
            "canonical_id": "SWE_RUST",
            "canonical_name": "Rust",
            "domain": "software_engineering",
            "synonyms": ["rust-lang"],
            "transferable_to": [{"target_id": "SWE_CPP", "weight": 0.75}],
        },
        "SWE_CPP": {
            "canonical_id": "SWE_CPP",
            "canonical_name": "C++",
            "domain": "software_engineering",
            "synonyms": ["cpp"],
            "transferable_to": [],
        },
    }


def test_skill_graph_2hop_transferability_and_neighborhood() -> None:
    graph = SkillKnowledgeGraph(_mini_ontology())
    assert graph.normalize_skill("Golang") == "SWE_GO"

    expanded = graph.expand_candidate_skills_forward(["SWE_GO"], min_weight=0.40, max_hops=2)
    assert expanded["SWE_GO"] == 1.0
    assert expanded["SWE_RUST"] == 0.70
    # 2-hop decayed: 0.70 * 0.75 * 0.85 = 0.44625 -> 0.4463
    assert expanded["SWE_CPP"] == round(0.70 * 0.75 * 0.85, 4)

    hood = graph.get_skill_neighborhood("SWE_RUST")
    assert hood["canonical_id"] == "SWE_RUST"
    assert hood["transfers_to"][0]["skill_id"] == "SWE_CPP"
    assert hood["transfers_from"][0]["skill_id"] == "SWE_GO"


def test_real_ontology_loads_cleanly() -> None:
    ont = json.loads((ROOT / "data" / "skill_ontology.json").read_text(encoding="utf-8"))
    graph = SkillKnowledgeGraph(ont)
    assert len(graph.ontology) >= 114
    assert graph.normalize_skill("K8s") is not None


def test_rules_engine_tolerance_hard_gates_and_onsite_warning() -> None:
    engine = DeterministicRulesEngine(experience_tolerance_years=0.5)
    job = {
        "remote_policy": "Onsite",
        "location": "Seattle, WA",
        "hard_constraints": {
            "min_years_experience": 5.0,
            "required_work_auth": "US Citizen / Green Card",
            "required_certification": "CKA",
            "required_phd": True,
        },
    }

    passing_resume = {
        "total_experience_years": 4.5,  # passes within 0.5 yr tolerance
        "work_authorization": "US Citizen / Green Card",
        "certifications": ["CKA"],
        "education": "Ph.D. in Computer Science",
        "location": "Austin, TX",  # triggers onsite warning, not hard failure
    }
    res_ok = engine.evaluate(job, passing_resume)
    assert res_ok.eligible is True
    assert res_ok.eligibility_score == 1.0
    assert len(res_ok.warnings) == 1

    failing_resume = {
        "total_experience_years": 3.0,
        "work_authorization": "US H-1B Visa",
        "certifications": [],
        "education": "B.S. Computer Science",
        "location": "Seattle, WA",
    }
    res_bad = engine.evaluate(job, failing_resume)
    assert res_bad.eligible is False
    assert res_bad.eligibility_score == 0.0
    assert len(res_bad.failed_rules) == 4


def test_tokenizer_preserves_technical_tokens() -> None:
    toks = tokenize("Built C and Node.js services with CI/CD and K8s.")
    for expected in ("c", "node.js", "ci/cd", "k8s"):
        assert expected in toks, toks
