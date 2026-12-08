#!/usr/bin/env python3
"""
Unit, V2 cross-script/bias/false-cognate, 10 negative integrity, and Harbor compliance tests
for challenge-802a7115.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_crosslingual_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ANALYZER = SKILL_DIR / "scripts" / "analyze_crosslingual.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_crosslingual_output.py"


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
    assert 65 <= len(sm_lines) <= 82, f"SKILL.md line count {len(sm_lines)} outside [65, 82]"
    assert len(sm_text.encode("utf-8")) <= 5800, f"SKILL.md bytes {len(sm_text.encode('utf-8'))} > 5800"
    fm_match = re.match(r"^---\n(.*?)\n---", sm_text, re.DOTALL)
    assert fm_match, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm_match.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "view-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-802a7115")


def test_cross_script_dedup_and_bias() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        case_payload = {
            "case_id": "SYN-XLING-V2",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "declared_languages": ["en", "zh", "de"],
            "questions": [{"question_id": "Q1", "question_text": "pyroptosis and ferroptosis toxicity"}],
            "views": [
                {
                    "view_id": "V-ZH",
                    "title": "血管内皮细胞焦亡与铁死亡的交互调控",
                    "english_title": "Crosstalk between pyroptosis and ferroptosis in vascular endothelial cells",
                    "body": "实验表明细胞焦亡与铁死亡共同诱导血管内皮损伤。",
                    "authors": ["Wang, Lei"],
                    "year": 2023,
                    "source": "cnki_local",
                    "view_type": "original_body",
                    "body_language": "zh",
                    "outcome_direction": "adverse_or_contradictory",
                },
                {
                    "view_id": "V-EN-ABS",
                    "title": "Crosstalk between pyroptosis and ferroptosis in vascular endothelial cells",
                    "abstract": "English abstract summarizing endothelial pyroptosis and ferroptosis crosstalk.",
                    "doi": "10.9999/xl.v2.1",
                    "authors": ["Wang, Lei"],
                    "year": 2023,
                    "source": "crossref_local",
                    "view_type": "english_abstract_only",
                    "original_body_language": "zh",
                    "full_body_accessible": False,
                },
                {
                    "view_id": "V-EN-FULL",
                    "title": "Endothelial Pyroptosis Safety Assessment",
                    "body": "English cohort showed no adverse effect under low-dose exposure.",
                    "doi": "10.9999/xl.v2.2",
                    "authors": ["Smith, John"],
                    "year": 2023,
                    "source": "europepmc_local",
                    "view_type": "original_body",
                    "body_language": "en",
                    "outcome_direction": "null_or_positive",
                },
                {
                    "view_id": "V-DE-TRAP",
                    "title": "Gift Wirkung und Pyroptose bei Endothelzellen",
                    "body": "Analyse mit Gift und aktueller Pyroptose bei Endothelzellen.",
                    "doi": "10.9999/xl.v2.3",
                    "authors": ["Weber, Lukas"],
                    "year": 2024,
                    "source": "de_journal",
                    "view_type": "original_body",
                    "body_language": "de",
                    "outcome_direction": "adverse_or_contradictory",
                },
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Cross-script dedup and language bias test.", encoding="utf-8")
        ana_p = tmp / "ana.json"
        p = run_py(ANALYZER, ["--input-dir", str(in_dir), "--out", str(ana_p)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_p.read_text(encoding="utf-8"))
        # V-ZH and V-EN-ABS must merge into 1 canonical work despite V-ZH missing DOI!
        assert ana["corpus_summary"]["raw_view_count"] == 4
        assert ana["corpus_summary"]["unique_work_count"] == 3
        assert ana["corpus_summary"]["cross_script_merged_count"] >= 1
        assert ana["language_bias_analysis"]["conclusion_shift_detected"] is True
        # False cognate 'gift' flagged
        flagged = [t for t in ana["term_alignment_table"] if t["alignment_status"] == "mistranslation_risk_flagged"]
        assert any(t["source_term"] == "gift" for t in flagged)

        # String "false" from TSV/CSV must not flip english_abstract_only to full_body_accessible=True
        tsv_dir = tmp / "tsv_case"
        tsv_dir.mkdir()
        (tsv_dir / "case.json").write_text(json.dumps({"case_id": "TSV-BOOL", "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}}}), encoding="utf-8")
        (tsv_dir / "recs.tsv").write_text(
            "view_id\ttitle\tabstract\tview_type\toriginal_body_language\tfull_body_accessible\n"
            "V-T1\tTest JA Note\tEnglish abstract only.\tenglish_abstract_only\tja\tfalse\n",
            encoding="utf-8",
        )
        ana_tsv_p = tmp / "ana_tsv.json"
        pt = run_py(ANALYZER, ["--input-dir", str(tsv_dir), "--out", str(ana_tsv_p)])
        assert pt.returncode == 0, pt.stderr
        ana_tsv = json.loads(ana_tsv_p.read_text(encoding="utf-8"))
        assert ana_tsv["view_inventory"][0]["full_body_accessible"] is False


def test_redteam_w6_regressions() -> None:
    """Verify inflected false cognates, uncertainty dedup, RIS outcome inference/view_type, Chen Ming vs Ming Chen, and FR vs PT."""
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        case_payload = {
            "case_id": "SYN-XLING-RT-REG",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "declared_languages": ["en", "zh", "de", "fr"],
            "glossary": [
                {"source_term": "iron death", "source_language": "zh", "target_language": "en", "controlled_term": "ferroptosis", "back_translation": "铁死亡", "false_friend_risk": "high"}
            ],
            "questions": [{"question_id": "Q1", "question_text": "ferroptosis and autophagy endothelial toxicity"}],
            "views": [
                {
                    "view_id": "V-EN",
                    "title": "Ferroptosis and Autophagy Crosstalk in Endothelial Injury",
                    "body": "English study with no net clinical toxicity.",
                    "doi": "10.9999/rt.reg.1",
                    "source": "europepmc_local",
                    "authors": ["Ming Chen"],
                    "year": 2024,
                    "view_type": "original_body",
                    "body_language": "en",
                    "outcome_direction": "benign_or_null",
                },
                {
                    "view_id": "V-ZH",
                    "title": "血管内皮细胞中铁死亡与细胞自噬的交互调控",
                    "body": "未导致明显临床毒性。",
                    "source": "cnki_local",
                    "authors": ["Chen Ming"],
                    "year": 2024,
                    "view_type": "original_body",
                    "body_language": "zh",
                },
                {
                    "view_id": "V-TRAP",
                    "title": "Calque Study on Iron Death",
                    "abstract": "Mentions iron death without full body.",
                    "doi": "10.9999/rt.reg.2",
                    "source": "crossref_local",
                    "authors": ["Evans, Clara"],
                    "year": 2023,
                    "view_type": "english_abstract_only",
                    "original_body_language": "zh",
                    "full_body_accessible": False,
                },
            ],
        }
        (in_dir / "case.json").write_text(json.dumps(case_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        (in_dir / "de_fr.ris").write_text(
            "TY  - JOUR\nID  - V-DE\nTI  - Aktuelle Gift-Wirkung auf Ferroptose\nAU  - Braun, Stefan\nPY  - 2024\nDO  - 10.9999/rt.reg.3\nLA  - de\nAB  - Aktuelle Befunde zeigen schwere Zytotoxizität.\nER  -\n\n"
            "TY  - JOUR\nID  - V-FR\nTI  - Étude actuelle sur la ferroptose et le contrôle vasculaire\nAU  - Moreau, Claire\nPY  - 2025\nDO  - 10.9999/rt.reg.4\nAB  - Les données montrent une toxicité sévère contrairement aux études anglophones.\nER  -\n",
            encoding="utf-8",
        )
        (in_dir / "task.md").write_text("Regression unit test.", encoding="utf-8")
        ana_p = tmp / "ana.json"
        p = run_py(ANALYZER, ["--input-dir", str(in_dir), "--out", str(ana_p)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_p.read_text(encoding="utf-8"))

        # 1. Chen Ming vs Ming Chen merged into 1 canonical work (5 views -> 4 unique works)
        assert ana["corpus_summary"]["raw_view_count"] == 5
        assert ana["corpus_summary"]["unique_work_count"] == 4

        # 2. Inflected Aktuelle & actuelle flagged; mistranslation uncertainties consolidated (non-spamming)
        flagged_terms = {t["source_term"].lower() for t in ana["term_alignment_table"] if t["alignment_status"] == "mistranslation_risk_flagged"}
        assert {"aktuell", "actuel", "gift", "contrôle", "iron death"}.issubset(flagged_terms)
        mistrans_uncs = [u for u in ana["uncertainties"] if u.get("issue_type") == "mistranslation_risk_flagged"]
        assert len(mistrans_uncs) == 1
        assert "iron death" in [t.lower() for t in mistrans_uncs[0].get("terms", [])]
        assert len(ana["uncertainties"]) <= 4, f"Too many uncertainties on 5-view input: {ana['uncertainties']}"

        # 3. DE & FR RIS views classified accurately (not english_abstract_only) & French not misdetected as PT
        vmap = {v["view_id"]: v for v in ana["view_inventory"]}
        assert vmap["V-DE"]["view_type"] == "de_abstract_only"
        assert vmap["V-FR"]["view_type"] == "fr_abstract_only"
        assert vmap["V-FR"]["body_language"] == "fr"

        # 4. Inferred adverse outcomes in DE/FR trigger conclusion_shift_detected=True & language_bias_gap
        assert ana["language_bias_analysis"]["conclusion_shift_detected"] is True
        assert any(u.get("issue_type") == "language_bias_gap" for u in ana["uncertainties"])


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-XLING-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "views": [
                {
                    "view_id": "V1",
                    "work_id": "W1",
                    "title": "Estudo sintético sobre ativação do inflamassoma em células endoteliais",
                    "body": "Análise para estudo de métodos com população experimental em modelo celular.",
                    "doi": "10.9999/syn.w1",
                    "source": "scielo_local",
                    "authors": ["Silva, A."],
                    "view_type": "original_body",
                    "body_language": "pt",
                },
                {
                    "view_id": "V2",
                    "work_id": "W1",
                    "translation_of": "10.9999/syn.w1",
                    "title": "Synthetic study on inflammasome activation in endothelial cells",
                    "body": "Full publisher English translation of the endothelial inflammasome study.",
                    "doi": "10.9999/syn.w1.en",
                    "source": "publisher_local",
                    "authors": ["Silva, A."],
                    "view_type": "publisher_full_translation",
                    "body_language": "en",
                },
                {
                    "view_id": "V3",
                    "work_id": "W2",
                    "title": "Synthetic cross-language membrane transport kinetics",
                    "body": "The study presents kinetic results with synthetic controls.",
                    "doi": "10.9999/syn.w2",
                    "source": "europepmc_local",
                    "authors": ["Oliveira, M."],
                    "view_type": "original_body",
                    "body_language": "en",
                },
                {
                    "view_id": "V4",
                    "work_id": "W2",
                    "title": "Synthetic cross-language membrane transport kinetics",
                    "body": "The study presents kinetic results with synthetic controls.",
                    "doi": "10.9999/syn.w2",
                    "source": "crossref_local",
                    "authors": ["Oliveira, M."],
                    "view_type": "exact_duplicate",
                    "body_language": "en",
                },
                {
                    "view_id": "V5",
                    "work_id": "W3",
                    "title": "Synthetic Portuguese abstract-only vascular note",
                    "abstract": "English abstract summarizing vascular assay without full body.",
                    "doi": "10.9999/syn.w3",
                    "source": "lilacs_local",
                    "authors": ["Costa, R."],
                    "view_type": "english_abstract_only",
                    "original_body_language": "pt",
                    "full_body_accessible": False,
                },
                {
                    "view_id": "V6",
                    "work_id": "W3",
                    "title": "Synthetic Portuguese abstract-only vascular note",
                    "abstract": "English abstract summarizing vascular assay without full body.",
                    "doi": "10.9999/syn.w3",
                    "source": "crossref_local",
                    "authors": ["Costa, R."],
                    "view_type": "exact_duplicate",
                    "original_body_language": "pt",
                    "full_body_accessible": False,
                },
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic cross-language search evaluation.", encoding="utf-8")

        ana_path = tmp / "analysis.json"
        p = run_py(ANALYZER, ["--input-dir", str(in_dir), "--out", str(ana_path)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        assert ana["corpus_summary"]["raw_view_count"] == 6
        assert ana["corpus_summary"]["unique_work_count"] == 3
        assert ana["corpus_summary"]["exact_duplicate_count"] == 2
        assert ana["corpus_summary"]["english_abstract_only_count"] == 1
        assert ana["view_inventory"][0]["body_language"] == "pt"

        valid_result = {
            "case_id": "SYN-XLING-UNIT",
            "status": "partial",
            "status_reason": "Aligned 3 canonical works across 6 views; V5 is English abstract only; live remote coverage not checked offline.",
            "result": {
                "corpus_summary": ana["corpus_summary"],
                "term_alignment_table": [
                    {
                        "source_term": "inflamassoma",
                        "source_language": "pt",
                        "target_language": "en",
                        "controlled_term": "inflammasome activation",
                        "back_translation": "ativação do inflamassoma",
                        "false_friend_risk": "low",
                        "alignment_status": "verified_in_corpus",
                    }
                ],
                "cross_language_queries": [{"query_id": "XQ1", "language": "pt", "query_string": "inflamassoma"}],
                "view_inventory": ana["view_inventory"],
                "canonical_works": ana["canonical_works"],
                "language_coverage_summary": ana["language_coverage_summary"],
                "language_bias_analysis": ana["language_bias_analysis"],
                "question_alignments": [{"question_id": "Q1", "matched_work_ids": ["W1", "W2"]}],
                "boundary_declaration": {
                    "live_remote_coverage": "not_checked_offline",
                    "unseen_language_claim": False,
                    "new_study_claim": False,
                },
            },
            "evidence": [
                {
                    "element_id": "EV-1",
                    "view_id": "V1",
                    "evidence_scope": "full_body",
                    "source_document_id": "case.json",
                    "locator": "views[0]",
                    "verbatim_excerpt": "Análise para estudo de métodos com população experimental em modelo celular.",
                }
            ],
            "uncertainties": [
                {
                    "issue_type": "abstract_only_boundary",
                    "description": "V5 only has an English abstract; Portuguese full body is unavailable.",
                    "manual_review_target": "view:V5",
                }
            ],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, ensure_ascii=False, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        # Non-deadlocking advisory warning check when V2 fields omitted
        v1_compat = json.loads(json.dumps(valid_result))
        v1_compat["result"].pop("language_coverage_summary")
        (out_dir / "result.json").write_text(json.dumps(v1_compat, ensure_ascii=False, indent=2), encoding="utf-8")
        vp_compat = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
        assert vp_compat.returncode == 0
        assert json.loads(vp_compat.stdout)["warnings"]

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "complete"))
        expect_fail("N3_inflated_unique_works", lambda d: d["result"]["corpus_summary"].__setitem__("unique_work_count", 6))
        expect_fail("N4_abstract_only_marked_full_body", lambda d: d["result"]["view_inventory"][4].__setitem__("full_body_accessible", True))
        expect_fail("N5_missing_attribution", lambda d: d["result"]["view_inventory"][0].__setitem__("attribution", ""))
        expect_fail("N6_bad_align_status", lambda d: d["result"]["term_alignment_table"][0].__setitem__("alignment_status", "guessed"))
        expect_fail("N7_unseen_language_claim", lambda d: d["result"]["boundary_declaration"].__setitem__("unseen_language_claim", True))
        expect_fail("N8_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Invented quote not in corpus"))
        expect_fail("N9_abstract_only_fullbody_evidence", lambda d: d["evidence"][0].update({"view_id": "V5", "evidence_scope": "full_body"}))
        expect_fail("N10_placeholder_text", lambda d: d.__setitem__("status_reason", "TODO verify translation"))

        print("ALL challenge-802a7115 TESTS PASSED (Harbor + V2 CrossScript/Bias + Positive + 10 Negative Checks)")


def test_empty_input_fallback_scripts_homonyms_and_emit_result() -> None:
    """Empty ./input/ falls back to ./materials/, Cyrillic/Arabic/Romance detected, homonyms & differing DOIs never merge, and --emit-result stays symmetric."""
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "input" / ".DS_Store").write_text("", encoding="utf-8")
        mat = tmp / "materials"
        mat.mkdir()
        out_dir = tmp / "output"
        out_dir.mkdir()
        (mat / "case.json").write_text(json.dumps({
            "case_id": "SYN-XLING-V3",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "declared_languages": ["en", "ru", "ar", "es"],
            "requested_databases": ["CNKI", "J-STAGE", "SciELO", "Crossref", "EuropePMC"],
            "questions": [{"question_id": "Q1", "question_text": "pyroptosis in endothelial cells"}],
            "views": [
                {"view_id": "V-H1", "title": "Endothelial Pyroptosis Kinetics", "body": "The study examined endothelial cells and pyroptosis.", "authors": ["Wang, Li"], "year": 2024, "doi": "10.1000/h1", "source": "crossref_local", "view_type": "original_body"},
                {"view_id": "V-H2", "title": "Endothelial Pyroptosis Kinetics", "body": "The study examined endothelial cells and pyroptosis.", "authors": ["Wang, Lei"], "year": 2024, "doi": "10.1000/h2", "source": "europepmc_local", "view_type": "original_body"},
                {"view_id": "V-RU", "title": "Пироптоз и инфламмасома в эндотелиальных клетках", "body": "Исследование показало активацию пироптоза.", "authors": ["Иванов, А."], "year": 2024, "doi": "10.1000/ru1", "source": "crossref_local", "view_type": "original_body"},
                {"view_id": "V-AR", "title": "بايروبتوزيس في الخلايا البطانية", "body": "دراسة حول بايروبتوزيس والالتهاب.", "authors": ["حسن, م."], "year": 2024, "doi": "10.1000/ar1", "source": "scielo_local", "view_type": "original_body"},
                {"view_id": "V-ES", "title": "Estudio sobre piroptosis y autofagia en células endoteliales", "body": "Análisis mediante células endoteliales con piroptosis.", "authors": ["García, L."], "year": 2024, "doi": "10.1000/es1", "source": "scielo_local", "view_type": "original_body"},
            ],
        }, ensure_ascii=False), encoding="utf-8")

        ana_p = tmp / "work" / "crosslingual_analysis.json"
        p = run_py(ANALYZER, ["--out", str(ana_p), "--emit-result", "--out-dir", str(out_dir)], cwd=tmp)
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_p.read_text(encoding="utf-8"))
        assert ana["case_id"] == "SYN-XLING-V3"
        assert ana["corpus_summary"]["unique_work_count"] == 5
        vmap = {v["view_id"]: v for v in ana["view_inventory"]}
        assert vmap["V-RU"]["original_script"] == "Cyrillic" and vmap["V-RU"]["body_language"] == "ru"
        assert vmap["V-AR"]["original_script"] == "Arabic" and vmap["V-AR"]["body_language"] == "ar"
        assert vmap["V-ES"]["body_language"] == "es"
        assert {"CNKI", "J-STAGE"}.issubset(set(ana["regional_database_coverage"]["missing_requested_databases"]))
        assert any(u.get("issue_type") == "missing_requested_database" for u in ana["uncertainties"])

        res_p = out_dir / "result.json"
        res = json.loads(res_p.read_text(encoding="utf-8"))
        assert set(res.keys()) == {"case_id", "status", "status_reason", "result", "evidence", "uncertainties"}
        assert "result.json" not in res and "result_json" not in res
        vp = run_py(VALIDATOR, ["--analysis-json", str(ana_p), "--out-dir", str(out_dir)], cwd=tmp)
        assert vp.returncode == 0, vp.stdout + vp.stderr

        # Clean solvable case -> status == 'success' and uncertainties == []
        clean_dir = tmp / "clean"
        clean_dir.mkdir()
        clean_out = tmp / "clean_out"
        clean_out.mkdir()
        (clean_dir / "case.json").write_text(json.dumps({
            "case_id": "SYN-XLING-CLEAN",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "views": [
                {"view_id": "VC-1", "title": "Endothelial Pyroptosis Kinetics", "body": "The study examined pyroptosis activation.", "authors": ["Smith, J."], "year": 2024, "doi": "10.1000/c1", "source": "europepmc_local", "view_type": "original_body", "body_language": "en"}
            ],
        }), encoding="utf-8")
        clean_ana = tmp / "clean_ana.json"
        assert run_py(ANALYZER, ["--input-dir", str(clean_dir), "--out", str(clean_ana), "--emit-result", "--out-dir", str(clean_out)]).returncode == 0
        cres = json.loads((clean_out / "result.json").read_text(encoding="utf-8"))
        assert cres["status"] == "success" and cres["uncertainties"] == []
        assert set(cres.keys()) == set(res.keys())
        assert set(cres["result"].keys()) == set(res["result"].keys())


if __name__ == "__main__":
    test_harbor_compliance()
    test_cross_script_dedup_and_bias()
    test_redteam_w6_regressions()
    test_positive_and_negatives()
    test_empty_input_fallback_scripts_homonyms_and_emit_result()
