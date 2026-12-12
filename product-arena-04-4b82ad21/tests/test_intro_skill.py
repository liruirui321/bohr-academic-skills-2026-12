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
    assert 55 <= len(sm_lines) <= 82, f"SKILL.md lines={len(sm_lines)} outside 55..82"
    assert sm_bytes <= 5400, f"SKILL.md bytes={sm_bytes} > 5400"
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
        expect_fatal("F6_hallucinated_arbitrary_bracket_key", lambda d: d["result"]["draft_sections"].__setitem__("introduction_text", "Prior work [MISSING_KEY] and [wang2023sparse] fail."))
        expect_fatal("F7_hallucinated_author_year_nonempty_lib", lambda d: d["result"]["draft_sections"].__setitem__("related_work_text", "Contrastingly (FakeAuthor, 2025) claims accuracy."))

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


def test_resilient_path_discovery_and_json_bib() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        (in_dir / "refs.json").write_text(
            json.dumps([
                {"id": "clin_1", "title": "Cohort Study on Survival", "year": 2022, "method_route": "Clinical cohort analysis", "limitation": "Single-center sample"},
                {"id": "sim_1", "title": "Mechanistic Kinetic PDE", "year": 2023, "method_route": "Mechanistic PDE simulation", "limitation": "High compute cost"},
            ]),
            encoding="utf-8",
        )
        (in_dir / "notes.md").write_text("Section 3.1 presents hybrid calibration with Table 1 metrics.", encoding="utf-8")
        audit_p = tmp / "work" / "intro_audit.json"
        # Even when passing non-existent /nonexistent_input, falls back cleanly to ./input
        p = run_py(AUDITOR, ["--input-dir", "/nonexistent_input_dir_xyz", "--out", str(audit_p)], cwd=tmp)
        assert p.returncode == 0, p.stderr
        audit = json.loads(audit_p.read_text(encoding="utf-8"))
        assert audit["supplied_ref_count"] == 2
        assert len(audit["thematic_route_clusters"]) >= 2
        assert audit["status"] == "success"


