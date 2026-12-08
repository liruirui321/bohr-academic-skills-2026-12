#!/usr/bin/env python3
"""
Unit, >=10 negative integrity, multi-format/expansion/I&E, and Harbor compliance tests
for challenge-a2909a72.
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

    sm_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    sm_lines = sm_text.splitlines()
    assert 65 <= len(sm_lines) <= 74, f"SKILL.md line count {len(sm_lines)} outside [65, 74]"
    assert len(sm_text.encode("utf-8")) <= 5600, f"SKILL.md bytes {len(sm_text.encode('utf-8'))} > 5600"
    fm = re.match(r"^---\n(.*?)\n---", sm_text, re.DOTALL)
    assert fm, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "facet-expansion-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-a2909a72")


def test_clean_success_and_multi_format_dedup() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        case_payload = {
            "case_id": "SYN-CLEAN-01",
            "constraints": {"year_min": 2020, "year_max": 2025, "allowed_languages": ["en"]},
            "research_facets": [
                {"facet_id": "F1", "terms": ["solid-state electrolyte", "garnet"], "synonyms": ["LLZO"]},
                {"facet_id": "F2", "terms": ["Solid Electrolyte Interphase (SEI)"]},
            ],
            "search_rounds": [
                {
                    "round_id": "R1",
                    "source_db": "crossref_local",
                    "search_field": "title_abstract",
                    "query_string": "(LLZO OR garnet) AND SEI",
                    "results": [
                        {
                            "title": "Garnet Solid State Electrolyte Behaviour and SEI Control",
                            "doi": "10.9999/clean.1",
                            "authors": ["Smith J."],
                            "year": 2023,
                            "language": "English",
                            "doc_type": "journal-article",
                        }
                    ],
                }
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case_payload), encoding="utf-8")
        # Duplicate without DOI in BibTeX using inverted author & preprint tag + latin-1 extra
        (in_dir / "extra.bib").write_bytes(
            (
                "@article{smith2023,\n"
                "  title = {Garnet Solid State Electrolyte Behaviour and SEI Control [Preprint]},\n"
                "  author = {John Smith},\n"
                "  year = {2023},\n"
                "  journal = {J. Synth. Ionics}\n"
                "}\n"
            ).encode("latin-1")
        )
        ana_path = tmp / "ana.json"
        p = run_py(PLANNER, ["--input-dir", str(in_dir), "--out", str(ana_path)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        assert ana["status"] == "success", f"Expected clean status='success', got {ana['status']}"
        assert ana["dedup_summary"]["raw_hits_count"] == 2
        assert ana["dedup_summary"]["unique_candidates_count"] == 1
        assert ana["dedup_summary"]["duplicates_merged_count"] == 1
        assert ana["ranked_candidates"][0]["facet_coverage_score"] == 1.0
        assert ana["inclusion_exclusion_summary"]["included_count"] == 1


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
            "constraints": {"year_min": 2021, "year_max": 2025, "allowed_languages": ["en"]},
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
                        {
                            "title": "Synthetic Garnet Solid Electrolyte Interfacial Resistance",
                            "doi": "10.9999/syn.s1",
                            "authors": ["Li, H."],
                            "year": 2023,
                            "references": [{"doi": "10.9999/unretrieved.ref", "title": "Unretrieved Seed Study"}],
                        },
                        {"title": "Synthetic Solid Electrolyte Baseline", "doi": "10.9999/syn.s2", "authors": ["Wu, K."], "year": 2019},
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
        assert ana["inclusion_exclusion_summary"]["by_reason_code"].get("E_OUTSIDE_TIME_WINDOW") == 1
        assert len(ana["retained_reference_graph"]["unretrieved_snowball_refs"]) == 1

        valid_result = {
            "case_id": "SYN-SCH-UNIT",
            "status": "partial",
            "status_reason": "Deduplicated 4 hits to 3 candidates; 1 year conflict and 1 rate-limited round flagged; live remote coverage not checked offline.",
            "result": {
                "query_plan": ana["query_plan"],
                "dedup_summary": ana["dedup_summary"],
                "inclusion_exclusion_summary": ana["inclusion_exclusion_summary"],
                "inclusion_exclusion_audit": ana["inclusion_exclusion_audit"],
                "ranked_candidates": ana["ranked_candidates"],
                "retained_reference_graph": ana["retained_reference_graph"],
                "metadata_conflicts": ana["metadata_conflicts"],
                "query_gaps": ana["query_gaps"],
                "coverage_risk_report": ana["coverage_risk_report"],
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
        expect_fail(
            "N11_duplicate_doi_across_keys",
            lambda d: (
                d["result"]["ranked_candidates"].append({
                    **dict(d["result"]["ranked_candidates"][0]),
                    "canonical_key": "tay:other|x|2023",
                    "rank": len(d["result"]["ranked_candidates"]) + 1,
                }),
                d["result"]["dedup_summary"].__setitem__("unique_candidates_count", len(d["result"]["ranked_candidates"])),
                d["result"]["dedup_summary"].__setitem__("duplicates_merged_count", d["result"]["dedup_summary"]["raw_hits_count"] - len(d["result"]["ranked_candidates"])),
            ),
        )

        # Non-deadlocking manual deduplication: different unique_candidates_count with valid hit conservation must exit 0
        manual_dedup = json.loads(json.dumps(valid_result))
        manual_dedup["result"]["ranked_candidates"] = manual_dedup["result"]["ranked_candidates"][:2]
        for idx, rc in enumerate(manual_dedup["result"]["ranked_candidates"], 1):
            rc["rank"] = idx
        manual_dedup["result"]["dedup_summary"]["unique_candidates_count"] = 2
        manual_dedup["result"]["dedup_summary"]["duplicates_merged_count"] = manual_dedup["result"]["dedup_summary"]["raw_hits_count"] - 2
        (out_dir / "result.json").write_text(json.dumps(manual_dedup, indent=2), encoding="utf-8")
        v_man = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
        assert v_man.returncode == 0, f"Validator deadlocked on legitimate manual dedup: {v_man.stdout}"

        print("ALL challenge-a2909a72 TESTS PASSED (Harbor + Clean Success + Multi-Format Dedup + 11 Negative Checks)")


def test_umlaut_latex_and_post_merge_doi_consolidation() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        case_payload = {
            "case_id": "SYN-UMLAUT-CONSOL",
            "research_facets": [{"facet_id": "F1", "terms": ["garnet", "dendrite"]}],
            "search_rounds": [
                {
                    "round_id": "R1",
                    "source_db": "crossref_local",
                    "search_field": "title_abstract",
                    "results": [
                        {"title": "Garnet Dendrite Interlayer [Preprint]", "authors": [{"family": "Müller", "given": "Hans"}], "year": 2022},
                        {"title": "Garnet Dendrite Interlayer Study Published", "doi": "10.1000/umlaut.1", "authors": ["Mueller, H."], "year": 2023},
                        {"title": "Garnet Dendrite Interlayer (2nd Edition)", "doi": "10.1000/umlaut.1", "authors": ["Muller, H."], "year": 2022},
                    ],
                }
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case_payload), encoding="utf-8")
        (in_dir / "latex.bib").write_text(
            "@article{muller2022,\n  title = {Garnet Dendrite Interlayer},\n  author = {M{\\\"u}ller, Hans},\n  year = {2022}\n}\n",
            encoding="utf-8",
        )
        ana_path = tmp / "ana.json"
        p = run_py(PLANNER, ["--input-dir", str(in_dir), "--out", str(ana_path)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        assert ana["dedup_summary"]["raw_hits_count"] == 4
        assert ana["dedup_summary"]["unique_candidates_count"] == 1, f"Expected all 4 consolidated into 1 cluster, got {ana['ranked_candidates']}"
        assert ana["ranked_candidates"][0]["canonical_key"] == "doi:10.1000/umlaut.1"


if __name__ == "__main__":
    test_harbor_compliance()
    test_clean_success_and_multi_format_dedup()
    test_positive_and_negatives()
    test_umlaut_latex_and_post_merge_doi_consolidation()
