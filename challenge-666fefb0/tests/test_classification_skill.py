#!/usr/bin/env python3
"""
V2.0.0 Unit, critical-gate, advisory-diagnostic, dynamic-contract, confidence & tie-break tests
for challenge-666fefb0 (Literature & Material Auto-Classification).
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_classification_skill.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
CLASSIFIER = SKILL_DIR / "scripts" / "classify_and_organize.py"
BUILDER = SKILL_DIR / "scripts" / "build_classification_output.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_classification_output.py"


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, cwd=cwd, env=env, check=False)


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

    sm = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    lines = sm.splitlines()
    assert 65 <= len(lines) <= 95, f"SKILL.md should be 65-95 lines, got {len(lines)}"
    assert len(sm.encode("utf-8")) <= 6500, f"SKILL.md exceeds 6500 bytes: {len(sm.encode('utf-8'))}"
    fm = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert fm and all(k in fm.group(1) for k in ("name:", "version:", "description:"))
    for s in ("config-schema.json", "output-schema.json", "controlled-tag-vocab.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-666fefb0"]


def test_auto_discovery_and_missing_case_json() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "note.md").write_text("Abstract: catalyst XRD measurement DOI: 10.1000/abc.1", encoding="utf-8")
        assert run_py(CLASSIFIER, [], cwd=tmp).returncode == 0
        assert run_py(BUILDER, [], cwd=tmp).returncode == 0
        p3 = run_py(VALIDATOR, [], cwd=tmp)
        assert p3.returncode == 0, p3.stdout + p3.stderr


def test_positive_dynamic_contract_and_diagnostics() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        mat_dir = work_dir / "classified_library"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()

        (in_dir / "study_2024_preprint.txt").write_text("Density functional theory catalysis study\narXiv preprint version\n", encoding="utf-8")
        (in_dir / "study_2024_published.txt").write_text("Density functional theory catalysis study\nDOI: 10.9999/syn.cls.1\n", encoding="utf-8")
        (in_dir / "study_2024_alias.txt").write_text("Density functional theory catalysis study\nDOI: 10.9999/syn.cls.1\n", encoding="utf-8")
        (in_dir / "broken_empty.txt").write_text("", encoding="utf-8")

        case_payload = {
            "case_id": "SYN-CLS-UNIT",
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "custom_library_index": "dynamic contract field",
                "summary_md": {"type": "path", "value": "custom_cls.md"},
            },
            "categories": {"catalysis": ["catalysis", "catalyst"], "spectroscopy": ["xrd", "x-ray diffraction"]},
            "metadata_records": [
                {"filename": "study_2024_preprint.txt", "authors": ["Chen, R."], "year": 2024, "title": "Synthetic Catalyst Preprint"},
                {"filename": "study_2024_published.txt", "authors": ["Chen, R."], "year": 2024, "title": "Synthetic Catalyst Journal", "doi": "10.9999/syn.cls.1"},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic auto-classification test.", encoding="utf-8")

        ana_path = work_dir / "classification_analysis.json"
        p = run_py(CLASSIFIER, ["--input-dir", str(in_dir), "--materialize-dir", str(mat_dir), "--out", str(ana_path)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        cs = ana["classification_summary"]
        assert cs["total_input_files"] == 4
        assert cs["classified_active_count"] == 2
        assert cs["duplicate_archived_count"] == 1
        assert cs["unhandled_or_anomalous_count"] == 1
        assert len(ana["version_groups"]) == 1
        assert ana["classified_items"][0]["classification_confidence"] > 0

        bp = run_py(BUILDER, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
        assert bp.returncode == 0, bp.stderr
        assert (out_dir / "custom_cls.md").exists()
        valid_result = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert "custom_library_index" in valid_result

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        assert json.loads(vp.stdout)["strict_fidelity_passed"] is True

        def expect_critical_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Critical '{name}' exited 0 unexpectedly: {v.stdout}"

        def expect_advisory_warning(name: str, mutator, substr: str) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
            assert v.returncode == 0, f"Advisory '{name}' deadlocked with exit 1: {v.stdout}"
            rep = json.loads(v.stdout)
            assert any(substr.lower() in w.lower() for w in rep["warnings"]), f"Missing warning '{substr}' in {rep['warnings']}"

        # Critical gates
        expect_critical_fail("C1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_critical_fail("C2_empty_result", lambda d: d.__setitem__("result", {}))
        expect_critical_fail("C3_placeholder_todo", lambda d: d.__setitem__("status_reason", "TODO classify remaining"))

        # Advisory diagnostics (non-deadlocking exit 0)
        expect_advisory_warning("W1_bad_status", lambda d: d.__setitem__("status", "complete"), "status")
        expect_advisory_warning("W2_batch_conservation_broken", lambda d: d["result"]["classification_summary"].__setitem__("classified_active_count", 1), "conservation")
        expect_advisory_warning("W3_missing_basis", lambda d: d["result"]["classified_items"][0].__setitem__("classification_basis", ""), "classification_basis")
        expect_advisory_warning("W4_bad_sha256", lambda d: d["result"]["classified_items"][0].__setitem__("sha256", "bad"), "sha256")
        expect_advisory_warning("W5_target_collision", lambda d: d["result"]["classified_items"][1].__setitem__("target_rel_path", d["result"]["classified_items"][0]["target_rel_path"]), "collision")
        expect_advisory_warning("W6_tag_explosion", lambda d: d["result"]["classified_items"][0].__setitem__("controlled_tags", ["t1", "t2", "t3", "t4", "t5", "t6", "t7"]), "tag cap")
        expect_advisory_warning("W7_missing_rollback", lambda d: d["result"].__setitem__("rollback_plan", []), "rollback_plan")
        expect_advisory_warning("W8_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Invented nonexistent excerpt xyz"), "verbatim_excerpt")
        expect_advisory_warning("W9_success_hiding_unhandled", lambda d: (d.__setitem__("status", "success"), d.__setitem__("uncertainties", [])), "unhandled")

        print("ALL challenge-666fefb0 V2.1 TESTS PASSED (Harbor + Auto-Discovery + Dynamic Contract + 3 Critical + 9 Advisory)")


def test_hierarchical_word_boundary_and_clean_status() -> None:
    if str(SKILL_DIR) not in sys.path:
        sys.path.insert(0, str(SKILL_DIR))
    from scripts.classify_and_organize import classify_and_organize
    from scripts.build_classification_output import build_classification_result

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        mat_dir = tmp / "work" / "classified_library"
        out_dir = tmp / "output"
        in_dir.mkdir(parents=True)
        (in_dir / "system_note.txt").write_text("Systematic catalyst evaluation without microscopy.", encoding="utf-8")
        (in_dir / "travel_receipt.txt").write_text("Hotel reimbursement receipt for conference registration.", encoding="utf-8")
        case_data = {
            "case_id": "SYN-HIER-01",
            "classification_mode": "single_label",
            "taxonomy": {
                "chemistry": {
                    "keywords": ["reaction", "molecule"],
                    "children": {"catalysis": ["catalyst", "catalysis"]},
                },
                "spectroscopy": ["tem", "sem", "xrd"],
            },
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
        }
        (in_dir / "case.json").write_text(json.dumps(case_data), encoding="utf-8")
        ana = classify_and_organize(in_dir, mat_dir)
        by_src = {it["source_rel_path"]: it for it in ana["classified_items"]}
        assert by_src["system_note.txt"]["primary_category"] == "chemistry/catalysis"
        assert by_src["system_note.txt"]["parent_category"] == "chemistry"
        assert "tem" not in by_src["system_note.txt"]["controlled_tags"]
        assert by_src["travel_receipt.txt"]["primary_category"] == "uncategorized"
        assert by_src["travel_receipt.txt"]["boundary_status"] == "out_of_scope"
        assert "sem" not in by_src["travel_receipt.txt"]["controlled_tags"]

        # Body-only prose without explicit Title:/# header must not double-count as title (conf < 0.99)
        (in_dir / "prose_only.txt").write_text("Experimental note on catalyst reactivity without header.", encoding="utf-8")
        ana_prose = classify_and_organize(in_dir, mat_dir)
        by_p = {it["source_rel_path"]: it for it in ana_prose["classified_items"]}
        assert by_p["prose_only.txt"]["classification_confidence"] <= 0.72
        assert by_p["prose_only.txt"]["metadata"]["title"] is None

        # Clean solvable batch must produce status="success"
        (in_dir / "travel_receipt.txt").unlink()
        ana_clean = classify_and_organize(in_dir, mat_dir)
        assert ana_clean["status"] == "success"
        res_clean = build_classification_result(case_data, ana_clean, {}, out_dir)
        assert res_clean["status"] == "success"


if __name__ == "__main__":
    test_harbor_compliance()
    test_auto_discovery_and_missing_case_json()
    test_positive_dynamic_contract_and_diagnostics()
    test_hierarchical_word_boundary_and_clean_status()
