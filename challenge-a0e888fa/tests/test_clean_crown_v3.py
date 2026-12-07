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


def test_case4_european_decimals_ambiguous_dates_and_units(tmp_path: Path) -> None:
    """Case 4: European decimals, C->K, %->fraction, micro sign, and ambiguous date/molar escalation."""
    inp, out = tmp_path / "in4", tmp_path / "out4"
    inp.mkdir(); out.mkdir()
    raw = (
        "sample_id;sample_date;conc;temp;recovery\n"
        "E\u200b-01;14/05/2026;12,5;25 °C;12.5%\n"
        "e_01;14/05/2026;12,5;25 °C;12.5%\n"
        "E-02;03/04/2026;1.250,50;20 C;85,5%\n"
        "E-03;2026年05月15日;2500 \u00b5g/L;298.15 K;50%\n"
    )
    (inp / "eu.csv").write_bytes(raw.encode("gb18030"))
    (inp / "case.json").write_text(json.dumps({
        "case_id": "clean_c4",
        "cleaning_workorder": {"primary_key": ["sample_id"]},
        "data_dictionary": {
            "sample_date": {"type": "date"},
            "conc": {"type": "numeric", "source_unit": "mg/L", "target_unit": "mg/L"},
            "temp": {"type": "numeric", "source_unit": "C", "target_unit": "K"},
            "recovery": {"type": "numeric", "source_unit": "%", "target_unit": "fraction"},
        },
    }), encoding="utf-8")
    audit_p = tmp_path / "audit4.json"
    subprocess.run([
        sys.executable, "-B", str(SCRIPTS / "profile_and_clean.py"),
        "--input-dir", str(inp), "--out-dir", str(out), "--out", str(audit_p),
    ], check=True)
    audit = json.loads(audit_p.read_text(encoding="utf-8"))
    assert audit["status"] == "success"
    with (out / "cleaned_eu.csv").open("r", encoding="utf-8") as f:
        crows = list(csv.DictReader(f))
    assert len(crows) == 3
    assert crows[0]["conc"] == "12.5" and crows[0]["temp"] == "298.15" and crows[0]["recovery"] == "0.125"
    assert crows[1]["conc"] == "1250.5" and crows[1]["sample_date"] == "2026-04-03" and crows[1]["recovery"] == "0.855"
    assert crows[2]["conc"] == "2.5" and crows[2]["sample_date"] == "2026-05-15"


def test_case5_comment_headers_sci_eu_and_missing_mw_escalation(tmp_path: Path) -> None:
    """Case 5: Leading # metadata comments, European sci notation, and missing molecular_weight escalation."""
    inp, out = tmp_path / "in5", tmp_path / "out5"
    inp.mkdir(); out.mkdir()
    (inp / "inst.csv").write_text(
        "# Instrument: ICP-MS\n# Operator: Lab\nsample_id,visit_date,glucose\nS1,03/04/2026,1,25e2\n",
        encoding="utf-8",
    )
    # Use semicolon so 1,25e2 doesn't split on comma!
    (inp / "inst.csv").write_text(
        "# Instrument: ICP-MS\n# Operator: Lab\nsample_id;visit_date;glucose\nS1;03/04/2026;1,25e2\n",
        encoding="utf-8",
    )
    (inp / "case.json").write_text(json.dumps({
        "case_id": "clean_c5",
        "cleaning_workorder": {"primary_key": ["sample_id"]},
        "data_dictionary": {
            "visit_date": {"type": "date"},
            "glucose": {"type": "numeric", "source_unit": "mg/dL", "target_unit": "mmol/L"},
        },
    }), encoding="utf-8")
    audit_p = tmp_path / "audit5.json"
    subprocess.run([
        sys.executable, "-B", str(SCRIPTS / "profile_and_clean.py"),
        "--input-dir", str(inp), "--out-dir", str(out), "--out", str(audit_p),
    ], check=True)
    audit = json.loads(audit_p.read_text(encoding="utf-8"))
    assert audit["status"] == "partial"
    itypes = {u["issue_type"] for u in audit["uncertainties"]}
    assert "ambiguous_date_format" in itypes and "ambiguous_unit_conversion" in itypes
    with (out / "cleaned_inst.csv").open("r", encoding="utf-8") as f:
        crows = list(csv.DictReader(f))
    assert crows[0]["glucose"] == "125.0" and crows[0]["visit_date"] == "03/04/2026"


def test_case6_no_false_partial_on_resolved_corrupt_or_equiv_dup(tmp_path: Path) -> None:
    """Case 6: Resolved invalid_or_corrupt clearing & equivalent-format PK dups stay status='success'."""
    inp, out = tmp_path / "in6", tmp_path / "out6"
    inp.mkdir(); out.mkdir()
    (inp / "clean_ok.csv").write_text(
        "sample_id,sample_date,conc\n"
        "A-01,2026-01-10,5000 ug/L\n"
        "a_01,2026/01/10,5 mg/L\n"
        "A-02,2026-02-30,ERR#CORRUPT\n",
        encoding="utf-8",
    )
    (inp / "case.json").write_text(json.dumps({
        "case_id": "clean_c6",
        "cleaning_workorder": {"primary_key": ["sample_id"], "allow_imputation": False},
        "data_dictionary": {
            "sample_date": {"type": "date"},
            "conc": {"type": "numeric", "source_unit": "mg/L", "target_unit": "mg/L"},
        },
        "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
    }), encoding="utf-8")
    audit_p = tmp_path / "audit6.json"
    subprocess.run([
        sys.executable, "-B", str(SCRIPTS / "profile_and_clean.py"),
        "--input-dir", str(inp), "--out-dir", str(out), "--out", str(audit_p),
    ], check=True)
    audit = json.loads(audit_p.read_text(encoding="utf-8"))
    assert audit["status"] == "success", audit
    assert audit["uncertainties"] == [], audit["uncertainties"]
    t0 = audit["tables"][0]
    assert t0["deduplication_log"][0]["conflicting_fields"] == []
    assert t0["field_profiles"]["sample_date"]["invalid_fault_count"] == 1
    assert t0["field_profiles"]["conc"]["invalid_fault_count"] == 1
    with (out / "cleaned_clean_ok.csv").open("r", encoding="utf-8") as f:
        crows = list(csv.DictReader(f))
    assert crows[1]["sample_date"] == "" and crows[1]["conc"] == ""

