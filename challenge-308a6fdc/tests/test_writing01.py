#!/usr/bin/env python3
"""
V2 positive, negative, non-deadlocking validator, and Harbor compliance tests
for challenge-308a6fdc (Writing 01).
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_writing01.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
INDEXER = SKILL_DIR / "scripts" / "audit_and_index_materials.py"
CHECKER = SKILL_DIR / "scripts" / "check_fact_preservation.py"
BUILDER = SKILL_DIR / "scripts" / "build_result_contract.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_writing_output.py"


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
    assert 1 <= len(files) <= 50, f"File count out of range: {len(files)}"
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

    slines = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8").splitlines()
    assert 100 <= len(slines) <= 200, f"SKILL.md lines={len(slines)}"
    m = re.match(r"^---\n(.*?)\n---", "\n".join(slines), re.DOTALL)
    assert m
    for k in ("name:", "version:", "description:"):
        assert k in m.group(1)
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-308a6fdc"]


def test_imrad_fact_check_and_non_deadlocking() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        (in_dir / "materials").mkdir(parents=True)
        work_dir.mkdir()
        out_dir.mkdir()

        case_json = in_dir / "case.json"
        case_json.write_text(
            json.dumps(
                {
                    "case_id": "SYN-W01-V2",
                    "task_instruction": "Draft Methods and Results from lab notes and refs.bib.",
                    "output_contract": {
                        "case_id": "preserve",
                        "deliverable": "manuscript",
                        "preserved_facts": "facts",
                        "evidence_map": "evidence",
                        "change_log": "log",
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (in_dir / "materials" / "lab_notes.md").write_text(
            "Observational cohort study with n = 64 patients, mean age 54.2 years.\n\n"
            "Recovery rate was 78.1% (P = 0.012) as summarized in Table 1.\n\n"
            "[LOCKED] All assays followed ISO-9001 calibration.",
            encoding="utf-8",
        )
        (in_dir / "materials" / "refs.bib").write_text(
            "@article{chen2023cohort,\n  author={Chen, Wei},\n  year={2023},\n"
            "  title={Observational recovery dynamics},\n  journal={J. Clin. Notes},\n"
            "  doi={10.1000/syn.2023.01}\n}\n",
            encoding="utf-8",
        )

        idx_path = work_dir / "material_index.json"
        assert run_py(INDEXER, ["--input-dir", str(in_dir), "--out", str(idx_path)]).returncode == 0
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        assert len(idx["imrad_scaffold"]) == 8

        draft_path = work_dir / "draft.md"
        draft_path.write_text(
            "## Methods\nThis observational cohort enrolled n = 64 patients (mean age 54.2 years). "
            "[LOCKED] All assays followed ISO-9001 calibration.\n\n"
            "## Results\nThe recovery rate reached 78.1% (P = 0.012; Table 1), consistent with Chen (2023) [doi: 10.1000/syn.2023.01].\n",
            encoding="utf-8",
        )

        rep_path = work_dir / "fact_rep.json"
        assert run_py(CHECKER, ["--index", str(idx_path), "--draft", str(draft_path), "--out", str(rep_path)]).returncode == 0
        assert json.loads(rep_path.read_text(encoding="utf-8"))["fact_preservation_ok"] is True

        assert run_py(BUILDER, ["--case-json", str(case_json), "--index", str(idx_path), "--draft", str(draft_path), "--out-dir", str(out_dir)]).returncode == 0
        vp = run_py(VALIDATOR, ["--case-json", str(case_json), "--index", str(idx_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        assert json.loads(vp.stdout)["critical_errors"] == []

        valid_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))

        # Advisory warning checks MUST NOT deadlock (exit 0)
        warn_res = json.loads(json.dumps(valid_res))
        warn_res["deliverable"]["text"] += "\nExtra 99.9% (P = 0.0001) and 10.9999/fake.doi.2026 and definitively proves causation."
        (out_dir / "result.json").write_text(json.dumps(warn_res, ensure_ascii=False, indent=2), encoding="utf-8")
        vw = run_py(VALIDATOR, ["--case-json", str(case_json), "--index", str(idx_path), "--out-dir", str(out_dir)])
        assert vw.returncode == 0 and len(json.loads(vw.stdout)["warnings"]) >= 3

        # Critical failure checks MUST fail (exit 1)
        def expect_crit(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
            vc = run_py(VALIDATOR, ["--case-json", str(case_json), "--index", str(idx_path), "--out-dir", str(out_dir)])
            assert vc.returncode == 1, f"Critical check '{name}' passed unexpectedly"

        expect_crit("C1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_crit("C2_empty_deliverable", lambda d: d["deliverable"].__setitem__("text", ""))
        expect_crit("C3_placeholder_todo", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + "\nTODO fill"))


def test_missing_case_json_discovery() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "notes.md").write_text("Methods: n = 30 samples tested at 25 °C.\n", encoding="utf-8")
        assert run_py(INDEXER, ["--out", str(tmp / "work" / "material_index.json")], cwd=tmp).returncode == 0
        assert run_py(BUILDER, ["--index", str(tmp / "work" / "material_index.json"), "--out-dir", str(tmp / "output")], cwd=tmp).returncode == 0
        assert run_py(VALIDATOR, ["--out-dir", str(tmp / "output")], cwd=tmp).returncode == 0


if __name__ == "__main__":
    test_harbor_compliance()
    test_imrad_fact_check_and_non_deadlocking()
    test_missing_case_json_discovery()
    print("ALL_WRITING01_V2_TESTS_PASSED")
