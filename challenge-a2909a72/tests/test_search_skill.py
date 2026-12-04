#!/usr/bin/env python3
"""
Unit, >=10 negative integrity, and Harbor compliance tests for challenge-a2909a72.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_search_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
PLANNER = SKILL_DIR / "scripts" / "plan_and_align_search.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_search_output.py"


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
    for s in ("config-schema.json", "output-schema.json", "facet-expansion-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-a2909a72")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-SCH-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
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

        ana_path = tmp / "search.json"
        p = run_py(PLANNER, ["--input-dir", str(in_dir), "--out", str(ana_path)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        assert ana["dedup_summary"]["raw_hits_count"] == 4
        assert ana["dedup_summary"]["unique_candidates_count"] == 3
        assert ana["dedup_summary"]["duplicates_merged_count"] == 1
        assert len(ana["metadata_conflicts"]) == 1

        valid_result = {
            "case_id": "SYN-SCH-UNIT",
            "status": "partial",
            "status_reason": "Deduplicated 4 hits to 3 candidates; 1 year conflict and 1 rate-limited round flagged; live remote coverage not checked offline.",
            "result": {
                "query_plan": ana["query_plan"],
                "dedup_summary": ana["dedup_summary"],
                "ranked_candidates": ana["ranked_candidates"],
                "metadata_conflicts": ana["metadata_conflicts"],
                "query_gaps": ana["query_gaps"],
                "boundary_disclosure": ana["boundary_disclosure"],
            },
            "evidence": [
                {
                    "element_id": "EV-1",
                    "source_document_id": "case.json",
                    "locator": "search_rounds[0].results[0]",
                    "verbatim_excerpt": "Synthetic Garnet Solid Electrolyte Interfacial Resistance",
                }
            ],
            "uncertainties": ana["uncertainties"],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "ok"))
        expect_fail("N3_hit_conservation_broken", lambda d: d["result"]["dedup_summary"].__setitem__("duplicates_merged_count", 5))
        expect_fail("N4_duplicate_canonical_key", lambda d: d["result"]["ranked_candidates"].append(dict(d["result"]["ranked_candidates"][0])))
        expect_fail("N5_missing_provenance", lambda d: d["result"]["ranked_candidates"][0].__setitem__("source_provenance", []))
        expect_fail("N6_missing_relevance_basis", lambda d: d["result"]["ranked_candidates"][0].__setitem__("relevance_basis", ""))
        expect_fail("N7_broken_rank_sequence", lambda d: d["result"]["ranked_candidates"][0].__setitem__("rank", 99))
        expect_fail("N8_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Invented fake literature quote xyz"))
        expect_fail("N9_false_live_recall_claim", lambda d: d.__setitem__("status_reason", "Verified live remote coverage and 100% global literature recall."))
        expect_fail("N10_success_hiding_conflicts", lambda d: (d.__setitem__("status", "success"), d.__setitem__("uncertainties", [])))

        print("ALL challenge-a2909a72 TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
