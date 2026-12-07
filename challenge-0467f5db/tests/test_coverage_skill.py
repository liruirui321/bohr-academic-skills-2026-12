#!/usr/bin/env python3
"""
Unit, V2 domain-capability, >=10 negative integrity, and Harbor compliance tests
for challenge-0467f5db.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider github_repo/challenge-0467f5db/tests -v
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ANALYZER = SKILL_DIR / "scripts" / "analyze_coverage.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_coverage_output.py"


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

    sm_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    sm_lines = sm_text.splitlines()
    assert 65 <= len(sm_lines) <= 90, f"SKILL.md line count {len(sm_lines)} outside [65, 90]"
    assert len(sm_text.encode("utf-8")) <= 6500, "SKILL.md > 6500 bytes"
    fm_match = re.match(r"^---\n(.*?)\n---", sm_text, re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "miss-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-0467f5db")

    for pyf in sorted((SKILL_DIR / "scripts").glob("*.py")):
        tree = ast.parse(pyf.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            mods: list[str] = []
            if isinstance(node, ast.Import):
                mods = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods = [node.module.split(".")[0]]
            for top in mods:
                if top in {"__future__", *sys.builtin_module_names}:
                    continue
                spec = importlib.util.find_spec(top)
                assert spec is not None and "site-packages" not in str(spec.origin or ""), f"Non-stdlib import {top} in {pyf.name}"


def test_v2_recall_snowball_leakage_and_db_contributions() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        case_payload = {
            "case_id": "SYN-V2-RECALL",
            "pico": {"population": ["PEMFC", "proton exchange"], "intervention": ["PtCo", "catalyst sintering"]},
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "reference_set": [
                {"ref_id": "R1", "title": "Proton Exchange Membrane Fuel Cell Kinetics", "doi": "10.9999/v2.1", "authors": ["Zhang, W."], "year": 2022, "is_anchor": True, "facets": ["population:PEMFC"]},
                {"ref_id": "R2", "title": "PtCo Catalyst Sintering Dynamics", "pmid": "8880002", "authors": ["Li, M."], "year": 2021, "is_anchor": True, "facets": ["intervention:PtCo"]},
                {"ref_id": "R3", "title": "Anode Ionomer Degradation in PEMFC", "doi": "10.9999/v2.3", "authors": ["Chen, K."], "year": 2018, "facets": ["population:PEMFC"]},
                {"ref_id": "R4", "title": "Preprint PtCo Alloy Durability Study", "doi": "10.1101/2023.01.01", "venue": "bioRxiv", "is_preprint": True, "authors": ["Park, S."], "year": 2023, "facets": ["intervention:PtCo"]},
                {"ref_id": "R5", "title": "质子交换膜衰减机理综述", "doi": "10.9999/v2.5", "language": "zh", "authors": ["Wang, L."], "year": 2022, "facets": ["population:PEMFC"]},
                {"ref_id": "R6", "title": "Membrane Crossover Impedance Model", "doi": "10.9999/v2.6", "abstract": "proton exchange crossover analysis", "authors": ["Kim, J."], "year": 2022, "facets": ["population:PEMFC"]},
            ],
            "reference_graph": [
                {"source": "R1", "target": "R3", "type": "cites"},
                {"source": "R4", "target": "R2", "type": "cites"},
            ],
            "search_rounds": [
                {
                    "round_id": "Q-CR",
                    "round_type": "initial_query",
                    "query_string": "proton exchange",
                    "source_db": "crossref_local",
                    "search_field": "title_only",
                    "time_window": "2020-2024",
                    "language_filter": "English",
                    "exclude_preprints": True,
                    "results": [
                        {"id": "C1", "title": "Proton Exchange Membrane Fuel Cell Kinetics", "doi": "10.9999/v2.1", "year": 2022},
                        {"id": "NOISE-1", "title": "Unrelated Solar Battery", "doi": "10.9999/noise", "year": 2022},
                    ],
                },
                {
                    "round_id": "Q-EPMC",
                    "round_type": "supplemental_query",
                    "query_string": "PtCo catalyst sintering",
                    "source_db": "europepmc_local",
                    "search_field": "title_abstract",
                    "time_window": "2020-2024",
                    "language_filter": "English",
                    "exclude_preprints": True,
                    "results": [
                        {"id": "E1", "title": "Proton Exchange Membrane Fuel Cell Kinetics", "doi": "10.9999/v2.1", "year": 2022},
                        {"id": "E2", "title": "PtCo Catalyst Sintering Dynamics", "pmid": "8880002", "year": 2021},
                    ],
                },
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        ana_p = tmp / "ana.json"
        p = run_py(ANALYZER, ["--input-dir", str(in_dir), "--out", str(ana_p)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_p.read_text(encoding="utf-8"))

        assert ana["anchor_seed_recall"]["anchor_total"] == 2
        assert ana["anchor_seed_recall"]["anchor_recall_rate"] == 1.0
        db_map = {d["source_db"]: d for d in ana["database_contribution_matrix"]}
        assert db_map["crossref_local"]["unique_covered_count"] == 0
        assert db_map["europepmc_local"]["unique_covered_count"] == 1
        assert db_map["europepmc_local"]["unique_ref_ids"] == ["R2"]
        sb = ana["snowballing_analysis"]
        assert sb["backward_snowball_recoverable_count"] == 1 and sb["backward_snowball_ids"] == ["R3"]
        assert sb["forward_snowball_recoverable_count"] == 1 and sb["forward_snowball_ids"] == ["R4"]
        assert sb["combined_keyword_plus_snowball_count"] == 4
        om_map = {o["ref_id"]: o for o in ana["omitted_candidates"]}
        assert om_map["R3"]["miss_category"] == "time_window_truncation"
        assert om_map["R4"]["leakage_axis"] == "preprint_filter"
        assert om_map["R5"]["leakage_axis"] == "language_filter"
        assert om_map["R6"]["miss_category"] == "field_restriction_too_narrow"
        assert len(ana["refined_query_proposals"]) >= 3
        assert len(ana["pico_concept_coverage_matrix"]) >= 2


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-COV-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "reference_set": [
                {"ref_id": "R1", "title": "Synthetic Proton Exchange Kinetics", "doi": "10.9999/syn.1", "authors": ["Zhang, W."], "year": 2022},
                {"ref_id": "R1-DUP", "title": "Synthetic Proton Exchange Kinetics", "doi": "https://doi.org/10.9999/SYN.1", "authors": ["Zhang, W."], "year": 2022},
                {"ref_id": "R2", "title": "Synthetic Catalyst Sintering Study", "pmid": "9990002", "authors": ["Li, M."], "year": 2021},
                {"ref_id": "R3", "title": "Synthetic Anode Solid Interphase", "doi": "10.9999/syn.3", "authors": ["Chen, K."], "year": 2018},
            ],
            "search_rounds": [
                {
                    "round_id": "Q1",
                    "round_type": "initial_query",
                    "query_string": "proton exchange",
                    "source_db": "crossref_local",
                    "search_field": "title",
                    "time_window": "2020-2024",
                    "results": [{"id": "C1", "title": "Synthetic Proton Exchange Kinetics", "doi": "10.9999/syn.1", "year": 2022}],
                },
                {
                    "round_id": "Q2",
                    "round_type": "supplemental_query",
                    "query_string": "proton transfer",
                    "source_db": "crossref_local",
                    "search_field": "title",
                    "time_window": "2020-2024",
                    "results": [{"id": "C2", "title": "Synthetic Proton Exchange Kinetics", "doi": "10.9999/syn.1", "year": 2022}],
                },
            ],
            "incremental_import_states": [
                {
                    "state_id": "IMP-W2",
                    "source_db": "organizer_local_import",
                    "records": [{"id": "I1", "title": "Synthetic Catalyst Sintering Study", "pmid": "9990002", "year": 2021}],
                }
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Evaluate synthetic coverage and omissions.", encoding="utf-8")

        analysis_path = tmp / "analysis.json"
        p = run_py(ANALYZER, ["--input-dir", str(in_dir), "--out", str(analysis_path)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(analysis_path.read_text(encoding="utf-8"))
        assert ana["reference_set_summary"]["raw_reference_count"] == 4
        assert ana["reference_set_summary"]["eligible_reference_count"] == 3
        assert ana["coverage_metrics"]["covered_count"] == 2
        assert ana["coverage_metrics"]["omitted_count"] == 1
        assert ana["round_progression"][1]["is_empty_spin"] is True

        valid_result = {
            "case_id": "SYN-COV-UNIT",
            "status": "partial",
            "status_reason": "2/3 covered across local query and import; R3 omitted due to 2020-2024 window.",
            "result": {
                "reference_set_summary": ana["reference_set_summary"],
                "coverage_metrics": ana["coverage_metrics"],
                "round_progression": ana["round_progression"],
                "item_status_matrix": ana["item_status_matrix"],
                "omitted_items": [
                    {
                        "ref_id": "R3",
                        "miss_category": "time_window_truncation",
                        "attributed_query_id": "Q1",
                        "attributed_field": "year",
                        "attributed_source": "crossref_local",
                        "root_cause_evidence": "Q1 time_window=2020-2024 excluded R3 (year=2018).",
                    }
                ],
                "residual_omissions_summary": {"residual_omitted_count": 1, "live_remote_coverage": "not_checked_offline"},
            },
            "evidence": [
                {
                    "element_id": "EV1",
                    "source_document_id": "case.json",
                    "locator": "reference_set[3]",
                    "verbatim_excerpt": "Synthetic Anode Solid Interphase",
                }
            ],
            "uncertainties": [
                {"issue_type": "empty_spin_round", "description": "Q2 yielded 0 new hits.", "manual_review_target": "round:Q2"}
            ],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        # Advisory missing V2 fields -> exit 0 with warnings[] (non-deadlocking)
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(analysis_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        v_rep = json.loads(vp.stdout)
        assert v_rep["valid"] is True and len(v_rep["warnings"]) >= 1

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(analysis_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "done"))
        expect_fail("N3_denominator_tampered", lambda d: d["result"]["coverage_metrics"].__setitem__("eligible_reference_count", 2))
        expect_fail("N4_rate_mismatch", lambda d: d["result"]["coverage_metrics"].__setitem__("coverage_rate", 0.99))
        expect_fail("N5_missing_omitted_attribution", lambda d: d["result"]["omitted_items"].__setitem__(0, {"ref_id": "R3", "miss_category": "bad_cat"}))
        expect_fail("N6_empty_spin_claimed_reduction", lambda d: d["result"]["round_progression"][1].__setitem__("reported_omission_decreased", True))
        expect_fail("N7_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated non-existent paper sentence xyz"))
        expect_fail("N8_false_live_remote_claim", lambda d: d.__setitem__("status_reason", "Verified live remote coverage across all databases."))
        expect_fail("N9_placeholder_text", lambda d: d.__setitem__("status_reason", "TODO verify remaining omitted items"))
        expect_fail("N10_duplicate_matrix_id", lambda d: d["result"]["item_status_matrix"].append(dict(d["result"]["item_status_matrix"][0])))


if __name__ == "__main__":
    test_harbor_compliance()
    test_v2_recall_snowball_leakage_and_db_contributions()
    test_positive_and_negatives()
    print("ALL challenge-0467f5db V2 TESTS PASSED")
