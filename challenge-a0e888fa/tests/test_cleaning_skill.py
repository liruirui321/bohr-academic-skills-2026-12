#!/usr/bin/env python3
"""
Unit, >=10 negative integrity, and Harbor compliance tests for challenge-a0e888fa.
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
CLEANER = SKILL_DIR / "scripts" / "profile_and_clean.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_cleaning_output.py"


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
    for s in ("sentinel-and-unit-rules.json", "config-schema.json", "output-schema.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-a0e888fa")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()

        # CSV with UTF-8 BOM, unicode minus, inline ug/L unit, <LOD, true zero, near-duplicate key, and corrupt cell
        raw_csv = (
            "\ufeffsample_id,sample_date,conc\n"
            "S-01,2026/1/5,2000 ug/L\n"
            "S-02,2026-01-06,0\n"
            "s 02,2026-01-06,0\n"
            "S-03,2026-01-07,\u2212999\n"
            "S-04,2026-01-08,<LOD\n"
            "S-05,2026-01-09,bad_text\n"
        )
        (in_dir / "raw_table.csv").write_bytes(raw_csv.encode("utf-8"))

        case_payload = {
            "case_id": "SYN-CLN-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "cleaning_workorder": {"primary_key": ["sample_id"]},
            "data_dictionary": {
                "sample_id": {"type": "string"},
                "sample_date": {"type": "date"},
                "conc": {"type": "numeric", "source_unit": "mg/L", "target_unit": "mg/L", "min": 0.0, "max": 100.0},
            },
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Clean raw_table.csv per data dictionary without imputation.", encoding="utf-8")

        audit_path = work_dir / "cleaning_audit.json"
        p = run_py(CLEANER, ["--input-dir", str(in_dir), "--work-dir", str(work_dir), "--out-dir", str(out_dir), "--out", str(audit_path)])
        assert p.returncode == 0, p.stderr
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        t0 = audit["tables"][0]
        assert t0["raw_snapshot"]["had_bom"] is True
        assert t0["row_conservation"] == {"raw_rows": 6, "duplicates_removed": 1, "excluded_invalid_rows": 0, "cleaned_rows": 5}
        fp = t0["field_profiles"]["conc"]
        assert fp["missing_count"] == 1
        assert fp["below_lod_count"] == 1
        assert fp["invalid_fault_count"] == 1
        assert fp["true_zero_count"] == 1
        assert fp["unit_converted_count"] == 1

        with (out_dir / "cleaned_raw_table.csv").open("r", encoding="utf-8") as f:
            crows = list(csv.DictReader(f))
        assert len(crows) == 5
        assert crows[0]["conc"] == "2.0" and crows[0]["sample_date"] == "2026-01-05"
        assert crows[1]["conc"] == "0.0"
        assert crows[2]["conc"] == ""  # -999 cleared, not imputed
        assert crows[3]["conc"] == "<LOD"
        assert crows[4]["conc"] == ""  # bad_text cleared, not imputed

        valid_result = {
            "case_id": "SYN-CLN-UNIT",
            "status": "success",
            "status_reason": "Cleaned raw_table.csv per workorder with 0 unauthorized imputations and 100% reconciled counts.",
            "result": {
                "raw_snapshot_manifest": [t0["raw_snapshot"]],
                "cleaning_rules_applied": {"imputation_performed": False, "primary_key": ["sample_id"]},
                "unit_conversion_map": t0["unit_conversion_map"],
                "data_quality_report": {
                    **t0["row_conservation"],
                    "field_profiles": t0["field_profiles"],
                },
                "cleaned_artifacts": [{"path": "cleaned_raw_table.csv", "format": "csv"}],
                "reproducibility": {"script": "profile_and_clean.py", "imputation_performed": False},
            },
            "evidence": [
                {"element_id": "EV1", "source_document_id": "raw_table.csv", "locator": "row 1", "verbatim_excerpt": "S-01"}
            ],
            "uncertainties": [
                {"issue_type": "invalid_cell_cleared", "description": "S-05 conc='bad_text' cleared without imputation."}
            ],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "done"))
        expect_fail("N3_row_conservation_broken", lambda d: d["result"]["data_quality_report"].__setitem__("cleaned_rows", 99))
        expect_fail("N4_field_reconciliation_mismatch", lambda d: d["result"]["data_quality_report"]["field_profiles"]["conc"].__setitem__("missing_count", 0))
        expect_fail("N5_unauthorized_imputation", lambda d: d["result"]["cleaning_rules_applied"].__setitem__("imputation_performed", True))
        expect_fail("N6_missing_unit_conversion_map", lambda d: d["result"].__setitem__("unit_conversion_map", []))
        expect_fail("N7_missing_cleaned_artifact", lambda d: d["result"]["cleaned_artifacts"].__setitem__(0, {"path": "missing.csv", "format": "csv"}))
        expect_fail("N8_fabricated_quality_gold_ref", lambda d: d.__setitem__("status_reason", "Matched against quality-gold.md"))
        expect_fail("N9_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Nonexistent cell value xyz"))
        expect_fail("N10_placeholder_text", lambda d: d.__setitem__("status_reason", "TODO verify deduplication"))

        print("ALL challenge-a0e888fa TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
