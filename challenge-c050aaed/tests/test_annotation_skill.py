#!/usr/bin/env python3
"""
Unit, >=9 negative integrity, and Harbor compliance tests for challenge-c050aaed.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_annotation_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
EXTRACTOR = SKILL_DIR / "scripts" / "extract_and_link_annotations.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_annotation_output.py"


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
    for s in ("config-schema.json", "output-schema.json", "annotation-and-link-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-c050aaed")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir = tmp / "input", tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-ANN-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "annotations": [
                {
                    "annotation_id": "A1",
                    "source_file": "paper_v2.md",
                    "page": 2,
                    "anchor_locator": "page=2;line=10-12",
                    "annotation_type": "highlight",
                    "color_or_tag": "yellow_finding",
                    "annotated_text": "Synthetic catalyst turnover doubled at 350 K.",
                    "topic": "kinetics",
                },
                {
                    "annotation_id": "A2",
                    "source_file": "scan_v1.md",
                    "page": 1,
                    "anchor_locator": "page=1;bbox=10,20,100,40",
                    "annotation_type": "handwritten_ocr",
                    "color_or_tag": "red_doubt",
                    "annotated_text": "Verify baseline baseline drift at 350 K.",
                    "ocr_confidence": 0.61,
                    "topic": "kinetics",
                },
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic annotation distillation test.", encoding="utf-8")

        bundle_path = tmp / "bundle.json"
        ep = run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(bundle_path)])
        assert ep.returncode == 0, ep.stderr
        bun = json.loads(bundle_path.read_text(encoding="utf-8"))
        assert len(bun["extracted_annotations"]) == 2
        assert bun["low_ocr_annotation_ids"] == ["A2"]

        valid_res = {
            "case_id": "SYN-ANN-UNIT",
            "status": "partial",
            "status_reason": "2 annotations extracted; A2 flagged for low OCR confidence.",
            "result": {
                "document_inventory": bun["document_inventory"],
                "extracted_annotations": bun["extracted_annotations"],
                "structured_notes": [
                    {"note_id": "N1", "note_category": "finding", "summary": "Turnover doubled at 350 K.", "source_annotation_ids": ["A1"], "verbatim_excerpt": "Synthetic catalyst turnover doubled at 350 K."},
                    {"note_id": "N2", "note_category": "open_doubt", "summary": "Possible baseline drift at 350 K.", "source_annotation_ids": ["A2"], "verbatim_excerpt": "Verify baseline baseline drift at 350 K."},
                ],
                "knowledge_links": [
                    {
                        "link_id": "L1",
                        "source_note_id": "N2",
                        "target_id": "N1",
                        "relation": "contradicts",
                        "link_rationale": "Baseline drift at 350 K may confound the reported doubling of turnover.",
                        "evidence_span": "Verify baseline baseline drift at 350 K.",
                    }
                ],
                "retrieval_index": bun["retrieval_index"],
            },
            "evidence": [
                {"element_id": "N1", "source_document_id": "case.json", "locator": "page=2;line=10-12", "verbatim_excerpt": "Synthetic catalyst turnover doubled at 350 K."}
            ],
            "uncertainties": [{"issue_type": "low_ocr_confidence", "description": "A2 ocr_confidence=0.61 < 0.75."}],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_res, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--bundle-json", str(bundle_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--bundle-json", str(bundle_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_fail("N2_invalid_page_zero", lambda d: d["result"]["extracted_annotations"][0].__setitem__("page", 0))
        expect_fail("N3_flattened_types", lambda d: [a.__setitem__("annotation_type", "highlight") for a in d["result"]["extracted_annotations"]])
        expect_fail("N4_note_missing_backlink", lambda d: d["result"]["structured_notes"][0].__setitem__("source_annotation_ids", []))
        expect_fail("N5_note_unknown_ann_id", lambda d: d["result"]["structured_notes"][0].__setitem__("source_annotation_ids", ["A999"]))
        expect_fail("N6_keyword_only_link", lambda d: d["result"]["knowledge_links"][0].__setitem__("link_rationale", "shared keyword"))
        expect_fail("N7_empty_retrieval_index", lambda d: d["result"].__setitem__("retrieval_index", {}))
        expect_fail("N8_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated non-existent annotation xyz"))
        expect_fail("N9_success_without_low_ocr_unc", lambda d: (d.__setitem__("status", "success"), d.__setitem__("uncertainties", [])))


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
    print("ALL_TESTS_PASSED")
