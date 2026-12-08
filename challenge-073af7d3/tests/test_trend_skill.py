#!/usr/bin/env python3
"""
V2 unit, negative integrity, non-deadlocking validator, and Harbor compliance tests
for challenge-073af7d3.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_trend_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ANALYZER = SKILL_DIR / "scripts" / "analyze_research_trends.py"
BUILDER = SKILL_DIR / "scripts" / "build_trend_contract.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_trend_output.py"


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
    assert 1 <= len(files) <= 50
    total_bytes = 0
    for f in files:
        assert not f.is_symlink()
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx"))
        sz = f.stat().st_size
        assert sz <= 500 * 1024
        total_bytes += sz
        f.read_text(encoding="utf-8")
    assert total_bytes <= 2 * 1024 * 1024
    stext = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    slines = stext.splitlines()
    assert 65 <= len(slines) <= 90, f"SKILL.md lines={len(slines)}"
    assert len(stext.encode("utf-8")) <= 6500, f"SKILL.md bytes={len(stext.encode('utf-8'))}"
    assert re.match(r"^---\n.*name:.*\n---", "\n".join(slines), re.DOTALL)
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0] == "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-073af7d3"


def test_frontier_inflection_gaps_and_non_deadlocking() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        case_payload = {
            "case_id": "SYN-TREND-V2",
            "output_contract": {
                "case_id": "preserve",
                "deliverable": "trend analysis",
                "result_json": {"type": "path", "required": True, "value": "result.json"},
            },
            "records": [
                {"record_id": "R1", "title": "Synthetic Proton Mesh Surrogate", "doi": "10.9999/tr.1", "year": 2021, "topics": ["ion_transport"], "methods": ["FEM"], "date_stage": "published_print"},
                {"record_id": "R1-DUP", "title": "Synthetic Proton Mesh Surrogate", "doi": "https://doi.org/10.9999/TR.1", "year": 2021},
                {"record_id": "R2", "title": "Synthetic Graph Surrogate Extension", "doi": "10.9999/tr.2", "year": 2023, "topics": ["graph_surrogate"], "methods": ["GNN"], "date_stage": "published_print"},
                {"record_id": "R3", "title": "Synthetic High-Humidity Failure Note", "doi": "10.9999/tr.3", "year": 2024, "topics": ["graph_surrogate"], "methods": ["GNN"], "date_stage": "preprint"},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")

        ana_path = work_dir / "trend_analysis.json"
        assert run_py(ANALYZER, ["--input-dir", str(in_dir), "--out", str(ana_path)]).returncode == 0
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        assert ana["corpus_summary"]["duplicates_removed"] == 1
        assert ana["corpus_summary"]["deduplicated_record_count"] == 3
        assert len(ana["frontier_topics"]) == 2
        assert len(ana["emerging_gap_matrix"]) >= 1

        assert run_py(BUILDER, ["--analysis-json", str(ana_path), "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["case_id"] == "SYN-TREND-V2"
        assert "deliverable" in res

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        assert json.loads(vp.stdout)["critical_errors"] == []

        # Advisory warning checks MUST NOT deadlock (exit 0)
        warn_res = json.loads(json.dumps(res))
        warn_res["result"]["temporal_trends"][0]["signal_classification"] = "sustained_inflection"
        warn_res["result"]["research_gaps"][0]["supporting_record_ids"] = []
        (out_dir / "result.json").write_text(json.dumps(warn_res, indent=2), encoding="utf-8")
        vw = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
        assert vw.returncode == 0 and len(json.loads(vw.stdout)["warnings"]) >= 2

        # Critical failure checks MUST fail (exit 1)
        bad_res = json.loads(json.dumps(res))
        bad_res["case_id"] = "BAD"
        (out_dir / "result.json").write_text(json.dumps(bad_res, indent=2), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--out-dir", str(out_dir)]).returncode == 1


def test_missing_case_json_and_bibtex() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "refs.bib").write_text(
            '@article{k1,\n  title={BibTeX Frontier Study},\n  year={2024},\n  doi={10.1000/bib1},\n  keywords={quantum, error_mitigation}\n}\n',
            encoding="utf-8",
        )
        assert run_py(ANALYZER, ["--out", str(tmp / "work" / "trend.json")], cwd=tmp).returncode == 0
        assert run_py(BUILDER, ["--analysis-json", str(tmp / "work" / "trend.json"), "--out-dir", str(tmp / "output")], cwd=tmp).returncode == 0
        assert run_py(VALIDATOR, ["--out-dir", str(tmp / "output"), "--input-dir", str(tmp / "input")], cwd=tmp).returncode == 0


def test_volume_bias_drift_burst_and_ris() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        case_payload = {
            "case_id": "SYN-BIAS-V21",
            "output_contract": {"case_id": "preserve", "deliverable": "trends"},
            "records": [
                {"record_id": "A1", "title": "Old Rule System", "year": 2020, "topics": ["rule_heuristics"], "methods": ["regex"], "abstract": "Regex matching."},
                {"record_id": "A2", "title": "Grounded Prompting Passage Retrieval", "year": 2020, "topics": ["grounded_prompting"], "methods": ["bm25", "dense"], "abstract": "Passage retrieval reduces hallucination."},
                {"record_id": "A3", "title": "Legacy Rule Update", "year": 2024, "topics": ["rule_heuristics"], "methods": ["regex"], "abstract": "Regex matching update."},
                {"record_id": "A4", "title": "Legacy Rule Benchmark", "year": 2024, "topics": ["rule_heuristics"], "methods": ["regex"], "abstract": "Regex matching benchmark."},
                {"record_id": "A5", "title": "RAG Passage Retrieval", "year": 2024, "topics": ["rag"], "methods": ["bm25", "dense"], "abstract": "Passage retrieval reduces hallucination."},
                {"record_id": "A6", "title": "RAG Multi-Hop Passage Retrieval", "year": 2024, "topics": ["rag"], "methods": ["bm25", "dense"], "abstract": "Passage retrieval reduces hallucination."},
                {"record_id": "A7", "title": "Agentic Denoising Tool Use", "year": 2024, "topics": ["agentic_tools"], "methods": ["tool_loop"], "abstract": "Failure modes of denoising tool calling."},
                {"record_id": "A8", "title": "Agentic Denoising Planner", "year": 2024, "topics": ["agentic_tools"], "methods": ["tool_loop"], "abstract": "Denoising planner."},
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "extra.ris").write_text("TY  - JOUR\nID  - RIS1\nTI  - Undated RIS Note\nKW  - rule_heuristics\nER  -\n", encoding="utf-8")

        ana_path = work_dir / "ana.json"
        assert run_py(ANALYZER, ["--input-dir", str(in_dir), "--out", str(ana_path)]).returncode == 0
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        assert ana["corpus_summary"]["unknown_year_count"] == 1
        ft_map = {f["topic"]: f for f in ana["frontier_topics"]}
        assert ft_map["rule_heuristics"]["share_delta"] < 0
        assert ft_map["rule_heuristics"]["evolution_signal"] != "growing"
        assert any(p["older_term"] == "grounded_prompting" and p["newer_term"] == "rag" for p in ana["terminology_drift_pairs"])
        assert len(ana["bursting_keywords"]) >= 1
        assert len(ana["cooccurrence_clusters"]) >= 2

        assert run_py(BUILDER, ["--analysis-json", str(ana_path), "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert "bias_and_coverage_caveats" in res["result"]
        assert "survivorship_bias" in res["result"]["bias_and_coverage_caveats"]


def test_inflection_separation_whitespace_and_venue_drift() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        records = [
            {"record_id": "E1", "title": "Solid State Pellet Study", "year": 2019, "venue": "ACS Energy Letters", "citations": 50, "topics": ["solid_state_electrolyte"], "abstract": "Impedance via eis_impedance and galvanostatic_cycling."},
            {"record_id": "E2", "title": "Solid State Interface Study", "year": 2020, "venue": "Journal of Power Sources", "citations": 60, "topics": ["solid_state_electrolyte"], "abstract": "Impedance via eis_impedance and galvanostatic_cycling."},
            {"record_id": "R1", "title": "All Solid State Stack 2023", "year": 2023, "venue": "ACS Energy Letters", "citations": 40, "topics": ["all_solid_state_battery"], "methods": ["eis_impedance", "galvanostatic_cycling"], "abstract": "Impedance stack."},
            {"record_id": "R2", "title": "All Solid State Stack 2024", "year": 2024, "venue": "Journal of Power Sources", "citations": 35, "topics": ["all_solid_state_battery"], "methods": ["eis_impedance", "galvanostatic_cycling"], "abstract": "Impedance stack."},
            {"record_id": "R3", "title": "All Solid State Stack 2025", "year": 2025, "venue": "ACS Energy Letters", "citations": 25, "topics": ["all_solid_state_battery"], "methods": ["eis_impedance", "galvanostatic_cycling"], "abstract": "Impedance stack."},
            {"record_id": "H1", "title": "Halide Conductor 2023", "year": 2023, "venue": "ACS Energy Letters", "citations": 80, "topics": ["halide_conductor"], "methods": ["milling"]},
            {"record_id": "H2", "title": "Halide Conductor 2024a", "year": 2024, "venue": "ACS Energy Letters", "citations": 45, "topics": ["halide_conductor"], "methods": ["milling"]},
            {"record_id": "H3", "title": "Halide Conductor 2024b", "year": 2024, "venue": "ACS Energy Letters", "citations": 40, "topics": ["halide_conductor"], "methods": ["milling"]},
            {"record_id": "H4", "title": "Halide Conductor 2025a", "year": 2025, "venue": "ACS Energy Letters", "citations": 20, "topics": ["halide_conductor"], "methods": ["milling"]},
            {"record_id": "H5", "title": "Halide Conductor 2025b", "year": 2025, "venue": "ACS Energy Letters", "citations": 15, "topics": ["halide_conductor"], "methods": ["milling"]},
            {"record_id": "H6", "title": "Halide Conductor 2025c", "year": 2025, "venue": "ACS Energy Letters", "citations": 10, "topics": ["halide_conductor"], "methods": ["milling"]},
            {"record_id": "S1", "title": "Flash Hype Buzzword 2024a", "year": 2024, "venue": "ChemRxiv", "citations": 2, "topics": ["flash_hype"], "methods": ["milling"]},
            {"record_id": "S2", "title": "Flash Hype Buzzword 2024b", "year": 2024, "venue": "ChemRxiv", "citations": 1, "topics": ["flash_hype"], "methods": ["milling"]},
        ]
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "SYN-INFLECT-V22",
            "output_contract": {"case_id": "preserve", "deliverable": "trends"},
            "records": records,
        }, indent=2), encoding="utf-8")

        ana_path = work_dir / "ana.json"
        assert run_py(ANALYZER, ["--input-dir", str(in_dir), "--out", str(ana_path)]).returncode == 0
        assert run_py(BUILDER, ["--analysis-json", str(ana_path), "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        b = res["result"]
        evo_map = {x["topic"]: x for x in b["topic_evolution"]}
        assert evo_map["halide_conductor"]["inflection_type"] == "sustained_multi_year_acceleration"
        assert evo_map["halide_conductor"]["citation_total"] == 210
        assert evo_map["flash_hype"]["inflection_type"] == "single_year_spike_or_burst"
        assert any(d["older_term"] == "solid_state_electrolyte" and d["newer_term"] == "all_solid_state_battery" and d["venue_jaccard"] > 0 for d in b["terminology_drift_pairs"])
        assert all(g["topic"] != g["dimension"] for g in b["research_gaps"])
        assert any(g.get("gap_classification") == "structural_whitespace" for g in b["research_gaps"])


def test_constant_volume_no_false_drift_and_balanced_bursts_gaps() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        recs = []
        # Sustained accelerating topic (2, 4, 8, 12)
        for yr, cnt in ((2021, 2), (2022, 4), (2023, 8), (2024, 12)):
            for i in range(cnt):
                recs.append({"record_id": f"S-{yr}-{i}", "title": f"Equivariant Lattice Screening {yr}", "year": yr, "venue": "J. Mater. Chem. A", "citations": 30, "topics": ["solid_state_ml"], "methods": ["equivariant_gnn"], "abstract": "Equivariant lattice surrogate screening."})
        # Single-year spike topic (15 in 2023, 2 in 2024)
        for yr, cnt in ((2023, 15), (2024, 2)):
            for i in range(cnt):
                recs.append({"record_id": f"F-{yr}-{i}", "title": f"Flash Sintering Hype Pulse {yr}", "year": yr, "venue": "Ceram. Int.", "citations": 2, "topics": ["flash_hype"], "methods": ["heuristic_thresh"], "abstract": f"Unique buzzword{i} rapid flash observation."})
        # True drift pair sharing venue + method
        for i in range(3):
            recs.append({"record_id": f"O-{i}", "title": "Ceramic Ion Transport Barrier", "year": 2021 + (i % 2), "venue": "Chem. Mater.", "citations": 40, "topics": ["ceramic_transport"], "methods": ["aimd"], "abstract": "Grain boundary barrier estimation."})
        for i in range(4):
            recs.append({"record_id": f"N-{i}", "title": "Solid Electrolyte Informatics Barrier", "year": 2023 + (i % 2), "venue": "Chem. Mater.", "citations": 25, "topics": ["electrolyte_informatics"], "methods": ["aimd"], "abstract": "Grain boundary barrier estimation."})
        # Constant-volume topic [1, 1, 1, 1] in disjoint venue -> MUST NOT be marked terminology_drift
        for yr in (2021, 2022, 2023, 2024):
            recs.append({"record_id": f"C-{yr}", "title": f"AIMD Benchmark {yr}", "year": yr, "venue": "J. Chem. Theory Comput.", "citations": 20, "topics": ["aimd_const"], "methods": ["aimd"], "abstract": "Constant volume potential validation."})

        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "SYN-W5-FIX2",
            "output_contract": {"case_id": "preserve", "deliverable": "trends"},
            "records": recs,
        }, indent=2), encoding="utf-8")

        ana_path = work_dir / "ana.json"
        assert run_py(ANALYZER, ["--input-dir", str(in_dir), "--out", str(ana_path)]).returncode == 0
        assert run_py(BUILDER, ["--analysis-json", str(ana_path), "--out-dir", str(out_dir)]).returncode == 0
        b = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))["result"]

        # 1. Constant-volume topic must NOT appear in terminology_drift_pairs or topic_evolution as terminology_drift
        assert not any(d["older_term"] == "aimd_const" for d in b["terminology_drift_pairs"])
        evo_map = {t["topic"]: t for t in b["topic_evolution"]}
        assert evo_map["aimd_const"]["evolution_type"] != "terminology_drift"
        assert any(d["older_term"] == "ceramic_transport" and d["newer_term"] == "electrolyte_informatics" for d in b["terminology_drift_pairs"])

        # 2. Sustained bursts not crowded out by single_year_spike decoys
        assert any(x["burst_classification"] == "sustained_multi_year_burst" for x in b["bursting_keywords"])

        # 3. Both structural_whitespace and sparse_or_unverified_hype retained in research_gaps[:6]
        gap_classes = {g["gap_classification"] for g in b["research_gaps"]}
        assert "structural_whitespace" in gap_classes and "sparse_or_unverified_hype" in gap_classes


if __name__ == "__main__":
    test_harbor_compliance()
    test_frontier_inflection_gaps_and_non_deadlocking()
    test_missing_case_json_and_bibtex()
    test_volume_bias_drift_burst_and_ris()
    test_inflection_separation_whitespace_and_venue_drift()
    test_constant_volume_no_false_drift_and_balanced_bursts_gaps()
    print("ALL_TREND_V2_TESTS_PASSED")
