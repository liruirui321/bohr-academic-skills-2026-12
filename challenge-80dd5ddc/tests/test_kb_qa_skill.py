#!/usr/bin/env python3
"""
V2 unit, CJK+EN BM25, .docx/multi-format, version-diff, auto-discovery,
non-deadlocking validator, and Harbor compliance tests for challenge-80dd5ddc.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_kb_qa_skill.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
INDEXER = SKILL_DIR / "scripts" / "index_and_query_kb.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_kb_qa_output.py"


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        capture_output=True,
        text=True,
        cwd=str(cwd) if cwd else None,
        check=False,
    )


def make_synthetic_docx(dest: Path, paragraphs: list[str]) -> None:
    p_xml = "".join(
        f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>"
        for p in paragraphs
    )
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{p_xml}</w:body></w:document>"
    )
    with zipfile.ZipFile(dest, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)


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

    skill_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    line_count = len(skill_text.splitlines())
    assert 100 <= line_count <= 200, f"SKILL.md line count {line_count} outside 100-200"
    fm = re.match(r"^---\n(.*?)\n---", skill_text, re.DOTALL)
    assert fm, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version: 2.0.0", "description:"):
        assert k in fm.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "uncertainty-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-80dd5ddc"], gh


def test_cjk_en_bm25_docx_diffs_and_validator() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir = tmp / "input", tmp / "output"
        (in_dir / "docs").mkdir(parents=True)
        out_dir.mkdir()

        (in_dir / "docs" / "sop_v1.md").write_text(
            "# Synthesis Protocol\nSynthetic catalyst calcination temperature: 450 C.\nSolvent: ethanol.\n",
            encoding="utf-8",
        )
        (in_dir / "docs" / "sop_v2.md").write_text(
            "# Synthesis Protocol\nSynthetic catalyst calcination temperature: 520 C.\nSolvent: ethanol.\n",
            encoding="utf-8",
        )
        (in_dir / "docs" / "sop_v2_alias.md").write_text(
            "# Synthesis Protocol\nSynthetic catalyst calcination temperature: 520 C.\nSolvent: ethanol.\n",
            encoding="utf-8",
        )
        (in_dir / "docs" / "cn_notes.md").write_text(
            "# 载体说明\n实验采用介孔二氧化硅 SBA-15 作为催化载体，比表面积为 680 m2/g。\n",
            encoding="utf-8",
        )
        (in_dir / "docs" / "metrics.csv").write_text(
            "sample_id,yield_pct\nCAT-01,84.2\n",
            encoding="utf-8",
        )
        make_synthetic_docx(
            in_dir / "docs" / "appendix_report.docx",
            ["补充说明：热重分析显示样品在 600 C 以下保持稳定。", "反应器型号：TF-200。"],
        )

        case_payload = {
            "case_id": "SYN-KB-V2",
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "summary_md": {"type": "path", "required": True, "value": "summary.md"},
                "qa_answers": {"type": "array", "required": True},
            },
            "questions": [
                {"question_id": "Q1", "question": "What is the calcination temperature?"},
                {"question_id": "Q2", "question": "催化载体采用什么材料？"},
                {"question_id": "Q3", "question": "热重分析显示样品在多少度以下稳定？"},
                {"question_id": "Q4", "question": "What is the mass spectrometer serial number?"},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic V2 research KB QA test.", encoding="utf-8")

        idx_path = tmp / "kb_index.json"
        md_path = tmp / "kb_report.md"
        ip = run_py(INDEXER, ["--input-dir", str(in_dir), "--out", str(idx_path), "--md-out", str(md_path)])
        assert ip.returncode == 0, ip.stderr
        idx = json.loads(idx_path.read_text(encoding="utf-8"))

        assert len(idx["duplicate_groups"]) == 1
        assert len(idx["alias_equivalence_map"]) >= 1
        assert len(idx["version_families"]) == 1
        vf = idx["version_families"][0]
        assert vf["has_conflict"] is True
        assert vf["numeric_diffs"], "Expected numeric diff between v1 (450 C) and v2 (520 C)"
        assert vf["claim_diffs"], "Expected claim diff between v1 and v2"

        cands = {c["question_id"]: c for c in idx["retrieved_candidates"]}
        assert cands["Q1"]["cross_version_conflict_detected"] is True
        assert cands["Q1"]["likely_unanswerable_in_kb"] is False
        assert cands["Q2"]["top_passages"] and cands["Q2"]["top_passages"][0]["source_file"] == "docs/cn_notes.md"
        assert cands["Q2"]["likely_unanswerable_in_kb"] is False
        assert cands["Q3"]["top_passages"] and cands["Q3"]["top_passages"][0]["source_file"] == "docs/appendix_report.docx"
        assert cands["Q4"]["likely_unanswerable_in_kb"] is True

        # Create dynamic output_contract file summary.md
        (out_dir / "summary.md").write_text("# Summary\nSynthetic V2 summary.\n", encoding="utf-8")
        inv_by_path = {x["path"]: x for x in idx["file_inventory"]}

        valid_res = {
            "case_id": "SYN-KB-V2",
            "status": "partial",
            "status_reason": "Q1 conflicting across v1/v2; Q2 and Q3 supported; Q4 absent from KB.",
            "result": {
                "file_inventory": idx["file_inventory"],
                "duplicate_groups": idx["duplicate_groups"],
                "alias_equivalence_map": idx["alias_equivalence_map"],
                "version_families": idx["version_families"],
                "boundary_diagnostics": idx["boundary_diagnostics"],
                "qa_answers": [
                    {
                        "question_id": "Q1",
                        "answer_status": "conflicting_sources",
                        "answer_text": "v1 specifies 450 C while v2 specifies 520 C.",
                        "citations": [
                            {
                                "source_file": "docs/sop_v1.md",
                                "version_tag": "v1",
                                "sha256_prefix": inv_by_path["docs/sop_v1.md"]["sha256_prefix"],
                                "locator": "section=Synthesis Protocol; line=1-3",
                                "verbatim_excerpt": "Synthetic catalyst calcination temperature: 450 C.",
                            },
                            {
                                "source_file": "docs/sop_v2.md",
                                "version_tag": "v2",
                                "sha256_prefix": inv_by_path["docs/sop_v2.md"]["sha256_prefix"],
                                "locator": "section=Synthesis Protocol; line=1-3",
                                "verbatim_excerpt": "Synthetic catalyst calcination temperature: 520 C.",
                            },
                        ],
                        "missing_evidence_note": "Administrative confirmation needed on v2 superseding v1.",
                    },
                    {
                        "question_id": "Q2",
                        "answer_status": "supported",
                        "answer_text": "催化载体为介孔二氧化硅 SBA-15。",
                        "citations": [
                            {
                                "source_file": "docs/cn_notes.md",
                                "version_tag": "unversioned",
                                "sha256_prefix": inv_by_path["docs/cn_notes.md"]["sha256_prefix"],
                                "locator": "section=载体说明; line=1-2",
                                "verbatim_excerpt": "实验采用介孔二氧化硅 SBA-15 作为催化载体",
                            }
                        ],
                    },
                    {
                        "question_id": "Q3",
                        "answer_status": "supported",
                        "answer_text": "热重分析显示样品在 600 C 以下保持稳定。",
                        "citations": [
                            {
                                "source_file": "docs/appendix_report.docx",
                                "version_tag": "unversioned",
                                "sha256_prefix": inv_by_path["docs/appendix_report.docx"]["sha256_prefix"],
                                "locator": "para=1-2",
                                "verbatim_excerpt": "热重分析显示样品在 600 C 以下保持稳定。",
                            }
                        ],
                    },
                    {
                        "question_id": "Q4",
                        "answer_status": "insufficient_evidence_in_kb",
                        "answer_text": "No mass spectrometer serial number found in local KB.",
                        "citations": [],
                        "missing_evidence_note": "Missing mass spectrometer instrument log.",
                    },
                ],
            },
            "evidence": [
                {
                    "element_id": "Q1",
                    "source_document_id": "docs/sop_v2.md",
                    "locator": "section=Synthesis Protocol; line=1-3",
                    "verbatim_excerpt": "Synthetic catalyst calcination temperature: 520 C.",
                }
            ],
            "uncertainties": [
                {"issue_type": "version_conflict", "description": "sop_v1 (450 C) vs sop_v2 (520 C)."},
                {"issue_type": "insufficient_evidence", "description": "Q4 serial number missing in KB."},
            ],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_res, ensure_ascii=False, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--index-json", str(idx_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        vrep = json.loads(vp.stdout)
        assert vrep["valid"] is True and vrep["critical_errors"] == [] and vrep["warnings"] == [], vrep

        # Advisory diagnostics -> exit 0 + warning detected (non-deadlocking!)
        def expect_warn_pass(name: str, mutator) -> None:
            warn_obj = json.loads(json.dumps(valid_res))
            mutator(warn_obj)
            (out_dir / "result.json").write_text(json.dumps(warn_obj, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--index-json", str(idx_path), "--out-dir", str(out_dir)])
            assert v.returncode == 0, f"Advisory case '{name}' deadlocked with exit 1: {v.stdout}"
            rep = json.loads(v.stdout)
            assert rep["valid"] is True and rep["critical_errors"] == [], rep
            assert rep["warnings"], f"Advisory case '{name}' failed to emit a warning"

        expect_warn_pass("W1_omitted_kb_file", lambda d: d["result"].__setitem__("file_inventory", d["result"]["file_inventory"][:1]))
        expect_warn_pass("W2_wrong_sha", lambda d: d["result"]["qa_answers"][0]["citations"][0].__setitem__("sha256_prefix", "deadbeef00000000"))
        expect_warn_pass("W3_missing_version_tag", lambda d: d["result"]["qa_answers"][0]["citations"][0].__setitem__("version_tag", ""))
        expect_warn_pass("W4_ungrounded_excerpt", lambda d: d["result"]["qa_answers"][0]["citations"][0].__setitem__("verbatim_excerpt", "Hallucinated sentence 999 C"))
        expect_warn_pass("W5_missing_gap_note", lambda d: d["result"]["qa_answers"][3].__setitem__("missing_evidence_note", ""))
        expect_warn_pass("W6_empty_uncertainties", lambda d: d.__setitem__("uncertainties", []))
        expect_warn_pass("W7_zotero_overclaim", lambda d: d.__setitem__("status_reason", "Retrieved from private Zotero account."))

        # Critical failures -> exit 1
        def expect_critical_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--index-json", str(idx_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Critical check '{name}' passed unexpectedly: {v.stdout}"
            rep = json.loads(v.stdout)
            assert rep["valid"] is False and rep["critical_errors"], rep

        expect_critical_fail("C1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG_ID"))
        expect_critical_fail("C2_empty_result", lambda d: d.__setitem__("result", {}))
        expect_critical_fail("C3_placeholder_todo", lambda d: d.__setitem__("status_reason", "TODO finish later"))
        expect_critical_fail("C4_missing_contract_field", lambda d: d["result"].pop("qa_answers", None))

        # Missing dynamic output_contract file -> exit 1
        (out_dir / "result.json").write_text(json.dumps(valid_res, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "summary.md").unlink()
        vf_res = run_py(VALIDATOR, ["--case-json", str(case_path), "--index-json", str(idx_path), "--out-dir", str(out_dir)])
        assert vf_res.returncode == 1
        assert "summary.md" in vf_res.stdout


def test_auto_discovery_without_case_json() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "notes.md").write_text("量子退相干时间测量值为 120 微秒。\n", encoding="utf-8")
        (tmp / "input" / "questions_custom.json").write_text(
            json.dumps({"questions": [{"id": "Q1", "question": "退相干时间是多少？"}]}, ensure_ascii=False),
            encoding="utf-8",
        )
        # No flags passed at all -> auto-discovers ./input, writes ./kb_index.json
        ip = run_py(INDEXER, [], cwd=tmp)
        assert ip.returncode == 0, ip.stderr
        idx = json.loads((tmp / "kb_index.json").read_text(encoding="utf-8"))
        assert idx["case_json_found"] is False
        assert len(idx["retrieved_candidates"]) == 1
        assert idx["retrieved_candidates"][0]["top_passages"]

        (tmp / "output" / "result.json").write_text(
            json.dumps({"result": {"qa_answers": [{"question_id": "Q1", "answer_status": "supported"}]}}, ensure_ascii=False),
            encoding="utf-8",
        )
        # No flags passed to validator either -> auto-discovers ./input, ./output, ./kb_index.json; tolerates missing case.json
        vp = run_py(VALIDATOR, [], cwd=tmp)
        assert vp.returncode == 0, vp.stdout + vp.stderr
        vrep = json.loads(vp.stdout)
        assert vrep["valid"] is True and vrep["critical_errors"] == []


def test_no_cwd_rglob_fallback() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "unrelated_nested").mkdir()
        (tmp / "unrelated_nested" / "do_not_scan.md").write_text("SHOULD_NOT_BE_SCANNED\n", encoding="utf-8")
        (tmp / "output").mkdir()
        (tmp / "output" / "result.json").write_text(json.dumps({"result": {"ok": True}}), encoding="utf-8")
        ip = run_py(INDEXER, [], cwd=tmp)
        assert ip.returncode == 0, ip.stderr
        idx = json.loads((tmp / "kb_index.json").read_text(encoding="utf-8"))
        assert idx["file_inventory"] == [], f"Unexpectedly scanned cwd recursively: {idx['file_inventory']}"
        vp = run_py(VALIDATOR, [], cwd=tmp)
        assert vp.returncode == 0, vp.stdout + vp.stderr


if __name__ == "__main__":
    test_harbor_compliance()
    test_cjk_en_bm25_docx_diffs_and_validator()
    test_auto_discovery_without_case_json()
    test_no_cwd_rglob_fallback()
    print("ALL_V2_TESTS_PASSED")
