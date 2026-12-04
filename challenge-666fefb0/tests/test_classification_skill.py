#!/usr/bin/env python3
"""
Unit, >=10 negative integrity, and Harbor compliance tests for challenge-666fefb0.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_classification_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
CLASSIFIER = SKILL_DIR / "scripts" / "classify_and_organize.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_classification_output.py"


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
    for s in ("config-schema.json", "output-schema.json", "controlled-tag-vocab.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-666fefb0")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        mat_dir = tmp / "classified"
        in_dir.mkdir()
        out_dir.mkdir()

        (in_dir / "study_2024_preprint.txt").write_text("Density functional theory catalysis study\narXiv preprint version\n", encoding="utf-8")
        (in_dir / "study_2024_published.txt").write_text("Density functional theory catalysis study\nDOI: 10.9999/syn.cls.1\n", encoding="utf-8")
        (in_dir / "study_2024_alias.txt").write_text("Density functional theory catalysis study\nDOI: 10.9999/syn.cls.1\n", encoding="utf-8")
        (in_dir / "broken_empty.txt").write_text("", encoding="utf-8")

        case_payload = {
            "case_id": "SYN-CLS-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "categories": {"catalysis": ["catalysis", "catalyst"], "spectroscopy": ["xrd", "x-ray diffraction"]},
            "metadata_records": [
                {"filename": "study_2024_preprint.txt", "authors": ["Chen, R."], "year": 2024, "title": "Synthetic Catalyst Preprint"},
                {"filename": "study_2024_published.txt", "authors": ["Chen, R."], "year": 2024, "title": "Synthetic Catalyst Journal", "doi": "10.9999/syn.cls.1"},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic auto-classification test.", encoding="utf-8")

        ana_path = tmp / "classification.json"
        p = run_py(CLASSIFIER, ["--input-dir", str(in_dir), "--materialize-dir", str(mat_dir), "--out", str(ana_path)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        cs = ana["classification_summary"]
        assert cs["total_input_files"] == 4
        assert cs["classified_active_count"] == 2
        assert cs["duplicate_archived_count"] == 1
        assert cs["unhandled_or_anomalous_count"] == 1
        assert len(ana["version_groups"]) == 1

        valid_result = {
            "case_id": "SYN-CLS-UNIT",
            "status": "partial",
            "status_reason": "Classified 2 active files, archived 1 content duplicate, and flagged 1 zero-byte file.",
            "result": {
                "classification_summary": cs,
                "classified_items": ana["classified_items"],
                "controlled_tag_index": ana["controlled_tag_index"],
                "version_groups": ana["version_groups"],
                "unhandled_or_anomalous_files": ana["unhandled_or_anomalous_files"],
                "operations_log": ana["operations_log"],
                "rollback_plan": ana["rollback_plan"],
            },
            "evidence": [
                {
                    "element_id": "EV-1",
                    "source_document_id": "study_2024_published.txt",
                    "locator": "line:1",
                    "verbatim_excerpt": "Density functional theory catalysis study",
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
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "complete"))
        expect_fail("N3_batch_conservation_broken", lambda d: d["result"]["classification_summary"].__setitem__("classified_active_count", 1))
        expect_fail("N4_missing_classification_basis", lambda d: d["result"]["classified_items"][0].__setitem__("classification_basis", ""))
        expect_fail("N5_bad_sha256", lambda d: d["result"]["classified_items"][0].__setitem__("sha256", "bad"))
        expect_fail("N6_target_collision", lambda d: d["result"]["classified_items"][1].__setitem__("target_rel_path", d["result"]["classified_items"][0]["target_rel_path"]))
        expect_fail("N7_tag_explosion_over_limit", lambda d: d["result"]["classified_items"][0].__setitem__("controlled_tags", ["t1", "t2", "t3", "t4", "t5", "t6", "t7"]))
        expect_fail("N8_missing_rollback_plan", lambda d: d["result"].__setitem__("rollback_plan", []))
        expect_fail("N9_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Invented nonexistent excerpt xyz"))
        expect_fail("N10_success_hiding_unhandled", lambda d: (d.__setitem__("status", "success"), d.__setitem__("uncertainties", [])))

        print("ALL challenge-666fefb0 TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
