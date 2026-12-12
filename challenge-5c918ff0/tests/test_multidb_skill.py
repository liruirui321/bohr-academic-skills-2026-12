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

    sm_txt = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    n_lines = len(sm_txt.splitlines())
    assert 65 <= n_lines <= 74, f"SKILL.md lines {n_lines} outside [65, 74]"
    assert len(sm_txt.encode("utf-8")) <= 5400, "SKILL.md > 5400 bytes"
    fm_match = re.match(r"^---\n(.*?)\n---", sm_txt, re.DOTALL)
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
                "database_bias_and_dedup_audit": m["database_bias_and_dedup_audit"],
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


def test_transitive_xml_openalex_cjk_and_query_drift() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "MDB-ADV-1",
            "query_plan": {"concepts": ["CO2 hydrogenation"], "year_range": [2020, 2025], "target_databases": ["crossref_local", "pubmed_local", "openalex_local", "scopus_local", "arxiv_local"]},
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
        qa = m["query_adaptations"]
        assert "TITLE-ABS-KEY(" in qa["scopus_local"] and "PUBYEAR > 2019" in qa["scopus_local"]
        assert "submittedDate:[202001010000 TO 202512312359]" in qa["arxiv_local"]
        assert "title_and_abstract.search" in qa["openalex_local"]
        assert "query.bibliographic=" in qa["crossref_local"]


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


def test_preprint_linkage_erratum_and_ris_bib_audit() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "MDB-ADV-3",
            "query_plan": {"concepts": ["zeolite membrane"], "year_range": [2022, 2025], "target_databases": ["arxiv_local", "scopus_local", "crossref_local"]},
        }), encoding="utf-8")
        (in_dir / "arxiv.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom">'
            '<title>arXiv Query: ti:"zeolite membrane"</title>'
            '<entry><id>http://arxiv.org/abs/2405.01234v1</id><published>2024-05-01T00:00:00Z</published>'
            '<title>Zeolite Membrane Separation Under Steam</title><author><name>Chen, W.</name></author></entry></feed>',
            encoding="utf-8",
        )
        (in_dir / "scopus.ris").write_text(
            "TY  - JOUR\nTI  - Zeolite Membrane Separation Under Steam\nAU  - Chen, W.\n"
            "JO  - J. Membr. Sci.\nPY  - 2024\nDO  - 10.1016/j.memsci.2024.100\nER  -\n",
            encoding="utf-8",
        )
        (in_dir / "crossref.json").write_text(json.dumps({
            "message": {
                "query": {"query.bibliographic": "zeolite membrane"},
                "items": [
                    {
                        "DOI": "10.1016/j.memsci.2024.101",
                        "title": ["Erratum: Zeolite Membrane Separation Under Steam"],
                        "author": [{"family": "Chen", "given": "W."}],
                        "container-title": ["J. Membr. Sci."],
                        "published-print": {"date-parts": [[2024]]},
                        "type": "erratum",
                        "update-to": [{"DOI": "10.1016/j.memsci.2024.100", "type": "erratum", "label": "Erratum"}],
                    }
                ],
            }
        }), encoding="utf-8")
        out_p = tmp / "merge3.json"
        p = run_py(MERGER, ["--input-dir", str(in_dir), "--out", str(out_p)])
        assert p.returncode == 0, p.stderr
        m = json.loads(out_p.read_text(encoding="utf-8"))
        assert m["merge_summary"]["raw_total_records"] == 3
        assert m["merge_summary"]["duplicates_merged_count"] == 1
        assert m["merge_summary"]["merged_unique_records"] == 2
        assert len(m["preprint_published_linkage"]) == 1
        assert len(m["erratum_correction_links"]) == 1
        target_rec = next(r for r in m["merged_records"] if r["doi"] == "10.1016/j.memsci.2024.100")
        assert target_rec["has_erratum_or_correction"] is True
        audit = m["database_bias_and_dedup_audit"]
        assert audit["dedup_tier_breakdown"]["fuzzy_title_author_year"] == 1
        assert audit["erratum_correction_link_count"] == 1


