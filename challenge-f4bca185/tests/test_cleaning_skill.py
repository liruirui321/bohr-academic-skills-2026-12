#!/usr/bin/env python3
"""
Unit, >=8 negative integrity, and Harbor compliance tests for challenge-f4bca185.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_cleaning_skill.py
"""

from __future__ import annotations

import csv
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
CLEANER = SKILL_DIR / "scripts" / "clean_literature_data.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_cleaning_output.py"


def run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, check=False)


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
    assert 1 <= len(files) <= 50
    total = 0
    for f in files:
        assert not f.is_symlink()
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx"))
        sz = f.stat().st_size
        assert sz <= 500 * 1024
        total += sz
        f.read_text(encoding="utf-8")
    assert total <= 2 * 1024 * 1024
    fm = re.match(r"^---\n(.*?)\n---", (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"), re.DOTALL)
    assert fm
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1)
    for s in ("config-schema.json", "output-schema.json", "cleaning-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-f4bca185")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        csv_path = in_dir / "extracted.csv"
        with csv_path.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["row_id", "paper_id", "page", "material", "property", "val", "units", "temperature", "extra_note"])
            w.writerow(["R1", "P1", "2", "MOF-Syn1", "uptake", "0.25", "g/g", "298 K", "Table 1"])
            w.writerow(["R2", "P1", "2", "MOF-Syn1", "uptake", "0.25", "g/g", "298 K", "Table 1"])  # exact dup of R1
            w.writerow(["R3", "P1", "2", "MOF-Syn1", "uptake", "0.25", "g/g", "323 K", "Table 1"])  # distinct temp -> MUST NOT merge
            w.writerow(["R4", "P2", "4", "MOF-Syn1", "uptake", "110.0", "mg/g", "298 K", "Table 2"])  # conflict with R1 (250 vs 110)
            w.writerow(["R5", "P2", "4", "MOF-Syn2", "uptake", "NR", "mg/g", "298 K", "missing"])
            w.writerow(["R6", "P2", "4", "MOF-Syn3", "uptake", "14.2", "MYSTERY_U", "298 K", "unknown unit"])

        case_payload = {
            "case_id": "SYN-CLN-UNIT",
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "cleaned_csv": {"type": "path", "required": True, "value": "cleaned_data.csv"},
            },
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Clean synthetic extracted literature records cleanly.", encoding="utf-8")

        bundle_path = tmp / "cleaned_bundle.json"
        out_csv = out_dir / "cleaned_data.csv"
        p = run_py(CLEANER, ["--input-dir", str(in_dir), "--out-json", str(bundle_path), "--out-csv", str(out_csv)])
        assert p.returncode == 0, p.stderr
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))

        assert bundle["summary_stats"]["input_row_count"] == 6
        assert bundle["summary_stats"]["merged_duplicate_count"] == 1
        assert bundle["summary_stats"]["output_row_count"] == 5
        assert bundle["summary_stats"]["unknown_unit_count"] == 1
        assert bundle["summary_stats"]["missing_value_count"] == 1
        assert bundle["summary_stats"]["scientific_conflict_count"] == 1
        # Verify R3 (323 K) was NOT merged with R1 (298 K)
        kept_ids = {r["source_row_id"] for r in bundle["cleaned_records"]}
        assert {"R1", "R3", "R4", "R5", "R6"} == kept_ids

        valid_res = {
            "case_id": "SYN-CLN-UNIT",
            "status": "partial",
            "status_reason": "Standardized 5 unique rows, merged 1 exact duplicate, preserved missing cell, quarantined 1 unknown unit and 1 scientific conflict.",
            "result": {
                "summary_stats": bundle["summary_stats"],
                "cleaned_records": bundle["cleaned_records"],
                "merged_duplicates": bundle["merged_duplicates"],
                "change_log": bundle["change_log"],
                "pending_review": bundle["pending_review"],
                "unmapped_columns": bundle["unmapped_columns"],
            },
            "evidence": [
                {
                    "element_id": "EV1",
                    "source_document_id": "extracted.csv",
                    "locator": "R1",
                    "verbatim_excerpt": "MOF-Syn1,uptake,0.25,g/g,298 K",
                }
            ],
            "uncertainties": bundle["uncertainties"],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_res, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--cleaned-bundle", str(bundle_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--cleaned-bundle", str(bundle_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative test '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_drop_row_silently", lambda d: d["result"]["cleaned_records"].pop())
        expect_fail("N3_tamper_raw_value", lambda d: d["result"]["cleaned_records"][0].__setitem__("raw_value", "999"))
        expect_fail("N4_impute_missing_cell", lambda d: next(r for r in d["result"]["cleaned_records"] if r["source_row_id"] == "R5").__setitem__("normalized_value", 0.0))
        expect_fail("N5_guess_unknown_unit", lambda d: next(r for r in d["result"]["cleaned_records"] if r["source_row_id"] == "R6").__setitem__("normalized_value", 14.2))
        expect_fail("N6_cross_condition_merge", lambda d: d["result"]["merged_duplicates"][0].__setitem__("condition_signature", "temperature=323 k"))
        expect_fail("N7_missing_changelog_rule_id", lambda d: d["result"]["change_log"][0].__setitem__("rule_id", ""))
        expect_fail("N8_hide_scientific_conflict", lambda d: d["result"].__setitem__("pending_review", [x for x in d["result"]["pending_review"] if x["issue_type"] != "scientific_conflict"]))
        expect_fail("N9_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated source row 999 mg/g"))
        expect_fail("N10_placeholder_text", lambda d: d.__setitem__("status_reason", "TODO resolve unknown units later"))

        print("ALL challenge-f4bca185 TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
