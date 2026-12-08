#!/usr/bin/env python3
"""
Unit, bibliographic multi-format, >=12 negative integrity, and Harbor compliance
tests for challenge-f4bca185.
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
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts]
    assert 1 <= len(files) <= 50
    total = 0
    for f in files:
        assert not f.is_symlink()
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert not rel.endswith((".pyc", ".log", ".pdf", ".docx"))
        sz = f.stat().st_size
        assert sz <= 500 * 1024
        total += sz
        f.read_text(encoding="utf-8")
    assert total <= 2 * 1024 * 1024

    sm_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    n_lines = len(sm_text.splitlines())
    n_bytes = len(sm_text.encode("utf-8"))
    assert 65 <= n_lines <= 72, f"SKILL.md lines={n_lines} outside [65, 72]"
    assert n_bytes <= 5400, f"SKILL.md bytes={n_bytes} > 5400"
    assert "--input-dir /input" not in sm_text
    assert "--case-json /input/case.json" not in sm_text

    fm = re.match(r"^---\n(.*?)\n---", sm_text, re.DOTALL)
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
            w.writerow(["R2", "P1", "2", "MOF-Syn1", "uptake", "0.25", "g/g", "298 K", "Table 1"])
            w.writerow(["R3", "P1", "2", "MOF-Syn1", "uptake", "0.25", "g/g", "323 K", "Table 1"])
            w.writerow(["R4", "P2", "4", "MOF-Syn1", "uptake", "110.0", "mg/g", "298 K", "Table 2"])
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
        out_res = out_dir / "result.json"
        p = run_py(CLEANER, ["--input-dir", str(in_dir), "--out-json", str(bundle_path), "--out-csv", str(out_csv), "--out-result", str(out_res)])
        assert p.returncode == 0, p.stderr
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))

        assert bundle["summary_stats"]["input_row_count"] == 6
        assert bundle["summary_stats"]["merged_duplicate_count"] == 1
        assert bundle["summary_stats"]["output_row_count"] == 5
        assert bundle["summary_stats"]["unknown_unit_count"] == 1
        assert bundle["summary_stats"]["missing_value_count"] == 1
        assert bundle["summary_stats"]["scientific_conflict_count"] == 1
        assert bundle["count_reconciliation"]["reconciled"] is True
        kept_ids = {r["source_row_id"] for r in bundle["cleaned_records"]}
        assert {"R1", "R3", "R4", "R5", "R6"} == kept_ids

        valid_res = json.loads(out_res.read_text(encoding="utf-8"))

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--cleaned-bundle", str(bundle_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--cleaned-bundle", str(bundle_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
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


def test_bibliographic_multiformat_cleaning_and_reconciliation() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        (in_dir / "case.json").write_text(
            json.dumps({
                "case_id": "SYN-BIB-CLEAN",
                "output_contract": {
                    "result_json": {"type": "path", "required": True, "value": "result.json"},
                    "cleaned_csv": {"type": "path", "required": True, "value": "cleaned_data.csv"},
                },
            }),
            encoding="utf-8",
        )
        # BibTeX with BOM, LaTeX diacritics, HTML entities, DOI URL prefix
        bib_content = (
            '\ufeff@article{muller2023,\n'
            '  title = {{M\\"uller} Catalysts &amp; Photodegradation   Studies,},\n'
            '  author = {Hans M\\"uller and Marie Curie},\n'
            '  journal = {Journal of   Catalysis &amp; Energy},\n'
            '  year = {2023},\n'
            '  doi = {https://doi.org/10.1016/J.JCAT.2023.1001}\n'
            '}\n'
            '@article{chen2024,\n'
            '  title = {Graph Pretraining for \\\'Evaluation},\n'
            '  author = {Wei Chen and Alice Doe},\n'
            '  journal = {Nature Machine Intelligence},\n'
            '  year = {2024},\n'
            '  eprint = {arXiv:2401.09876v2},\n'
            '  pmid = {PMID: 38123456}\n'
            '}\n'
        )
        (in_dir / "refs.bib").write_bytes(bib_content.encode("utf-8"))

        # RIS duplicate of muller2023 via DOI (adds abstract/volume/pages!) + new record
        ris_content = (
            "TY  - JOUR\n"
            "ID  - RIS-01\n"
            "TI  - Müller Catalysts & Photodegradation Studies\n"
            "AU  - Müller, Hans\n"
            "AU  - Curie, Marie\n"
            "JO  - Journal of Catalysis & Energy\n"
            "PY  - 2023\n"
            "DO  - 10.1016/j.jcat.2023.1001\n"
            "VL  - 42\n"
            "SP  - 101\n"
            "EP  - 115\n"
            "AB  - Full abstract supplied only in RIS export.\n"
            "ER  -\n"
        )
        (in_dir / "refs.ris").write_text(ris_content, encoding="utf-8")

        # CSV with mojibake duplicate of chen2024 matched via normalized title+author+year (fills DOI!) + unique record
        csv_content = (
            "\ufeffrecord_id,title,authors,journal,year,doi\n"
            'CSV-01,Graph Pretraining for Ã‰valuation,"Chen, Wei; Doe, Alice",Nature Machine Intelligence,2024,10.1038/nmi.2024.55\n'
            "CSV-02,Clean   Benchmarking of Solar Fuels,,Applied Energy,2022,http://dx.doi.org/10.1016/J.APEN.2022.999\n"
        )
        (in_dir / "extra.csv").write_bytes(csv_content.encode("utf-8"))

        bundle_path = tmp / "cleaned_bundle.json"
        out_csv = out_dir / "cleaned_data.csv"
        out_res = out_dir / "result.json"
        p = run_py(CLEANER, ["--input-dir", str(in_dir), "--out-json", str(bundle_path), "--out-csv", str(out_csv), "--out-result", str(out_res)])
        assert p.returncode == 0, p.stderr
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))

        # Clean solvable messy bibliography MUST produce status="success"
        assert bundle["status"] == "success", bundle
        rc = bundle["count_reconciliation"]
        assert rc["raw_records"] == 5
        assert rc["exact_duplicates_removed"] == 1  # RIS-01 matched exact_doi
        assert rc["normalized_duplicates_removed"] == 1  # CSV-01 matched normalized_title+first_author+year
        assert rc["unique_records"] == 3
        assert rc["reconciled"] is True

        by_doi = {r.get("doi_canonical"): r for r in bundle["cleaned_records"] if r.get("doi_canonical")}
        muller_rec = by_doi["10.1016/j.jcat.2023.1001"]
        assert muller_rec["title_clean"] == "Müller Catalysts & Photodegradation Studies"
        assert muller_rec["abstract"] == "Full abstract supplied only in RIS export."
        chen_rec = by_doi["10.1038/nmi.2024.55"]
        assert chen_rec["title_clean"] == "Graph Pretraining for Évaluation"
        assert chen_rec["pmid_canonical"] == "38123456"
        assert chen_rec["arxiv_canonical"] == "2401.09876"
        assert "10.1016/j.apen.2022.999" in by_doi

        vp = run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--cleaned-bundle", str(bundle_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr


def test_w6_regression_rich_abstract_ris_ids_hybrid_and_validator_guards() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        (in_dir / "case.json").write_text(json.dumps({"case_id": "REG-W6-F4BC"}), encoding="utf-8")
        (in_dir / "01_stub.csv").write_text(
            'record_id,title,authors,journal,year,abstract\n'
            'CSV-1,Solar Fuel Benchmarking Across Oxide Photoanodes,"Lin, Mei",Applied Energy,2021,Short stub.\n'
            'CSV-BAD,Forthcoming Study,"Patel, Raj",Fuel,forthcoming,\n',
            encoding="utf-8",
        )
        (in_dir / "02_rich.ris").write_text(
            "TY  - JOUR\nTI  - Solar Fuel Benchmarking Across Oxide Photoanodes\nAU  - Lin, Mei\nJO  - Applied Energy\nPY  - 2021\nAB  - Comprehensive mechanistic abstract from RIS exceeding stub length.\nER  -\n",
            encoding="utf-8",
        )
        (in_dir / "a.ris").write_text("TY  - JOUR\nTI  - Paper Alpha\nAU  - Kim, A\nPY  - 2020\nER  -\n", encoding="utf-8")
        (in_dir / "b.ris").write_text("TY  - JOUR\nTI  - Paper Beta\nAU  - Lee, B\nPY  - 2021\nER  -\n", encoding="utf-8")
        (in_dir / "hybrid.csv").write_text(
            'source_row_id,title,authors,year,doi,entity,metric,value,unit\n'
            'H1,Paper One,"Doe, John",2023,10.1000/HYB,Cat-1,yield,80,%\n'
            'H2,Paper One,"Doe, John",2023,https://doi.org/10.1000/hyb,Cat-2,yield,85,%\n',
            encoding="utf-8",
        )

        bundle_path = tmp / "cleaned_bundle.json"
        out_csv = out_dir / "cleaned_data.csv"
        out_res = out_dir / "result.json"
        p = run_py(CLEANER, ["--input-dir", str(in_dir), "--out-json", str(bundle_path), "--out-csv", str(out_csv), "--out-result", str(out_res)])
        assert p.returncode == 0, p.stderr
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        assert bundle["status"] == "partial"  # CSV-BAD has invalid_year='forthcoming'
        by_id = {r["source_row_id"]: r for r in bundle["cleaned_records"]}
        assert by_id["CSV-1"]["abstract"] == "Comprehensive mechanistic abstract from RIS exceeding stub length."
        assert any("abstract" in m.get("merged_fields_filled", []) for m in bundle["merged_duplicates"])
        assert "a-RIS-0001" in by_id and "b-RIS-0001" in by_id
        assert by_id["H1"]["doi_canonical"] == "10.1000/hyb" and by_id["H2"]["doi_canonical"] == "10.1000/hyb"
        csv_header = out_csv.read_text(encoding="utf-8").splitlines()[0]
        assert "doi_canonical" in csv_header and "title_clean" in csv_header

        orig = out_res.read_text(encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--cleaned-bundle", str(bundle_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)]).returncode == 0

        # Guard 1: fabricated year on 'forthcoming'
        bad1 = json.loads(orig)
        next(r for r in bad1["result"]["cleaned_records"] if r["source_row_id"] == "CSV-BAD")["year_clean"] = 2025
        out_res.write_text(json.dumps(bad1), encoding="utf-8")
        v1 = run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--cleaned-bundle", str(bundle_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert v1.returncode == 1, v1.stdout

        # Guard 2: forced status='success' while invalid_year remains
        bad2 = json.loads(orig)
        bad2["status"] = "success"
        out_res.write_text(json.dumps(bad2), encoding="utf-8")
        v2 = run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--cleaned-bundle", str(bundle_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert v2.returncode == 1, v2.stdout


def test_clean_missing_values_do_not_force_partial(tmp_path: Path) -> None:
    in_dir, out_dir = tmp_path / "in", tmp_path / "out"
    in_dir.mkdir()
    out_dir.mkdir()
    (in_dir / "case.json").write_text(json.dumps({"case_id": "CLN-MISSING-OK"}), encoding="utf-8")
    (in_dir / "meas.csv").write_text(
        "source_row_id,source_doc,entity,metric,temperature,value,unit\n"
        "M1,meas.csv,Cat-A,temp,25 C,25,°C\n"
        "M2,meas.csv,Cat-A,uptake,298 K,NA,mg/g\n"
        "M3,meas.csv,Cat-B,uptake,298 K,—,mg/g\n",
        encoding="utf-8",
    )
    bundle_p = tmp_path / "bundle.json"
    res_p = out_dir / "result.json"
    p = run_py(CLEANER, ["--input-dir", str(in_dir), "--out-json", str(bundle_p), "--out-csv", str(out_dir / "cleaned_data.csv"), "--out-result", str(res_p)])
    assert p.returncode == 0, p.stderr
    b = json.loads(bundle_p.read_text(encoding="utf-8"))
    assert b["summary_stats"]["missing_value_count"] == 2
    assert b["status"] == "success"
    assert b["uncertainties"] == []
    assert run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--cleaned-bundle", str(bundle_p), "--out-dir", str(out_dir), "--input-dir", str(in_dir)]).returncode == 0


def test_empty_input_materials_fallback_and_locale_and_contract_purity(tmp_path: Path) -> None:
    empty_in = tmp_path / "input"
    empty_in.mkdir()
    (empty_in / ".gitkeep").write_text("", encoding="utf-8")
    mats = tmp_path / "materials"
    mats.mkdir()
    out_dir = tmp_path / "output"
    out_dir.mkdir()

    (mats / "case.json").write_text(
        json.dumps({
            "case_id": "MAT-FALLBACK-01",
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "cleaned_csv": {"type": "path", "required": True, "value": "cleaned_data.csv"},
            },
        }),
        encoding="utf-8",
    )
    (mats / "locale_meas.csv").write_text(
        "source_row_id,source_doc,entity,metric,temperature,value,unit\n"
        'L1,PaperA,Cat-X,uptake,298 K,"0,25",g/g\n'
        'L2,PaperB,Cat-X,uptake,298 K,"1,250.0",mg/g\n',
        encoding="utf-8",
    )

    bundle_p = tmp_path / "bundle.json"
    res_p = out_dir / "result.json"
    # Run from tmp_path WITHOUT --input-dir or --case-json -> empty ./input falls back to ./materials
    p = subprocess.run(
        [sys.executable, "-B", str(CLEANER), "--out-json", str(bundle_p), "--out-csv", str(out_dir / "cleaned_data.csv"), "--out-result", str(res_p)],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p.returncode == 0, p.stderr
    res = json.loads(res_p.read_text(encoding="utf-8"))
    assert res["case_id"] == "MAT-FALLBACK-01"
    assert set(res.keys()) == {"case_id", "status", "status_reason", "result", "evidence", "uncertainties"}
    assert "result_json" not in res and "cleaned_csv" not in res
    by_id = {r["source_row_id"]: r for r in res["result"]["cleaned_records"]}
    assert by_id["L1"]["raw_value"] == "0,25" and by_id["L1"]["normalized_value"] == 250.0
    assert by_id["L2"]["raw_value"] == "1,250.0" and by_id["L2"]["normalized_value"] == 1250.0
    assert res["status"] == "partial"
    assert any(p_item.get("issue_type") == "scientific_conflict" and "distinction" in p_item for p_item in res["result"]["pending_review"])

    # Validator also auto-discovers ./materials when --case-json and --input-dir are omitted
    vp = subprocess.run(
        [sys.executable, "-B", str(VALIDATOR), "--cleaned-bundle", str(bundle_p), "--out-dir", str(out_dir)],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )
    assert vp.returncode == 0, vp.stdout + vp.stderr

    # Copying output_contract path spec as top-level key must be rejected by validator
    bad = json.loads(res_p.read_text(encoding="utf-8"))
    bad["result_json"] = "result.json"
    res_p.write_text(json.dumps(bad), encoding="utf-8")
    vp_bad = subprocess.run(
        [sys.executable, "-B", str(VALIDATOR), "--cleaned-bundle", str(bundle_p), "--out-dir", str(out_dir)],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )
    assert vp_bad.returncode == 1