def test_retraction_in_directionality_and_malformed_resilience() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        (in_dir / "case.json").write_text(json.dumps({"case_id": "MDB-R2-DIR"}), encoding="utf-8")
        (in_dir / "pubmed.xml").write_text(
            '<PubmedArticleSet><PubmedArticle><MedlineCitation>'
            '<PMID>11111</PMID><Article><Journal><JournalIssue><PubDate><Year>2024</Year></PubDate></JournalIssue>'
            '<Title>Nature</Title></Journal><ArticleTitle>Target Paper</ArticleTitle></Article>'
            '<CommentsCorrectionsList><CommentsCorrections RefType="RetractionIn"><RefSource>Nature 2025</RefSource><PMID>22222</PMID></CommentsCorrections></CommentsCorrectionsList>'
            '</MedlineCitation></PubmedArticle>'
            '<PubmedArticle><MedlineCitation><PMID>22222</PMID><Article><Journal><JournalIssue><PubDate><Year>2025</Year></PubDate></JournalIssue>'
            '<Title>Nature</Title></Journal><ArticleTitle>Notice of Retraction: Target Paper</ArticleTitle></Article></MedlineCitation></PubmedArticle>'
            '</PubmedArticleSet>',
            encoding="utf-8",
        )
        (in_dir / "corrupt.xml").write_text("<PubmedArticleSet><bad></PubmedArticleSet>", encoding="utf-8")
        out_p = tmp / "r2.json"
        p = run_py(MERGER, ["--input-dir", str(in_dir), "--out", str(out_p)])
        assert p.returncode == 0, p.stderr
        m = json.loads(out_p.read_text(encoding="utf-8"))
        target_p = next(r for r in m["merged_records"] if r["pmid"] == "11111")
        notice_p = next(r for r in m["merged_records"] if r["pmid"] == "22222")
        assert target_p["retracted_flag"] is True
        assert notice_p["retracted_flag"] is False
        assert any(u["issue_type"] == "source_degradation" for u in m["uncertainties"])


def test_wos_ieee_prisma_homonym_and_resilient_fallback() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        mat = tmp / "materials"
        mat.mkdir()
        (mat / "case.json").write_text(json.dumps({
            "case_id": "MDB-WOS-IEEE-HOM",
            "query_plan": {"concepts": ["solid electrolyte"], "year_range": [2021, 2025], "target_databases": ["wos_local", "ieee_local", "scopus_local"]},
            "database_responses": [
                {
                    "source_db": "wos_local",
                    "query_string": "TS=(\"solid electrolyte\") AND PY=(2021-2025)",
                    "degradation_status": "offline_snapshot_only",
                    "records": [{"id": "W1", "title": "Solid Electrolyte Interface Study", "authors": ["Zhang, Wei"], "year": 2024, "journal": "J. Power Sources"}],
                },
                {
                    "source_db": "ieee_local",
                    "query_string": "(\"Document Title\":\"solid electrolyte\" OR \"Abstract\":\"solid electrolyte\")",
                    "degradation_status": "offline_snapshot_only",
                    "records": [{"id": "I1", "title": "Solid Electrolyte Interface Study", "authors": ["Zhang, Lei"], "year": 2024, "journal": "IEEE Trans."}],
                },
                {
                    "source_db": "scopus_local",
                    "query_string": "TITLE-ABS-KEY(\"solid electrolyte\") AND PUBYEAR > 2020 AND PUBYEAR < 2026",
                    "degradation_status": "offline_snapshot_only",
                    "records": [{"id": "S1", "title": "Solid Electrolyte Interface Study", "authors": ["Zhang, W."], "year": 2024, "journal": "Journal of Power Sources"}],
                },
            ],
        }), encoding="utf-8")
        out_p = tmp / "work" / "multidb_merge.json"
        p = subprocess.run([sys.executable, "-B", str(MERGER), "--out", str(out_p)], cwd=str(tmp), capture_output=True, text=True, check=False)
        assert p.returncode == 0, p.stderr
        m = json.loads(out_p.read_text(encoding="utf-8"))
        assert m["query_adaptations"]["wos_local"].startswith("TS=(")
        assert '"Document Title":' in m["query_adaptations"]["ieee_local"]
        # Homonym guard keeps Zhang, Wei separate from Zhang, Lei while merging Zhang, W. with Zhang, Wei
        assert m["merge_summary"]["merged_unique_records"] == 2
        assert m["merge_summary"]["prisma_reconciliation"]["conservation_ok"] is True
        assert m["status"] == "success" and m["uncertainties"] == []
        assert "language_bias" in m["database_bias_and_dedup_audit"]
        assert "date_coverage" in m["database_bias_and_dedup_audit"]


