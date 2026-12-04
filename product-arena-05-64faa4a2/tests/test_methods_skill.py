#!/usr/bin/env python3
"""
V2 unit, negative integrity, non-deadlocking validator, and Harbor compliance tests
for product-arena-05-64faa4a2.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_methods_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
EXTRACTOR = SKILL_DIR / "scripts" / "extract_experiment_facts.py"
FIDELITY = SKILL_DIR / "scripts" / "check_methods_fidelity.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_methods_output.py"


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
    assert 1 <= len(files) <= 50, f"File count={len(files)}"
    total_bytes = 0
    for f in files:
        assert not f.is_symlink(), f"Symlink forbidden: {f}"
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx")), f"Forbidden: {rel}"
        sz = f.stat().st_size
        assert sz <= 500 * 1024
        total_bytes += sz
        f.read_text(encoding="utf-8")
    assert total_bytes <= 2 * 1024 * 1024

    skill_lines = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8").splitlines()
    assert 100 <= len(skill_lines) <= 200, f"SKILL.md lines={len(skill_lines)}"
    fm = re.match(r"^---\n(.*?)\n---", "\n".join(skill_lines), re.DOTALL)
    assert fm
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1)
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0] == "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/product-arena-05-64faa4a2"


def test_missing_case_json_and_fidelity_drift() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "config.yaml").write_text("lr: 0.001\nbatch_size: 32\nseed: 42\n", encoding="utf-8")
        (tmp / "input" / "train.py").write_text("lr = 0.0005\n# split 80/10/10\n", encoding="utf-8")
        (tmp / "work" / "draft.md").write_text("We trained with lr=0.999 and dropout=0.77.\n", encoding="utf-8")

        ep = run_py(EXTRACTOR, ["--out", str(tmp / "work" / "extracted_facts.json")], cwd=tmp)
        assert ep.returncode == 0, ep.stderr
        ext = json.loads((tmp / "work" / "extracted_facts.json").read_text(encoding="utf-8"))
        assert ext["case_id"] == ""
        assert any(c["parameter"] == "learning_rate" for c in ext["conflicts"])
        assert len(ext["completeness_checklist"]) == 6

        fp = run_py(
            FIDELITY,
            [
                "--extracted-json", str(tmp / "work" / "extracted_facts.json"),
                "--draft", str(tmp / "work" / "draft.md"),
                "--out", str(tmp / "work" / "fidelity.json"),
                "--build-result",
                "--out-dir", str(tmp / "output"),
            ],
            cwd=tmp,
        )
        assert fp.returncode == 0, fp.stderr
        fid = json.loads((tmp / "work" / "fidelity.json").read_text(encoding="utf-8"))
        assert fid["fidelity_ok"] is False
        assert any(d["parameter"] == "learning_rate" for d in fid["param_value_drifts"])
        assert any(u["parameter"] == "dropout" for u in fid["ungrounded_param_values"])

        vp = run_py(VALIDATOR, ["--out-dir", str(tmp / "output"), "--input-dir", str(tmp / "input")], cwd=tmp)
        assert vp.returncode == 0, vp.stdout + vp.stderr


def test_contract_and_non_deadlocking_validator() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        case_payload = {
            "case_id": "SYN-METH-V2",
            "output_contract": {
                "case_id": "preserve",
                "deliverable": "methods text",
                "methods_md": {"type": "path", "required": True, "value": "methods_section.md"},
            },
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "config.json").write_text(json.dumps({"learning_rate": 0.001, "epochs": 20, "random_seed": 42}), encoding="utf-8")
        (in_dir / "notes.md").write_text("Train/val/test split 70/15/15 on A100 80GB with PyTorch 2.3.0.\n", encoding="utf-8")
        (work_dir / "draft.md").write_text(
            "## Methods\nWe trained the model for 20 epochs with learning_rate=0.001 and seed=42 using a 70/15/15 split on PyTorch 2.3.0 (A100 80GB).\n",
            encoding="utf-8",
        )

        ext_path = work_dir / "extracted_facts.json"
        assert run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(ext_path)]).returncode == 0
        assert run_py(
            FIDELITY,
            ["--extracted-json", str(ext_path), "--draft", str(work_dir / "draft.md"), "--out", str(work_dir / "fid.json"), "--build-result", "--out-dir", str(out_dir)],
        ).returncode == 0

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["case_id"] == "SYN-METH-V2"
        assert (out_dir / "methods_section.md").exists()

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--extracted-json", str(ext_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        assert json.loads(vp.stdout)["critical_errors"] == []

        # Advisory warning must NOT deadlock
        warn_res = json.loads(json.dumps(res))
        warn_res["evidence"][0]["verbatim_excerpt"] = "Paraphrased excerpt"
        (out_dir / "result.json").write_text(json.dumps(warn_res, indent=2), encoding="utf-8")
        vw = run_py(VALIDATOR, ["--case-json", str(case_path), "--extracted-json", str(ext_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vw.returncode == 0 and len(json.loads(vw.stdout)["warnings"]) >= 1

        # Critical failure must fail (exit 1)
        bad_res = json.loads(json.dumps(res))
        bad_res["case_id"] = "WRONG_ID"
        (out_dir / "result.json").write_text(json.dumps(bad_res, indent=2), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--out-dir", str(out_dir)]).returncode == 1

        bad_res2 = json.loads(json.dumps(res))
        bad_res2["status_reason"] = "TODO complete later"
        (out_dir / "result.json").write_text(json.dumps(bad_res2, indent=2), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--out-dir", str(out_dir)]).returncode == 1


if __name__ == "__main__":
    test_harbor_compliance()
    test_missing_case_json_and_fidelity_drift()
    test_contract_and_non_deadlocking_validator()
    print("ALL_METHODS_V2_TESTS_PASSED")
