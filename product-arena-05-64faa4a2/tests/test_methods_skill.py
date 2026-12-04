#!/usr/bin/env python3
"""
Unit, >=10 negative integrity, and Harbor compliance tests for product-arena-05-64faa4a2.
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
VALIDATOR = SKILL_DIR / "scripts" / "validate_methods_output.py"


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

    fm_match = re.match(r"^---\n(.*?)\n---", (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"), re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "element-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/product-arena-05-64faa4a2")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-METH-UNIT",
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "methods_draft_md": {"type": "path", "required": True, "value": "methods_draft.md"},
            },
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Draft Methods & Experiments from local config, log, and notes.", encoding="utf-8")
        (in_dir / "config.yaml").write_text("learning_rate: 1e-4\nbatch_size: 16\nepochs: 50\nseed: 2025\n", encoding="utf-8")
        (in_dir / "train.log").write_text("PyTorch 2.3.1 on 1x NVIDIA A100 40GB\nrepeat_count: 3\nsplit: 70/15/15\n", encoding="utf-8")
        (in_dir / "notes.md").write_text("Earlier draft mentioned batch_size = 32.\n", encoding="utf-8")

        ext_path = tmp / "extracted_facts.json"
        p = run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(ext_path)])
        assert p.returncode == 0, p.stderr
        ext = json.loads(ext_path.read_text(encoding="utf-8"))
        assert len(ext["conflicts"]) == 1
        assert ext["conflicts"][0]["parameter"] == "batch_size"

        (out_dir / "methods_draft.md").write_text("# Methods\nTrained for 50 epochs with lr=1e-4.\n", encoding="utf-8")
        valid_result = {
            "case_id": "SYN-METH-UNIT",
            "status": "partial",
            "status_reason": "Extracted 6 elements; batch_size conflict (16 vs 32) flagged for author confirmation.",
            "result": {
                "draft_section": {"format": "markdown", "text": "# Methods\nTrained for 50 epochs.", "output_file": "methods_draft.md"},
                "method_steps": [
                    {
                        "step_id": "S1",
                        "operation": "Split dataset 70/15/15 and train model",
                        "inputs": "Raw dataset",
                        "outputs": "Trained weights",
                        "stop_or_decision_condition": "Stop at epoch 50",
                        "source_locator": "config.yaml:L3",
                    }
                ],
                "experimental_setup": {
                    "train": "50 epochs, lr=1e-4",
                    "validation": "Val split selection",
                    "test": "Held-out test split",
                    "environment": "PyTorch 2.3.1, 1x NVIDIA A100 40GB",
                    "seeds_and_repeats": "seed=2025, repeat_count=3",
                },
                "parameters": [
                    {
                        "name": "learning_rate",
                        "value": "1e-4",
                        "unit": "dimensionless",
                        "target_component": "optimizer",
                        "source_file": "config.yaml",
                        "locator": "L1",
                        "verification_status": "verified_from_source",
                    },
                    {
                        "name": "batch_size",
                        "value": "16 vs 32",
                        "unit": "samples",
                        "target_component": "dataloader",
                        "source_file": "config.yaml",
                        "locator": "L2",
                        "verification_status": "conflict_detected",
                    },
                ],
                "datasets_and_splits": [{"dataset_name": "SynSet", "split_scheme": "70/15/15"}],
                "baselines_and_controls": [{"baseline_name": "SynBase", "equal_budget_status": "matched"}],
                "reproducibility_and_limitations": {
                    "reproducibility_checklist": {"env": "PyTorch 2.3.1"},
                    "limitations": [{"failure_scenario": "Fails on sequence lengths > 512 due to fixed window truncation."}],
                },
                "conflicts_and_gaps": [
                    {"conflict_type": "cross_file_value_conflict", "parameter": "batch_size", "details": "16 in config.yaml vs 32 in notes.md"}
                ],
                "author_confirmation_items": [
                    {"item_id": "AC-1", "question": "Confirm batch_size (16 vs 32)", "manual_review_target": "config.yaml:L2"}
                ],
            },
            "evidence": [
                {
                    "element_id": "EV1",
                    "source_document_id": "config.yaml",
                    "locator": "L1",
                    "verbatim_excerpt": "learning_rate: 1e-4",
                }
            ],
            "uncertainties": [
                {"issue_type": "cross_file_value_conflict", "description": "batch_size 16 vs 32", "manual_review_target": "config.yaml:L2"}
            ],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--extracted-json", str(ext_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--extracted-json", str(ext_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "finished"))
        expect_fail("N3_success_despite_conflict", lambda d: d.__setitem__("status", "success"))
        expect_fail("N4_dropped_conflict", lambda d: d["result"].__setitem__("conflicts_and_gaps", []))
        expect_fail("N5_empty_author_confirm", lambda d: d["result"].__setitem__("author_confirmation_items", []))
        expect_fail("N6_missing_test_separation", lambda d: d["result"]["experimental_setup"].pop("test"))
        expect_fail("N7_bad_param_status", lambda d: d["result"]["parameters"][0].__setitem__("verification_status", "guessed"))
        expect_fail("N8_generic_limitation", lambda d: d["result"]["reproducibility_and_limitations"]["limitations"][0].__setitem__("failure_scenario", "Future work will improve performance."))
        expect_fail("N9_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Nonexistent fabricated line xyz"))
        expect_fail("N10_placeholder_text", lambda d: d.__setitem__("status_reason", "TODO confirm seed"))
        expect_fail("N11_missing_draft_file", lambda d: d["result"]["draft_section"].__setitem__("output_file", "missing.md"))

        print("ALL product-arena-05-64faa4a2 TESTS PASSED (Harbor + Positive + 11 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
