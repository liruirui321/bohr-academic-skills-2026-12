#!/usr/bin/env python3
"""
Unit, comparison-matrix, fatal-vs-warning negative checks, and Harbor compliance
tests for product-arena-04-4b82ad21 V2.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_intro_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
AUDITOR = SKILL_DIR / "scripts" / "audit_intro_materials.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_intro_output.py"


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

    skill_lines = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8").splitlines()
    assert 100 <= len(skill_lines) <= 200, f"SKILL.md lines={len(skill_lines)} outside 100..200"
    fm_match = re.match(r"^---\n(.*?)\n---", "\n".join(skill_lines), re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "cliche-and-structure-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/product-arena-04-4b82ad21")


def test_matrix_and_validator() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-INTRO-V2",
            "output_contract": {
                "case_id": "preserve",
                "deliverable": "introduction and related work",
                "result_json": {"type": "path", "required": True, "value": "result.json"},
            },
            "references": [
                {"ref_id": "ref_a", "title": "Lexical Graph Matching", "year": 2021, "dataset": "DBP15K", "metric": "Hits@1", "limitation": "Fails under alias drift"},
                {"ref_id": "ref_b", "title": "Homophily GNN Alignment", "year": 2023, "dataset": "DWY100K", "metric": "MRR", "limitation": "Degrades under degree skew"},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Write Introduction and Related Work grounded in supplied refs and method notes.", encoding="utf-8")
        (in_dir / "notes.md").write_text(
            "In recent years, graph alignment has attracted widespread attention.\n"
            "Our method in Section 3.1 achieves +4.2% Hits@1 in Table 2.\n",
            encoding="utf-8",
        )

        # Auto-discovery from cwd + skeleton + emit-result generation
        audit_path = work_dir / "intro_audit.json"
        p = run_py(AUDITOR, ["--out", str(audit_path), "--skeleton-out", str(work_dir), "--emit-result", "--out-dir", str(out_dir)], cwd=tmp)
        assert p.returncode == 0, p.stderr
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        assert audit["supplied_ref_count"] == 2
        assert len(audit["related_work_comparison_matrix"]) == 2
        assert len(audit["gap_to_contribution_traceability"]) == 2
        assert len(audit["cliches_detected_in_input_draft"]) >= 1
        assert any(a["anchor"] == "Table 2" for a in audit["method_and_result_anchors"])
        assert (work_dir / "intro_skeleton.json").exists()
        assert (out_dir / "result.json").exists()
        assert (out_dir / "intro_and_related_work.md").exists()
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)]).returncode == 0

        valid_result = {
            "case_id": "SYN-INTRO-V2",
            "status": "success",
            "status_reason": "Drafted cliché-free Introduction and grouped Related Work backed by supplied refs and Table 2.",
            "deliverable": {
                "introduction_text": "Schema drift breaks entity alignment when labels are sparse. In Section 3.1 we propose residual propagation achieving +4.2% Hits@1 in Table 2.",
                "related_work_text": "Prior work splits into lexical matchers (ref_a) on DBP15K and homophily GNNs (ref_b) on DWY100K.",
            },
            "result": {
                "draft_sections": {
                    "introduction_text": "Schema drift breaks entity alignment when labels are sparse. In Section 3.1 we propose residual propagation achieving +4.2% Hits@1 in Table 2.",
                    "related_work_text": "Prior work splits into lexical matchers (ref_a) on DBP15K and homophily GNNs (ref_b) on DWY100K.",
                },
                "research_background": {
                    "problem_statement": "Sparse labels and schema drift break cross-graph alignment.",
                    "technical_constraints": "Surface aliases invalidate string heuristics while degree skew breaks homophily.",
                    "why_now": "Heterogeneous graphs expose both bottlenecks simultaneously.",
                },
                "related_work_groups": [
                    {
                        "group_id": "G1",
                        "theme_label": "Lexical Matchers",
                        "comparison_dimension": "problem_setting, method_route, dataset, metric, limitation",
                        "ref_ids": ["ref_a"],
                        "tradeoffs_and_limitations": "Fails under alias drift.",
                    },
                    {
                        "group_id": "G2",
                        "theme_label": "Homophily GNNs",
                        "comparison_dimension": "problem_setting, method_route, dataset, metric, limitation",
                        "ref_ids": ["ref_b"],
                        "tradeoffs_and_limitations": "Degrades under degree skew.",
                    },
                ],
                "research_gaps": [
                    {
                        "gap_id": "GAP1",
                        "basis_type": "shared_limitation",
                        "supporting_ref_ids": ["ref_a", "ref_b"],
                        "gap_statement": "Neither route handles alias drift and degree skew jointly.",
                        "how_this_work_addresses": "Residual propagation in Section 3.1 combines structural and lexical signals.",
                    }
                ],
                "contributions": [
                    {
                        "contrib_id": "C1",
                        "claim": "Residual propagation achieves +4.2% Hits@1 in Table 2.",
                        "method_or_result_anchor": "Table 2",
                        "anchor_verified_in_source": True,
                    }
                ],
                "citation_coverage_audit": {
                    "cited_ref_ids": ["ref_a", "ref_b"],
                    "unverified_or_hallucinated_refs": [],
                },
            },
            "evidence": [
                {
                    "element_id": "EV1",
                    "source_document_id": "notes.md",
                    "locator": "L2",
                    "verbatim_excerpt": "Our method in Section 3.1 achieves +4.2% Hits@1 in Table 2.",
                }
            ],
            "uncertainties": [],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        vrep = json.loads(vp.stdout)
        assert vrep["valid"] is True and vrep["errors"] == [] and vrep["warnings"] == [], vrep

        def expect_fatal(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Fatal check '{name}' returned 0 unexpectedly: {v.stdout}"

        expect_fatal("F1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fatal("F2_placeholder", lambda d: d["result"]["draft_sections"].__setitem__("introduction_text", "TODO write intro"))
        expect_fatal("F3_empty_deliverable", lambda d: [d.pop(k, None) for k in ("result", "deliverable")])

        def expect_warning(name: str, mutator) -> None:
            w = json.loads(json.dumps(valid_result))
            mutator(w)
            (out_dir / "result.json").write_text(json.dumps(w, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 0, f"Warning check '{name}' deadlocked: {v.stdout}"
            assert len(json.loads(v.stdout)["warnings"]) > 0, f"Warning check '{name}' produced no warning"

        expect_warning("W1_cliche_opener", lambda d: d["result"]["draft_sections"].__setitem__("introduction_text", "近年来受到广泛关注。"))
        expect_warning("W2_chronological_list", lambda d: d["result"]["draft_sections"].__setitem__("related_work_text", "In 2019, A did X. In 2020, B did Y. In 2021, C did Z."))
        expect_warning("W3_hallucinated_ref", lambda d: d["result"]["citation_coverage_audit"]["cited_ref_ids"].append("fake_ref"))
        expect_warning("W4_numeric_drift", lambda d: d["result"]["draft_sections"].__setitem__("introduction_text", "Achieves +99.9% accuracy."))
        expect_warning("W5_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Invented quote"))

        print("ALL product-arena-04-4b82ad21 V2 TESTS PASSED")


if __name__ == "__main__":
    test_harbor_compliance()
    test_matrix_and_validator()
