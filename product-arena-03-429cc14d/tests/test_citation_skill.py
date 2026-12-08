#!/usr/bin/env python3
"""
Unit, multi-format parsing, cross-reconciliation, fatal-vs-warning validator,
and Harbor compliance tests for product-arena-03-429cc14d.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_citation_skill.py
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

    sm_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    sm_lines = sm_text.splitlines()
    sm_bytes = len(sm_text.encode("utf-8"))
    assert 65 <= len(sm_lines) <= 82, f"SKILL.md lines={len(sm_lines)} outside [65, 82]"
    assert sm_bytes <= 5800, f"SKILL.md bytes={sm_bytes} > 5800"
    fm_match = re.match(r"^---\n(.*?)\n---", sm_text, re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "format-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/product-arena-03-429cc14d")


def test_multiformat_reconciliation_and_validator() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-CITE-CLEAN",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Deduplicate BibTeX/RIS/CSL-JSON/plain refs, sync 1..N, format.", encoding="utf-8")
        (in_dir / "refs.bib").write_text(
            '@string{jsc = "Journal of Synthetic Catalysts"}\n'
            "@preamble{{\\providecommand{\\noop}[1]{}}}\n"
            "@comment{\n@article{commented_fake, title={Should Ignore}, author={Fake, A.}, year={2020}}\n}\n"
            "@article{zhang2023a,\n  title={{Synthetic {Thermal {Annealing}} Study}},\n  author={Zhang, W.},\n  journal={arXiv preprint},\n  year={2023},\n  doi={10.9999/syn.10}\n}\n"
            "@article{zhang2023b,\n  title={Synthetic Membrane Porosity Scaling},\n  author={Zhang, W.},\n  journal=jsc,\n  year={2023},\n  volume={12},\n  pages={45-52},\n  doi={10.9999/syn.20}\n}\n",
            encoding="utf-8",
        )
        (in_dir / "refs.ris").write_text(
            "TY  - JOUR\nAU  - Zhang, W.\nTI  - Synthetic Thermal Annealing\n  Study\nJO  - Journal of Synthetic Catalysts\nPY  - 2024\nVL  - 8\nIS  - 2\nSP  - 10\nEP  - 19\nDO  - 10.9999/syn.10\nER  - \n",
            encoding="utf-8",
        )
        (in_dir / "csl.json").write_text(
            json.dumps([{"id": "wang2025", "type": "article-journal", "title": "CSL JSON Benchmark", "author": [{"family": "Wang", "given": "Y."}], "issued": {"date-parts": [[2025]]}, "container-title": "Synth. Rev.", "volume": "3", "page": "1-9", "DOI": "10.9999/syn.30"}]),
            encoding="utf-8",
        )
        (in_dir / "plain_refs.txt").write_text(
            "[1] Chen, L. (2022). Plain List Polymer Review. Polymer Notes, 5(1): 12-20. doi: 10.9999/syn.40\n",
            encoding="utf-8",
        )
        (in_dir / "manuscript.md").write_text(
            "Porosity controls flux \\cite{zhang2023b}. Annealing helps (Zhang, 2024) and [@wang2025]. Polymer review (Chen, 2022).\n",
            encoding="utf-8",
        )

        audit_path = tmp / "citation_audit.json"
        p = run_py(MANAGER, ["--input-dir", str(in_dir), "--style", "gbt7714_2015_numeric", "--out", str(audit_path)])
        assert p.returncode == 0, p.stderr
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        assert audit["status"] == "success", audit
        assert audit["library_summary"]["raw_entry_count"] == 5  # commented_fake ignored!
        assert audit["library_summary"]["merged_duplicate_count"] == 1
        assert audit["library_summary"]["canonical_entry_count"] == 4
        assert audit["library_summary"]["cited_count"] == 4
        assert audit["library_summary"]["dangling_citation_count"] == 0
        # Verify @string expansion, nested math braces, no '..', and Author-Year -> [N] replacement
        by_id = {b["canonical_id"]: b for b in audit["formatted_bibliography"]}
        assert "Journal of Synthetic Catalysts" in by_id["zhang2023b"]["formatted"]
        assert "Journal of Synthetic Catalysts" in by_id["zhang2023a"]["formatted"]
        assert "vancouver" in by_id["zhang2023b"]["formatted_variants"]
        assert "apa7" in by_id["zhang2023b"]["formatted_variants"]
        for b in audit["formatted_bibliography"]:
            for sty_name, txt in b["formatted_variants"].items():
                if sty_name != "bibtex":
                    assert ".." not in txt, f"Double period in {sty_name}: {txt}"
        assert audit["updated_manuscript_text"].strip().endswith("[4].")
        assert "(Zhang, 2024)" not in audit["updated_manuscript_text"]
        assert "(Chen, 2022)" not in audit["updated_manuscript_text"]

        # Regression test: co-author disambiguation ((Lee & Park, 2023) vs Lee, J. 2023) + nested math braces
        reg_in = tmp / "reg_in"
        reg_in.mkdir()
        (reg_in / "case.json").write_text(json.dumps({"case_id": "REG-AY"}), encoding="utf-8")
        (reg_in / "refs.bib").write_text(
            "@article{k1,\n  title={{Cu$_{2}$O} {Nanocubes} Study},\n  author={Chen, L. and Wu, Y.},\n  journal={J. Am. Chem. Soc.},\n  year={2022},\n  pages={10-20},\n  doi={10.1000/reg.1}\n}\n"
            "@article{lee_single,\n  title={Copper Foam Catalysis},\n  author={Lee, J.},\n  journal={Catal. Lett.},\n  year={2023},\n  pages={12-20},\n  doi={10.1000/reg.2}\n}\n"
            "@article{lee_park,\n  title={Oxide Interface Kinetics},\n  author={Lee, H. and Park, M.},\n  journal={Nat. Chem.},\n  year={2023},\n  pages={50-60},\n  doi={10.1000/reg.3}\n}\n",
            encoding="utf-8",
        )
        (reg_in / "manuscript.md").write_text(
            "Nanocubes \\cite{k1}. Kinetics (Lee & Park, 2023). Both (Chen et al., 2022; Lee, 2023).\n",
            encoding="utf-8",
        )
        reg_out = tmp / "reg_audit.json"
        rp = run_py(MANAGER, ["--input-dir", str(reg_in), "--style", "ieee_numeric", "--out", str(reg_out)])
        assert rp.returncode == 0, rp.stderr
        raud = json.loads(reg_out.read_text(encoding="utf-8"))
        assert raud["status"] == "success", raud
        assert raud["library_summary"]["cited_count"] == 3
        assert raud["updated_manuscript_text"].strip() == "Nanocubes [1]. Kinetics [2]. Both [1, 3]."
        k1_title = raud["canonical_entries"][0]["title"]
        assert k1_title == "Cu$_{2}$O Nanocubes Study", f"Unexpected unwrapped title: {k1_title!r}"

        valid_result = {
            "case_id": "SYN-CITE-CLEAN",
            "status": "success",
            "status_reason": "Deduplicated 1 duplicate by DOI, avoided same-author false merge, and synced [1]-[4].",
            "result": {
                "library_summary": audit["library_summary"],
                "deduplication_log": audit["deduplication_log"],
                "numbering_sync_map": audit["numbering_sync_map"],
                "claim_citation_links": [
                    {
                        "claim_id": "C1",
                        "claim_text": "Porosity controls flux [1].",
                        "citation_keys": ["zhang2023b"],
                        "support_status": "supported",
                        "evidence_basis": "Matches refs.bib:zhang2023b.",
                    }
                ],
                "formatted_bibliography": audit["formatted_bibliography"],
                "updated_manuscript_text": "Porosity controls flux [1]. Annealing helps [2] and [3]. Polymer review [4].",
                "anomalies_and_fabricated_checks": [],
            },
            "evidence": [
                {
                    "element_id": "EV1",
                    "source_document_id": "refs.bib",
                    "locator": "zhang2023b",
                    "verbatim_excerpt": "Synthetic Membrane Porosity Scaling",
                }
            ],
            "uncertainties": [],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        assert json.loads(vp.stdout)["errors"] == []

        def expect_fatal(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Fatal check '{name}' passed unexpectedly: {v.stdout}"

        expect_fatal("F1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fatal("F2_bad_status", lambda d: d.__setitem__("status", "complete"))
        expect_fatal("F3_placeholder_text", lambda d: d.__setitem__("status_reason", "TBD check remaining DOI"))
        expect_fatal("F4_false_online", lambda d: d.__setitem__("status_reason", "Verified live via Crossref API."))
        expect_fatal("F5_empty_deliverable", lambda d: [d.pop(k, None) for k in ("result", "deliverable")])

        def expect_warning(name: str, mutator) -> None:
            w = json.loads(json.dumps(valid_result))
            mutator(w)
            (out_dir / "result.json").write_text(json.dumps(w, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 0, f"Warning check '{name}' deadlocked: {v.stdout}"
            assert len(json.loads(v.stdout)["warnings"]) > 0, f"Warning check '{name}' produced no warning"

        expect_warning("W1_arithmetic_mismatch", lambda d: d["result"]["library_summary"].__setitem__("canonical_entry_count", 9))
        expect_warning("W2_out_of_order", lambda d: d["result"].__setitem__("updated_manuscript_text", "Second [2], first [1]."))
        expect_warning("W3_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated title xyz"))

        # Test partial status on orphan citation + malformed metadata
        (in_dir / "manuscript.md").write_text("See \\cite{zhang2023b} and \\cite{orphan_key}.\n", encoding="utf-8")
        p2 = run_py(MANAGER, ["--input-dir", str(in_dir), "--style", "apa_7th_author_year", "--out", str(audit_path)])
        assert p2.returncode == 0
        aud2 = json.loads(audit_path.read_text(encoding="utf-8"))
        assert aud2["status"] == "partial"
        assert "orphan_key" in aud2["orphan_citations"]
        assert "zhang2023a" in aud2["uncited_entries"]

        print("ALL product-arena-03-429cc14d TESTS PASSED")


if __name__ == "__main__":
    test_harbor_compliance()
    test_multiformat_reconciliation_and_validator()
