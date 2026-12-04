#!/usr/bin/env python3
"""
V2 unit, negative integrity, non-deadlocking validator, and Harbor compliance tests
for challenge-c050aaed.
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
SYNTH = SKILL_DIR / "scripts" / "synthesize_annotations_contract.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_annotation_output.py"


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
    assert 1 <= len(files) <= 50, f"File count={len(files)}"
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
    slines = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8").splitlines()
    assert 100 <= len(slines) <= 200, f"SKILL.md lines={len(slines)}"
    assert re.match(r"^---\n.*name:.*\n---", "\n".join(slines), re.DOTALL)
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0] == "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-c050aaed"


def test_multidoc_anchoring_and_non_deadlocking() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        (in_dir / "paper_v2.md").write_text("Synthetic catalyst turnover doubled at 350 K under steady flow.\n", encoding="utf-8")
        (in_dir / "scan_v1.md").write_text("Verify baseline drift at 350 K in reactor B.\n", encoding="utf-8")
        case_payload = {
            "case_id": "SYN-ANN-V2",
            "output_contract": {
                "case_id": "preserve",
                "deliverable": "distilled notes",
                "result_json": {"type": "path", "required": True, "value": "result.json"},
            },
            "annotations": [
                {
                    "annotation_id": "A1",
                    "source_file": "paper_v2.md",
                    "page": 1,
                    "anchor_locator": "page=1;line=1",
                    "annotation_type": "highlight",
                    "color_or_tag": "yellow_finding",
                    "annotated_text": "Synthetic catalyst turnover doubled at 350 K",
                    "topic": "kinetics",
                },
                {
                    "annotation_id": "A2",
                    "source_file": "scan_v1.md",
                    "page": 1,
                    "anchor_locator": "page=1;line=1",
                    "annotation_type": "handwritten_ocr",
                    "color_or_tag": "red_doubt",
                    "annotated_text": "Verify baseline drift at 350 K",
                    "ocr_confidence": 0.61,
                    "topic": "kinetics",
                },
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")

        bundle_path = work_dir / "annotation_bundle.json"
        assert run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(bundle_path)]).returncode == 0
        bun = json.loads(bundle_path.read_text(encoding="utf-8"))
        assert bun["anchor_stats"]["exact_anchor"] == 2
        assert len(bun["multi_doc_synthesis"]["topic_clusters"]) == 1
        assert bun["multi_doc_synthesis"]["topic_clusters"][0]["cross_document"] is True

        assert run_py(SYNTH, ["--bundle-json", str(bundle_path), "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["case_id"] == "SYN-ANN-V2"
        assert "deliverable" in res
        assert len(res["result"]["knowledge_links"]) >= 1

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--bundle-json", str(bundle_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        assert json.loads(vp.stdout)["critical_errors"] == []

        # Advisory warning checks MUST NOT deadlock (exit 0 with warnings)
        warn_res = json.loads(json.dumps(res))
        warn_res["result"]["structured_notes"][0]["source_annotation_ids"] = []
        warn_res["result"]["knowledge_links"][0]["link_rationale"] = "shared keyword"
        (out_dir / "result.json").write_text(json.dumps(warn_res, indent=2), encoding="utf-8")
        vw = run_py(VALIDATOR, ["--case-json", str(case_path), "--bundle-json", str(bundle_path), "--out-dir", str(out_dir)])
        assert vw.returncode == 0 and len(json.loads(vw.stdout)["warnings"]) >= 2

        # Critical failure checks MUST fail (exit 1)
        bad_res = json.loads(json.dumps(res))
        bad_res["case_id"] = "BAD"
        (out_dir / "result.json").write_text(json.dumps(bad_res, indent=2), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--out-dir", str(out_dir)]).returncode == 1


def test_missing_case_json_discovery() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "notes.md").write_text("==Key empirical takeaway in section 2==\n> Margin comment about sample bias\n", encoding="utf-8")
        assert run_py(EXTRACTOR, ["--out", str(tmp / "work" / "bundle.json")], cwd=tmp).returncode == 0
        assert run_py(SYNTH, ["--bundle-json", str(tmp / "work" / "bundle.json"), "--out-dir", str(tmp / "output")], cwd=tmp).returncode == 0
        assert run_py(VALIDATOR, ["--out-dir", str(tmp / "output"), "--input-dir", str(tmp / "input")], cwd=tmp).returncode == 0


if __name__ == "__main__":
    test_harbor_compliance()
    test_multidoc_anchoring_and_non_deadlocking()
    test_missing_case_json_discovery()
    print("ALL_ANNOTATION_V2_TESTS_PASSED")
