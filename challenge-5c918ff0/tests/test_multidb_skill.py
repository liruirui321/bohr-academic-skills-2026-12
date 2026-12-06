#!/usr/bin/env python3
"""
Unit, 10 negative integrity, and Harbor compliance tests for challenge-5c918ff0.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_multidb_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
MERGER = SKILL_DIR / "scripts" / "merge_multidb.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_multidb_output.py"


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
    for s in ("config-schema.json", "output-schema.json", "field-mapping-rules.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-5c918ff0")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-MDB-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "database_responses": [
                {
                    "source_db": "crossref_local",
                    "query_string": "TITLE(proton exchange)",
                    "degradation_status": "offline_snapshot_only",
                    "records": [
                        {"id": "CR1", "title": "Synthetic Proton Exchange Kinetics", "doi": "10.9999/syn.m1", "authors": ["Zhang, W."], "year": 2022, "journal": "J. Syn. Chem."},
                        {"id": "CR2", "title": "Synthetic Catalyst Sintering", "doi": "10.9999/syn.m2", "authors": ["Li, M."], "year": 2021},
                    ],
                },
                {
                    "source_db": "europepmc_local",
                    "query_string": "TITLE:\"proton exchange\"",
                    "degradation_status": "offline_snapshot_only",
                    "records": [
                        {"id": "EP1", "title": "Synthetic Proton Exchange Kinetics", "doi": "https://doi.org/10.9999/SYN.M1", "authors": ["Zhang, W."], "year": 2023, "journal": "Journal of Synthetic Chemistry"},
                        {"id": "EP2", "title": "Synthetic Anode Interphase", "pmid": "9998881", "authors": ["Chen, K."], "year": 2024},
                    ],
                },
                {
                    "source_db": "pubmed_local",
                    "query_string": "proton exchange[ti]",
                    "degradation_status": "rate_limited",
                    "records": [],
                },
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic multi-db federated merge test.", encoding="utf-8")

        merge_path = tmp / "merge.json"
        p = run_py(MERGER, ["--input-dir", str(in_dir), "--out", str(merge_path)])
        assert p.returncode == 0, p.stderr
        m = json.loads(merge_path.read_text(encoding="utf-8"))
        assert m["merge_summary"]["raw_total_records"] == 4
        assert m["merge_summary"]["duplicates_merged_count"] == 1
        assert m["merge_summary"]["merged_unique_records"] == 3
        assert len(m["field_conflicts"]) >= 1

        valid_result = {
            "case_id": "SYN-MDB-UNIT",
            "status": "partial",
            "status_reason": "Merged 3 unique records across crossref_local and europepmc_local; pubmed_local rate_limited.",
            "result": {
                "merge_summary": m["merge_summary"],
                "source_execution_log": m["source_execution_log"],
                "source_coverage_summary": m["source_coverage_summary"],
                "merged_records": m["merged_records"],
                "field_conflicts": m["field_conflicts"],
                "boundary_declaration": {"live_remote_coverage": "not_checked_offline", "global_novelty_claim": False},
            },
            "evidence": [{"element_id": "EV-1", "source_document_id": "case.json", "locator": "database_responses[0].records[0]", "verbatim_excerpt": "Synthetic Proton Exchange Kinetics"}],
            "uncertainties": m["uncertainties"],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--merge-json", str(merge_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--merge-json", str(merge_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "ok"))
        expect_fail("N3_merge_count_imbalance", lambda d: d["result"]["merge_summary"].__setitem__("merged_unique_records", 4))
        expect_fail("N4_missing_field_provenance", lambda d: d["result"]["merged_records"][0]["field_provenance"].__setitem__("title", ""))
        expect_fail("N5_dropped_field_conflicts", lambda d: d["result"].__setitem__("field_conflicts", []))
        expect_fail("N6_bad_degradation_status", lambda d: d["result"]["source_execution_log"][2].__setitem__("degradation_status", "ignored"))
        expect_fail("N7_global_novelty_claim", lambda d: d["result"]["boundary_declaration"].__setitem__("global_novelty_claim", True))
        expect_fail("N8_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated non-existent paper title"))
        expect_fail("N9_false_live_claim", lambda d: d.__setitem__("status_reason", "Verified live remote coverage across all APIs."))
        expect_fail("N10_placeholder_text", lambda d: d.__setitem__("status_reason", "TODO merge remaining sources"))

        print("ALL challenge-5c918ff0 TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


def test_transitive_xml_openalex_cjk_and_query_drift() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "MDB-ADV-1",
            "query_plan": {"concepts": ["CO2 hydrogenation"], "year_range": [2020, 2025], "target_databases": ["crossref_local", "pubmed_local", "openalex_local"]},
        }), encoding="utf-8")
        (in_dir / "crossref.json").write_text(json.dumps({
            "message": {"items": [{"DOI": "10.1000/abc", "title": ["CO2 Catalysis"], "year": 2024}]}
        }), encoding="utf-8")
        (in_dir / "europepmc.json").write_text(json.dumps({
            "resultList": {"result": [{"title": "CO2 Catalysis", "doi": "10.1000/abc", "pmid": "123456", "pubYear": 2024}]}
        }), encoding="utf-8")
        (in_dir / "pubmed.xml").write_text(
            '<PubmedArticleSet query_string="TITLE-ABS-KEY(CO2)"><PubmedArticle><MedlineCitation>'
            '<PMID>123456</PMID><Article><Journal><JournalIssue><PubDate><Year>2024</Year></PubDate></JournalIssue>'
            '<Title>J Catal</Title></Journal><ArticleTitle>CO2 Catalysis</ArticleTitle></Article>'
            '</MedlineCitation></PubmedArticle></PubmedArticleSet>',
            encoding="utf-8",
        )
        (in_dir / "openalex.json").write_text(json.dumps({
            "source_db": "openalex_local",
            "results": [{"id": "W1", "display_name": "Zeolite Study", "publication_year": 2023, "is_retracted": True, "abstract_inverted_index": {"Good": [0], "stability.": [1]}}],
        }), encoding="utf-8")
        (in_dir / "cnki.csv").write_text("篇名,作者,刊名,年,DOI\n催化研究,张三,催化学报,2023,bad_doi\n", encoding="utf-8")
        out_p = tmp / "merge.json"
        p = run_py(MERGER, ["--input-dir", str(in_dir), "--out", str(out_p)])
        assert p.returncode == 0, p.stderr
        m = json.loads(out_p.read_text(encoding="utf-8"))
        assert m["merge_summary"]["raw_total_records"] == 5
        assert m["merge_summary"]["duplicates_merged_count"] == 2
        assert m["merge_summary"]["merged_unique_records"] == 3
        assert any(u["issue_type"] == "query_drift" for u in m["uncertainties"])
        cn_rec = next(r for r in m["merged_records"] if r["title"] == "催化研究")
        assert cn_rec["field_status"]["doi"] == "unknown_unparsed"


def test_pubmed_retraction_concept_drift_and_author_conflict() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "MDB-ADV-2",
            "query_plan": {"concepts": ["perovskite solar"], "year_range": [2020, 2025]},
            "database_responses": [
                {
                    "source_db": "crossref_local",
                    "query_string": "unrelated biology query",
                    "degradation_status": "offline_snapshot_only",
                    "records": [{"id": "C1", "title": "Perovskite Stability", "doi": "10.1000/p1", "authors": ["Li, H."], "year": 2024}],
                }
            ],
        }), encoding="utf-8")
        (in_dir / "pubmed.xml").write_text(
            '<PubmedArticleSet query_string="perovskite[tiab]"><PubmedArticle><MedlineCitation>'
            '<PMID>998877</PMID><Article><Journal><JournalIssue><PubDate><Year>2024</Year></PubDate></JournalIssue>'
            '<Title>Nature</Title></Journal><ArticleTitle>Perovskite Stability</ArticleTitle>'
            '<ELocationID EIdType="doi">10.1000/p1</ELocationID>'
            '<AuthorList><Author><LastName>Zhang</LastName><ForeName>M</ForeName></Author></AuthorList>'
            '<PublicationTypeList><PublicationType>Retracted Publication</PublicationType></PublicationTypeList>'
            '</Article></MedlineCitation></PubmedArticle></PubmedArticleSet>',
            encoding="utf-8",
        )
        out_p = tmp / "merge2.json"
        p = run_py(MERGER, ["--input-dir", str(in_dir), "--out", str(out_p)])
        assert p.returncode == 0, p.stderr
        m = json.loads(out_p.read_text(encoding="utf-8"))
        assert m["merged_records"][0]["retracted_flag"] is True
        assert any(c["field"] == "authors" for c in m["field_conflicts"])
        assert any(u["issue_type"] == "query_drift" for u in m["uncertainties"])


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
    test_transitive_xml_openalex_cjk_and_query_drift()
    test_pubmed_retraction_concept_drift_and_author_conflict()
