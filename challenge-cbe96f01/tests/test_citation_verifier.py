#!/usr/bin/env python3
"""
Unit, >=10 negative integrity, and Harbor compliance tests for challenge-cbe96f01.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/test_citation_verifier.py -v
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
INSPECTOR = SKILL_DIR / "scripts" / "inspect_citation_case.py"
AUDITOR = SKILL_DIR / "scripts" / "audit_citation_output.py"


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
    assert 65 <= n_lines <= 88, f"SKILL.md lines={n_lines} outside [65, 88]"
    assert n_bytes <= 6200, f"SKILL.md bytes={n_bytes} > 6200"

    fm = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert fm, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-cbe96f01")


def test_atomic_parity_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()

        manuscript = "\n".join([
            "# Abstract",
            "We enrolled N = 120 patients and observed a 42% improvement in systolic control (p < 0.01) [1,2].",
            "",
            "# Methods",
            "We enrolled n = 80 participants under IRB protocol #2024-09.",
            "",
            "# Results",
            "Compound X reduced mortality by 18% (p = 0.08) as cited in [3] and confirmed by (Doe, 2023) [4].",
            "",
            "# Ethics",
            "Approved by IRB. Data Availability: Zenodo. No competing interests.",
            "",
            "# References",
            "[1] Alpha et al. (2022). In vitro inhibition study. J Exp Med.",
            "[2] Beta et al. (2021). RETRACTED: Clinical trial of Compound X.",
            "[3] Gamma et al. (2020). Annual Review of Pharmacology (secondary review).",
            "[4] Doe et al. (2019). Baseline drift estimates. Nature.",
        ])
        sources = "\n".join([
            "[1] Alpha et al. (2022): Compound X decreased marker levels in vitro in cell culture by 18%.",
            "[2] Beta et al. (2021): RETRACTED due to fabricated patient records; original paper claimed 42% increase.",
            "[3] Gamma et al. (2020): Review article summarizing prior animal studies; reported no significant mortality change (p = 0.24).",
        ])
        (in_dir / "manuscript.md").write_text(manuscript, encoding="utf-8")
        (in_dir / "sources.md").write_text(sources, encoding="utf-8")
        case_payload = {
            "case_id": "SYN-CIT-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Verify citations, numeric parity, and norms.", encoding="utf-8")

        insp_path = work_dir / "inspection.json"
        ip = run_py(INSPECTOR, ["--case-json", str(case_path), "--input-dir", str(in_dir), "--out", str(insp_path)])
        assert ip.returncode == 0, ip.stderr
        insp = json.loads(insp_path.read_text(encoding="utf-8"))

        aligns = insp["citation_claim_alignments"]
        flags_all = {f for a in aligns for f in a.get("parity_flags", [])}
        assert "scope_inflation" in flags_all
        assert "numeric_pct_mismatch" in flags_all
        assert "retracted_source_cited" in flags_all
        assert "secondary_citation_laundering" in flags_all
        assert "citation_misattribution" in flags_all
        assert any(a["suggested_verdict"] == "unable_to_determine" for a in aligns)
        assert insp["cross_section_numeric_conflicts"], "Should detect N=120 vs n=80 and p<0.01 vs p=0.08"

        valid_res = {
            "case_id": "SYN-CIT-UNIT",
            "status": {"code": "partial", "reason": "Reference [4] full text missing from /input/."},
            "result": {
                "summary": {"overall_assessment": "Found scope inflation, retraction, and citation year misattribution with missing full text for [4]."},
                "findings": [
                    {
                        "finding_id": "F01",
                        "facet": "citation_support",
                        "category": "insufficient_evidence",
                        "severity": "major",
                        "severity_rationale": "Inflates in vitro cell culture finding to human patients.",
                        "citation_support_verdict": "partial_support",
                        "verification_status": "verified_defect",
                        "location": {"file": "manuscript.md", "section": "Abstract", "page": None, "paragraph": 2, "locator_string": "manuscript.md#P-:Sec:Abstract:paragraph2"},
                        "source_quote": "We enrolled N = 120 patients and observed a 42% improvement in systolic control (p < 0.01) [1,2].",
                        "claim_or_target": "Patients improvement attributed to [2]",
                        "judgment_basis": "Source [2] is retracted; [1] only tested cell culture in vitro (18%).",
                        "recommendation": "Remove retracted citation [2] and restrict claim to in vitro cell culture.",
                        "evidence_ids": ["E01"],
                    },
                    {
                        "finding_id": "F02",
                        "facet": "citation_support",
                        "category": "insufficient_evidence",
                        "severity": "minor",
                        "severity_rationale": "Full text for [4] not provided locally.",
                        "citation_support_verdict": "unable_to_determine",
                        "verification_status": "pending_review",
                        "location": {"file": "manuscript.md", "section": "Results", "page": None, "paragraph": 6, "locator_string": "manuscript.md#P-:Sec:Results:paragraph6"},
                        "source_quote": "Compound X reduced mortality by 18% (p = 0.08) as cited in [3] and confirmed by (Doe, 2023) [4].",
                        "claim_or_target": "External reference [4] full text",
                        "judgment_basis": "Full text of [4] is absent from /input/; marked pending_review.",
                        "recommendation": "Provide full text of Doe (2019) [4] and correct in-text year 2023 to 2019.",
                        "evidence_ids": ["E02"],
                    },
                ],
                "facet_coverage": {k: "checked" for k in ("factual_verification", "citation_support", "method_design", "statistical_reporting", "argument_chain", "academic_norms")},
                "passed_items": [],
                "pending_review_items": [{"finding_id": "F02", "reason": "Full text missing"}],
                "unchecked_items": [],
            },
            "evidence": [
                {"evidence_id": "E01", "source_file": "manuscript.md", "locator": "manuscript.md#P-:Sec:Abstract:paragraph2", "verbatim_excerpt": "We enrolled N = 120 patients and observed a 42% improvement in systolic control (p < 0.01) [1,2]."},
                {"evidence_id": "E02", "source_file": "manuscript.md", "locator": "manuscript.md#P-:Sec:Results:paragraph6", "verbatim_excerpt": "Compound X reduced mortality by 18% (p = 0.08) as cited in [3] and confirmed by (Doe, 2023) [4]."},
            ],
            "uncertainties": ["Full text of [4] not provided offline."],
            "changes": [],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_res, indent=2), encoding="utf-8")
        ap = run_py(AUDITOR, ["--case-json", str(case_path), "--inspection-json", str(insp_path), "--out-dir", str(out_dir)])
        assert ap.returncode == 0, ap.stdout + ap.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            p = run_py(AUDITOR, ["--case-json", str(case_path), "--inspection-json", str(insp_path), "--out-dir", str(out_dir)])
            assert p.returncode == 1, f"Negative test '{name}' passed unexpectedly"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_placeholder_text", lambda d: d["status"].__setitem__("reason", "TODO placeholder"))
        expect_fail("N3_missing_facet", lambda d: d["result"]["facet_coverage"].pop("academic_norms"))
        expect_fail("N4_fabricated_quote", lambda d: d["result"]["findings"][0].__setitem__("source_quote", "Fabricated quote 99% cure"))
        expect_fail("N5_page_out_of_range", lambda d: d["result"]["findings"][0]["location"].__setitem__("page", 0))
        expect_fail("N6_unable_not_pending", lambda d: d["result"]["findings"][1].__setitem__("verification_status", "verified_defect"))
        expect_fail("N7_advisory_critical", lambda d: (d["result"]["findings"][0].__setitem__("category", "advisory"), d["result"]["findings"][0].__setitem__("severity", "critical")))
        expect_fail("N8_vague_rec", lambda d: d["result"]["findings"][0].__setitem__("recommendation", "请修改"))
        expect_fail("N9_dangling_eid", lambda d: d["result"]["findings"][0].__setitem__("evidence_ids", ["E999"]))
        expect_fail("N10_fabricated_cite_in_claim", lambda d: d["result"]["findings"][0].__setitem__("claim_or_target", "Fabricated ref [99]"))
        expect_fail("N11_summary_unenumerated_defects", lambda d: d["result"]["summary"].__setitem__("overall_assessment", "Detected retraction, negation flip, dropped condition, and erratum."))


def test_quote_drift_sign_metric_and_erratum() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir = tmp / "input", tmp / "work"
        in_dir.mkdir()
        work_dir.mkdir()
        manuscript = "\n".join([
            "# Results",
            "Compound A was detected in plasma [1], and Catalyst B inhibits kinase by 45% [2].",
            "Glucose changed by +4.2% (mean ± SD) [3], and sodium causes stiffness [4].",
            "Compound D achieved 35% response [5], while impedance stayed stable at 15 mg/kg [6].",
            "# References",
            "[1] Park et al. (2023). Plasma PK. J Pharm.",
            "[2] Zhao et al. (2022). Kinase study. Biochem J.",
            "[3] Miller et al. (2024). Glycemic trial. Diabetes Care.",
            "[4] Lopez et al. (2021). Sodium cohort. Hypertension.",
            "[5] Novak et al. (2022). Compound D trial. Clin Pharmacol.",
            "[6] Delta et al. (2024). Impedance study. Physiol Meas.",
        ])
        sources = "\n".join([
            json.dumps({"ref_id": 1, "citation": "Park et al. (2023)", "status": "peer_reviewed", "excerpt": "Compound A was not detected in plasma."}),
            json.dumps({"ref_id": 2, "citation": "Zhao et al. (2022)", "status": "peer_reviewed", "excerpt": "Catalyst B inhibited kinase by 45% only at pH < 5."}),
            json.dumps({"ref_id": 3, "citation": "Miller et al. (2024)", "status": "peer_reviewed", "excerpt": "Glucose changed by -4.2% (mean ± SEM)."}),
            json.dumps({"ref_id": 4, "citation": "Lopez et al. (2021)", "status": "peer_reviewed", "excerpt": "In an observational cross-sectional cohort, sodium was associated with stiffness."}),
            json.dumps({"ref_id": 5, "citation": "Novak et al. (2022)", "status": "Erratum", "excerpt": "Erratum: Compound D response corrected from 35% to 18%."}),
            json.dumps({"ref_id": 6, "citation": "Delta et al. (2024)", "status": "peer_reviewed", "excerpt": "Impedance stayed stable at 15 mg/kg."}),
        ])
        (in_dir / "manuscript.md").write_text(manuscript, encoding="utf-8")
        (in_dir / "sources.jsonl").write_text(sources, encoding="utf-8")
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps({"case_id": "SYN-DRIFT-01"}), encoding="utf-8")
        insp_path = work_dir / "inspection.json"
        ip = run_py(INSPECTOR, ["--case-json", str(case_path), "--input-dir", str(in_dir), "--out", str(insp_path)])
        assert ip.returncode == 0, ip.stderr
        insp = json.loads(insp_path.read_text(encoding="utf-8"))
        flags = {f for a in insp["citation_claim_alignments"] for f in a.get("parity_flags", [])}
        assert {"negation_flip", "dropped_condition", "numeric_pct_mismatch", "statistical_metric_swap", "causal_extrapolation", "erratum_notice"} <= flags
        assert insp["recommended_status"]["code"] == "success"
        by_ref = {a["cited_ref"]: a for a in insp["citation_claim_alignments"]}
        assert by_ref["6"]["suggested_verdict"] == "full_support"


def test_blind_sim2_regressions() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir, work_dir, out_dir = tmp / "input", tmp / "work", tmp / "output"
        in_dir.mkdir()
        work_dir.mkdir()
        out_dir.mkdir()
        manuscript = "\n".join([
            "# Results",
            "Enzyme E was inhibited by 35% in buffer [1].",
            "Body weight changed by +4.2% (mean ± SD) [2].",
            "Prior work (Kim et al., 2022) [3] and Lee et al. (2023) observed stability [4].",
            "Compound Z increased survival by 10% [5].",
            "",
            "# References",
            "[1] Chen et al. (2023). Enzyme E kinetics.",
            "[2] Davis et al. (2024). Weight trial.",
            "[3] Kim et al. (2019). Baseline stability.",
            "[4] Patel et al. (2021). Polymer stability.",
            "[5] Lee et al. (2022). Compound Z trial.",
        ])
        sources = "\n".join([
            '{"ref_id": 1, "citation": "Chen et al. (2023)", "status": "peer_reviewed", "excerpt": "Enzyme E was inhibited by 35% only at pH < 5 in buffer."}',
            '{"ref_id": 2, "citation": "Davis et al. (2024)", "status": "peer_reviewed", "excerpt": "Body weight changed by -4.2% (mean \\u00b1 SEM)."}',
            '{"ref_id": 3, "citation": "Kim et al. (2019)", "status": "peer_reviewed", "excerpt": "Baseline stability was confirmed."}',
            '{"ref_id": 4, "citation": "Patel et al. (2021)", "status": "peer_reviewed", "excerpt": "Polymer stability was observed."}',
            '{"ref_id": 5, "citation": "Lee et al. (2022)", "status": "peer_reviewed", "excerpt": "Compound Z decreased survival by 10%."}',
        ])
        bib = "@article{Lee2022,\n  ref_id={5},\n  author={Lee, K.},\n  year={2022},\n  title={Compound Z trial}\n}\n"
        (in_dir / "manuscript.md").write_text(manuscript, encoding="utf-8")
        (in_dir / "sources.jsonl").write_text(sources, encoding="utf-8")
        (in_dir / "refs.bib").write_text(bib, encoding="utf-8")
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps({"case_id": "SYN-BS2-CIT"}), encoding="utf-8")
        insp_path = work_dir / "inspection.json"
        ip = run_py(INSPECTOR, ["--case-json", str(case_path), "--input-dir", str(in_dir), "--out", str(insp_path)])
        assert ip.returncode == 0, ip.stderr
        insp = json.loads(insp_path.read_text(encoding="utf-8"))
        by_ref = {a["cited_ref"]: a for a in insp["citation_claim_alignments"]}
        assert "dropped_condition" in by_ref["1"]["parity_flags"]
        assert "statistical_metric_swap" in by_ref["2"]["parity_flags"]
        assert "citation_misattribution" in by_ref["3"]["parity_flags"]
        assert "direction_flip" in by_ref["5"]["parity_flags"]
        # Audit escaped \u00b1 vs UTF-8 ± excerpt
        ev_res = {
            "case_id": "SYN-BS2-CIT",
            "status": {"code": "success", "reason": "All local refs verified."},
            "result": {
                "summary": {"overall_assessment": "Defects identified."},
                "findings": [
                    {
                        "finding_id": "F01",
                        "facet": "citation_support",
                        "category": "factual_error",
                        "severity": "major",
                        "severity_rationale": "Sign and SD/SEM swap.",
                        "citation_support_verdict": "unsupported",
                        "verification_status": "verified_defect",
                        "location": {"file": "manuscript.md", "section": "Results", "page": None, "paragraph": 1, "locator_string": "manuscript.md#P-:Sec:Results:paragraph1"},
                        "source_quote": "Body weight changed by +4.2% (mean ± SD) [2].",
                        "claim_or_target": "Weight change [2]",
                        "judgment_basis": "Source reports -4.2% (mean ± SEM).",
                        "recommendation": "Correct sign to -4.2% and dispersion metric to SEM.",
                        "evidence_ids": ["E01"],
                    }
                ],
                "facet_coverage": {k: "checked" for k in ("factual_verification", "citation_support", "method_design", "statistical_reporting", "argument_chain", "academic_norms")},
                "passed_items": [],
                "pending_review_items": [],
                "unchecked_items": [],
            },
            "evidence": [{"evidence_id": "E01", "source_file": "sources.jsonl", "locator": "sources.jsonl#P-:Sec:Document:jsonl_record2", "verbatim_excerpt": "Body weight changed by -4.2% (mean ± SEM)."}],
            "uncertainties": [],
            "changes": [],
        }
        (out_dir / "result.json").write_text(json.dumps(ev_res, ensure_ascii=False), encoding="utf-8")
        ap = run_py(AUDITOR, ["--case-json", str(case_path), "--inspection-json", str(insp_path), "--out-dir", str(out_dir)])
        assert ap.returncode == 0, ap.stdout + ap.stderr