def test_w11_blind_sim_regressions() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        # 1. Clean Journal Article vs Article synonym -> status=success, uncertainties=[], --emit-result
        clean_in, clean_out = tmp / "clean_in", tmp / "clean_out"
        clean_in.mkdir(); clean_out.mkdir()
        (clean_in / "case.json").write_text(json.dumps({
            "case_id": "W11-5C91-CLEAN",
            "query_plan": {"concepts": ["perovskite", "stability"], "year_range": [2022, 2024], "target_databases": ["pubmed_local", "scopus_local"]},
            "database_responses": [
                {"source_db": "pubmed_local", "query_string": "perovskite[tiab] AND stability[tiab]", "degradation_status": "offline_snapshot_only", "records": [{"id": "P1", "doi": "10.1021/j.1", "title": "Perovskite Stability", "journal": "Journal of the American Chemical Society", "publication_type": "Journal Article", "year": 2023}]},
                {"source_db": "scopus_local", "query_string": "TITLE-ABS-KEY(perovskite AND stability)", "degradation_status": "offline_snapshot_only", "records": [{"id": "S1", "doi": "10.1021/j.1", "title": "Perovskite Stability", "journal": "J. Am. Chem. Soc.", "publication_type": "Article", "year": 2023}]},
            ],
        }), encoding="utf-8")
        assert run_py(MERGER, ["--input-dir", str(clean_in), "--out", str(tmp / "cm.json"), "--emit-result", "--out-dir", str(clean_out)]).returncode == 0
        cres = json.loads((clean_out / "result.json").read_text(encoding="utf-8"))
        assert cres["status"] == "success" and cres["uncertainties"] == []
        assert run_py(VALIDATOR, ["--case-json", str(clean_in / "case.json"), "--merge-json", str(tmp / "cm.json"), "--out-dir", str(clean_out)]).returncode == 0
        # Validator must reject status=success when uncertainties is non-empty
        cres["uncertainties"] = [{"issue_type": "query_drift", "description": "bad"}]
        (clean_out / "result.json").write_text(json.dumps(cres), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(clean_in / "case.json"), "--merge-json", str(tmp / "cm.json"), "--out-dir", str(clean_out)]).returncode == 1

        # 2. Homonym (Wang, Li vs Wang, Lei), differing DOIs, and partial concept drop query_drift
        trap_in = tmp / "trap_in"
        trap_in.mkdir()
        (trap_in / "case.json").write_text(json.dumps({
            "case_id": "W11-5C91-TRAP",
            "query_plan": {"concepts": ["solid state electrolyte", "dendrite suppression"], "year_range": [2021, 2024], "target_databases": ["wos_local", "ieee_local"]},
            "database_responses": [
                {"source_db": "wos_local", "query_string": 'TS=("solid state electrolyte") AND PY=(2021-2024)', "degradation_status": "offline_snapshot_only", "records": [{"id": "W1", "doi": "10.1016/a.1", "title": "Lithium metal dendrite suppression via halide coating", "authors": ["Wang, Li"], "year": 2023}]},
                {"source_db": "ieee_local", "query_string": '"Document Title":"solid state electrolyte" AND "Document Title":"dendrite suppression"', "degradation_status": "offline_snapshot_only", "records": [{"id": "I1", "doi": "10.1109/b.2", "title": "Lithium metal dendrite suppression via halide coating", "authors": ["Wang, Lei"], "year": 2023}]},
            ],
        }), encoding="utf-8")
        assert run_py(MERGER, ["--input-dir", str(trap_in), "--out", str(tmp / "tm.json")]).returncode == 0
        tm = json.loads((tmp / "tm.json").read_text(encoding="utf-8"))
        assert tm["merge_summary"]["merged_unique_records"] == 2
        assert any(u["issue_type"] == "query_drift" and u.get("source_db") == "wos_local" for u in tm["uncertainties"])


