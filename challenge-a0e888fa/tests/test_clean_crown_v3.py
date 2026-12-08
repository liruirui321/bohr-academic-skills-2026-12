import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from validate_cleaning_output import validate  # noqa: E402


def test_case1_per_field_sentinel_rules_and_reversible_applied_rules(tmp_path: Path) -> None:
    """Case 1: Per-field sentinel rules preserve negative sentinels on code cols while clearing NA & logging reversible factors."""
    inp, out = tmp_path / "in1", tmp_path / "out1"
    inp.mkdir(); out.mkdir()

    (inp / "sentinel-and-unit-rules.json").write_text(json.dumps({
        "fields": {
            "sensor_offset": {"preserve_negative_sentinels": True},
            "conc": {"missing_tokens": ["NA", "-999"], "target_unit": "mg/L"},
        }
    }), encoding="utf-8")

    with (inp / "samples.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sample_id", "sensor_offset", "conc"])
        w.writerow(["S-01", "-999", "5000 ug/L"])
        w.writerow(["s_01", "-999", "5000 ug/L"])  # normalized PK dup!
        w.writerow(["S-02", "0", "<LOD"])
        w.writerow(["S-03", "12.5", "-999"])

    (inp / "case.json").write_text(json.dumps({
        "case_id": "clean_c1",
        "cleaning_workorder": {"primary_key": ["sample_id"]},
        "data_dictionary": {"conc": {"type": "numeric", "target_unit": "mg/L"}},
        "output_contract": {"result_json": {"required": True, "type": "path", "value": "result.json"}},
    }), encoding="utf-8")

    audit_p = tmp_path / "cleaning_audit.json"
    subprocess.run([
        sys.executable, str(SCRIPTS / "profile_and_clean.py"),
        "--input-dir", str(inp),
        "--out-dir", str(out),
        "--out", str(audit_p),
    ], check=True)

    audit = json.loads(audit_p.read_text(encoding="utf-8"))
    tbl = audit["tables"][0]
    assert tbl["row_conservation"]["duplicates_removed"] == 1
    assert tbl["row_conservation"]["cleaned_rows"] == 3
    # sensor_offset preserved -999 and true zero 0!
    assert tbl["field_profiles"]["sensor_offset"]["missing_count"] == 0
    assert tbl["field_profiles"]["sensor_offset"]["true_zero_count"] == 1
    # conc cleared -999, flagged <LOD separately, and converted 5000 ug/L -> 5.0 mg/L
    assert tbl["field_profiles"]["conc"]["missing_count"] == 1
    assert tbl["field_profiles"]["conc"]["below_lod_count"] == 1
    assert tbl["field_profiles"]["conc"]["unit_converted_count"] == 1

    rules_j = json.loads((out / "applied_rules.json").read_text(encoding="utf-8"))
    assert rules_j["unit_conversions"][0]["inverse_factor"] == 1000.0

    (out / "result.json").write_text(json.dumps({
        "case_id": "clean_c1",
        "status": "success",
        "status_reason": "Cleaned with per-field sentinel rules and zero imputation.",
        "result": {
            "raw_snapshot_manifest": [tbl["raw_snapshot"]],
            "cleaning_rules_applied": {"imputation_performed": False, "applied_rules_path": "applied_rules.json"},
            "data_quality_report": {
                **tbl["row_conservation"],
                "field_profiles": tbl["field_profiles"],
            },
            "unit_conversion_map": tbl["unit_conversion_map"],
            "cleaned_artifacts": [{"path": tbl["cleaned_csv"]}],
        },
        "evidence": [{"source_document_id": "samples.csv", "locator": "row 2", "verbatim_excerpt": "S-01"}],
        "uncertainties": [],
    }), encoding="utf-8")

    rep = validate(inp / "case.json", audit_p, out, inp)
    assert rep["valid"], rep


def test_case2_unreported_subdir_csv_reconciliation_catches_tamper(tmp_path: Path) -> None:
    """Case 2: Validator scans every CSV in out_dir/cleaned/ and catches row mismatch."""
    inp, out = tmp_path / "in2", tmp_path / "out2"
    inp.mkdir(); (out / "cleaned").mkdir(parents=True)
    (inp / "raw.csv").write_text("id,val\n1,10\n2,20\n", encoding="utf-8")
    (inp / "case.json").write_text(json.dumps({"case_id": "clean_c2"}), encoding="utf-8")
    (out / "cleaned_raw.csv").write_text("id,val\n1,10\n2,20\n", encoding="utf-8")
    (out / "cleaned" / "rogue.csv").write_text("id,val\n1,10\n", encoding="utf-8")  # 1 row != 2 cleaned_rows!
    (out / "result.json").write_text(json.dumps({
        "case_id": "clean_c2",
        "status": "success",
        "status_reason": "done",
        "result": {
            "raw_snapshot_manifest": [{"sha256": "0" * 64}],
            "cleaning_rules_applied": {"imputation_performed": False},
            "data_quality_report": {
                "raw_rows": 2, "duplicates_removed": 0, "excluded_invalid_rows": 0, "cleaned_rows": 2,
                "field_profiles": {"val": {"missing_count": 0, "invalid_fault_count": 0}},
            },
            "unit_conversion_map": [],
            "cleaned_artifacts": [{"path": "cleaned_raw.csv"}],
        },
        "evidence": [{"source_document_id": "raw.csv", "locator": "row 1", "verbatim_excerpt": "1,10"}],
        "uncertainties": [],
    }), encoding="utf-8")
    rep = validate(inp / "case.json", None, out, inp)
    assert not rep["valid"] and any("rogue.csv" in e for e in rep["errors"])


