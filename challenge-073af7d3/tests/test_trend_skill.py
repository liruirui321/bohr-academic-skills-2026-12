#!/usr/bin/env python3
"""
Unit, >=9 negative integrity, and Harbor compliance tests for challenge-073af7d3.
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
VALIDATOR = SKILL_DIR / "scripts" / "validate_trend_output.py"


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

    fm = re.match(r"^---\n(.*?)\n---", (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"), re.DOTALL)
    assert fm, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "trend-gap-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-073af7d3")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir = tmp / "input", tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-TREND-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "records": [
                {"record_id": "R1", "title": "Synthetic Proton Mesh Surrogate", "doi": "10.9999/tr.1", "year": 2021, "topics": ["ion_transport"], "date_stage": "published_print"},
                {"record_id": "R1-DUP", "title": "Synthetic Proton Mesh Surrogate", "doi": "https://doi.org/10.9999/TR.1", "year": 2021},
                {"record_id": "R2", "title": "Synthetic Graph Surrogate Extension", "doi": "10.9999/tr.2", "year": 2023, "topics": ["graph_surrogate"], "date_stage": "published_print"},
                {"record_id": "R3", "title": "Synthetic High-Humidity Failure Note", "doi": "10.9999/tr.3", "year": 2024, "topics": ["graph_surrogate"], "date_stage": "preprint"},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic temporal trend analysis test.", encoding="utf-8")

        ana_path = tmp / "trend_analysis.json"
        ap = run_py(ANALYZER, ["--input-dir", str(in_dir), "--out", str(ana_path)])
        assert ap.returncode == 0, ap.stderr
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        assert ana["corpus_summary"]["raw_record_count"] == 4
        assert ana["corpus_summary"]["duplicates_removed"] == 1
        assert ana["corpus_summary"]["deduplicated_record_count"] == 3

        valid_res = {
            "case_id": "SYN-TREND-UNIT",
            "status": "partial",
            "status_reason": "3 deduplicated records analyzed; small-sample (<5) counts flagged.",
            "result": {
                "corpus_summary": ana["corpus_summary"],
                "temporal_trends": ana["temporal_trends"],
                "topic_evolution": [
                    {"theme_id": "T1", "stage_label": "2021-2023", "evolution_type": "terminology_drift", "evidence_note": "Mesh surrogate renamed to graph surrogate."}
                ],
                "representative_works": [
                    {"record_id": "R1", "stage_label": "2021", "selection_criterion": "foundational_method", "rationale": "Initial mesh surrogate benchmark."},
                    {"record_id": "R3", "stage_label": "2024", "selection_criterion": "recent_frontier_shift", "rationale": "Preprint highlights high-humidity failure regime."},
                ],
                "research_gaps": [
                    {"gap_id": "G1", "gap_type": "method_regime_failure", "search_scope_checked": "Local corpus 2021-2024", "exclusion_evidence": "R3 reports failure above 95% RH.", "supporting_record_ids": ["R3"]}
                ],
            },
            "evidence": [
                {"element_id": "G1", "source_document_id": "case.json", "locator": "records[3]", "verbatim_excerpt": "Synthetic High-Humidity Failure Note"}
            ],
            "uncertainties": [{"issue_type": "small_sample_warning", "description": "Annual counts < 5."}],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_res, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_fail("N2_global_frontier_overclaim", lambda d: d.__setitem__("status_reason", "100% global frontier coverage verified."))
        expect_fail("N3_year_sum_mismatch", lambda d: d["result"]["temporal_trends"][0].__setitem__("record_count", 99))
        expect_fail("N4_small_n_sustained_inflection", lambda d: d["result"]["temporal_trends"][0].__setitem__("signal_classification", "sustained_inflection"))
        expect_fail("N5_bad_evolution_type", lambda d: d["result"]["topic_evolution"][0].__setitem__("evolution_type", "magic_boom"))
        expect_fail("N6_bad_rep_criterion", lambda d: d["result"]["representative_works"][0].__setitem__("selection_criterion", "citations_only"))
        expect_fail("N7_gap_without_supporting_records", lambda d: d["result"]["research_gaps"][0].__setitem__("supporting_record_ids", []))
        expect_fail("N8_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated trend quote xyz"))
        expect_fail("N9_empty_uncertainties_on_small_n", lambda d: d.__setitem__("uncertainties", []))


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
    print("ALL_TESTS_PASSED")
