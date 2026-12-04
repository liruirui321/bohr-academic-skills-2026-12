#!/usr/bin/env python3
"""
Positive, >=8 negative integrity, and Harbor compliance tests for challenge-308a6fdc (Writing 01).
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
BUILDER = SKILL_DIR / "scripts" / "build_result_contract.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_writing_output.py"


def run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, check=False)


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
    assert 1 <= len(files) <= 50, f"File count out of range: {len(files)}"
    total = 0
    for f in files:
        assert not f.is_symlink(), f"Symlink forbidden: {f}"
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx")), f"Forbidden file: {rel}"
        sz = f.stat().st_size
        assert sz <= 500 * 1024, f"File > 500KB: {rel}"
        total += sz
        f.read_text(encoding="utf-8")
    assert total <= 2 * 1024 * 1024, f"Total size > 2MB: {total}"

    skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---", skill_md, re.DOTALL)
    assert m, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in m.group(1), f"SKILL.md missing {k}"
    for s in ("config-schema.json", "output-schema.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-308a6fdc"]


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        (in_dir / "materials").mkdir(parents=True)
        work_dir.mkdir()
        out_dir.mkdir()

        case_json = in_dir / "case.json"
        case_json.write_text(
            json.dumps(
                {
                    "case_id": "SYN-W01-CASE",
                    "task_instruction": "Draft Methods and Results from lab notes and refs.bib.",
                    "output_contract": {
                        "case_id": {"type": "string", "required": True},
                        "deliverable": {"type": "object", "required": True},
                        "preserved_facts": {"type": "object", "required": True},
                        "evidence_map": {"type": "array", "required": True},
                        "change_log": {"type": "array", "required": True},
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (in_dir / "task.md").write_text("Write grounded Methods and Results preserving locked paragraph.", encoding="utf-8")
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
        p1 = run_py(INDEXER, ["--input-dir", str(in_dir), "--out", str(idx_path)])
        assert p1.returncode == 0, p1.stderr

        draft_path = work_dir / "draft.md"
        draft_path.write_text(
            "## Methods\nThis observational cohort enrolled n = 64 patients (mean age 54.2 years). "
            "[LOCKED] All assays followed ISO-9001 calibration.\n\n"
            "## Results\nThe recovery rate reached 78.1% (P = 0.012; Table 1), consistent with Chen (2023) [doi: 10.1000/syn.2023.01].\n",
            encoding="utf-8",
        )
        meta_path = work_dir / "meta.json"
        meta_path.write_text(
            json.dumps(
                {
                    "evidence_map": [
                        {
                            "claim_id": "CL-01",
                            "claim_excerpt": "n = 64 patients, recovery rate reached 78.1% (P = 0.012)",
                            "material_id": "materials/lab_notes.md",
                            "locator": "materials/lab_notes.md#B02",
                            "support_status": "verified",
                        }
                    ],
                    "change_log": [
                        {"location": "Results", "action": "synthesized_from_notes", "reason": "Grounded in lab_notes.md", "requires_human_review": False}
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        p2 = run_py(BUILDER, ["--case-json", str(case_json), "--index", str(idx_path), "--draft", str(draft_path), "--meta", str(meta_path), "--out-dir", str(out_dir)])
        assert p2.returncode == 0, p2.stderr

        p3 = run_py(VALIDATOR, ["--case-json", str(case_json), "--index", str(idx_path), "--out-dir", str(out_dir)])
        assert p3.returncode == 0, p3.stdout + p3.stderr

        valid_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_json), "--index", str(idx_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative test '{name}' unexpectedly passed: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG-ID"))
        expect_fail("N2_stub_deliverable", lambda d: d["deliverable"].__setitem__("text", "Outline only."))
        expect_fail("N3_placeholder_todo", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + "\nTODO fill table."))
        expect_fail("N4_invented_number", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + "\nExtra rate was 99.9% (P = 0.0001)."))
        expect_fail("N5_fabricated_doi", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + "\nSee 10.9999/fake.doi.2026."))
        expect_fail("N6_fabricated_author_year", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + "\nConfirmed by (Hallucinator, 2025)."))
        expect_fail("N7_broken_locked_span", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"].replace("ISO-9001", "ISO-14001")))
        expect_fail("N8_causal_overclaim", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + "\nThis definitively proves causation."))
        expect_fail("N9_unknown_material_id", lambda d: d["evidence_map"][0].__setitem__("material_id", "materials/nonexistent.md"))

        print("ALL challenge-308a6fdc TESTS PASSED (Harbor + Positive + 9 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
