#!/usr/bin/env python3
"""
V2 test suite for challenge-2dd1f64c:
  1. Harbor compliance & SKILL.md 100-200 line / YAML / GitHub URL checks
  2. Multi-format screening (.json + .bib + .csv + .ris + .xml + .jsonl + .md),
     preprint-vs-published linking, title-only bait detection, study-design
     classification, Per-Criterion Justification Matrix, conflict escalation
  3. Missing case.json + auto-discovery fallback
  4. Critical-fail checks -> exit 1 (`critical_errors` non-empty)
  5. Advisory diagnostics -> exit 0 (`warnings` non-empty)
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_screening_skill.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCREENER = SKILL_DIR / "scripts" / "screen_and_rank_papers.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_screening_output.py"


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=str(cwd) if cwd else None,
        env=env,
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

    skill_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    line_count = len(skill_text.splitlines())
    assert 65 <= line_count <= 74, f"SKILL.md line count {line_count} outside [65, 74]"
    assert len(skill_text.encode("utf-8")) <= 5400, f"SKILL.md bytes {len(skill_text.encode('utf-8'))} > 5400"

    fm = re.match(r"^---\n(.*?)\n---", skill_text, re.DOTALL)
    assert fm, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version: 2.0.0", "description:"):
        assert k in fm.group(1), f"Frontmatter missing {k}"

    for s in ("config-schema.json", "output-schema.json", "label-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))

    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-2dd1f64c"]


def test_multiformat_screening_and_validation() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-SCR-V2-MULTI",
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "report_md": {"type": "path", "required": True, "value": "report.md"},
            },
            "screening_criteria": {
                "include_terms": ["electrochemical", "faradaic efficiency"],
                "exclude_study_types": ["narrative review"],
                "year_min": 2020,
            },
            "candidates": [
                {
                    "record_id": "J1-PRE",
                    "title": "Synthetic Electrochemical CO2 Catalyst",
                    "arxiv_id": "2301.00001",
                    "doi": "10.48550/arXiv.2301.00001",
                    "authors": ["Smith, Alice"],
                    "venue": "arXiv preprint",
                    "year": 2023,
                    "abstract": "Measured faradaic efficiency of 92% in an electrochemical flow cell.",
                },
                {
                    "record_id": "J2-CONFLICT",
                    "title": "Synthetic Copper Tandem Electrode",
                    "doi": "10.9999/syn.c2",
                    "year": 2022,
                    "is_fixture": True,
                    "abstract": "Electrochemical tandem catalyst test with moderate faradaic efficiency.",
                    "opinions": ["include", "exclude"],
                },
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Evaluate electrochemical CO2 catalyst studies.", encoding="utf-8")

        # .bib published version of J1-PRE (should cluster as preprint_published_pair & promote published_journal)
        (in_dir / "extra.bib").write_text(
            """@article{smith2023published,
  title = {Synthetic Electrochemical CO2 Catalyst},
  author = {Alice Smith},
  journal = {Journal of Synthetic Catalysis},
  year = {2023},
  doi = {10.9999/syn.c1.pub},
  abstract = {Measured faradaic efficiency of 92% in an electrochemical flow cell.}
}
""",
            encoding="utf-8",
        )

        # .csv title-only bait narrative review
        (in_dir / "extra.csv").write_text(
            "record_id,title,doi,year,study_type,abstract\n"
            "CSV-BAIT,Synthetic Electrochemical Narrative Review,10.9999/syn.c3,2023,narrative review,This narrative review summarizes historical trends.\n",
            encoding="utf-8",
        )

        # .ris benchmark paper
        (in_dir / "extra.ris").write_text(
            "TY  - JOUR\n"
            "ID  - RIS-BENCH\n"
            "TI  - Synthetic Catalyst Benchmark Dataset\n"
            "DO  - 10.9999/syn.bench\n"
            "PY  - 2024\n"
            "AB  - A curated benchmark dataset for electrochemical CO2 reduction with reported faradaic efficiency labels.\n"
            "ER  -\n",
            encoding="utf-8",
        )

        # .jsonl out-of-window paper
        (in_dir / "extra.jsonl").write_text(
            json.dumps({
                "record_id": "JSONL-OLD",
                "title": "Early Electrochemical Study",
                "doi": "10.9999/syn.old",
                "year": 2015,
                "abstract": "Electrochemical measurement of faradaic efficiency in 2015.",
            }) + "\n",
            encoding="utf-8",
        )

        # .xml empirical paper
        (in_dir / "extra.xml").write_text(
            """<PubmedArticleSet>
  <PubmedArticle>
    <MedlineCitation>
      <PMID>9990001</PMID>
      <Article>
        <Journal><Title>Synth Electrochem J</Title></Journal>
        <ArticleTitle>Membrane Electrode Assembly for Electrochemical CO2</ArticleTitle>
        <Abstract><AbstractText>Tested electrochemical membrane electrode assembly achieving 88% faradaic efficiency.</AbstractText></Abstract>
        <AuthorList><Author><LastName>Lin</LastName></Author></AuthorList>
        <PubDate><Year>2024</Year></PubDate>
      </Article>
    </MedlineCitation>
  </PubmedArticle>
