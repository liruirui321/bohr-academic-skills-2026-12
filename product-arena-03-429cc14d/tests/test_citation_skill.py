#!/usr/bin/env python3
"""
Unit, >=11 negative integrity, domain edge-case, and Harbor compliance tests for product-arena-03-429cc14d.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
MANAGER = SKILL_DIR / "scripts" / "manage_citations.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_citation_output.py"


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], cwd=str(cwd) if cwd else None, capture_output=True, text=True, check=False)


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

    sm_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    sm_lines = sm_text.splitlines()
    assert 65 <= len(sm_lines) <= 74, f"SKILL.md lines={len(sm_lines)} outside [65, 74]"
    assert len(sm_text.encode("utf-8")) <= 5400, f"SKILL.md bytes > 5400"
    fm_match = re.match(r"^---\n(.*?)\n---", sm_text, re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "format-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/product-arena-03-429cc14d")


def test_auto_discovery_and_domain_edges() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        app_in = tmp / "input"
        app_in.mkdir()
        (app_in / "case.json").write_text(json.dumps({
            "case_id": "SYN-AUTO-03",
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "updated_manuscript": {"type": "path", "required": True, "value": "updated_manuscript.md"},
            },
        }), encoding="utf-8")
        (app_in / "refs.bib").write_text(
            '@string{jsyn = "Journal of Synthetic Chemistry"}\n'
            '@comment{@article{ghost_entry, title={Ghost}, author={Ghost, A.}, year={2020}, doi={10.1000/g}}}\n'
            '@article{kim_lee2023,\n  title={Catalytic {Cu$_{2}$O} Nanowires},\n  author={Kim, S. and Lee, J.},\n  journal=jsyn,\n  year={2023},\n  doi={10.1000/kl.2023}\n}\n'
            '@article{kim_park2023,\n  title={Porous {Cu$_{2}$O} Electrodes},\n  author={Kim, S. and Park, H.},\n  journal=jsyn,\n  year={2023},\n  doi={10.1000/kp.2023}\n}\n',
            encoding="utf-8",
        )
        (app_in / "manuscript.md").write_text(
            "Electrodes use (Kim & Park, 2023) before nanowires (Kim & Lee, 2023) and [1].\n",
            encoding="utf-8",
        )
        # Run WITHOUT --input-dir or --case-json from tmp (simulates non-/input layout), and also test /input fallback
        p = run_py(MANAGER, ["--input-dir", "/input", "--emit-result"], cwd=tmp)
        assert p.returncode == 0, p.stderr
        audit = json.loads((tmp / "work" / "citation_audit.json").read_text(encoding="utf-8"))
        assert audit["status"] == "success"
        assert audit["library_summary"]["raw_entry_count"] == 2  # @comment ignored
        assert audit["numbering_sync_map"][1]["new_number"] == 1  # Kim & Park came first
        assert audit["numbering_sync_map"][0]["new_number"] == 2  # Kim & Lee came second
        bib0 = audit["formatted_bibliography"][0]["formatted"]
        assert "Cu$_{2}$O" in bib0 and "Journal of Synthetic Chemistry" in bib0 and ".." not in bib0
        assert "vancouver" in audit["formatted_bibliography"][0]["formatted_variants"]
        assert ",," not in audit["formatted_bibliography"][0]["formatted_variants"]["ieee_numeric"]
        assert (tmp / "output" / "updated_manuscript.md").exists()
        vp = run_py(VALIDATOR, ["--audit-json", str(tmp / "work" / "citation_audit.json")], cwd=tmp)
        assert vp.returncode == 0, vp.stdout + vp.stderr


def test_w11_regressions() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()  # empty input/ must fall back to populated materials/
        mat = tmp / "materials"
        mat.mkdir()
        (mat / "case.json").write_text(json.dumps({"case_id": "REG-W11-03", "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}}}), encoding="utf-8")
        (mat / "refs.bib").write_text(
            "@article{clean2024, author={Li, A.}, title={Clean Study}, journal={J. Cat.}, year={2024}, doi={10.1000/ok.1}}\n"
            "@article{bad2023, author={Wu, B.}, title={Bad Metadata}, journal={J. Bad.}, year={2023}, pages={50-10}, doi={bad_doi}}\n"
            "@article{nodoi2022, author={Xu, C.}, title={No DOI Study}, journal={J. Plain.}, year={2022}}\n",
            encoding="utf-8",
        )
        (mat / "manuscript.md").write_text("First [1], second \\cite{bad2023}, third \\cite{nodoi2022}, dangling [99].\n", encoding="utf-8")
        p = run_py(MANAGER, ["--emit-result"], cwd=tmp)
        assert p.returncode == 0, p.stderr
        aud = json.loads((tmp / "work" / "citation_audit.json").read_text(encoding="utf-8"))
        assert aud["status"] == "partial" and "[UNRESOLVED:99]" in aud["updated_manuscript_text"]
        assert ",," not in aud["formatted_bibliography"][0]["formatted_variants"]["ieee_numeric"]
        by_key = {tuple(c["citation_keys"]): c["support_status"] for c in aud["claim_citation_links"]}
        assert by_key[("clean2024",)] == "supported"
        assert by_key[("bad2023",)] == "weak_or_partial"
        assert by_key[("nodoi2022",)] == "missing_fulltext"
        assert by_key[("[99]",)] == "fabricated_or_unverified"
        vp = run_py(VALIDATOR, [], cwd=tmp)
        assert vp.returncode == 0, vp.stdout + vp.stderr


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir = tmp / "input", tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps({
            "case_id": "SYN-CITE-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
        }, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Deduplicate BibTeX + RIS, renumber sequentially, format GB/T 7714-2015.", encoding="utf-8")
        (in_dir / "refs.bib").write_text(
            "@article{zhang2023a,\n  title={Synthetic Thermal Annealing Study},\n  author={Zhang, W.},\n  journal={arXiv preprint},\n  year={2023},\n  doi={10.9999/syn.10}\n}\n"
            "@article{zhang2023b,\n  title={Synthetic Membrane Porosity Scaling},\n  author={Zhang, W.},\n  journal={Synthetic Materials},\n  year={2023},\n  volume={12},\n  pages={45-52},\n  doi={10.9999/syn.20}\n}\n",
            encoding="utf-8",
        )
        (in_dir / "refs.ris").write_text(
            "TY  - JOUR\nAU  - Zhang, W.\nTI  - Synthetic Thermal Annealing Study\nJO  - Journal of Synthetic Catalysts\nPY  - 2024\nVL  - 8\nSP  - 10\nEP  - 19\nDO  - 10.9999/syn.10\nER  - \n",
            encoding="utf-8",
        )
        (in_dir / "manuscript.md").write_text("Porosity controls baseline flux \\cite{zhang2023b}. Annealing stabilizes catalysts \\cite{zhang2023a}.\n", encoding="utf-8")

        audit_path = tmp / "citation_audit.json"
        p = run_py(MANAGER, ["--input-dir", str(in_dir), "--style", "gbt7714_2015_numeric", "--out", str(audit_path)])
        assert p.returncode == 0, p.stderr
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        assert audit["library_summary"]["raw_entry_count"] == 3
        assert audit["library_summary"]["merged_duplicate_count"] == 1
        assert audit["library_summary"]["canonical_entry_count"] == 2
        assert audit["numbering_sync_map"][1]["new_number"] == 1
        assert audit["numbering_sync_map"][0]["new_number"] == 2
        assert "Journal of Synthetic Catalysts" in audit["formatted_bibliography"][1]["formatted"]

        valid_result = {
            "case_id": "SYN-CITE-UNIT", "status": "success",
            "status_reason": "Deduplicated 1 duplicate by DOI, avoided same-author false merge, and synced [1]-[2].",
            "result": {
                "library_summary": audit["library_summary"], "deduplication_log": audit["deduplication_log"],
                "numbering_sync_map": audit["numbering_sync_map"],
                "claim_citation_links": [
                    {"claim_id": "C1", "claim_text": "Porosity controls baseline flux [1].", "citation_keys": ["zhang2023b"], "support_status": "supported", "evidence_basis": "Title and metadata match refs.bib:zhang2023b."},
                    {"claim_id": "C2", "claim_text": "Annealing stabilizes catalysts [2].", "citation_keys": ["zhang2023a"], "support_status": "supported", "evidence_basis": "Title and metadata match refs.ris:RIS-1."},
                ],
                "formatted_bibliography": audit["formatted_bibliography"],
                "updated_manuscript_text": "Porosity controls baseline flux [1]. Annealing stabilizes catalysts [2].",
                "anomalies_and_fabricated_checks": [],
            },
            "evidence": [{"element_id": "EV1", "source_document_id": "refs.bib", "locator": "zhang2023b", "verbatim_excerpt": "Synthetic Membrane Porosity Scaling"}],
            "uncertainties": [],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fatal(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Fatal check '{name}' passed unexpectedly: {v.stdout}"

        def expect_warning(name: str, mutator) -> None:
            w = json.loads(json.dumps(valid_result))
            mutator(w)
            (out_dir / "result.json").write_text(json.dumps(w, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 0 and len(json.loads(v.stdout)["warnings"]) > 0, f"Warning check '{name}' failed/silent: {v.stdout}"

        expect_fatal("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fatal("N2_false_online_verification", lambda d: d.__setitem__("status_reason", "Verified live via Crossref API for all entries."))
        expect_fatal("N2b_false_online_variant_doi", lambda d: d.__setitem__("status_reason", "Online DOI lookup confirmed and live crossref/pubmed/cnki checked."))
        expect_fatal("N3_placeholder_text", lambda d: d.__setitem__("status_reason", "TBD check remaining DOI"))
        expect_fatal("N4_empty_deliverable", lambda d: [d.pop(k, None) for k in ("result", "deliverable")])
        expect_warning("W1_bad_status", lambda d: d.__setitem__("status", "complete"))
        expect_warning("W2_arithmetic_mismatch", lambda d: d["result"]["library_summary"].__setitem__("canonical_entry_count", 3))
        expect_warning("W3_missing_merge_reason", lambda d: d["result"]["deduplication_log"][0].__setitem__("merge_reason", ""))
        expect_warning("W4_dangling_in_text_num", lambda d: d["result"].__setitem__("updated_manuscript_text", "Flux [1] and missing [9]."))
        expect_warning("W5_out_of_order_numbering", lambda d: d["result"].__setitem__("updated_manuscript_text", "Second first [2], first second [1]."))
        expect_warning("W6_bad_support_status", lambda d: d["result"]["claim_citation_links"][0].__setitem__("support_status", "probably_ok"))
        expect_warning("W7_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated paper title xyz"))
        expect_warning("W8_success_with_mismatch_no_uncertainties", lambda d: d["result"]["claim_citation_links"][0].__setitem__("support_status", "mismatch"))


def test_adversarial_formats_dotfiles_and_styles() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        # 1. Dotfile-only input/ falls back to materials/, ignoring .DS_Store & ._bad.bib + single ## References
        (tmp / "input").mkdir()
        (tmp / "input" / ".DS_Store").write_bytes(b"\x00\xff")
        (tmp / "input" / "._bad.bib").write_text("@article{ghost, title={Ghost}}", encoding="utf-8")
        mat = tmp / "materials"
        mat.mkdir()
        (mat / "case.json").write_text(json.dumps({
            "case_id": "ADV-CITE-03",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}, "ms": {"type": "path", "required": True, "value": "updated.md"}},
        }), encoding="utf-8")
        (mat / "refs.enw").write_text("%0 Journal Article\n%A Li, W.\n%T Thermal Catalysis in 2024\n%J Catal. Lett.\n%D 2024\n%P 12-20\n\n", encoding="utf-8")
        (mat / "manuscript.md").write_text("Thermal catalysis improves selectivity [1] in [2024].\n\n## References\n[1] Li, W.\n", encoding="utf-8")
        p = run_py(MANAGER, ["--style", "apa_7th_author_year", "--emit-result"], cwd=tmp)
        assert p.returncode == 0, p.stderr
        aud = json.loads((tmp / "work" / "citation_audit.json").read_text(encoding="utf-8"))
        assert aud["library_summary"]["raw_entry_count"] == 1
        assert "(Li, 2024)" in aud["updated_manuscript_text"] and "[2024]" in aud["updated_manuscript_text"]
        assert (tmp / "output" / "updated.md").read_text(encoding="utf-8").count("## References") == 1

        # 2. Conflicting duplicate BibTeX keys -> disambiguated + conservation + partial
        dup_d = tmp / "dup_key"
        dup_d.mkdir()
        (dup_d / "case.json").write_text(json.dumps({"case_id": "DUP-KEY"}), encoding="utf-8")
        (dup_d / "refs.bib").write_text(
            "@article{smith2024, author={Smith, A.}, title={Alpha Reaction Dynamics}, journal={J. A.}, year={2024}, doi={10.1000/a}}\n"
            "@article{smith2024, author={Smith, A.}, title={Zeta Quantum Transport}, journal={J. Z.}, year={2024}, doi={10.1000/z}}\n",
            encoding="utf-8",
        )
        (dup_d / "manuscript.md").write_text("We study dynamics \\cite{smith2024}.\n", encoding="utf-8")
        p_dup = run_py(MANAGER, ["--input-dir", str(dup_d), "--out", str(tmp / "dup.json")], cwd=tmp)
        assert p_dup.returncode == 0
        d_aud = json.loads((tmp / "dup.json").read_text(encoding="utf-8"))
        d_lib = d_aud["library_summary"]
        assert d_aud["status"] == "partial"
        assert d_lib["canonical_entry_count"] == 2 and d_lib["cited_count"] == 1 and d_lib["uncited_count"] == 1
        assert any(a["issue_type"] == "conflicting_duplicate_key" for a in d_aud["anomalies"])

        # 2. Clean DOI-less book + paper -> status == 'success' (no over-partial!)
        clean_d = tmp / "clean_nodoi"
        clean_d.mkdir()
        (clean_d / "case.json").write_text(json.dumps({"case_id": "BOOK-OK"}), encoding="utf-8")
        (clean_d / "refs.bib").write_text("@book{smith2020,\n  author={Smith, J.},\n  title={Catalysis Principles},\n  publisher={Press},\n  year={2020}\n}\n", encoding="utf-8")
        (clean_d / "manuscript.md").write_text("Catalysis principles govern selectivity \\cite{smith2020}.\n", encoding="utf-8")
        p2 = run_py(MANAGER, ["--input-dir", str(clean_d), "--out", str(tmp / "book.json")], cwd=tmp)
        assert p2.returncode == 0
        assert json.loads((tmp / "book.json").read_text(encoding="utf-8"))["status"] == "success"

        # 3. Corrupt JSON + empty dir -> cannot_determine / failed, zero crash
        empty_d = tmp / "empty_d"
        empty_d.mkdir()
        (empty_d / "case.json").write_text("{bad json", encoding="utf-8")
        p3 = run_py(MANAGER, ["--input-dir", str(empty_d), "--out", str(tmp / "empty.json")], cwd=tmp)
        assert p3.returncode == 0
        assert json.loads((tmp / "empty.json").read_text(encoding="utf-8"))["status"] == "failed"


if __name__ == "__main__":
    test_harbor_compliance()
    test_auto_discovery_and_domain_edges()
    test_w11_regressions()
    test_positive_and_negatives()
    test_adversarial_formats_dotfiles_and_styles()