def test_w16b_prisma_flow_boolean_lang_cnki_drift_and_zero_fabrication() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, out_dir = tmp / "input", tmp / "output"
        in_dir.mkdir(); out_dir.mkdir()
        (in_dir / ".DS_Store").write_bytes(b"\x00\x01")
        (in_dir / "._case.json").write_bytes(b"\x00\x05")
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "W16B-CROWN",
            "query_plan": {
                "concepts": [
                    {"term": "solid electrolyte", "synonyms": ["solid-state electrolyte"], "mesh": "Solid Electrolytes", "emtree": "solid electrolyte"},
                    "dendrite suppression OR dendrite growth",
                ],
                "year_range": [2021, 2025],
                "languages": ["English", "Chinese"],
                "target_databases": ["pubmed_local", "scopus_local", "wos_local", "ieee_local", "cnki_export", "embase_local"],
            },
            "database_responses": [
                {"source_db": "pubmed_local", "query_string": "solid electrolyte[tiab] AND dendrite[tiab]", "degradation_status": "offline_snapshot_only", "records": [{"id": "P1", "title": "<i>In situ</i> Dendrite Suppression Study", "authors": ["Zhang W"], "year": 2024, "pmid": "777001"}]},
                {"source_db": "scopus_local", "query_string": "TI='solid electrolyte'", "degradation_status": "offline_snapshot_only", "records": [{"id": "S1", "title": "In situ Dendrite Suppression Study", "authors": ["Zhang, W."], "year": 2024, "doi": "10.1016/j.syn.1"}]},
            ],
        }), encoding="utf-8")
        mp, mdp = tmp / "work" / "m.json", tmp / "work" / "m.md"
        assert run_py(MERGER, ["--input-dir", str(in_dir), "--out", str(mp), "--md-out", str(mdp), "--emit-result", "--out-dir", str(out_dir)]).returncode == 0
        m = json.loads(mp.read_text(encoding="utf-8"))
        assert not any(f["path"].startswith(".") for f in m["files_inventory"])
        assert m["merge_summary"]["duplicates_merged_count"] == 1 and m["merge_summary"]["merged_unique_records"] == 1
        pf = m["merge_summary"]["prisma_reconciliation"]["prisma_flow"]
        assert pf["prisma_equation_ok"] is True and pf["identified_total"] - pf["duplicates_removed"] == pf["records_screened"]
        qa = m["query_adaptations"]
        assert 'Solid Electrolytes"[mh]' in qa["pubmed_local"] and "english[la]" in qa["pubmed_local"]
        assert "LANGUAGE(english OR chinese)" in qa["scopus_local"] and "LA=(English OR Chinese)" in qa["wos_local"]
        assert "'solid electrolyte'/exp" in qa["embase_local"]
        assert any(u["issue_type"] == "query_drift" and u.get("source_db") == "scopus_local" for u in m["uncertainties"])
        assert "PRISMA Flow" in mdp.read_text(encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--merge-json", str(mp), "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        # Fabricated title must fail
        bad_t = json.loads(json.dumps(res))
        bad_t["result"]["merged_records"][0]["title"] = "Completely Fabricated Phantom Study 2099"
        (out_dir / "result.json").write_text(json.dumps(bad_t), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--merge-json", str(mp), "--out-dir", str(out_dir)]).returncode == 1
        # Fabricated DOI with real title must fail
        bad_d = json.loads(json.dumps(res))
        bad_d["result"]["merged_records"][0]["doi"] = "10.9999/fabricated.doi.999"
        (out_dir / "result.json").write_text(json.dumps(bad_d), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--merge-json", str(mp), "--out-dir", str(out_dir)]).returncode == 1
        # Broken second PRISMA equation (screened != included + excluded) must fail even if prisma_equation_ok=True
        bad_p = json.loads(json.dumps(res))
        bad_p["result"]["merge_summary"]["prisma_reconciliation"]["prisma_flow"]["records_included_primary"] = 99
        (out_dir / "result.json").write_text(json.dumps(bad_p), encoding="utf-8")
        assert run_py(VALIDATOR, ["--case-json", str(in_dir / "case.json"), "--merge-json", str(mp), "--out-dir", str(out_dir)]).returncode == 1

        # Corrupt case.json -> non-empty fallback case_id + parse_warnings + parse_error in slog & uncertainties
        cor_in = tmp / "corrupt_case"
        cor_in.mkdir()
        (cor_in / "case.json").write_text("{corrupt", encoding="utf-8")
        cm_p = tmp / "corrupt_m.json"
        assert run_py(MERGER, ["--input-dir", str(cor_in), "--out", str(cm_p)]).returncode == 0
        cm = json.loads(cm_p.read_text(encoding="utf-8"))
        assert cm["case_id"] == "corrupt_case" and cm["parse_warnings"]
        assert any(s.get("parse_error") for s in cm["source_execution_log"])
        assert any(u.get("issue_type") == "source_degradation" for u in cm["uncertainties"])


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
    test_transitive_xml_openalex_cjk_and_query_drift()
    test_pubmed_retraction_concept_drift_and_author_conflict()
    test_preprint_linkage_erratum_and_ris_bib_audit()
    test_retraction_in_directionality_and_malformed_resilience()
    test_w11_blind_sim_regressions()
    test_wos_ieee_prisma_homonym_and_resilient_fallback()
    test_w16b_prisma_flow_boolean_lang_cnki_drift_and_zero_fabrication()