def test_w11_regressions_empty_lib_cite_sentence_pct_doi_and_gap_link() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        in_dir.mkdir(); work_dir.mkdir(); out_dir.mkdir()
        case_p = in_dir / "case.json"
        case_p.write_text(json.dumps({"case_id": "W11-REG-INTRO"}), encoding="utf-8")
        # Trap draft with fake DOI and [R99] while library is empty
        (in_dir / "draft_intro.md").write_text("See doi:10.9999/fake.2025.999 and [R99].", encoding="utf-8")
        audit_p = work_dir / "audit.json"
        assert run_py(AUDITOR, ["--input-dir", str(in_dir), "--out", str(audit_p)]).returncode == 0

        # 1. Empty library + inline [R99] or (Smith, 2024) MUST fail (exit 1)
        bad_empty = {
            "case_id": "W11-REG-INTRO",
            "status": "partial",
            "status_reason": "Empty library",
            "result": {
                "draft_sections": {"introduction_text": "Claim [R99] (Smith, 2024).", "related_work_text": "None."},
                "research_background": {"problem_statement": "P", "technical_constraints": "C", "why_now": "W"},
                "related_work_groups": [{"group_id": "G1", "theme_label": "Empty", "comparison_dimension": "none", "ref_ids": ["none_supplied"], "tradeoffs_and_limitations": "N/A"}],
                "research_gaps": [{"gap_id": "G1", "gap_statement": "Gap", "basis_type": "author_judgment", "supporting_ref_ids": [], "how_this_work_addresses": ""}],
                "contributions": [{"contrib_id": "C1", "claim": "Claim", "method_or_result_anchor": "Section 1", "anchor_verified_in_source": True}],
                "citation_coverage_audit": {"supplied_ref_count": 0, "cited_ref_ids": [], "uncited_key_refs": [], "unverified_or_hallucinated_refs": []},
            },
            "evidence": [],
            "uncertainties": [],
        }
        (out_dir / "result.json").write_text(json.dumps(bad_empty), encoding="utf-8")
        v1 = run_py(VALIDATOR, ["--case-json", str(case_p), "--audit-json", str(audit_p), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert v1.returncode == 1
        assert any("R99" in e for e in json.loads(v1.stdout)["errors"])

        # 2. Valid citation-free prose, but sentence-final 45%., trap-draft DOI, and empty how_this_work_addresses MUST warn
        warn_res = json.loads(json.dumps(bad_empty))
        warn_res["result"]["draft_sections"]["introduction_text"] = "Accuracy reached 45%. See doi:10.9999/fake.2025.999."
        (out_dir / "result.json").write_text(json.dumps(warn_res), encoding="utf-8")
        v2 = run_py(VALIDATOR, ["--case-json", str(case_p), "--audit-json", str(audit_p), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert v2.returncode == 0
        w_blob = " ".join(json.loads(v2.stdout)["warnings"])
        assert "45%" in w_blob and "10.9999/fake.2025.999" in w_blob and "how_this_work_addresses" in w_blob, w_blob


def test_adversarial_dotfiles_corrupt_json_and_emit() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        # 1. Dotfile-only input/ falls back to materials/, ignoring .DS_Store & ._bad.bib
        (tmp / "input").mkdir()
        (tmp / "input" / ".DS_Store").write_bytes(b"\x00\xff")
        (tmp / "input" / "._bad.bib").write_text("@article{ghost, title={Ghost}}", encoding="utf-8")
        mat = tmp / "materials"
        mat.mkdir()
        (mat / "case.json").write_text(json.dumps({
            "case_id": "ADV-INTRO-04",
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "draft_md": {"type": "path", "required": True, "value": "intro_and_related_work.md"},
            },
        }), encoding="utf-8")
        (mat / "refs.bib").write_text(
            '@string{jcat = "J. Catal."}\n'
            '@article{lin2024, author={Lin, A.}, title={Catalytic {Cu$_{2}$O} Surfaces}, journal=jcat, year={2024}, method={Neural GNN}, limitation={Fails above 400 K}}\n'
            '@article{chen2023, author={Chen, B.}, title={Rule-Based Screening}, journal={Chem. Eng.}, year={2023}, method={Lexical heuristic}, limitation={Misses multi-site steps}}\n',
            encoding="utf-8",
        )
        (mat / "method.md").write_text("Section 2.1 and Table 1 validate multi-site kinetics.\n", encoding="utf-8")
        p = run_py(AUDITOR, ["--emit-result", "--out", str(tmp / "work" / "intro_audit.json"), "--out-dir", str(tmp / "output")], cwd=tmp)
        assert p.returncode == 0, p.stderr
        aud = json.loads((tmp / "work" / "intro_audit.json").read_text(encoding="utf-8"))
        assert aud["status"] == "success" and aud["supplied_ref_count"] == 2
        assert aud["supplied_references"][0]["venue"] == "J. Catal."
        assert (tmp / "output" / "intro_and_related_work.md").is_file()
        vp = run_py(VALIDATOR, ["--case-json", str(mat / "case.json"), "--audit-json", str(tmp / "work" / "intro_audit.json"), "--out-dir", str(tmp / "output"), "--input-dir", str(mat)])
        assert vp.returncode == 0 and json.loads(vp.stdout)["valid"] is True

        # 2. Empty dir + corrupt case.json -> status == 'failed', no crash
        bad_d = tmp / "bad_d"
        bad_d.mkdir()
        (bad_d / "case.json").write_text("{corrupt", encoding="utf-8")
        p2 = run_py(AUDITOR, ["--input-dir", str(bad_d), "--out", str(tmp / "bad_aud.json")])
        assert p2.returncode == 0
        assert json.loads((tmp / "bad_aud.json").read_text(encoding="utf-8"))["status"] == "failed"

        # 3. Truly empty dir -> status == 'cannot_determine'
        empty_d = tmp / "empty_d"
        empty_d.mkdir()
        p3 = run_py(AUDITOR, ["--input-dir", str(empty_d), "--out", str(tmp / "empty_aud.json")])
        assert p3.returncode == 0
        assert json.loads((tmp / "empty_aud.json").read_text(encoding="utf-8"))["status"] == "cannot_determine"

        # 4. Plural cliche + arbitrary bracket dangling keys in input draft -> caught cleanly as partial
        trap_d = tmp / "trap_d"
        trap_d.mkdir()
        (trap_d / "case.json").write_text(json.dumps({"case_id": "TRAP-04", "references": [{"ref_id": "ok2024", "title": "OK", "authors": "Ok, A.", "year": 2024}]}), encoding="utf-8")
        (trap_d / "draft_intro.md").write_text("In recent years, graph models have attracted widespread attention [MISSING_KEY] and [wang2023sparse] in [2024].\n", encoding="utf-8")
        p4 = run_py(AUDITOR, ["--input-dir", str(trap_d), "--out", str(tmp / "trap_aud.json")])
        assert p4.returncode == 0
        t_aud = json.loads((tmp / "trap_aud.json").read_text(encoding="utf-8"))
        assert t_aud["status"] == "partial"
        assert len(t_aud["cliches_detected_in_input_draft"]) >= 1
        assert {"MISSING_KEY", "wang2023sparse"}.issubset(set(t_aud["dangling_keys_in_input_draft"]))
        assert "2024" not in t_aud["dangling_keys_in_input_draft"]


if __name__ == "__main__":
    test_harbor_compliance()
    test_cars_matrix_and_validator()
    test_bib_comment_and_draft_bracket_audit()
    test_resilient_path_discovery_and_json_bib()
    test_w11_regressions_empty_lib_cite_sentence_pct_doi_and_gap_link()
    test_adversarial_dotfiles_corrupt_json_and_emit()
    print("ALL product-arena-04-4b82ad21 TESTS PASSED")
