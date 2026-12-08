#!/usr/bin/env python3
"""Unit & regression tests for challenge-2bfd9194 V3 upgrades."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from validate_library_output import validate  # noqa: E402


def test_clean_dedup_canonical_naming_and_zero_bloat(tmp_path: Path) -> None:
    """Clean dedup + Author_Year_ShortTitle canonical plan -> status='success' and no extra archives in out_dir."""
    inp, work, out = tmp_path / "in1", tmp_path / "work1", tmp_path / "out1"
    inp.mkdir(); work.mkdir(); out.mkdir()

    (inp / "meta.csv").write_text(
        "rel_path,title,authors,year,doi\n"
        "paper_draft_v1.md,Solid Electrolyte Kinetics,\"Zhang, Wei; Li, Ming\",2023,10.1000/sek.1\n"
        "paper_final_v2.md,Solid Electrolyte Kinetics Revised,\"Zhang, Wei; Li, Ming\",2024,10.1000/sek.1\n",
        encoding="utf-8",
    )
    (inp / "paper_draft_v1.md").write_text("# Solid Electrolyte Kinetics\n10.1000/sek.1\nDraft text.\n", encoding="utf-8")
    (inp / "paper_final_v2.md").write_text("# Solid Electrolyte Kinetics Revised\n10.1000/sek.1\nFinal text with results.\n", encoding="utf-8")
    (inp / "duplicate_copy.md").write_text("# Solid Electrolyte Kinetics Revised\n10.1000/sek.1\nFinal text with results.\n", encoding="utf-8")
    (inp / "case.json").write_text(json.dumps({
        "case_id": "LIB-CLEAN-1",
        "output_contract": {"result_json": {"required": True, "type": "path", "value": "result.json"}},
    }), encoding="utf-8")

    ana_p = work / "lib_analysis.json"
    mat_dir = work / "organized"
    rc = subprocess.run([
        sys.executable, "-B", str(SCRIPTS / "manage_research_library.py"),
        "--input-dir", str(inp),
        "--materialize-dir", str(mat_dir),
        "--out", str(ana_p),
    ], check=False).returncode
    assert rc == 0
    assert list(out.iterdir()) == []  # Zero unrequested bloat in /app/output

    ana = json.loads(ana_p.read_text(encoding="utf-8"))
    assert ana["status"] == "success"
    assert len(ana["exact_hash_duplicates"]) == 1
    assert len(ana["near_duplicates"]) == 1
    assert len(ana["version_chains"]) == 1
    assert ana["version_chains"][0]["transitions"][0]["bytes_delta"] > 0

    by_src = {m["source_rel_path"]: m for m in ana["file_manifest"]}
    assert by_src["paper_final_v2.md"]["canonical_filename"].startswith("Zhang_2024_Solid_Electrolyte_Kinetics")
    assert by_src["paper_final_v2.md"]["naming_basis"] == "Author_Year_ShortTitle"
    assert by_src["meta.csv"]["metadata"]["doi"] is None
    assert not any("duplicate_copy.md" in o["source_rel_path"] for o in ana["audit_findings"]["orphan_files"])

    (out / "result.json").write_text(json.dumps({
        "case_id": "LIB-CLEAN-1",
        "status": ana["status"],
        "status_reason": "Organized library, archived 1 exact duplicate, and linked version chain.",
        "result": {k: ana[k] for k in (
            "library_summary", "file_manifest", "exact_hash_duplicates", "near_duplicates",
            "version_chains", "audit_findings", "skipped_or_anomalous_files", "operations_log", "rollback_plan",
        )},
        "evidence": [{"element_id": "E1", "source_document_id": "paper_final_v2.md", "locator": "line 1", "verbatim_excerpt": "Solid Electrolyte Kinetics Revised"}],
        "uncertainties": [],
    }), encoding="utf-8")
    rep = validate(inp / "case.json", ana_p, out, inp)
    assert rep["valid"] is True


def test_broken_link_missing_sidecar_and_no_metadata_fabrication(tmp_path: Path) -> None:
    """Broken link + missing catalog target trigger partial status; missing author/DOI stay null."""
    inp, work, out = tmp_path / "in2", tmp_path / "work2", tmp_path / "out2"
    inp.mkdir(); work.mkdir(); out.mkdir()

    (inp / "notes.md").write_text("# Lab Protocol Notes\nSee [missing table](tables/missing.csv) for data.\n", encoding="utf-8")
    (inp / "meta.csv").write_text(
        "rel_path,title,authors,year,doi\n"
        "notes.md,Lab Protocol Notes,,,\n"
        "ghost_paper.pdf,Ghost Study,Doe,2022,10.1000/ghost\n",
        encoding="utf-8",
    )
    (inp / "case.json").write_text(json.dumps({"case_id": "LIB-AUDIT-2"}), encoding="utf-8")

    ana_p = work / "ana2.json"
    subprocess.run([
        sys.executable, "-B", str(SCRIPTS / "manage_research_library.py"),
        "--input-dir", str(inp),
        "--materialize-dir", str(work / "org2"),
        "--out", str(ana_p),
    ], check=True)
    ana = json.loads(ana_p.read_text(encoding="utf-8"))
    assert ana["status"] == "partial"
    assert len(ana["audit_findings"]["broken_links"]) == 1
    assert len(ana["audit_findings"]["missing_catalog_targets"]) == 1
    notes_rec = next(m for m in ana["file_manifest"] if m["source_rel_path"] == "notes.md")
    assert notes_rec["metadata"]["authors"] is None
    assert notes_rec["metadata"]["doi"] is None
    assert notes_rec["naming_basis"] == "sanitized_original_no_fabrication"


def test_smith2023_year_extraction_and_title_author_reconciliation(tmp_path: Path) -> None:
    """AuthorYear.ext extracts year without meta.csv; title/authors conflicts detected in reconciliation."""
    inp, work = tmp_path / "in3", tmp_path / "work3"
    inp.mkdir(); work.mkdir()
    (inp / "Smith2023.md").write_text("# Polymer Membrane\nAuthors: Smith, Alice\n", encoding="utf-8")
    (inp / "mismatch.md").write_text("# Unrelated Thermal Study\nAuthors: Jones, Bob\n", encoding="utf-8")
    (inp / "meta.csv").write_text(
        "rel_path,title,authors,year,doi\n"
        "mismatch.md,Catalyst Synthesis,Lee Kevin,2024,\n",
        encoding="utf-8",
    )
    (inp / "case.json").write_text(json.dumps({"case_id": "LIB-EDGE-3"}), encoding="utf-8")
    ana_p = work / "ana3.json"
    subprocess.run([
        sys.executable, "-B", str(SCRIPTS / "manage_research_library.py"),
        "--input-dir", str(inp),
        "--out", str(ana_p),
    ], check=True)
    ana = json.loads(ana_p.read_text(encoding="utf-8"))
    by_src = {m["source_rel_path"]: m for m in ana["file_manifest"]}
    smith = by_src["Smith2023.md"]
    assert smith["metadata"]["year"] == 2023
    assert smith["canonical_filename"] == "Smith_2023_Polymer_Membrane.md"
    assert smith["naming_basis"] == "Author_Year_ShortTitle"
    recs = {(r["field"], r["conflict"]) for r in ana["metadata_reconciliation"]}
    assert ("title", True) in recs
    assert ("authors", True) in recs
    assert ana["status"] == "partial"

