#!/usr/bin/env python3
"""
Unit, 10 negative integrity, and Harbor compliance tests for challenge-60a8202d.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_citation_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
TRACER = SKILL_DIR / "scripts" / "trace_citations.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_citation_output.py"


def run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, check=False)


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

    skill_txt = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    skill_lines = skill_txt.splitlines()
    assert 65 <= len(skill_lines) <= 74, f"SKILL.md lines={len(skill_lines)} outside [65,74]"
    assert len(skill_txt.encode("utf-8")) <= 5600, "SKILL.md exceeds 5.6KB"
    fm_match = re.match(r"^---\n(.*?)\n---", skill_txt, re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "edge-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-60a8202d")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-CIT-UNIT",
            "seed_ids": ["S1"],
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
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

        trace_path = tmp / "trace.json"
        p = run_py(TRACER, ["--input-dir", str(in_dir), "--out", str(trace_path)])
        assert p.returncode == 0, p.stderr
        tr = json.loads(trace_path.read_text(encoding="utf-8"))
        assert tr["graph_summary"]["raw_node_count"] == 4
        assert tr["graph_summary"]["canonical_node_count"] == 3
        assert tr["graph_summary"]["edge_count"] == 4

        valid_result = {
            "case_id": "SYN-CIT-UNIT",
            "status": "partial",
            "status_reason": "Consolidated 4 raw nodes to 3 canonical works around seed S1; C1 retracted; finite local graph only.",
            "result": {
                "graph_summary": tr["graph_summary"],
                "canonical_nodes": tr["canonical_nodes"],
                "citation_edges": tr["citation_edges"],
                "citation_paths": tr["citation_paths"],
                "related_work_signals": tr["related_work_signals"],
                "stopping_criteria": tr["stopping_criteria"],
                "boundary_declaration": {"live_remote_coverage": "not_checked_offline", "global_novelty_claim": False},
            },
            "evidence": [{"element_id": "EV-1", "source_document_id": "case.json", "locator": "nodes[0]", "verbatim_excerpt": "Synthetic Seed Proton Model"}],
            "uncertainties": tr["uncertainties"],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--trace-json", str(trace_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--trace-json", str(trace_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "done"))
        expect_fail("N3_inflated_canon_nodes", lambda d: d["result"]["graph_summary"].__setitem__("canonical_node_count", 5))
        expect_fail("N4_bad_network_role", lambda d: d["result"]["canonical_nodes"][1].__setitem__("network_role", "random_node"))
        expect_fail("N5_bad_edge_type", lambda d: d["result"]["citation_edges"][0].__setitem__("edge_type", "undirected_guess"))
        expect_fail("N6_missing_edge_source_db", lambda d: d["result"]["citation_edges"][0].__setitem__("source_db", ""))
        expect_fail("N7_dangling_edge_node", lambda d: d["result"]["citation_edges"][0].__setitem__("target_node_id", "GHOST-99"))
        expect_fail("N8_global_novelty_claim", lambda d: d["result"]["boundary_declaration"].__setitem__("global_novelty_claim", True))
        expect_fail("N9_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Non-existent paper quote"))
        expect_fail("N10_placeholder_text", lambda d: d.__setitem__("status_reason", "FIXME finish citation paths"))

        print("ALL challenge-60a8202d TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


def test_clean_multihop_self_citation_and_traps() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()

        # 1. Clean multi-hop + BibTeX + Crossref reference DOI resolution + co-citation/coupling + self-citation
        case_clean = {
            "case_id": "SYN-CIT-CLEAN",
            "seed_ids": ["S1"],
            "nodes": [
                {"node_id": "S1", "title": "Seed Neural Solver", "doi": "10.1234/seed.1", "authors": ["Lin, A.", "Chen, B."], "year": 2023, "references": ["10.1234/bridge.1", "10.1234/found.1"]},
                {"node_id": "B1", "title": "Bridge Preconditioner", "doi": "10.1234/bridge.1", "authors": ["Chen, B."], "year": 2021, "references": ["10.1234/found.1"]},
                {"node_id": "F1", "title": "Foundational Basis Method", "doi": "10.1234/found.1", "authors": ["Park, K."], "year": 2018},
                {"node_id": "P1", "title": "Parallel Solver Variant", "doi": "10.1234/par.1", "authors": ["Kim, D."], "year": 2023, "references": ["10.1234/bridge.1", "10.1234/found.1"]},
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case_clean), encoding="utf-8")
        (in_dir / "extra.bib").write_text(
            "@article{S1_PRE,\n  title = {Seed Neural Solver (preprint)},\n  author = {Lin, A. and Chen, B.},\n  year = {2022}\n}\n",
            encoding="utf-8",
        )
        tr_clean_p = tmp / "clean.json"
        p = run_py(TRACER, ["--input-dir", str(in_dir), "--out", str(tr_clean_p)])
        assert p.returncode == 0, p.stderr
        tr = json.loads(tr_clean_p.read_text(encoding="utf-8"))
        assert tr["status"] == "success", f"Expected clean status='success', got {tr['status']} with {tr['uncertainties']}"
        assert tr["graph_summary"]["raw_node_count"] == 5
        assert tr["graph_summary"]["canonical_node_count"] == 4
        assert tr["graph_summary"]["self_citation_count"] >= 2
        assert any(s["signal_type"] == "bibliographic_coupling" and s["cosine_similarity"] > 0 for s in tr["related_work_signals"])
        assert all("hop_distance" in e for e in tr["citation_edges"])

        # 2. Trap case: broken DOI, author-year mismatch, homonym guard, missing hop
        in_trap = tmp / "trap_in"
        in_trap.mkdir()
        (in_trap / "case.json").write_text(json.dumps({
            "case_id": "SYN-CIT-TRAP",
            "seed_ids": ["S1"],
            "nodes": [
                {"node_id": "S1", "title": "Quantum Catalyst Screening", "doi": "10.1234/qcs.1", "authors": ["Li, W."], "year": 2023, "references": ["MISSING-99"]},
                {"node_id": "S1-HOMONYM", "title": "Quantum Catalyst Screening", "authors": ["Smith, R."], "year": 2010},
                {"node_id": "BAD-DOI", "title": "Broken DOI Study", "doi": "not_a_valid_doi", "authors": ["Wu, Z."], "year": 2024},
            ],
        }), encoding="utf-8")
        tr_trap_p = tmp / "trap.json"
        p2 = run_py(TRACER, ["--input-dir", str(in_trap), "--out", str(tr_trap_p)])
        assert p2.returncode == 0, p2.stderr
        tr2 = json.loads(tr_trap_p.read_text(encoding="utf-8"))
        assert tr2["status"] == "partial"
        issues = {u["issue_type"] for u in tr2["uncertainties"]}
        assert {"broken_doi", "author_year_mismatch", "missing_hop"}.issubset(issues), f"Missing trap issues: {issues}"
        assert tr2["graph_summary"]["canonical_node_count"] == 3


def test_blind_sim2_regressions() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "CIT-BS2-REG",
            "seed_ids": ["S1"],
            "nodes": [
                {"node_id": "S1", "title": "Deep Graph Learning", "doi": "10.1000/dgl.1", "authors": ["Zhang, A."], "year": 2020, "references": ["B1"]},
                {"node_id": "B1", "title": "Spectral Convolutions", "doi": "10.1000/spec.1", "authors": ["Kipf, M."], "year": 2016},
                {"node_id": "P1", "title": "Parallel Spectral Study", "doi": "10.1000/par.1", "authors": ["Wu, D."], "year": 2023, "references": ["B1"]},
                {"node_id": "F_ERR", "title": "Erratum-Linked Study on Placeholder Tokens", "doi": "10.xxxx/bad", "authors": ["Park, G."], "year": 2023, "status": "erratum", "references": ["S1"]},
            ],
            "edges": [
                {"source": "MISSING_SRC", "target": "S1", "edge_type": "cites_backward", "source_db": "retained_graph"}
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case_payload), encoding="utf-8")
        (in_dir / "refs.bib").write_text(
            "@article{bib_pd1,\n  title = {A Study of {PD-1} Blockade and Graph Networks},\n  author = {Alice Zhang},\n  year = {2021},\n  doi = {10.1000/bib.2021}\n}\n",
            encoding="utf-8",
        )
        tr_p = tmp / "trace.json"
        p = run_py(TRACER, ["--input-dir", str(in_dir), "--out", str(tr_p)])
        assert p.returncode == 0, p.stderr
        tr = json.loads(tr_p.read_text(encoding="utf-8"))
        nmap = {n["canonical_node_id"]: n for n in tr["canonical_nodes"]}

        assert nmap["bib_pd1"]["title"] == "A Study of PD-1 Blockade and Graph Networks"
        assert nmap["F_ERR"]["retracted_or_corrected"] is True
        assert nmap["P1"]["network_role"] == "parallel_related"
        assert any(u["issue_type"] == "missing_hop" and u["node_id"] == "S1" and "MISSING_SRC" in u["description"] for u in tr["uncertainties"])

        # Validator must allow legitimate 'Placeholder' inside title & excerpt
        res_obj = {
            "case_id": "CIT-BS2-REG",
            "status": "partial",
            "status_reason": "Audited erratum node and missing source hop.",
            "result": {
                "graph_summary": tr["graph_summary"],
                "canonical_nodes": tr["canonical_nodes"],
                "citation_edges": tr["citation_edges"],
                "citation_paths": tr["citation_paths"],
                "related_work_signals": tr["related_work_signals"],
                "stopping_criteria": tr["stopping_criteria"],
                "boundary_declaration": tr["boundary_declaration"],
            },
            "evidence": [{"element_id": "EV-1", "source_document_id": "case.json", "locator": "nodes[3]", "verbatim_excerpt": "Erratum-Linked Study on Placeholder Tokens"}],
            "uncertainties": tr["uncertainties"],
        }
        (out_dir / "result.json").write_text(json.dumps(res_obj), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--trace-json", str(tr_p), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
    test_clean_multihop_self_citation_and_traps()
    test_blind_sim2_regressions()
