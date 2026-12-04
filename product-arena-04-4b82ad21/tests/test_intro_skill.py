#!/usr/bin/env python3
"""
Unit, >=11 negative integrity, and Harbor compliance tests for product-arena-04-4b82ad21.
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
    for s in ("config-schema.json", "output-schema.json", "cliche-and-structure-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/product-arena-04-4b82ad21")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-INTRO-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "references": [
                {"ref_id": "ref_a", "title": "Lexical Graph Matching", "year": 2021, "limitation": "Fails under alias drift"},
                {"ref_id": "ref_b", "title": "Homophily GNN Alignment", "year": 2023, "limitation": "Degrades under degree skew"},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Write Introduction and Related Work grounded in supplied refs and method notes.", encoding="utf-8")
        (in_dir / "notes.md").write_text(
            "In recent years, graph alignment has attracted widespread attention.\n"
            "Our method in Section 3.1 achieves +4.2 Hits@1 in Table 2.\n",
            encoding="utf-8",
        )

        audit_path = tmp / "intro_audit.json"
        p = run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)])
        assert p.returncode == 0, p.stderr
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        assert audit["supplied_ref_count"] == 2
        assert len(audit["cliches_detected_in_input_draft"]) >= 1
        assert any(a["anchor"] == "Table 2" for a in audit["method_and_result_anchors"])

        valid_result = {
            "case_id": "SYN-INTRO-UNIT",
            "status": "success",
            "status_reason": "Drafted cliché-free Introduction and grouped Related Work backed by supplied refs and Table 2.",
            "result": {
                "draft_sections": {
                    "introduction_text": "Schema drift breaks entity alignment when labels are sparse. In Section 3.1 we propose residual propagation verified in Table 2.",
                    "related_work_text": "Prior work splits into lexical matchers (ref_a) and homophily GNNs (ref_b), each failing under distinct regimes.",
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
                        "comparison_dimension": "alias_robustness",
                        "ref_ids": ["ref_a"],
                        "tradeoffs_and_limitations": "Zero training cost, fails under alias drift.",
                    },
                    {
                        "group_id": "G2",
                        "theme_label": "GNN Matchers",
                        "comparison_dimension": "degree_sensitivity",
                        "ref_ids": ["ref_b"],
                        "tradeoffs_and_limitations": "Models neighborhood structure, degrades under degree skew.",
                    },
                ],
                "research_gaps": [
                    {
                        "gap_id": "GAP-1",
                        "gap_statement": "Neither group preserves accuracy under combined alias drift and degree skew.",
                        "basis_type": "shared_limitation",
                        "supporting_ref_ids": ["ref_a", "ref_b"],
                        "how_this_work_addresses": "Section 3.1 introduces degree-normalized residual propagation.",
                    }
                ],
                "contributions": [
                    {
                        "contrib_id": "C1",
                        "claim": "Residual propagation improves alignment accuracy.",
                        "method_or_result_anchor": "Section 3.1, Table 2",
                        "anchor_verified_in_source": True,
                    }
                ],
                "citation_coverage_audit": {
                    "supplied_ref_count": 2,
                    "cited_ref_ids": ["ref_a", "ref_b"],
                    "uncited_key_refs": [],
                    "unverified_or_hallucinated_refs": [],
                },
            },
            "evidence": [
                {
                    "element_id": "EV1",
                    "source_document_id": "notes.md",
                    "locator": "L2",
                    "verbatim_excerpt": "Our method in Section 3.1 achieves +4.2 Hits@1 in Table 2.",
                }
            ],
            "uncertainties": [],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "done"))
        expect_fail("N3_cliche_en", lambda d: d["result"]["draft_sections"].__setitem__("introduction_text", "In recent years, GNNs has attracted widespread attention."))
        expect_fail("N4_cliche_zh", lambda d: d["result"]["draft_sections"].__setitem__("introduction_text", "近年来图对齐受到了广泛关注。"))
        expect_fail("N5_missing_comparison_dimension", lambda d: d["result"]["related_work_groups"][0].__setitem__("comparison_dimension", ""))
        expect_fail("N6_gap_without_supporting_refs", lambda d: d["result"]["research_gaps"][0].__setitem__("supporting_ref_ids", []))
        expect_fail("N7_bad_gap_basis", lambda d: d["result"]["research_gaps"][0].__setitem__("basis_type", "guess"))
        expect_fail("N8_hallucinated_citation_key", lambda d: d["result"]["citation_coverage_audit"]["cited_ref_ids"].append("fake_ref_999"))
        expect_fail("N9_unverified_contrib_success", lambda d: d["result"]["contributions"][0].__setitem__("anchor_verified_in_source", False))
        expect_fail("N10_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated sentence xyz"))
        expect_fail("N11_placeholder_text", lambda d: d.__setitem__("status_reason", "TBD polish background"))

        print("ALL product-arena-04-4b82ad21 TESTS PASSED (Harbor + Positive + 11 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
