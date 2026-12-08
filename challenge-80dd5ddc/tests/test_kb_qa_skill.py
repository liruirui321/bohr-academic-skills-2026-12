#!/usr/bin/env python3
"""
Unit, >=10 negative integrity, multi-hop/bilingual/supersession, and Harbor compliance tests
for challenge-80dd5ddc.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/test_kb_qa_skill.py -v
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
INDEXER = SKILL_DIR / "scripts" / "index_and_query_kb.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_kb_qa_output.py"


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

    sm = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    n_lines = len(sm.splitlines())
    n_bytes = len(sm.encode("utf-8"))
    assert 65 <= n_lines <= 90, f"SKILL.md lines={n_lines} outside [65, 90]"
    assert n_bytes <= 6500, f"SKILL.md bytes={n_bytes} > 6500"

    fm = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert fm, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "uncertainty-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-80dd5ddc")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir = tmp / "input", tmp / "output"
        (in_dir / "docs").mkdir(parents=True)
        out_dir.mkdir()

        (in_dir / "docs" / "sop_v1.md").write_text("Synthetic catalyst calcination temperature: 450 C.\n", encoding="utf-8")
        (in_dir / "docs" / "sop_v2.md").write_text("Synthetic catalyst calcination temperature: 520 C.\n", encoding="utf-8")
        (in_dir / "docs" / "sop_v2_alias.md").write_text("Synthetic catalyst calcination temperature: 520 C.\n", encoding="utf-8")

        case_payload = {
            "case_id": "SYN-KB-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "questions": [
                {"question_id": "Q1", "question": "What is the calcination temperature?"},
                {"question_id": "Q2", "question": "What is the mass spectrometer serial number?"},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic research KB QA test.", encoding="utf-8")

        idx_path = tmp / "kb_index.json"
        ip = run_py(INDEXER, ["--input-dir", str(in_dir), "--out", str(idx_path)])
        assert ip.returncode == 0, ip.stderr
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        assert len(idx["duplicate_groups"]) == 1
        assert len(idx["version_families"]) == 1
        assert idx["version_families"][0]["resolution_mode"] == "unresolved_conflict"
        assert idx["retrieved_candidates"][0]["top_passages"]

        inv_by_path = {x["path"]: x for x in idx["file_inventory"]}
        valid_res = {
            "case_id": "SYN-KB-UNIT",
            "status": "partial",
            "status_reason": "Q1 resolved across v1/v2 conflict; Q2 absent from KB.",
            "result": {
                "file_inventory": idx["file_inventory"],
                "duplicate_groups": idx["duplicate_groups"],
                "version_families": idx["version_families"],
                "qa_answers": [
                    {
                        "question_id": "Q1",
                        "answer_status": "conflicting_sources",
                        "answer_text": "v1 gives 450 C while v2 gives 520 C.",
                        "citations": [
                            {
                                "source_file": "docs/sop_v1.md",
                                "version_tag": "v1",
                                "sha256_prefix": inv_by_path["docs/sop_v1.md"]["sha256_prefix"],
                                "locator": "line=1-1",
                                "verbatim_excerpt": "Synthetic catalyst calcination temperature: 450 C.",
                            },
                            {
                                "source_file": "docs/sop_v2.md",
                                "version_tag": "v2",
                                "sha256_prefix": inv_by_path["docs/sop_v2.md"]["sha256_prefix"],
                                "locator": "line=1-1",
                                "verbatim_excerpt": "Synthetic catalyst calcination temperature: 520 C.",
                            },
                        ],
                        "missing_evidence_note": "Administrative sign-off needed on v2.",
                    },
                    {
                        "question_id": "Q2",
                        "answer_status": "insufficient_evidence_in_kb",
                        "answer_text": "No serial number found in local KB.",
                        "citations": [],
                        "missing_evidence_note": "Missing mass spectrometer instrument log.",
                    },
                ],
            },
            "evidence": [
                {"element_id": "Q1", "source_document_id": "docs/sop_v2.md", "locator": "line=1-1", "verbatim_excerpt": "Synthetic catalyst calcination temperature: 520 C."}
            ],
            "uncertainties": [{"issue_type": "insufficient_evidence", "description": "Q2 evidence missing in KB."}],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_res, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--index-json", str(idx_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--index-json", str(idx_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_fail("N2_private_zotero_overclaim", lambda d: d.__setitem__("status_reason", "Retrieved from private Zotero account."))
        expect_fail("N3_omitted_kb_file", lambda d: d["result"].__setitem__("file_inventory", d["result"]["file_inventory"][:1]))
        expect_fail("N4_supported_without_citations", lambda d: d["result"]["qa_answers"][0].__setitem__("citations", []))
        expect_fail("N5_wrong_sha_in_citation", lambda d: d["result"]["qa_answers"][0]["citations"][0].__setitem__("sha256_prefix", "deadbeef00000000"))
        expect_fail("N6_citation_missing_version", lambda d: d["result"]["qa_answers"][0]["citations"][0].__setitem__("version_tag", ""))
        expect_fail("N7_ungrounded_citation_excerpt", lambda d: d["result"]["qa_answers"][0]["citations"][0].__setitem__("verbatim_excerpt", "Hallucinated sentence 999 C"))
        expect_fail("N8_insufficient_without_gap_note", lambda d: d["result"]["qa_answers"][1].__setitem__("missing_evidence_note", ""))
        expect_fail("N9_empty_uncertainties_on_abstention", lambda d: d.__setitem__("uncertainties", []))
        expect_fail("N10_dishonest_success_on_missing", lambda d: d.__setitem__("status", "success"))


def test_bilingual_multihop_and_supersession() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        (in_dir / "protocols").mkdir(parents=True)
        (in_dir / "samples.csv").write_text("sample_id,protocol_id,batch\nS-04,P-2B,B-2025\n", encoding="utf-8")
        (in_dir / "protocols" / "sop_v1.md").write_text("STATUS: DEPRECATED\nProtocol P-2B calcination: 450 C for 6 h.\n", encoding="utf-8")
        (in_dir / "protocols" / "sop_v2.md").write_text(
            "STATUS: APPROVED. Supersedes sop_v1. Effective Date: 2025-04-01.\n"
            "Protocol P-2B 煅烧温度为 520 C，保温时间 14 h。\n",
            encoding="utf-8",
        )
        (in_dir / "refs.bib").write_text("@article{Lin2024,\n  author={Lin, W.},\n  title={Nickel catalyst calcination},\n  year={2024}\n}\n", encoding="utf-8")
        (in_dir / "case.json").write_text(
            json.dumps({
                "case_id": "SYN-MH-01",
                "questions": [
                    {"question_id": "Q1", "question": "样品 S-04 的煅烧温度和保温时间是多少？"},
                    {"question_id": "Q2", "question": "What is the XPS binding energy of S-04?"},
                    {"question_id": "Q3", "question": "What is the calcination temperature of S-04 and the mass spectrometer serial number?"},
                ],
            }),
            encoding="utf-8",
        )
        idx_path = tmp / "kb_index.json"
        ip = run_py(INDEXER, ["--input-dir", str(in_dir), "--out", str(idx_path)])
        assert ip.returncode == 0, ip.stderr
        idx = json.loads(idx_path.read_text(encoding="utf-8"))

        assert idx["version_families"][0]["resolution_mode"] == "authoritative_supersession"
        assert idx["version_families"][0]["canonical_active_path"] == "protocols/sop_v2.md"

        q1 = idx["retrieved_candidates"][0]
        assert q1["suggested_answer_status"] == "supported"
        assert q1["multi_hop_chains"], "Expected multi-hop bridge S-04 -> P-2B across samples.csv and sop_v2.md"
        assert any("sop_v2.md" in tp["source_file"] for tp in q1["top_passages"])

        q2 = idx["retrieved_candidates"][1]
        assert q2["suggested_answer_status"] == "insufficient_evidence_in_kb"

        q3 = idx["retrieved_candidates"][2]
        assert q3["suggested_answer_status"] == "partially_supported"


def test_erratum_crossfile_conflict_and_bilingual_bridge() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        (in_dir / "preprints").mkdir(parents=True)
        (in_dir / "records").mkdir(parents=True)
        (in_dir / "preprints" / "study_2024_preprint.md").write_text("Preprint Date: 2024-05-01. Activation energy = 48 kJ/mol.\n", encoding="utf-8")
        (in_dir / "preprints" / "study_2025_erratum.md").write_text("ERRATUM Effective Date: 2025-02-10. Activation energy corrected to 63 kJ/mol.\n", encoding="utf-8")
        (in_dir / "records" / "lab_a.md").write_text("Run-9 buffer pH = 4.5.\n", encoding="utf-8")
        (in_dir / "records" / "lab_b.md").write_text("Run-9 buffer pH = 7.2.\n", encoding="utf-8")
        (in_dir / "case.json").write_text(
            json.dumps({
                "case_id": "SYN-EDGE-01",
                "questions": [
                    {"question_id": "Q1", "question": "What is the authoritative activation energy?"},
                    {"question_id": "Q2", "question": "What is the buffer pH for Run-9?"},
                ],
            }),
            encoding="utf-8",
        )
        idx_path = tmp / "kb_index.json"
        ip = run_py(INDEXER, ["--input-dir", str(in_dir), "--out", str(idx_path)])
        assert ip.returncode == 0, ip.stderr
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        assert idx["version_families"][0]["resolution_mode"] == "authoritative_supersession"
        assert idx["version_families"][0]["canonical_active_path"] == "preprints/study_2025_erratum.md"
        assert idx["retrieved_candidates"][0]["suggested_answer_status"] == "supported"
        assert idx["retrieved_candidates"][1]["suggested_answer_status"] == "conflicting_sources"


def test_blind_sim2_regressions() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        (in_dir / "protocols").mkdir(parents=True)
        (in_dir / "sops").mkdir(parents=True)
        (in_dir / "corrupt").mkdir(parents=True)
        (in_dir / "samples.csv").write_text("sample_id,protocol_id,material\nS-301,P-7X,MOF-808\n", encoding="utf-8")
        (in_dir / "protocols" / "P-7X_en.md").write_text("Protocol P-7X uses MOF-808 catalyst with ethyl acetate solvent and yields 88% product after 12 h.\n", encoding="utf-8")
        (in_dir / "sops" / "sop_v2_draft.md").write_text("STATUS: DRAFT\nAssay A-50 dosing concentration: 50 mg/kg.\n", encoding="utf-8")
        (in_dir / "corrupt" / "bad.json").write_text("{not valid json", encoding="utf-8")
        (in_dir / "case.json").write_text(
            json.dumps({
                "case_id": "SYN-BS2-01",
                "questions": [{"question_id": "Q1", "question": "样品 S-301 使用的溶剂和产率分别是多少？"}],
            }),
            encoding="utf-8",
        )
        idx_path = tmp / "kb_index.json"
        ip = run_py(INDEXER, ["--input-dir", str(in_dir), "--out", str(idx_path)])
        assert ip.returncode == 0, ip.stderr
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        inv_map = {x["path"]: x for x in idx["file_inventory"]}
        assert inv_map["corrupt/bad.json"]["read_status"] == "parse_error"
        assert inv_map["sops/sop_v2_draft.md"]["version_tag"] == "draft"
        assert idx["retrieved_candidates"][0]["suggested_answer_status"] == "supported"


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
    test_bilingual_multihop_and_supersession()
    test_erratum_crossfile_conflict_and_bilingual_bridge()
    test_blind_sim2_regressions()
    print("ALL_TESTS_PASSED")
