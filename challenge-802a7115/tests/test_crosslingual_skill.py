#!/usr/bin/env python3
"""
Unit, 10 negative integrity, and Harbor compliance tests for challenge-802a7115.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_crosslingual_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ANALYZER = SKILL_DIR / "scripts" / "analyze_crosslingual.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_crosslingual_output.py"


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

    fm_match = re.match(r"^---\n(.*?)\n---", (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"), re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "view-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-802a7115")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-XLING-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "views": [
                {
                    "view_id": "V1",
                    "work_id": "W1",
                    "title": "Estudo sintético sobre ativação do inflamassoma em células endoteliais",
                    "body": "Análise para estudo de métodos com população experimental em modelo celular.",
                    "doi": "10.9999/syn.w1",
                    "source": "scielo_local",
                    "authors": ["Silva, A."],
                    "view_type": "original_body",
                    "body_language": "pt",
                },
                {
                    "view_id": "V2",
                    "work_id": "W1",
                    "translation_of": "10.9999/syn.w1",
                    "title": "Synthetic study on inflammasome activation in endothelial cells",
                    "body": "Full publisher English translation of the endothelial inflammasome study.",
                    "doi": "10.9999/syn.w1.en",
                    "source": "publisher_local",
                    "authors": ["Silva, A."],
                    "view_type": "publisher_full_translation",
                    "body_language": "en",
                },
                {
                    "view_id": "V3",
                    "work_id": "W2",
                    "title": "Synthetic cross-language membrane transport kinetics",
                    "body": "The study presents kinetic results with synthetic controls.",
                    "doi": "10.9999/syn.w2",
                    "source": "europepmc_local",
                    "authors": ["Oliveira, M."],
                    "view_type": "original_body",
                    "body_language": "en",
                },
                {
                    "view_id": "V4",
                    "work_id": "W2",
                    "title": "Synthetic cross-language membrane transport kinetics",
                    "body": "The study presents kinetic results with synthetic controls.",
                    "doi": "10.9999/syn.w2",
                    "source": "crossref_local",
                    "authors": ["Oliveira, M."],
                    "view_type": "exact_duplicate",
                    "body_language": "en",
                },
                {
                    "view_id": "V5",
                    "work_id": "W3",
                    "title": "Synthetic Portuguese abstract-only vascular note",
                    "abstract": "English abstract summarizing vascular assay without full body.",
                    "doi": "10.9999/syn.w3",
                    "source": "lilacs_local",
                    "authors": ["Costa, R."],
                    "view_type": "english_abstract_only",
                    "original_body_language": "pt",
                    "full_body_accessible": False,
                },
                {
                    "view_id": "V6",
                    "work_id": "W3",
                    "title": "Synthetic Portuguese abstract-only vascular note",
                    "abstract": "English abstract summarizing vascular assay without full body.",
                    "doi": "10.9999/syn.w3",
                    "source": "crossref_local",
                    "authors": ["Costa, R."],
                    "view_type": "exact_duplicate",
                    "original_body_language": "pt",
                    "full_body_accessible": False,
                },
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic cross-language search evaluation.", encoding="utf-8")

        ana_path = tmp / "analysis.json"
        p = run_py(ANALYZER, ["--input-dir", str(in_dir), "--out", str(ana_path)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        assert ana["corpus_summary"]["raw_view_count"] == 6
        assert ana["corpus_summary"]["unique_work_count"] == 3
        assert ana["corpus_summary"]["exact_duplicate_count"] == 2
        assert ana["corpus_summary"]["english_abstract_only_count"] == 1
        assert ana["view_inventory"][0]["body_language"] == "pt"

        valid_result = {
            "case_id": "SYN-XLING-UNIT",
            "status": "partial",
            "status_reason": "Aligned 3 canonical works across 6 views; V5 is English abstract only; live remote coverage not checked offline.",
            "result": {
                "corpus_summary": ana["corpus_summary"],
                "term_alignment_table": [
                    {
                        "source_term": "inflamassoma",
                        "source_language": "pt",
                        "target_language": "en",
                        "controlled_term": "inflammasome activation",
                        "back_translation": "ativação do inflamassoma",
                        "false_friend_risk": "low",
                        "alignment_status": "verified_in_corpus",
                    }
                ],
                "cross_language_queries": [{"query_id": "XQ1", "language": "pt", "query_string": "inflamassoma"}],
                "view_inventory": ana["view_inventory"],
                "canonical_works": ana["canonical_works"],
                "question_alignments": [{"question_id": "Q1", "matched_work_ids": ["W1", "W2"]}],
                "boundary_declaration": {
                    "live_remote_coverage": "not_checked_offline",
                    "unseen_language_claim": False,
                    "new_study_claim": False,
                },
            },
            "evidence": [
                {
                    "element_id": "EV-1",
                    "view_id": "V1",
                    "evidence_scope": "full_body",
                    "source_document_id": "case.json",
                    "locator": "views[0]",
                    "verbatim_excerpt": "Análise para estudo de métodos com população experimental em modelo celular.",
                }
            ],
            "uncertainties": [
                {
                    "issue_type": "abstract_only_boundary",
                    "description": "V5 only has an English abstract; Portuguese full body is unavailable.",
                    "manual_review_target": "view:V5",
                }
            ],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, ensure_ascii=False, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "complete"))
        expect_fail("N3_inflated_unique_works", lambda d: d["result"]["corpus_summary"].__setitem__("unique_work_count", 6))
        expect_fail("N4_abstract_only_marked_full_body", lambda d: d["result"]["view_inventory"][4].__setitem__("full_body_accessible", True))
        expect_fail("N5_missing_attribution", lambda d: d["result"]["view_inventory"][0].__setitem__("attribution", ""))
        expect_fail("N6_bad_align_status", lambda d: d["result"]["term_alignment_table"][0].__setitem__("alignment_status", "guessed"))
        expect_fail("N7_unseen_language_claim", lambda d: d["result"]["boundary_declaration"].__setitem__("unseen_language_claim", True))
        expect_fail("N8_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Invented quote not in corpus"))
        expect_fail("N9_abstract_only_fullbody_evidence", lambda d: d["evidence"][0].update({"view_id": "V5", "evidence_scope": "full_body"}))
        expect_fail("N10_placeholder_text", lambda d: d.__setitem__("status_reason", "TODO verify translation"))

        print("ALL challenge-802a7115 TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