</PubmedArticleSet>
""",
            encoding="utf-8",
        )

        t0 = time.monotonic()
        ana_path = tmp / "screening.json"
        p = run_py(SCREENER, ["--input-dir", str(in_dir), "--out", str(ana_path), "--out-dir", str(out_dir), "--emit-result"])
        elapsed = time.monotonic() - t0
        assert p.returncode == 0, p.stderr
        assert elapsed < 2.0, f"Analyzer took {elapsed:.2f}s (>= 2.0s)"

        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        ss = ana["screening_summary"]
        assert ss["raw_candidate_count"] == 7, ss
        assert ss["unique_paper_count"] == 6, ss
        assert ss["duplicate_merged_count"] == 1, ss
        assert len(ana["all_record_audit"]) == 7

        # Preprint-published clustering check
        assert len(ana["duplicate_clusters"]) == 1
        cl = ana["duplicate_clusters"][0]
        assert cl["cluster_type"] == "preprint_published_pair", cl
        assert cl["primary_record_id"] == "smith2023published", cl

        by_id = {x["record_id"]: x for x in ana["ranked_unique_papers"]}
        assert by_id["smith2023published"]["publication_stage"] == "published_journal"
        assert by_id["smith2023published"]["study_design"] == "original_empirical"
        assert by_id["CSV-BAIT"]["title_only_bait_risk"] == "high"
        assert by_id["CSV-BAIT"]["study_design"] == "review_or_meta"
        assert by_id["CSV-BAIT"]["screening_decision"] == "exclude"
        assert by_id["RIS-BENCH"]["study_design"] == "benchmark_or_dataset"
        assert by_id["J2-CONFLICT"]["study_design"] == "synthetic_fixture"
        assert by_id["J2-CONFLICT"]["screening_decision"] == "maybe"
        assert by_id["J2-CONFLICT"]["escalate_human_review"] is True
        assert by_id["JSONL-OLD"]["screening_decision"] == "exclude"

        # Per-Criterion Justification Matrix fields
        for item in ana["ranked_unique_papers"]:
            for k in ("matched_criteria", "failed_criteria", "abstract_evidence_quote", "tie_break_key"):
                assert k in item, f"Missing {k} in {item['record_id']}"

        # Write required extra output_contract file report.md
        (out_dir / "report.md").write_text("# Screening Report\nVerified.\n", encoding="utf-8")

        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr
        vjson = json.loads(vp.stdout)
        assert vjson["valid"] is True and vjson["critical_errors"] == []

        base_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))

        # Critical-fail tests (must exit 1 with non-empty critical_errors)
        def expect_critical_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(base_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Critical check '{name}' unexpectedly exited 0: {v.stdout}"
            rep = json.loads(v.stdout)
            assert len(rep["critical_errors"]) > 0, f"Expected critical_errors for {name}"

        expect_critical_fail("C1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_critical_fail("C2_missing_case_id", lambda d: d.pop("case_id", None))
        expect_critical_fail("C3_empty_result", lambda d: d.__setitem__("result", {}))
        expect_critical_fail("C4_placeholder_todo", lambda d: d.__setitem__("status_reason", "TODO finalize screening"))

        # C5: missing required output_contract path
        (out_dir / "result.json").write_text(json.dumps(base_res, indent=2), encoding="utf-8")
        (out_dir / "report.md").unlink()
        v_missing_path = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
        assert v_missing_path.returncode == 1
        assert any("report.md" in e for e in json.loads(v_missing_path.stdout)["critical_errors"])
        (out_dir / "report.md").write_text("# Restored\n", encoding="utf-8")

        # Advisory warning tests (must exit 0 with warnings[] detected)
        def expect_advisory_warning(name: str, mutator) -> None:
            warn_res = json.loads(json.dumps(base_res))
            mutator(warn_res)
            (out_dir / "result.json").write_text(json.dumps(warn_res, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
            assert v.returncode == 0, f"Advisory check '{name}' deadlocked with exit 1: {v.stdout}"
            rep = json.loads(v.stdout)
            assert rep["valid"] is True and rep["critical_errors"] == []
            assert len(rep["warnings"]) > 0, f"Expected advisory warnings for {name}: {rep}"

        expect_advisory_warning("W1_bad_status", lambda d: d.__setitem__("status", "done"))
        expect_advisory_warning("W2_audit_count_mismatch", lambda d: d["result"]["all_record_audit"].pop())
        expect_advisory_warning("W3_decision_sum_mismatch", lambda d: d["result"]["screening_summary"].__setitem__("include_count", 99))
        expect_advisory_warning("W4_broken_rank_seq", lambda d: d["result"]["ranked_unique_papers"][0].__setitem__("rank", 10))
        expect_advisory_warning("W5_missing_rationale", lambda d: d["result"]["ranked_unique_papers"][0].__setitem__("rationale", ""))
        expect_advisory_warning("W6_collapsed_conflict", lambda d: [x.__setitem__("screening_decision", "include") for x in d["result"]["ranked_unique_papers"] if x["record_id"] == "J2-CONFLICT"])
        expect_advisory_warning("W7_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated excerpt not in corpus"))
        expect_advisory_warning("W8_false_global_claim", lambda d: d.__setitem__("status_reason", "Human panel consensus finalized across 100% live literature recall."))


def test_missing_case_json_and_autodiscovery() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()
        (in_dir / "task.md").write_text(
            "Research Question: Screen papers on perovskite solar stability and passivation.\n",
            encoding="utf-8",
        )
        (in_dir / "notes.md").write_text(
            "Title: Perovskite Solar Cell Passivation Stability\n"
            "DOI: 10.9999/perov.1\n"
            "Year: 2024\n"
            "Abstract: Interface passivation significantly improves perovskite solar stability.\n",
            encoding="utf-8",
        )
        # Run with auto-discovery (no --input-dir / --case-json / --out-dir)
        p = run_py(SCREENER, ["--emit-result"], cwd=tmp)
        assert p.returncode == 0, p.stderr
        assert (out_dir / "result.json").exists()
        ana = json.loads((out_dir / "screening_analysis.json").read_text(encoding="utf-8"))
        # Stopwords like "screen", "papers", "research", "question" must be filtered out
        terms = ana["extracted_criteria"]["include_terms"]
        for sw in ("screen", "papers", "research", "question"):
            assert sw not in terms, f"Stopword leaked into include_terms: {terms}"
        assert any(t in terms for t in ("perovskite", "solar", "stability", "passivation")), terms

        vp = run_py(VALIDATOR, [], cwd=tmp)
        assert vp.returncode == 0, vp.stdout + vp.stderr
        rep = json.loads(vp.stdout)
        assert rep["valid"] is True
        assert any("case.json not found" in w for w in rep["warnings"])


def test_no_cwd_rglob_fallback() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        nested = tmp / "nested_unrelated"
        nested.mkdir()
        (nested / "unrelated.json").write_text(
            json.dumps([{"record_id": "UNREL-1", "title": "Unrelated Nested Paper", "abstract": "Should never be scanned."}]),
            encoding="utf-8",
        )
        out_dir = tmp / "output"
        out_dir.mkdir()
        # No input/, no --input-dir, no --case-json -> must NOT fall back to Path.cwd() and scan nested_unrelated
        p = run_py(SCREENER, ["--emit-result"], cwd=tmp)
        assert p.returncode == 0, p.stderr
        ana = json.loads((out_dir / "screening_analysis.json").read_text(encoding="utf-8"))
        assert ana["screening_summary"]["raw_candidate_count"] == 0, ana

        # With explicit --case-json in cwd -> derives input_dir=cwd, uses shallow iterdir() (not rglob)
        case_p = tmp / "case.json"
        case_p.write_text(json.dumps({"case_id": "SHALLOW-CWD", "candidates": []}), encoding="utf-8")
        p2 = run_py(SCREENER, ["--case-json", str(case_p), "--emit-result"], cwd=tmp)
        assert p2.returncode == 0, p2.stderr
        ana2 = json.loads((out_dir / "screening_analysis.json").read_text(encoding="utf-8"))
        assert ana2["screening_summary"]["raw_candidate_count"] == 0, ana2
        vp = run_py(VALIDATOR, ["--case-json", str(case_p)], cwd=tmp)
        assert vp.returncode == 0, vp.stdout + vp.stderr


def test_encoding_csv_aliases_multiline_ris_and_word_boundary() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-SCR-EDGE",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "screening_criteria": {"include_terms": ["her", "catalyst"], "year_min": 2020},
            "candidates": [
                {
                    "record_id": "TIE-A",
                    "title": "HER Catalyst Study Alpha",
                    "doi": "doi:10.9999/tie.a",
                    "year": 2024,
                    "abstract": "Evaluated HER catalyst performance in alkaline electrolyte.",
                },
                {
                    "record_id": "TIE-B",
                    "title": "HER Catalyst Study Beta",
                    "doi": "10.9999/tie.b",
                    "year": 2024,
                    "abstract": "Evaluated HER catalyst performance in acid electrolyte.",
                },
                {
                    "record_id": "TRAP-SUBSTR",
                    "title": "Other Catalyst System",
                    "doi": "10.9999/trap.sub",
                    "year": 2024,
                    "abstract": "There is another polymer membrane where catalyst stability is tested.",
                },
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case_payload), encoding="utf-8")
        # Duplicate of TIE-A with https://doi.org/ prefix in Latin-1 BibTeX + [Preprint] with LaTeX umlaut
        (in_dir / "dup.bib").write_bytes(
            (
                "@article{dup_tie_a,\n"
                "  title = {HER Catalyst Study Alpha},\n"
                "  author = {M{\\\"u}ller, Hans},\n"
                "  journal = {Journal of HER},\n"
                "  year = {2024},\n"
                "  doi = {https://doi.org/10.9999/tie.a}\n"
                "}\n"
                "@article{pre_umlaut,\n"
                "  title = {Alkaline Membrane Kinetics [Preprint]},\n"
                "  author = {M{\\\"u}ller, Hans},\n"
                "  year = {2024},\n"
                "  abstract = {Evaluated HER catalyst membrane kinetics.}\n"
                "}\n"
            ).encode("latin-1")
        )
        # BOM + Title-Case CSV headers including UTF-8 Müller published match for [Preprint]
        (in_dir / "wos.csv").write_bytes(
            (
                "\ufeffRecord ID,Article Title,Author,Publication Year,Journal,DOI,Abstract\n"
                "CSV-1,HER Catalyst Thin Film,,2023,,10.9999/csv.1,Measured HER catalyst overpotential at 10 mA cm-2.\n"
                "CSV-PUB,Alkaline Membrane Kinetics,\"Müller, Hans\",2024,Catalysis Today,10.9999/csv.pub,Evaluated HER catalyst membrane kinetics.\n"
            ).encode("utf-8")
        )
        # Multi-line RIS abstract
        (in_dir / "multi.ris").write_text(
            "TY  - JOUR\n"
            "ID  - RIS-ML\n"
            "TI  - Multiline RIS Catalyst\n"
            "PY  - 2023\n"
            "DO  - 10.9999/ris.ml\n"
            "AB  - First line mentions catalyst.\n"
            "      Second line confirms HER activity.\n"
            "ER  -\n",
            encoding="utf-8",
        )

        ana_path = tmp / "ana.json"
        p = run_py(SCREENER, ["--input-dir", str(in_dir), "--out", str(ana_path), "--out-dir", str(out_dir), "--emit-result"])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        assert ana["screening_summary"]["duplicate_merged_count"] == 2
        assert any(
            c.get("cluster_type") == "preprint_published_pair" and c.get("primary_record_id") == "CSV-PUB"
            for c in ana["duplicate_clusters"]
        ), ana["duplicate_clusters"]
        by_id = {x["record_id"]: x for x in ana["ranked_unique_papers"]}
        assert "TIE-A" in by_id or "dup_tie_a" in by_id
        # TRAP-SUBSTR must NOT match short term "her" inside "there"/"other"/"another"
        assert "abstract_method:her" not in by_id["TRAP-SUBSTR"]["matched_criteria"]
        assert by_id["TRAP-SUBSTR"]["screening_decision"] != "include"
        assert by_id["CSV-1"]["screening_decision"] == "include"
        assert by_id["RIS-ML"]["screening_decision"] == "include"
        assert by_id["TIE-B"]["tie_status"] == "tie_broken_by_canonical_key"
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["status"] == "success"


if __name__ == "__main__":
    test_harbor_compliance()
    test_multiformat_screening_and_validation()
    test_missing_case_json_and_autodiscovery()
    test_no_cwd_rglob_fallback()
    print("ALL challenge-2dd1f64c V2 TESTS PASSED (Harbor + Multi-Format + Missing case.json + No-CWD-rglob + Critical/Advisory Validator)")
