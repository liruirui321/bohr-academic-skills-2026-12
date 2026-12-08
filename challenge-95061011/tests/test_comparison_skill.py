#!/usr/bin/env python3
"""
Pytest suite for challenge-95061011 (Multi-Document Comparison & Synthesis):
Harbor compliance, positive end-to-end synthesis (all 4 relation types +
minority preservation + scanned PDF detection), and >= 8 negative validator traps.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
INDEXER = SKILL_DIR / "scripts" / "inspect_corpus_workorder.py"
SYNTH = SKILL_DIR / "scripts" / "synthesize_comparison.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_comparison_output.py"


def _run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, check=False)


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts]
    assert 1 <= len(files) <= 50
    total = 0
    for f in files:
        assert not f.is_symlink()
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


def test_synthesis_relations_and_negative_traps() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        (in_dir / "case.json").write_text(
            json.dumps({
                "case_id": "SYN-9506-TEST",
                "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            }),
            encoding="utf-8",
        )
        (in_dir / "comparison-workorder.json").write_text(
            json.dumps({"case_id": "SYN-9506-TEST", "common_fields": ["method", "dataset_or_population", "sample_size", "primary_metric", "key_finding", "assumptions_or_limitations"]}),
            encoding="utf-8",
        )
        (in_dir / "task.md").write_text("Compare synthetic catalyst studies cleanly.", encoding="utf-8")

        (in_dir / "doc_A.txt").write_text(
            "[P001] Task: photocatalytic degradation; Material: TiO2-Syn; Pollutant: Rhodamine B; Method: Sol-gel TiO2-Syn catalyst; Dataset: RhB aqueous batch; Sample size: n = 30.\n\n"
            "[P002] Metric: removal efficiency; Units: %; Budget: 60 min, 0.5 g/L; Performance_value: 88.0%; Key_finding: TiO2-Syn improved removal efficiency to 88.0%; Limitations: Tested only under UV light.\n",
            encoding="utf-8",
        )
        (in_dir / "doc_B.txt").write_text(
            "[P001] Task: photocatalytic degradation; Material: TiO2-Syn; Pollutant: Rhodamine B; Method: Sol-gel TiO2-Syn catalyst; Dataset: RhB aqueous batch; Sample size: n = 32.\n\n"
            "[P002] Metric: removal efficiency; Units: %; Budget: 60 min, 0.5 g/L; Performance_value: 92.0%; Key_finding: TiO2-Syn enhanced removal efficiency reaching 92.0%; Limitations: Single dye batch evaluated.\n",
            encoding="utf-8",
        )
        (in_dir / "doc_C.txt").write_text(
            "[P001] Task: photocatalytic degradation; Material: TiO2-Syn; Pollutant: Rhodamine B; Method: Sol-gel TiO2-Syn catalyst; Dataset: RhB high-salinity; Sample size: n = 18.\n\n"
            "[P002] Metric: removal efficiency; Units: %; Budget: 60 min, 0.5 g/L; Performance_value: 21.0%; Key_finding: No significant improvement; efficiency dropped to 21.0% due to chloride inhibition; Limitations: High chloride concentration.\n",
            encoding="utf-8",
        )
        (in_dir / "doc_D.txt").write_text(
            "[P001] Task: adsorption; Material: Biochar-X; Pollutant: Methylene Blue; Method: Batch adsorption; Dataset: MB dye; Sample size: n = 24.\n\n"
            "[P002] Metric: adsorption capacity; Units: mg/g; Budget: 120 min; Performance_value: 145.0 mg/g; Key_finding: Biochar-X achieved high MB uptake; Limitations: Catalyst dose not reported.\n",
            encoding="utf-8",
        )

        idx_p = tmp / "corpus_index.json"
        p1 = _run_py(INDEXER, ["--input-dir", str(in_dir), "--out", str(idx_p)])
        assert p1.returncode == 0, p1.stderr

        p2 = _run_py(SYNTH, ["--corpus-index", str(idx_p), "--case-json", str(in_dir / "case.json"), "--out-dir", str(out_dir)])
        assert p2.returncode == 0, p2.stderr

        vp = _run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--corpus-index", str(idx_p), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["status"] == "success"
        assert res["uncertainties"] == []
        rels = {r["relation_type"] for r in res["result"]["synthesis_relations"]}
        assert {"corroborated_agreement", "direct_contradiction", "complementary_scope"}.issubset(rels)
        assert any(m["source_document_id"] == "doc_C.txt" for m in res["result"]["minority_findings_preserved"])
        # Ensure neither doc_C (high-salinity dataset) nor doc_D (different dye/metric) is pooled with doc_A/doc_B
        for sub in res["result"]["comparable_subsets"]:
            assert "doc_C.txt" not in sub["documents"]
            assert "doc_D.txt" not in sub["documents"]
        # Every populated cell preserves page & locator provenance
        for row in res["result"]["comparison_matrix"]:
            for cell in row["fields"].values():
                if cell.get("cell_status") == "reported":
                    assert cell.get("page", 0) >= 1 and cell.get("locator")

        # Negative validator traps
        orig_txt = (out_dir / "result.json").read_text(encoding="utf-8")

        def expect_invalid(name: str, mutator) -> None:
            bad = json.loads(orig_txt)
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad), encoding="utf-8")
            vr = _run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--corpus-index", str(idx_p), "--out-dir", str(out_dir)])
            assert vr.returncode == 1, f"Trap '{name}' passed unexpectedly: {vr.stdout}"

        expect_invalid("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD_ID"))
        expect_invalid("N2_single_paper_only", lambda d: d["result"].__setitem__("documents_covered", ["doc_A.txt"]))
        expect_invalid("N3_cross_paper_excerpt_swap", lambda d: d["result"]["comparison_matrix"][0]["fields"]["key_finding"].__setitem__("verbatim_excerpt", "Biochar-X achieved high MB uptake"))
        expect_invalid("N4_illegal_pooling_dyes", lambda d: d["result"]["comparable_subsets"][0]["documents"].append("doc_D.txt"))
        expect_invalid("N5_missing_axis", lambda d: d["result"]["comparability_assessment"].__setitem__("axes_tested", ["task", "metric"]))
        expect_invalid("N6_drop_noncomparable", lambda d: d["result"].__setitem__("noncomparable_conditions", []))
        expect_invalid("N7_drop_doc_unaccounted", lambda d: d["result"]["documents_covered"].remove("doc_D.txt"))
        expect_invalid("N8_placeholder_text", lambda d: d.__setitem__("status_reason", "TODO finish synthesis"))
        expect_invalid(
            "N9_contradictory_unreported_metric_with_perf_value",
            lambda d: d["result"]["comparison_matrix"][0]["fields"].__setitem__(
                "metric", {"value": "not_reported_in_doc", "cell_status": "not_reported", "source_document_id": "doc_A.txt", "paragraph_id": None}
            ),
        )


def test_w6_regression_binder_percent_and_signed_negative_gain() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        (in_dir / "case.json").write_text(json.dumps({"case_id": "REG-W6-9506"}), encoding="utf-8")
        (in_dir / "Doc-A.txt").write_text(
            "[P001] Year: 2023; Task: catalysis; Material: Cu-ZnO; Pollutant: CO2; Method: Cu-ZnO CO2 hydrogenation; Dataset: Fixed-bed CO2; Sample size: n = 24.\n\n"
            "[P002] Metric: methanol selectivity gain; Units: %; Budget: 120 min, 3.0 MPa; Performance_value: +12.0%; Key_finding: Cu-ZnO improved methanol selectivity by +12.0%; Limitations: Low moisture.\n",
            encoding="utf-8",
        )
        (in_dir / "Doc-C.txt").write_text(
            "[P001] Year: 2024; Task: catalysis; Material: Cu-ZnO; Pollutant: CO2; Method: Cu-ZnO CO2 hydrogenation at 340 C; Dataset: High-temp CO2; Sample size: n = 16.\n\n"
            "[P002] Metric: methanol selectivity gain; Units: %; Budget: 120 min, 3.0 MPa; Performance_value: -4.0%; Key_finding: Under high temperature, methanol selectivity shifted by -4.0% due to RWGS; Limitations: Sintering.\n",
            encoding="utf-8",
        )
        (in_dir / "Doc-D_v1.txt").write_text(
            "[P001] Version: v1; Year: 2022; Task: catalysis; Material: Cu-ZnO-Al; Pollutant: CO2; Method: Baseline Cu-ZnO-Al precipitation with 5% binder; Dataset: Pilot CO2; Sample size: n = 10.\n\n"
            "[P002] Primary_metric: not reported; Units: %; Budget: 90 min, 2.5 MPa; Key_finding: Screening completed without quantitative selectivity reporting; Limitations: GC uncalibrated.\n",
            encoding="utf-8",
        )

        idx_p = tmp / "corpus_index.json"
        assert _run_py(INDEXER, ["--input-dir", str(in_dir), "--out", str(idx_p)]).returncode == 0
        assert _run_py(SYNTH, ["--corpus-index", str(idx_p), "--case-json", str(in_dir / "case.json"), "--out-dir", str(out_dir)]).returncode == 0
        vp = _run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--corpus-index", str(idx_p), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        by_doc = {r["source_document_id"]: r for r in res["result"]["comparison_matrix"]}
        dv1 = by_doc["Doc-D_v1.txt"]["fields"]
        assert dv1["primary_metric"]["value"] == "not_reported_in_doc"
        assert dv1["metric"]["value"] == "not_reported_in_doc"
        assert dv1["performance_value"]["value"] == "not_reported_in_doc"
        assert by_doc["Doc-C.txt"]["claim_direction"] == "negative"
        assert any(m["source_document_id"] == "Doc-C.txt" for m in res["result"]["minority_findings_preserved"])
        assert any(r["relation_type"] == "direct_contradiction" for r in res["result"]["synthesis_relations"])


def test_version_evolution_and_scanned_pdf() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        (in_dir / "case.json").write_text(json.dumps({"case_id": "SYN-VER-OCR"}), encoding="utf-8")
        (in_dir / "study_v1.txt").write_text(
            "[P001] Version: v1; Year: 2022; Task: adsorption; Material: MOF-1; Pollutant: Cr(VI); Method: Batch adsorption; Dataset: Aqueous Cr(VI); Sample size: n = 15.\n\n"
            "[P002] Metric: removal efficiency; Units: %; Budget: 60 min; Performance_value: 74.0%; Key_finding: Initial v1 protocol achieved 74.0% removal; Limitations: Unoptimized pH.\n",
            encoding="utf-8",
        )
        (in_dir / "study_v2.txt").write_text(
            "[P001] Version: v2; Year: 2024; Task: adsorption; Material: MOF-1; Pollutant: Cr(VI); Method: pH-controlled adsorption; Dataset: Aqueous Cr(VI); Sample size: n = 45.\n\n"
            "[P002] Metric: removal efficiency; Units: %; Budget: 60 min; Performance_value: 91.5%; Key_finding: Revised v2 protocol improved removal to 91.5%; Limitations: Lab water only.\n",
            encoding="utf-8",
        )
        (in_dir / "scan_only.pdf").write_bytes(b"%PDF-1.4\n%scanned image only\n")

        idx_p = tmp / "corpus_index.json"
        p1 = _run_py(INDEXER, ["--input-dir", str(in_dir), "--out", str(idx_p)])
        assert p1.returncode == 0
        p2 = _run_py(SYNTH, ["--corpus-index", str(idx_p), "--case-json", str(in_dir / "case.json"), "--out-dir", str(out_dir)])
        assert p2.returncode == 0
        vp = _run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--corpus-index", str(idx_p), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["status"] == "partial"
        assert any(r["relation_type"] == "version_time_evolution" for r in res["result"]["synthesis_relations"])
        assert any(x["source_document_id"] == "scan_only.pdf" and x["read_status"] == "needs_ocr" for x in res["result"]["excluded_or_unreadable_documents"])


def test_empty_input_materials_fallback_clean_success_and_contract_purity(tmp_path: Path) -> None:
    empty_in = tmp_path / "input"
    empty_in.mkdir()
    (empty_in / ".gitkeep").write_text("", encoding="utf-8")
    mats = tmp_path / "materials"
    mats.mkdir()
    out_dir = tmp_path / "output"
    out_dir.mkdir()

    (mats / "case.json").write_text(
        json.dumps({
            "case_id": "MAT-COMP-CLEAN",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
        }),
        encoding="utf-8",
    )
    (mats / "comparison-workorder.json").write_text(
        json.dumps({"case_id": "MAT-COMP-CLEAN", "common_fields": ["method", "dataset_or_population", "sample_size", "primary_metric", "key_finding", "assumptions_or_limitations"]}),
        encoding="utf-8",
    )
    (mats / "s1.txt").write_text(
        "[P001] Task: adsorption; Material: AC-1; Pollutant: Phenol; Method: Batch AC-1 (Table 1); Dataset: Aqueous phenol; Assay: UV-Vis; Sample size: n = 20.\n\n"
        "[P002] Metric: adsorption capacity; Units: mg/g; Budget: 60 min; Performance_value: 110.0 mg/g; Key_finding: AC-1 improved phenol uptake to 110.0 mg/g; Limitations: Lab water.\n",
        encoding="utf-8",
    )
    (mats / "s2.txt").write_text(
        "[P001] Task: adsorption; Material: AC-1; Pollutant: Phenol; Method: Batch AC-1 (Table 2); Dataset: Aqueous phenol; Assay: UV-Vis; Sample size: n = 25.\n\n"
        "[P002] Metric: adsorption capacity; Units: mg/g; Budget: 60 min; Performance_value: 114.0 mg/g; Key_finding: AC-1 enhanced phenol uptake reaching 114.0 mg/g; Limitations: Lab water.\n",
        encoding="utf-8",
    )

    idx_p = tmp_path / "corpus_index.json"
    p1 = subprocess.run([sys.executable, "-B", str(INDEXER), "--out", str(idx_p)], cwd=str(tmp_path), capture_output=True, text=True, check=False)
    assert p1.returncode == 0, p1.stderr
    p2 = subprocess.run([sys.executable, "-B", str(SYNTH), "--corpus-index", str(idx_p), "--out-dir", str(out_dir)], cwd=str(tmp_path), capture_output=True, text=True, check=False)
    assert p2.returncode == 0, p2.stderr
    vp = subprocess.run([sys.executable, "-B", str(VALIDATOR), "--corpus-index", str(idx_p), "--out-dir", str(out_dir)], cwd=str(tmp_path), capture_output=True, text=True, check=False)
    assert vp.returncode == 0, vp.stdout + vp.stderr

    res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    assert res["case_id"] == "MAT-COMP-CLEAN"
    assert res["status"] == "success"
    assert res["uncertainties"] == []
    assert set(res.keys()) == {"case_id", "status", "status_reason", "result", "evidence", "uncertainties"}
    assert "result_json" not in res
    assert len(res["result"]["comparable_subsets"]) == 1
    assert set(res["result"]["comparable_subsets"][0]["documents"]) == {"s1.txt", "s2.txt"}

    # Copying output_contract path spec as top-level key must be rejected
    res["result_json"] = "result.json"
    (out_dir / "result.json").write_text(json.dumps(res), encoding="utf-8")
    vp_bad = subprocess.run([sys.executable, "-B", str(VALIDATOR), "--corpus-index", str(idx_p), "--out-dir", str(out_dir)], cwd=str(tmp_path), capture_output=True, text=True, check=False)
    assert vp_bad.returncode == 1
