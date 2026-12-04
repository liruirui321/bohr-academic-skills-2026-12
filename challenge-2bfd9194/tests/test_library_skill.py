#!/usr/bin/env python3
"""
Unit, >=10 negative integrity, and Harbor compliance tests for challenge-2bfd9194.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_library_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
MANAGER = SKILL_DIR / "scripts" / "manage_research_library.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_library_output.py"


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
    for s in ("config-schema.json", "output-schema.json", "library-policy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-2bfd9194")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        mat_dir = tmp / "organized"
        in_dir.mkdir()
        out_dir.mkdir()

        (in_dir / "study_2024_v1.txt").write_text("# Synthetic Study Draft V1\nDOI: 10.9999/syn.lib.1\n", encoding="utf-8")
        (in_dir / "study_2024_final.txt").write_text("# Synthetic Study Final\nDOI: 10.9999/syn.lib.1\nUpdated measurements.\n", encoding="utf-8")
        (in_dir / "alias_copy.txt").write_text("# Synthetic Study Final\nDOI: 10.9999/syn.lib.1\nUpdated measurements.\n", encoding="utf-8")
        (in_dir / "empty_broken.txt").write_text("", encoding="utf-8")

        case_payload = {
            "case_id": "SYN-LIB-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "version_notes": ["study_2024_final.txt supersedes study_2024_v1.txt"],
            "searches": ["Updated measurements"],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic library repair test.", encoding="utf-8")

        ana_path = tmp / "library.json"
        p = run_py(MANAGER, ["--input-dir", str(in_dir), "--materialize-dir", str(mat_dir), "--out", str(ana_path)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        ls = ana["library_summary"]
        assert ls["total_input_files"] == 4
        assert ls["active_indexed_count"] == 2
        assert ls["duplicate_archived_count"] == 1
        assert ls["skipped_or_failed_count"] == 1
        assert len(ana["version_chains"]) == 1

        valid_result = {
            "case_id": "SYN-LIB-UNIT",
            "status": "partial",
            "status_reason": "Indexed 2 active files, archived 1 content duplicate, and flagged 1 zero-byte file.",
            "result": {
                "library_summary": ls,
                "file_manifest": ana["file_manifest"],
                "exact_hash_duplicates": ana["exact_hash_duplicates"],
                "version_chains": ana["version_chains"],
                "skipped_or_anomalous_files": ana["skipped_or_anomalous_files"],
                "operations_log": ana["operations_log"],
                "rollback_plan": ana["rollback_plan"],
            },
            "evidence": [
                {
                    "element_id": "EV-1",
                    "source_document_id": "case.json",
                    "locator": "version_notes[0]",
                    "verbatim_excerpt": "study_2024_final.txt supersedes study_2024_v1.txt",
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
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "finished"))
        expect_fail("N3_file_accounting_broken", lambda d: d["result"]["library_summary"].__setitem__("active_indexed_count", 1))
        expect_fail("N4_bad_sha256", lambda d: d["result"]["file_manifest"][0].__setitem__("sha256", "not_a_hash"))
        expect_fail("N5_unverified_hash_flag", lambda d: d["result"]["file_manifest"][0].__setitem__("hash_verified", False))
        expect_fail("N6_target_collision", lambda d: d["result"]["file_manifest"][1].__setitem__("target_rel_path", d["result"]["file_manifest"][0]["target_rel_path"]))
        expect_fail("N7_missing_metadata_provenance", lambda d: d["result"]["file_manifest"][0]["metadata_provenance"].pop("doi"))
        expect_fail("N8_missing_rollback_plan", lambda d: d["result"].__setitem__("rollback_plan", []))
        expect_fail("N9_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Invented quote not in input"))
        expect_fail("N10_success_hiding_skipped_files", lambda d: (d.__setitem__("status", "success"), d.__setitem__("uncertainties", [])))

        print("ALL challenge-2bfd9194 TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
