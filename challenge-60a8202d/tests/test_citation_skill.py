#!/usr/bin/env python3
"""
V2.0.0 Unit, critical-gate, advisory-diagnostic, dynamic-contract, and bridge-ranking tests
for challenge-60a8202d (Citation Tracing & Related-Work Discovery).
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_citation_skill.py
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
TRACER = SKILL_DIR / "scripts" / "trace_citations.py"
BUILDER = SKILL_DIR / "scripts" / "build_citation_output.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_citation_output.py"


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
    fm_match = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert fm_match and all(k in fm_match.group(1) for k in ("name:", "version:", "description:"))
    for s in ("config-schema.json", "output-schema.json", "edge-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-60a8202d"]


def test_auto_discovery_and_missing_case_json() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "graph.json").write_text(
            json.dumps({
                "seed_ids": ["S1"],
                "nodes": [
                    {"node_id": "S1", "title": "Seed Paper", "doi": "10.1000/s1", "year": 2022, "references": ["F1"]},
                    {"node_id": "F1", "title": "Foundational Paper", "doi": "10.1000/f1", "year": 2019},
                ],
            }),
            encoding="utf-8",
        )
        assert run_py(TRACER, [], cwd=tmp).returncode == 0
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
            "case_id": "SYN-CIT-UNIT",
            "seed_ids": ["S1"],
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "custom_bridge_summary": "dynamic contract field",
                "report_md": {"type": "path", "value": "custom_citation.md"},
            },
            "nodes": [
                {"node_id": "S1", "title": "Synthetic Seed Proton Model", "doi": "10.9999/syn.seed", "authors": ["Zhou, L."], "year": 2022, "source_db": "crossref_local", "references": ["F1"]},
                {"node_id": "S1-PRE", "version_of": "S1", "title": "Synthetic Seed Proton Model Preprint", "arxiv_id": "2201.99999", "authors": ["Zhou, L."], "year": 2021, "source_db": "arxiv_local"},
                {"node_id": "F1", "title": "Synthetic Foundational Solver", "doi": "10.9999/syn.found", "authors": ["Park, J."], "year": 2018, "source_db": "crossref_local"},
                {"node_id": "C1", "title": "Synthetic Followup Study", "doi": "10.9999/syn.fol", "authors": ["Liu, Q."], "year": 2024, "source_db": "europepmc_local", "retracted": True, "references": ["S1"]},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic citation tracing unit test.", encoding="utf-8")

        trace_path = work_dir / "citation_trace.json"
        p = run_py(TRACER, ["--input-dir", str(in_dir), "--out", str(trace_path)])
        assert p.returncode == 0, p.stderr
        tr = json.loads(trace_path.read_text(encoding="utf-8"))
        assert tr["graph_summary"]["raw_node_count"] == 4
        assert tr["graph_summary"]["canonical_node_count"] == 3
        assert tr["graph_summary"]["edge_count"] == 4
        assert tr["bridge_paper_rankings"][0]["canonical_node_id"] == "S1"

        bp = run_py(BUILDER, ["--case-json", str(case_path), "--trace-json", str(trace_path), "--out-dir", str(out_dir)])
        assert bp.returncode == 0, bp.stderr
        assert (out_dir / "custom_citation.md").exists()
        valid_result = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert "custom_bridge_summary" in valid_result

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--trace-json", str(trace_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        assert json.loads(vp.stdout)["strict_fidelity_passed"] is True

        def expect_critical_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--trace-json", str(trace_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Critical '{name}' exited 0 unexpectedly: {v.stdout}"

        def expect_advisory_warning(name: str, mutator, substr: str) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--trace-json", str(trace_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
            assert v.returncode == 0, f"Advisory '{name}' deadlocked with exit 1: {v.stdout}"
            rep = json.loads(v.stdout)
            assert any(substr.lower() in w.lower() for w in rep["warnings"]), f"Missing warning '{substr}' in {rep['warnings']}"

        # Critical gates
        expect_critical_fail("C1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_critical_fail("C2_empty_result", lambda d: d.__setitem__("result", {}))
        expect_critical_fail("C3_placeholder_text", lambda d: d.__setitem__("status_reason", "FIXME finish citation paths"))

        # Advisory diagnostics (non-deadlocking exit 0)
        expect_advisory_warning("W1_bad_status", lambda d: d.__setitem__("status", "done"), "status")
        expect_advisory_warning("W2_inflated_canon_nodes", lambda d: d["result"]["graph_summary"].__setitem__("canonical_node_count", 5), "conservation")
        expect_advisory_warning("W3_bad_network_role", lambda d: d["result"]["canonical_nodes"][1].__setitem__("network_role", "random_node"), "network_role")
        expect_advisory_warning("W4_bad_edge_type", lambda d: d["result"]["citation_edges"][0].__setitem__("edge_type", "undirected_guess"), "edge_type")
        expect_advisory_warning("W5_missing_edge_source_db", lambda d: d["result"]["citation_edges"][0].__setitem__("source_db", ""), "source_db")
        expect_advisory_warning("W6_dangling_edge_node", lambda d: d["result"]["citation_edges"][0].__setitem__("target_node_id", "GHOST-99"), "unknown canonical_node_id")
        expect_advisory_warning("W7_global_novelty_claim", lambda d: d["result"]["boundary_declaration"].__setitem__("global_novelty_claim", True), "global_novelty_claim")
        expect_advisory_warning("W8_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Non-existent paper quote"), "verbatim_excerpt")
        expect_advisory_warning("W9_success_hiding_retracted", lambda d: (d.__setitem__("status", "success"), d.__setitem__("uncertainties", [])), "retracted")

        print("ALL challenge-60a8202d V2 TESTS PASSED (Harbor + Auto-Discovery + Dynamic Contract + 3 Critical + 9 Advisory)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_auto_discovery_and_missing_case_json()
    test_positive_dynamic_contract_and_diagnostics()
