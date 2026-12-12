#!/usr/bin/env python3
"""
V3 unit, negative integrity, non-deadlocking validator, and Harbor compliance tests
for challenge-c050aaed.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_annotation_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
EXTRACTOR = SKILL_DIR / "scripts" / "extract_and_link_annotations.py"
SYNTH = SKILL_DIR / "scripts" / "synthesize_annotations_contract.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_annotation_output.py"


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
        assert not f.is_symlink()
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx"))
        sz = f.stat().st_size
        assert sz <= 500 * 1024
        total_bytes += sz
        f.read_text(encoding="utf-8")
    assert total_bytes <= 2 * 1024 * 1024
    raw_skill = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    slines = raw_skill.splitlines()
    assert 65 <= len(slines) <= 82, f"SKILL.md lines={len(slines)}"
    assert len(raw_skill.encode("utf-8")) <= 5800, f"SKILL.md bytes={len(raw_skill.encode('utf-8'))}"
    assert re.match(r"^---\n.*name:.*\n---", "\n".join(slines), re.DOTALL)
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0] == "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-c050aaed"


def test_multidoc_anchoring_and_non_deadlocking() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        (in_dir / "paper_v2.md").write_text("Synthetic catalyst turnover doubled at 350 K under steady flow.\n", encoding="utf-8")
        (in_dir / "scan_v1.md").write_text("Verify baseline drift at 350 K in reactor B.\n", encoding="utf-8")
        case_payload = {
            "case_id": "SYN-ANN-V2",
            "output_contract": {
                "case_id": "preserve",
                "deliverable": "distilled notes",
                "result_json": {"type": "path", "required": True, "value": "result.json"},
            },
            "annotations": [
                {
                    "annotation_id": "A1",
                    "source_file": "paper_v2.md",
                    "page": 1,
                    "anchor_locator": "page=1;line=1",
                    "annotation_type": "highlight",
                    "color_or_tag": "yellow_finding",
                    "annotated_text": "Synthetic catalyst turnover doubled at 350 K",
                    "topic": "kinetics",
                },
                {
                    "annotation_id": "A2",
                    "source_file": "scan_v1.md",
                    "page": 1,
                    "anchor_locator": "page=1;line=1",
                    "annotation_type": "handwritten_ocr",
                    "color_or_tag": "red_doubt",
                    "annotated_text": "Verify baseline drift at 350 K",
                    "ocr_confidence": 0.61,
                    "topic": "kinetics",
                },
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")

        bundle_path = work_dir / "annotation_bundle.json"
        assert run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(bundle_path)]).returncode == 0
        bun = json.loads(bundle_path.read_text(encoding="utf-8"))
        assert bun["anchor_stats"]["exact_anchor"] == 2
        assert len(bun["multi_doc_synthesis"]["topic_clusters"]) == 1
        assert bun["multi_doc_synthesis"]["topic_clusters"][0]["cross_document"] is True

        assert run_py(SYNTH, ["--bundle-json", str(bundle_path), "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["case_id"] == "SYN-ANN-V2"
        assert "deliverable" in res
        assert len(res["result"]["knowledge_links"]) >= 1
        assert res["result"]["backlink_conservation"]["conserved"] is True

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--bundle-json", str(bundle_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        assert json.loads(vp.stdout)["critical_errors"] == []

        # Advisory warning checks MUST NOT deadlock (exit 0 with warnings)
        warn_res = json.loads(json.dumps(res))
        warn_res["result"]["structured_notes"][0]["source_annotation_ids"] = []
        warn_res["result"]["knowledge_links"][0]["link_rationale"] = "shared keyword"
        (out_dir / "result.json").write_text(json.dumps(warn_res, indent=2), encoding="utf-8")
        vw = run_py(VALIDATOR, ["--case-json", str(case_path), "--bundle-json", str(bundle_path), "--out-dir", str(out_dir)])
        assert vw.returncode == 0 and len(json.loads(vw.stdout)["warnings"]) >= 2

        # Broken asymmetric or dangling backlinks MUST fail (exit 1)
        broken_bl = json.loads(json.dumps(res))
        broken_bl["result"]["structured_notes"][0]["related_notes"].append({"note_id": "N099", "link_id": "L-DAN", "relation": "supports", "direction": "outgoing"})
        (out_dir / "result.json").write_text(json.dumps(broken_bl, indent=2), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--bundle-json", str(bundle_path), "--out-dir", str(out_dir)]).returncode == 1

        asym_bl = json.loads(json.dumps(res))
        asym_bl["result"]["structured_notes"][1]["related_notes"] = []
        (out_dir / "result.json").write_text(json.dumps(asym_bl, indent=2), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--bundle-json", str(bundle_path), "--out-dir", str(out_dir)]).returncode == 1

        # Critical failure checks MUST fail (exit 1)
        bad_res = json.loads(json.dumps(res))
        bad_res["case_id"] = "BAD"
        (out_dir / "result.json").write_text(json.dumps(bad_res, indent=2), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(case_path), "--out-dir", str(out_dir)]).returncode == 1


def test_concept_canonicalization_backlinks_and_contradictions() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        (in_dir / "paper_a_v1.md").write_text(
            "Retrieval-Augmented Generation (RAG) improves factual precision by 18%.\n"
            "We apply dense passage indexing before decoding.\n",
            encoding="utf-8",
        )
        (in_dir / "paper_a_v1_copy.md").write_text(
            "Retrieval-Augmented Generation (RAG) improves factual precision by 18%.\n"
            "We apply dense passage indexing before decoding.\n",
            encoding="utf-8",
        )
        (in_dir / "paper_b_v2.md").write_text(
            "However, knowledge grounded prompting degrades accuracy by 9% under noisy retrieval.\n",
            encoding="utf-8",
        )
        case_payload = {
            "case_id": "ADV-ANN-CANON",
            "concept_aliases": {"retrieval_augmented_generation": ["RAG", "knowledge grounded prompting"]},
            "annotations": [
                {
                    "annotation_id": "A1",
                    "source_file": "paper_a_v1.md",
                    "page": 1,
                    "annotation_type": "highlight",
                    "color_or_tag": "yellow_finding",
                    "annotated_text": "Retrieval-Augmented Generation (RAG) improves factual precision by 18%.",
                    "topic": "RAG",
                },
                {
                    "annotation_id": "A1_DUP",
                    "source_file": "paper_a_v1_copy.md",
                    "page": 1,
                    "annotation_type": "highlight",
                    "color_or_tag": "yellow_finding",
                    "annotated_text": "Retrieval-Augmented Generation (RAG) improves factual precision by 18%.",
                    "topic": "Retrieval-Augmented Generation",
                },
                {
                    "annotation_id": "A2",
                    "source_file": "paper_a_v1.md",
                    "page": 1,
                    "annotation_type": "underline",
                    "color_or_tag": "blue_method",
                    "annotated_text": "We apply dense passage indexing before decoding.",
                    "topic": "retrieval_augmented_generation",
                },
                {
                    "annotation_id": "A3",
                    "source_file": "paper_b_v2.md",
                    "page": 1,
                    "annotation_type": "margin_note",
                    "color_or_tag": "red_doubt",
                    "annotated_text": "However, knowledge grounded prompting degrades accuracy by 9% under noisy retrieval.",
                    "topic": "knowledge grounded prompting",
                },
                {
                    "annotation_id": "A4_UNGROUNDED",
                    "source_file": "paper_b_v2.md",
                    "page": 1,
                    "annotation_type": "highlight",
                    "color_or_tag": "green_claim",
                    "annotated_text": "Fabricated quote not appearing in any document whatsoever.",
                    "topic": "RAG",
                },
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case_payload, indent=2), encoding="utf-8")

        bundle_path = work_dir / "bundle.json"
        assert run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(bundle_path)]).returncode == 0
        assert run_py(SYNTH, ["--bundle-json", str(bundle_path), "--out-dir", str(out_dir)]).returncode == 0

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        body = res["result"]
        assert res["status"] == "partial"
        assert len(body["duplicate_groups"]) == 1
        assert len(body["canonical_concepts"]) == 1
        assert body["canonical_concepts"][0]["canonical_concept"] == "retrieval_augmented_generation"
        assert list(body["retrieval_index"]["by_topic"].keys()) == ["retrieval_augmented_generation"]
        cats = {n["note_category"] for n in body["structured_notes"]}
        assert {"empirical_finding", "method", "limitation"}.issubset(cats)
        assert body["backlink_conservation"]["conserved"] is True
        assert len(body["contradictions_and_evolutions"]) >= 1
        assert any(u["issue_type"] == "unanchored_quote" for u in res["uncertainties"])


def test_missing_case_json_discovery() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "work").mkdir()
        (tmp / "output").mkdir()
        (tmp / "input" / "notes.md").write_text("==Key empirical takeaway in section 2==\n> Margin comment about sample bias\n", encoding="utf-8")
        assert run_py(EXTRACTOR, ["--out", str(tmp / "work" / "bundle.json")], cwd=tmp).returncode == 0
        assert run_py(SYNTH, ["--bundle-json", str(tmp / "work" / "bundle.json"), "--out-dir", str(tmp / "output")], cwd=tmp).returncode == 0
        assert run_py(VALIDATOR, ["--out-dir", str(tmp / "output"), "--input-dir", str(tmp / "input")], cwd=tmp).returncode == 0


def test_stopword_alias_nonadjacent_contradiction_and_numeric_mismatch() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir, work_dir = tmp / "input", tmp / "output", tmp / "work"
        in_dir.mkdir()
        out_dir.mkdir()
        work_dir.mkdir()

        (in_dir / "paper_a.md").write_text(
            "Solid-State Electrolyte (SSE) improves ionic conductivity by 35% at room temperature.\n"
            "Our Graph Neural Network (GNN) predicts ion hopping barriers within 0.04 eV across garnet lattices.\n"
            "Garnet SSE pellets are sintered at 1050C in argon.\n",
            encoding="utf-8",
        )
        (in_dir / "paper_b.md").write_text(
            "However, SSE fails under high humidity (>70% RH), causing conductivity to drop by 48%.\n"
            "GNN message passing remains accurate on dry crystal structures.\n",
            encoding="utf-8",
        )
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "REG-C050-W5",
            "annotations": [
                {"annotation_id": "R1", "source_file": "paper_a.md", "page": 1, "annotation_type": "highlight",
                 "annotated_text": "Solid-State Electrolyte (SSE) improves ionic conductivity by 35% at room temperature.", "topic": "SSE"},
                {"annotation_id": "R2_MID", "source_file": "paper_a.md", "page": 1, "annotation_type": "underline",
                 "annotated_text": "Garnet SSE pellets are sintered at 1050C in argon.", "topic": "SSE"},
                {"annotation_id": "R3", "source_file": "paper_b.md", "page": 1, "annotation_type": "margin_note",
                 "annotated_text": "However, SSE fails under high humidity (>70% RH), causing conductivity to drop by 48%.", "topic": "Solid-State Electrolyte"},
                {"annotation_id": "R4_GNN", "source_file": "paper_a.md", "page": 1, "annotation_type": "underline",
                 "annotated_text": "Our Graph Neural Network (GNN) predicts ion hopping barriers within 0.04 eV across garnet lattices.", "topic": "Graph Neural Network"},
                {"annotation_id": "R5_GNN", "source_file": "paper_b.md", "page": 1, "annotation_type": "inline_comment",
                 "annotated_text": "GNN message passing remains accurate on dry crystal structures.", "topic": "GNN"},
                {"annotation_id": "R6_NUM_ERR", "source_file": "paper_a.md", "page": 1, "annotation_type": "highlight",
                 "annotated_text": "Solid-State Electrolyte improves ionic conductivity by 99% at room temperature.", "topic": "SSE"},
            ],
        }), encoding="utf-8")

        bp = work_dir / "bundle.json"
        assert run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(bp)]).returncode == 0
        assert run_py(SYNTH, ["--bundle-json", str(bp), "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        body = res["result"]

        # Lead-in stopword "Our" stripped -> GNN merges cleanly with Graph Neural Network (no our_graph_neural_network)
        topics = set(body["retrieval_index"]["by_topic"].keys())
        assert "our_graph_neural_network" not in topics
        assert topics == {"solid_state_electrolyte", "graph_neural_network"}, f"Got topics={topics}"

        # Non-adjacent R1 and R3 linked with contradicts; R6_NUM_ERR flagged for numeric discrepancy & excluded from contradictions
        ann_map = {a["annotation_id"]: a for a in body["extracted_annotations"]}
        assert ann_map["R6_NUM_ERR"]["anchor_similarity"] < 1.0
        assert ann_map["R6_NUM_ERR"].get("anchor_mismatch") is True
        ce_pairs = [set(c["annotation_ids"]) for c in body["contradictions_and_evolutions"]]
        assert {"R1", "R3"} in ce_pairs
        assert all("R6_NUM_ERR" not in p for p in ce_pairs)
        assert res["status"] == "partial"


def test_dotfiles_bib_jsonl_corrupt_and_query_ranking() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "input" / ".DS_Store").write_text("junk", encoding="utf-8")
        mat = tmp / "materials"
        mat.mkdir()
        (mat / ".hidden.md").write_text("==Hidden note should be ignored==", encoding="utf-8")
        (mat / "refs.bib").write_text(
            "@article{smith2025,\n  title={Sparse Attention Scaling},\n  keywords={sparse_attention},\n  note={Block-sparse attention cuts memory by 60% at 32k tokens.}\n}\n",
            encoding="utf-8",
        )
        (mat / "extra.jsonl").write_text(
            json.dumps({"annotation_id": "J1", "source_file": "refs.bib", "annotated_text": "Block-sparse attention cuts memory by 60% at 32k tokens.", "topic": "sparse_attention"}) + "\n{bad_json_line\n",
            encoding="utf-8",
        )
        (mat / "case.json").write_text(
            json.dumps({"case_id": "C050-ADV-BIB", "queries": [{"id": "Q1", "query": "sparse attention memory 32k"}]}),
            encoding="utf-8",
        )
        bp = tmp / "work" / "bundle.json"
        assert run_py(EXTRACTOR, ["--out", str(bp)], cwd=tmp).returncode == 0
        bun = json.loads(bp.read_text(encoding="utf-8"))
        assert all(not d["path"].startswith(".") for d in bun["document_inventory"])
        assert len(bun["extracted_annotations"]) == 2
        assert bun["parse_warnings"] and "extra.jsonl#L2" in bun["parse_warnings"][0]
        qr = bun["retrieval_index"]["query_rankings"]
        assert qr and qr[0]["top_hits"] and qr[0]["top_hits"][0]["score"] > 0.5
        assert run_py(SYNTH, ["--bundle-json", str(bp), "--out-dir", str(tmp / "output")], cwd=tmp).returncode == 0
        assert run_py(VALIDATOR, ["--case-json", str(mat / "case.json"), "--bundle-json", str(bp), "--out-dir", str(tmp / "output"), "--input-dir", str(mat)], cwd=tmp).returncode == 0

        # Regression: fabricated quote in JSONL must NOT self-anchor to extra.jsonl; bad XFDF page & corrupt XFDF must not crash
        (mat / "notes.jsonl").write_text(json.dumps({"annotation_id": "FAB1", "source_file": "paper.md", "annotated_text": "Completely fabricated quote inside jsonl file."}) + "\n", encoding="utf-8")
        (mat / "bad_page.xfdf").write_text('<xfdf><annots><highlight page="abc" name="X1"><contents>Some xfdf quote</contents></highlight></annots></xfdf>', encoding="utf-8")
        (mat / "corrupt.xfdf").write_text("<xfdf><unclosed", encoding="utf-8")
        bp2 = tmp / "work" / "bundle2.json"
        assert run_py(EXTRACTOR, ["--input-dir", str(mat), "--out", str(bp2)], cwd=tmp).returncode == 0
        bun2 = json.loads(bp2.read_text(encoding="utf-8"))
        fab = next(a for a in bun2["extracted_annotations"] if a["annotation_id"] == "FAB1")
        assert fab["anchor_verification"] == "unanchored_quote"
        assert any("Non-integer XFDF page" in w for w in bun2["parse_warnings"])
        assert any("Malformed XFDF skipped" in w for w in bun2["parse_warnings"])

        # Dishonest status='success' when unanchored quotes exist MUST fail validation (exit 1)
        assert run_py(SYNTH, ["--bundle-json", str(bp2), "--out-dir", str(tmp / "output")], cwd=tmp).returncode == 0
        res2 = json.loads((tmp / "output" / "result.json").read_text(encoding="utf-8"))
        assert res2["status"] == "partial"
        res2["status"] = "success"
        (tmp / "output" / "result.json").write_text(json.dumps(res2), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(mat / "case.json"), "--bundle-json", str(bp2), "--out-dir", str(tmp / "output")], cwd=tmp).returncode == 1


if __name__ == "__main__":
    test_harbor_compliance()
    test_multidoc_anchoring_and_non_deadlocking()
    test_concept_canonicalization_backlinks_and_contradictions()
    test_missing_case_json_discovery()
    test_stopword_alias_nonadjacent_contradiction_and_numeric_mismatch()
    test_dotfiles_bib_jsonl_corrupt_and_query_ranking()
    print("ALL_ANNOTATION_V3_TESTS_PASSED")
