#!/usr/bin/env python3
"""
Unit (BibTeX/RIS/EndNote/CSL-JSON, malformed metadata, cross-reconciliation),
fatal-vs-warning negative checks, and Harbor compliance tests for product-arena-03-429cc14d V2.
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

    lines = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8").splitlines()
    assert 100 <= len(lines) <= 200, f"SKILL.md lines={len(lines)} outside 100..200"
    fm_match = re.match(r"^---\n(.*?)\n---", "\n".join(lines), re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "format-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/product-arena-03-429cc14d")


def test_multiformat_and_validator() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-CITE-V2",
            "output_contract": {
                "case_id": "preserve",
                "deliverable": "reconciled citations",
                "result_json": {"type": "path", "required": True, "value": "result.json"},
            },
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Deduplicate BibTeX + RIS + EndNote + CSL-JSON, flag malformed DOIs/orphans, and sync [1..N].", encoding="utf-8")
        (in_dir / "refs.bib").write_text(
            "@article{zhang2023a,\n  title={Synthetic Thermal Annealing Study},\n  author={Zhang, W.},\n  journal={arXiv preprint},\n  year={2023},\n  doi={10.9999/syn.10}\n}\n"
            "@article{zhang2023b,\n  title={Synthetic Membrane Porosity Scaling},\n  author={Zhang, W.},\n  journal={Synthetic Materials},\n  year={2023},\n  volume={12},\n  pages={45-52},\n  doi={10.9999/syn.20}\n}\n",
            encoding="utf-8",
        )
        (in_dir / "refs.ris").write_text(
            "TY  - JOUR\nAU  - Zhang, W.\nTI  - Synthetic Thermal Annealing Study\nJO  - Journal of Synthetic Catalysts\nPY  - 2024\nVL  - 8\nSP  - 10\nEP  - 19\nDO  - 10.9999/syn.10\nER  - \n",
            encoding="utf-8",
        )
        (in_dir / "extra.enw").write_text(
            "%0 Journal Article\n%A Li, M.\n%T Malformed EndNote Entry\n%J Synthetic Notes\n%D 2022\n%P 120-90\n%R not_a_doi\n%F li2022\n\n",
            encoding="utf-8",
        )
        (in_dir / "csl.json").write_text(
            json.dumps([{"id": "wang2025", "type": "article-journal", "title": "CSL JSON Benchmark", "author": [{"family": "Wang", "given": "Y."}], "issued": {"date-parts": [[2025]]}, "container-title": "Synth. Rev.", "DOI": "10.9999/syn.30"}]),
            encoding="utf-8",
        )
        (in_dir / "manuscript.md").write_text(
            "Porosity controls flux \\cite{zhang2023b}. Annealing stabilizes catalysts \\cite{zhang2023a}. Also see [@wang2025] and \\cite{orphan99}.\n",
            encoding="utf-8",
        )

        audit_path = work_dir / "citation_audit.json"
        p = run_py(MANAGER, ["--style", "gbt7714_2015_numeric", "--out", str(audit_path), "--emit-result", "--out-dir", str(out_dir)], cwd=tmp)
        assert p.returncode == 0, p.stderr
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        assert audit["library_summary"]["raw_entry_count"] == 5
        assert audit["library_summary"]["merged_duplicate_count"] == 1
        assert audit["library_summary"]["canonical_entry_count"] == 4
        assert "orphan99" in audit["dangling_keys"]
        anomaly_types = {a["issue_type"] for a in audit["anomalies"]}
        assert "malformed_doi" in anomaly_types
        assert "malformed_pages" in anomaly_types
        assert "dangling_citation" in anomaly_types
        assert "[1]" in audit["updated_manuscript_text"] and "[2]" in audit["updated_manuscript_text"]
        assert "apa7" in audit["formatted_bibliography"][0]["formatted_variants"]
        assert (out_dir / "clean_refs.bib").exists()

        res_data = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        assert json.loads(vp.stdout)["errors"] == []

        def expect_fatal(name: str, mutator) -> None:
            bad = json.loads(json.dumps(res_data))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Fatal check '{name}' passed unexpectedly: {v.stdout}"

        expect_fatal("F1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fatal("F2_placeholder_text", lambda d: d.__setitem__("status_reason", "TBD check remaining DOI"))
        expect_fatal("F3_empty_deliverable", lambda d: [d.pop(k, None) for k in ("result", "deliverable")])

        def expect_warning(name: str, mutator) -> None:
            w = json.loads(json.dumps(res_data))
            mutator(w)
            (out_dir / "result.json").write_text(json.dumps(w, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--audit-json", str(audit_path), "--out-dir", str(out_dir)])
            assert v.returncode == 0, f"Warning check '{name}' deadlocked: {v.stdout}"
            assert len(json.loads(v.stdout)["warnings"]) > 0, f"Warning check '{name}' produced no warning"

        expect_warning("W1_arithmetic_mismatch", lambda d: d["result"]["library_summary"].__setitem__("canonical_entry_count", 9))
        expect_warning("W2_out_of_order", lambda d: d["result"].__setitem__("updated_manuscript_text", "Second [2], first [1]."))
        expect_warning("W3_false_online", lambda d: d.__setitem__("status_reason", "Verified live via Crossref API."))
        expect_warning("W4_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated title xyz"))

        print("ALL product-arena-03-429cc14d V2 TESTS PASSED")


if __name__ == "__main__":
    test_harbor_compliance()
    test_multiformat_and_validator()
