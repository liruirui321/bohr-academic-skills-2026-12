#!/usr/bin/env python3
"""
V2.0.0 Unit, critical-gate, advisory-diagnostic, dynamic-contract, and facet-matrix tests
for challenge-a2909a72 (Academic Literature Search).
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_search_skill.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
PLANNER = SKILL_DIR / "scripts" / "plan_and_align_search.py"
BUILDER = SKILL_DIR / "scripts" / "build_search_output.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_search_output.py"


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, cwd=cwd, env=env, check=False)


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
    assert 1 <= len(files) <= 50, f"File count out of range: {len(files)}"
    total_bytes = 0
    for f in files:
        assert not f.is_symlink(), f"Symlink forbidden: {f}"
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx")), f"Forbidden: {rel}"
        sz = f.stat().st_size
        assert sz <= 500 * 1024, f"File > 500KB: {rel}"
        total_bytes += sz
        f.read_text(encoding="utf-8")
    assert total_bytes <= 2 * 1024 * 1024, f"Total > 2MB: {total_bytes}"

    sm = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    lines = sm.splitlines()
    assert 100 <= len(lines) <= 200, f"SKILL.md should be 100-200 lines, got {len(lines)}"
    fm = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert fm and all(k in fm.group(1) for k in ("name:", "version:", "description:"))
    for s in ("config-schema.json", "output-schema.json", "facet-expansion-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-a2909a72"]


def test_auto_discovery_and_missing_case_json() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "hits.json").write_text(
            json.dumps([{"title": "Solid Electrolyte Garnet Study", "doi": "10.1000/test.1", "year": 2024}]),
            encoding="utf-8",
        )
        assert run_py(PLANNER, [], cwd=tmp).returncode == 0
        assert run_py(BUILDER, [], cwd=tmp).returncode == 0
        p3 = run_py(VALIDATOR, [], cwd=tmp)
        assert p3.returncode == 0, p3.stdout + p3.stderr


def test_positive_dynamic_contract_and_diagnostics() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-SCH-UNIT",
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "custom_search_matrix": "dynamic contract field",
                "report_md": {"type": "path", "value": "custom_search.md"},
            },
            "research_facets": [
                {"facet_id": "F1", "terms": ["solid electrolyte", "garnet"]},
                {"facet_id": "F2", "terms": ["interfacial resistance", "dendrite"]},
            ],
            "search_rounds": [
                {
                    "round_id": "R1",
                    "source_db": "crossref_local",
                    "search_field": "title_abstract",
                    "query_string": "garnet AND interfacial resistance",
                    "results": [
                        {"title": "Synthetic Garnet Solid Electrolyte Interfacial Resistance", "doi": "10.9999/syn.s1", "authors": ["Li, H."], "year": 2023},
                        {"title": "Synthetic Solid Electrolyte Baseline", "doi": "10.9999/syn.s2", "authors": ["Wu, K."], "year": 2022},
                    ],
                },
                {
                    "round_id": "R2",
                    "source_db": "europepmc_local",
                    "search_field": "title_only",
                    "query_string": "garnet dendrite",
                    "results": [
                        {"title": "Synthetic Garnet Solid Electrolyte Interfacial Resistance", "doi": "https://doi.org/10.9999/SYN.S1", "authors": ["Li, H."], "year": 2024},
                    ],
                },
                {
                    "round_id": "R3",
                    "source_db": "pubmed_local",
                    "search_field": "title_abstract",
                    "query_string": "garnet AND dendrite",
                    "status_code": 429,
                    "error": "rate_limit",
                    "results": [],
                },
            ],
            "incremental_import_states": [
                {
                    "state_id": "IMP1",
                    "source_db": "organizer_local_import",
                    "records": [{"title": "Synthetic Dendrite Inhibition Review", "pmid": "8887771", "authors": ["Zhou, P."], "year": 2024}],
                }
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic academic search test.", encoding="utf-8")

        ana_path = work_dir / "search_analysis.json"
        p = run_py(PLANNER, ["--input-dir", str(in_dir), "--out", str(ana_path)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        assert ana["dedup_summary"]["raw_hits_count"] == 4
        assert ana["dedup_summary"]["unique_candidates_count"] == 3
        assert ana["dedup_summary"]["duplicates_merged_count"] == 1
        assert len(ana["metadata_conflicts"]) == 1
        assert len(ana["query_plan"]["facet_synonym_matrix"]) == 2
        assert "pubmed_mesh_tiab" in ana["query_plan"]["multi_db_boolean_queries"]

        bp = run_py(BUILDER, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
        assert bp.returncode == 0, bp.stderr
        assert (out_dir / "custom_search.md").exists()
        valid_result = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert "custom_search_matrix" in valid_result

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        assert json.loads(vp.stdout)["strict_fidelity_passed"] is True

        def expect_critical_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Critical '{name}' exited 0 unexpectedly: {v.stdout}"

        def expect_advisory_warning(name: str, mutator, substr: str) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
            assert v.returncode == 0, f"Advisory '{name}' deadlocked with exit 1: {v.stdout}"
            rep = json.loads(v.stdout)
            assert any(substr.lower() in w.lower() for w in rep["warnings"]), f"Missing warning '{substr}' in {rep['warnings']}"

        # Critical gates
        expect_critical_fail("C1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_critical_fail("C2_empty_result", lambda d: d.__setitem__("result", {}))
        expect_critical_fail("C3_placeholder_todo", lambda d: d.__setitem__("status_reason", "TODO refine search"))

        # Advisory diagnostics (non-deadlocking exit 0)
        expect_advisory_warning("W1_bad_status", lambda d: d.__setitem__("status", "ok"), "status")
        expect_advisory_warning("W2_hit_conservation_broken", lambda d: d["result"]["dedup_summary"].__setitem__("duplicates_merged_count", 5), "conservation")
        expect_advisory_warning("W3_duplicate_canonical_key", lambda d: d["result"]["ranked_candidates"].append(dict(d["result"]["ranked_candidates"][0])), "duplicate")
        expect_advisory_warning("W4_missing_provenance", lambda d: d["result"]["ranked_candidates"][0].__setitem__("source_provenance", []), "source_provenance")
        expect_advisory_warning("W5_missing_relevance_basis", lambda d: d["result"]["ranked_candidates"][0].__setitem__("relevance_basis", ""), "relevance_basis")
        expect_advisory_warning("W6_broken_rank_sequence", lambda d: d["result"]["ranked_candidates"][0].__setitem__("rank", 99), "rank")
        expect_advisory_warning("W7_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Invented fake literature quote xyz"), "verbatim_excerpt")
        expect_advisory_warning("W8_false_live_recall_claim", lambda d: d.__setitem__("status_reason", "Verified live remote coverage and 100% global literature recall."), "live-remote")
        expect_advisory_warning("W9_success_hiding_conflicts", lambda d: (d.__setitem__("status", "success"), d.__setitem__("uncertainties", [])), "uncertainties")

        print("ALL challenge-a2909a72 V2 TESTS PASSED (Harbor + Auto-Discovery + Dynamic Contract + 3 Critical + 9 Advisory)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_auto_discovery_and_missing_case_json()
    test_positive_dynamic_contract_and_diagnostics()
