#!/usr/bin/env python3
"""
Unit, CARS/matrix/laundry-list/superlative, fatal-vs-warning negative checks,
and Harbor compliance tests for product-arena-04-4b82ad21.
Run: PYTHONDONTWRITEBYTECODE=1 pytest -q tests/test_intro_skill.py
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
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    assert 1 <= len(files) <= 50, f"File count out of range: {len(files)}"
    total_bytes = 0
    for f in files:
        assert not f.is_symlink(), f"Symlink forbidden: {f}"
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert not rel.endswith((".pyc", ".log", ".pdf", ".docx")), f"Forbidden: {rel}"
        sz = f.stat().st_size
        assert sz <= 500 * 1024, f"File > 500KB: {rel}"
        total_bytes += sz
        f.read_text(encoding="utf-8")
    assert total_bytes <= 2 * 1024 * 1024, f"Total > 2MB: {total_bytes}"

    sm_txt = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    sm_lines = sm_txt.splitlines()
    sm_bytes = len(sm_txt.encode("utf-8"))
    assert 65 <= len(sm_lines) <= 82, f"SKILL.md lines={len(sm_lines)} outside 65..82"
    assert sm_bytes <= 5800, f"SKILL.md bytes={sm_bytes} > 5800"
    fm_match = re.match(r"^---\n(.*?)\n---", sm_txt, re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "cliche-and-structure-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/product-arena-04-4b82ad21")


def test_cars_matrix_and_validator() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-INTRO-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "references": [
                {
                    "ref_id": "ref_a",
                    "title": "Lexical Graph Matching",
                    "year": 2021,
                    "problem_setting": "Zero-shot entity alignment",
                    "method_route": "Lexical string matching",
                    "dataset": "DBP15K",
                    "metric": "Hits@1",
                    "limitation": "Fails under alias drift",
                },
                {
                    "ref_id": "ref_b",
                    "title": "Homophily GNN Alignment",
                    "year": 2023,
                    "problem_setting": "Structural graph alignment",
                    "method_route": "Homophily graph neural network",
                    "dataset": "DWY100K",
                    "metric": "MRR",
                    "limitation": "Degrades under degree skew",
                },
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Write Introduction and Related Work grounded in supplied refs and method notes.", encoding="utf-8")
        (in_dir / "draft_notes.md").write_text(
            "In recent years, graph alignment has attracted widespread attention.\n"
            "Smith (2020) proposed X. Lee (2021) developed Y. Wang (2022) studied Z.\n"
            "This is the first-ever solution in history.\n"
            "Our method in Section 3.1 achieves +4.2% Hits@1 in Table 2.\n",
            encoding="utf-8",
        )

        audit_path = work_dir / "intro_audit.json"
        p = run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_path)], cwd=work_dir)
        assert p.returncode == 0, p.stderr
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        assert audit["status"] == "success"
        assert audit["supplied_ref_count"] == 2
        assert len(audit["related_work_comparison_matrix"]) == 2
        assert len(audit["thematic_route_clusters"]) == 2
        assert len(audit["gap_to_contribution_traceability"]) == 2
        assert len(audit["cliches_detected_in_input_draft"]) >= 1
        assert len(audit["laundry_list_risk_in_draft"]) >= 1
        assert len(audit["unsupported_superlatives_in_draft"]) >= 1
        assert any(a["anchor"] == "Table 2" for a in audit["method_and_result_anchors"])

        valid_result = {
            "case_id": "SYN-INTRO-UNIT",
            "status": "success",
            "status_reason": "Drafted cliché-free CARS Introduction and multi-axis Related Work backed by supplied refs and Table 2.",
            "result": {
                "draft_sections": {
                    "introduction_text": "Schema drift breaks entity alignment when labels are sparse. In Section 3.1 we propose residual propagation achieving +4.2% Hits@1 in Table 2.",
                    "related_work_text": "Prior work splits by methodological axis: lexical matchers (ref_a) on DBP15K fail under alias drift, whereas homophily GNNs (ref_b) on DWY100K degrade under degree skew.",
                },
                "cars_move_coverage": {"move_1_territory": True, "move_2_niche": True, "move_3_occupying": True},
                "research_background": {
                    "problem_statement": "Sparse labels and schema drift break cross-graph alignment.",
                    "technical_constraints": "Surface aliases invalidate string heuristics while degree skew breaks homophily.",
                    "why_now": "Heterogeneous graphs expose both bottlenecks simultaneously.",
                },
                "related_work_groups": [
                    {
                        "group_id": "G1",
                        "theme_label": "Lexical / Rule-Based Axis",
                        "comparison_dimension": "problem_setting, method_route, dataset_or_domain, evaluation_metric, limitation",
                        "ref_ids": ["ref_a"],
                        "tradeoffs_and_limitations": "Zero training cost, fails under alias drift.",
                    },
                    {
                        "group_id": "G2",
                        "theme_label": "Neural / Representation Learning Axis",
                        "comparison_dimension": "problem_setting, method_route, dataset_or_domain, evaluation_metric, limitation",
                        "ref_ids": ["ref_b"],
                        "tradeoffs_and_limitations": "Models neighborhood structure, degrades under degree skew.",
                    },
                ],
                "related_work_comparison_matrix": audit["related_work_comparison_matrix"],
                "research_gaps": [
                    {
                        "gap_id": "GAP-1",
                        "gap_statement": "Neither route preserves accuracy under combined alias drift and degree skew.",
                        "basis_type": "shared_limitation",
                        "supporting_ref_ids": ["ref_a", "ref_b"],
                        "how_this_work_addresses": "Section 3.1 introduces degree-normalized residual propagation.",
                    }
                ],
                "contributions": [
                    {
                        "contrib_id": "C1",
                        "claim": "Residual propagation achieves +4.2% Hits@1 in Table 2.",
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
                    "source_document_id": "draft_notes.md",
                    "locator": "L4",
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
        expect_fatal("F4_hallucinated_ref", lambda d: d["result"]["citation_coverage_audit"]["cited_ref_ids"].append("fake_ref_999"))
        expect_fatal("F5_hallucinated_inline_bracket_ref", lambda d: d["result"]["draft_sections"].__setitem__("introduction_text", "We present a framework [R99] in Section 3.1."))

        def expect_warning(name: str, mutator) -> None:
            w = json.loads(json.dumps(valid_result))
            mutator(w)
            (out_dir / "result.json").write_text(json.dumps(w, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 0, f"Warning check '{name}' deadlocked: {v.stdout}"
            assert len(json.loads(v.stdout)["warnings"]) > 0, f"Warning check '{name}' produced no warning"

        expect_warning("W1_cliche_opener", lambda d: d["result"]["draft_sections"].__setitem__("introduction_text", "近年来受到广泛关注。"))
        expect_warning("W2_chrono_laundry_list", lambda d: d["result"]["draft_sections"].__setitem__("related_work_text", "In 2019, A did X. In 2020, B did Y."))
        expect_warning("W3_author_laundry_list", lambda d: d["result"]["draft_sections"].__setitem__("related_work_text", "Author A proposed X. Author B developed Y. Author C studied Z."))
        expect_warning("W3b_multiword_author_year_list", lambda d: d["result"]["draft_sections"].__setitem__("related_work_text", "Author A (2021) proposed X. Author B (2022) used Y. Author C (2023) tested Z."))
        expect_warning("W4_unsupported_superlative", lambda d: d["result"]["draft_sections"].__setitem__("introduction_text", "We present the first-ever solution achieving +4.2% Hits@1."))
        expect_warning("W5_numeric_drift", lambda d: d["result"]["draft_sections"].__setitem__("introduction_text", "Achieves +99.9% accuracy."))
        expect_warning("W6_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Invented quote"))


def test_bib_comment_and_draft_bracket_audit() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        (in_dir / "case.json").write_text(json.dumps({"case_id": "SYN-BIB-TRAP"}), encoding="utf-8")
        (in_dir / "refs.bib").write_text(
            "@comment{\n@article{decoy_fake, title={Decoy}, author={Fake, Z.}, year={2022}}\n}\n"
            "@article{real_ref, title={Real Study}, author={Real, A.}, year={2023}}\n",
            encoding="utf-8",
        )
        (in_dir / "draft_intro.md").write_text(
            "Claims rely on [R99].\n"
            "Author A (2021) proposed X. Author B (2022) used Y. Author C (2023) tested Z.\n",
            encoding="utf-8",
        )
        audit_p = tmp / "audit.json"
        p = run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_p)])
        assert p.returncode == 0, p.stderr
        audit = json.loads(audit_p.read_text(encoding="utf-8"))
        ref_ids = [r["ref_id"] for r in audit["supplied_references"]]
        assert ref_ids == ["real_ref"], ref_ids
        assert "R99" in audit["dangling_keys_in_input_draft"]
        assert len(audit["laundry_list_risk_in_draft"]) >= 1


if __name__ == "__main__":
    test_harbor_compliance()
    test_cars_matrix_and_validator()
    print("ALL product-arena-04-4b82ad21 TESTS PASSED")
