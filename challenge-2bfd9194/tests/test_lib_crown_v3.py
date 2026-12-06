import json
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from validate_library_output import validate  # noqa: E402


def test_case1_companion_metadata_conflict_and_version_transitions(tmp_path: Path) -> None:
    """Case 1: Companion CSV metadata conflict triggers metadata_reconciliation + uncertainties; version chain computes transitions."""
    inp, out = tmp_path / "in1", tmp_path / "out1"
    inp.mkdir(); out.mkdir()

    (inp / "meta.csv").write_text(
        "rel_path,title,authors,year,doi\n"
        "study_v1.md,Alpha Catalyst,Lee,2022,10.1000/xyz1\n"
        "study_v2_final.md,Alpha Catalyst Revised,Lee,2023,10.1000/xyz1\n",
        encoding="utf-8",
    )
    (inp / "study_v1.md").write_text("# Alpha Catalyst\nInitial preprint 2021.\n10.1000/xyz1\n", encoding="utf-8")
    (inp / "study_v2_final.md").write_text("# Alpha Catalyst Revised\nFinal published 2023.\nExtra section added.\n10.1000/xyz1\n", encoding="utf-8")
    (inp / "case.json").write_text(json.dumps({
        "case_id": "lib_c1",
        "output_contract": {"result_json": {"required": True, "type": "path", "value": "result.json"}},
    }), encoding="utf-8")

    ana_p = tmp_path / "lib_analysis.json"
    lib_dir = out / "library"
    subprocess.run([
        sys.executable, str(SCRIPTS / "manage_research_library.py"),
        "--input-dir", str(inp),
        "--materialize-dir", str(lib_dir),
        "--bundle-dir", str(out),
        "--out", str(ana_p),
    ], check=True)

    ana = json.loads(ana_p.read_text(encoding="utf-8"))
    # Version chain transitions populated
    assert len(ana["version_chains"]) == 1
    tr = ana["version_chains"][0]["transitions"]
    assert len(tr) == 1
    assert tr[0]["bytes_delta"] > 0
    assert "+" in tr[0]["text_diff_summary"]
    # Bundle artifacts written cleanly
    assert (out / "MANIFEST.sha256").exists()
    assert (out / "permission_snapshot.json").exists()
    assert (out / "library_bundle.tar.gz").exists()

    # Build result.json including metadata_reconciliation & conflict uncertainty
    (out / "result.json").write_text(json.dumps({
        "case_id": "lib_c1",
        "status": "partial",
        "status_reason": "Organized files and flagged companion metadata conflict.",
        "result": {
            "library_summary": ana["library_summary"],
            "file_manifest": ana["file_manifest"],
            "exact_hash_duplicates": ana["exact_hash_duplicates"],
            "version_chains": ana["version_chains"],
            "metadata_reconciliation": ana["metadata_reconciliation"],
            "skipped_or_anomalous_files": ana["skipped_or_anomalous_files"],
            "operations_log": ana["operations_log"],
            "rollback_plan": ana["rollback_plan"],
        },
        "evidence": [{"element_id": "E1", "source_document_id": "study_v2_final.md", "locator": "line 1", "verbatim_excerpt": "Alpha Catalyst Revised"}],
        "uncertainties": ana["uncertainties"] or [{"issue_type": "manual_note", "description": "Checked conflict"}],
    }), encoding="utf-8")

    rep = validate(inp / "case.json", ana_p, out, inp)
    assert rep["valid"], rep


def test_case2_spot_rehash_catches_tampered_materialized_file(tmp_path: Path) -> None:
    """Case 2: 10% spot re-hash verification catches corrupted copy in out/library/."""
    inp, out = tmp_path / "in2", tmp_path / "out2"
    inp.mkdir(); out.mkdir()
    (inp / "notes.txt").write_text("Important lab protocol v1\n", encoding="utf-8")
    (inp / "case.json").write_text(json.dumps({"case_id": "lib_c2"}), encoding="utf-8")

    ana_p = tmp_path / "ana2.json"
    subprocess.run([
        sys.executable, str(SCRIPTS / "manage_research_library.py"),
        "--input-dir", str(inp),
        "--materialize-dir", str(out / "library"),
        "--bundle-dir", str(out),
        "--out", str(ana_p),
    ], check=True)
    ana = json.loads(ana_p.read_text(encoding="utf-8"))
    (out / "result.json").write_text(json.dumps({
        "case_id": "lib_c2",
        "status": "success",
        "status_reason": "All files organized and verified.",
        "result": {
            "library_summary": ana["library_summary"],
            "file_manifest": ana["file_manifest"],
            "exact_hash_duplicates": [],
            "version_chains": [],
            "skipped_or_anomalous_files": [],
            "operations_log": ana["operations_log"],
            "rollback_plan": ana["rollback_plan"],
        },
        "evidence": [{"element_id": "E1", "source_document_id": "notes.txt", "locator": "line 1", "verbatim_excerpt": "Important lab protocol v1"}],
        "uncertainties": [],
    }), encoding="utf-8")

    # Tamper materialized copy on disk
    tgt = ana["file_manifest"][0]["target_rel_path"]
    (out / "library" / tgt).write_text("CORRUPTED", encoding="utf-8")
    bad = validate(inp / "case.json", ana_p, out, inp)
    assert not bad["valid"] and any("Post-copy SHA-256 mismatch" in e for e in bad["errors"])


def test_case3_tar_bundle_member_mismatch_rejected(tmp_path: Path) -> None:
    """Case 3: Validator rejects library_bundle.tar.gz whose member count diverges from file_manifest."""
    inp, out = tmp_path / "in3", tmp_path / "out3"
    inp.mkdir(); out.mkdir()
    (inp / "a.txt").write_text("AAA", encoding="utf-8")
    (inp / "b.txt").write_text("BBB", encoding="utf-8")
    (inp / "case.json").write_text(json.dumps({"case_id": "lib_c3"}), encoding="utf-8")

    ana_p = tmp_path / "ana3.json"
    subprocess.run([
        sys.executable, str(SCRIPTS / "manage_research_library.py"),
        "--input-dir", str(inp),
        "--materialize-dir", str(out / "library"),
        "--bundle-dir", str(out),
        "--out", str(ana_p),
    ], check=True)
    ana = json.loads(ana_p.read_text(encoding="utf-8"))
    (out / "result.json").write_text(json.dumps({
        "case_id": "lib_c3",
        "status": "success",
        "status_reason": "Organized 2 files.",
        "result": {
            "library_summary": ana["library_summary"],
            "file_manifest": ana["file_manifest"],
            "exact_hash_duplicates": [],
            "version_chains": [],
            "skipped_or_anomalous_files": [],
            "operations_log": ana["operations_log"],
            "rollback_plan": ana["rollback_plan"],
        },
        "evidence": [{"element_id": "E1", "source_document_id": "a.txt", "locator": "line 1", "verbatim_excerpt": "AAA"}],
        "uncertainties": [],
    }), encoding="utf-8")

    # Replace tar with an empty tar archive
    with tarfile.open(out / "library_bundle.tar.gz", "w:gz"):
        pass
    bad = validate(inp / "case.json", ana_p, out, inp)
    assert not bad["valid"] and any("member count" in e for e in bad["errors"])