def test_case3_imputation_or_bad_inverse_factor_rejected(tmp_path: Path) -> None:
    """Case 3: Validator rejects imputation_performed=true and broken applied_rules inverse_factor."""
    inp, out = tmp_path / "in3", tmp_path / "out3"
    inp.mkdir(); out.mkdir()
    (inp / "raw.csv").write_text("id,val\n1,10\n", encoding="utf-8")
    (inp / "case.json").write_text(json.dumps({"case_id": "clean_c3"}), encoding="utf-8")
    (out / "cleaned_raw.csv").write_text("id,val\n1,10\n", encoding="utf-8")
    (out / "applied_rules.json").write_text(json.dumps({
        "unit_conversions": [{"column": "val", "factor": 0.001, "inverse_factor": 10.0}],
    }), encoding="utf-8")
    (out / "result.json").write_text(json.dumps({
        "case_id": "clean_c3",
        "status": "success",
        "status_reason": "imputed",
        "result": {
            "raw_snapshot_manifest": [{"sha256": "0" * 64}],
            "cleaning_rules_applied": {"imputation_performed": True},
            "data_quality_report": {
                "raw_rows": 1, "duplicates_removed": 0, "excluded_invalid_rows": 0, "cleaned_rows": 1,
                "field_profiles": {},
            },
            "cleaned_artifacts": [{"path": "cleaned_raw.csv"}],
        },
        "evidence": [{"source_document_id": "raw.csv", "locator": "row 1", "verbatim_excerpt": "1,10"}],
        "uncertainties": [],
    }), encoding="utf-8")
    rep = validate(inp / "case.json", None, out, inp)
    assert not rep["valid"]
    assert any("imputation_performed" in e for e in rep["errors"])
    assert any("non-reversible" in e for e in rep["errors"])


def test_case4_eu_decimal_temp_kelvin_and_conflicting_pk(tmp_path: Path) -> None:
    """Case 4: EU decimals, C->K conversion, and conflicting duplicate PK flagged without false success."""
    inp, out = tmp_path / "in4", tmp_path / "out4"
    inp.mkdir(); out.mkdir()
    (inp / "eu.csv").write_text(
        "sample_id;sample_date;conc;temp\n"
        "E-01;14/05/2026;1.250,50;25 °C\n"
        "e_01;14/05/2026;999,0;25 °C\n"
        "E-02;03/04/2026;0,025;20 C\n",
        encoding="utf-8",
    )
    (inp / "case.json").write_text(json.dumps({
        "case_id": "clean_c4",
        "cleaning_workorder": {"primary_key": ["sample_id"]},
        "data_dictionary": {
            "sample_date": {"type": "date"},
            "conc": {"type": "numeric", "target_unit": "mg/L"},
            "temp": {"type": "numeric", "source_unit": "C", "target_unit": "K"},
        },
    }), encoding="utf-8")
    audit_p = tmp_path / "audit4.json"
    subprocess.run([sys.executable, "-B", str(SCRIPTS / "profile_and_clean.py"), "--input-dir", str(inp), "--out-dir", str(out), "--out", str(audit_p)], check=True)
    audit = json.loads(audit_p.read_text(encoding="utf-8"))
    assert audit["status"] == "partial"
    assert any(u["issue_type"] == "conflicting_duplicate_primary_key" for u in audit["uncertainties"])
    with (out / "cleaned_eu.csv").open("r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2
    assert rows[0]["conc"] == "1250.5" and rows[0]["temp"] == "298.15"
    assert rows[1]["sample_date"] == "2026-04-03" and rows[1]["conc"] == "0.025" and rows[1]["temp"] == "293.15"


def test_case5_equiv_dmy_sentinel_unit_and_cross_table_canonical_pk(tmp_path: Path) -> None:
    """Case 5: Equivalent DMY/ISO dates + sentinel_rules target_unit + string preserve_negative_sentinels + canonical cross-table PK."""
    inp, out = tmp_path / "in5", tmp_path / "out5"
    inp.mkdir(); out.mkdir()
    (inp / "sentinel-and-unit-rules.json").write_text(json.dumps({
        "fields": {
            "sensor_code": {"preserve_negative_sentinels": True, "missing_tokens": []},
            "conc": {"target_unit": "mg/L"},
        }
    }), encoding="utf-8")
    (inp / "a.csv").write_text(
        "\ufeffsample_id;obs_date;conc;sensor_code\n"
        "S\u200b-01;14/05/2024;1000 mg/L;-999\n"
        "s_01;2024-05-14;100 mg/dL;-999\n"
        "S-02;03/04/2024;1.250,50 mg/L;NA\n"
        "s-02;2024-04-03;1,250.5 mg/L;NA\n",
        encoding="utf-8",
    )
    (inp / "b.csv").write_text("sample_id,assay_val\ns_01,42.5\n", encoding="utf-8")
    (inp / "case.json").write_text(json.dumps({
        "case_id": "clean_c5",
        "cleaning_workorder": {"primary_key": ["sample_id"]},
        "data_dictionary": {"obs_date": {"type": "date"}, "sensor_code": {"type": "string"}},
    }), encoding="utf-8")
    audit_p = tmp_path / "audit5.json"
    subprocess.run([sys.executable, "-B", str(SCRIPTS / "profile_and_clean.py"), "--input-dir", str(inp), "--out-dir", str(out), "--out", str(audit_p)], check=True)
    audit = json.loads(audit_p.read_text(encoding="utf-8"))
    assert audit["status"] == "success", audit["uncertainties"]
    assert audit["uncertainties"] == []
    assert audit["cross_table_consistency"]["shared_primary_keys"] == ["s01"]
    with (out / "cleaned_a.csv").open("r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2
    assert rows[0]["sensor_code"] == "-999" and rows[1]["sensor_code"] == "" and rows[1]["obs_date"] == "2024-04-03"
