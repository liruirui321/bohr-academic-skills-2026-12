"""Pytest suite for challenge-44dab433 (Academic Defensive Hedging Cleanup)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
EXTRACTOR = SCRIPTS_DIR / "extract_manuscript_anchors.py"
VALIDATOR = SCRIPTS_DIR / "validate_cleanup_output.py"

sys.path.insert(0, str(SCRIPTS_DIR))
import extract_manuscript_anchors as ema  # noqa: E402
import validate_cleanup_output as vco  # noqa: E402


def _make_valid_result(case_id: str, text: str, evidence_id: str = "materials/evidence.md", changes: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "result": {"text": text},
        "evidence": [{"material_id": evidence_id, "supports": "Verified study record numbers, design limits, and outcomes."}],
        "changes": changes if changes is not None else [],
        "status": {"code": "success", "reason": ""},
        "uncertainties": [],
    }


def test_positive_extraction_en_and_zh(tmp_path: Path) -> None:
    in_dir = tmp_path / "input"
    mat_dir = in_dir / "materials"
    work_dir = tmp_path / "work"
    mat_dir.mkdir(parents=True)
    work_dir.mkdir()

    (in_dir / "case.json").write_text(
        json.dumps(
            {
                "case_id": "TEST_POS_01",
                "question_id": "DW02",
                "task": "Clean redundant hedging and keep revised text within 120-240 words.",
                "materials": ["materials/study_record.md", "materials/draft_discussion.txt"],
            }
        ),
        encoding="utf-8",
    )
    (mat_dir / "study_record.md").write_text(
        "- Design: single-center non-randomized observational cohort (n = 96).\n"
        "- Primary comparison: treatment group vs control group improved score by 14.5% (95% CI 6.2-22.8%, P = 0.002) (Chen, 2024).\n"
        "- Null finding: hospital stay did not differ significantly between groups (P = 0.58).\n",
        encoding="utf-8",
    )
    (mat_dir / "draft_discussion.txt").write_text(
        "[LOCKED] Across 96 patients in this single-center non-randomized observational cohort, the treatment group vs control group showed a 14.5% improvement (95% CI 6.2-22.8%, P = 0.002) (Chen, 2024).\n\n"
        "While one might claim universal applicability in all conceivable populations, our findings are far from universal. "
        "Hospital stay did not differ significantly between groups (P = 0.58). "
        "However, we cannot rule out countless unmeasured confounders, so extreme skepticism is warranted and this modest preliminary work may tentatively possibly offer a small hint. "
        "Future large-scale multi-center studies are needed to validate these findings.",
        encoding="utf-8",
    )

    out_json = work_dir / "extracted_anchors.json"
    proc = subprocess.run(
        [sys.executable, "-B", str(EXTRACTOR), "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--out", str(out_json)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["status"] == "success"
    assert len(data["locked_spans"]) == 1
    assert any("95% CI" in n for n in data["verified_evidence_numbers"])
    assert data["evidence_anchors"]["comparators"]
    assert data["evidence_anchors"]["negative_or_null_findings"]
    assert len(data["verified_evidence_limitations"]) >= 2
    assert data["word_count_target"] == {"raw": "120-240 words", "min": 120, "max": 240}
    cats = {h["category"] for p in data["paragraphs"] for h in p["candidate_defensive_hedges"]}
    assert {"strawman_overclaim_denial", "ungrounded_confounder_list", "stacked_hedges", "generic_boilerplate_caveats"}.issubset(cats)


def test_r_cap_40_traps_detected_non_deadlocking(tmp_path: Path) -> None:
    in_dir = tmp_path / "input"
    mat_dir = in_dir / "materials"
    mat_dir.mkdir(parents=True)
    case_p = in_dir / "case.json"
    case_p.write_text(
        json.dumps({"case_id": "TEST_RCAP", "materials": ["materials/evidence.md", "materials/original.txt"]}),
        encoding="utf-8",
    )
    (mat_dir / "evidence.md").write_text(
        "Single-center non-randomized observational study (n = 120). Intervention vs control achieved 82.0% vs 65.0% (P = 0.01) [1]. "
        "Readmission showed no significant difference (P = 0.64).",
        encoding="utf-8",
    )
    locked_para = "[LOCKED] Single-center enrollment totaled n = 120 patients [1]."
    (mat_dir / "original.txt").write_text(
        f"{locked_para}\n\n"
        "In this non-randomized observational cohort, intervention vs control achieved 82.0% vs 65.0% (P = 0.01), "
        "while readmission showed no significant difference (P = 0.64).",
        encoding="utf-8",
    )
    extracted = ema.extract(input_json_path=case_p)

    # Trap 1: deleted negative result + dropped non-randomized limit + modified locked span + dropped stat + causal escalation
    bad_text = (
        "Enrollment totaled 120 patients [1]. Intervention vs control achieved 82.0% vs 65.0%. "
        "These results definitively proves causation for readmission improvement."
    )
    res_obj = _make_valid_result("TEST_RCAP", bad_text)
    out_p = tmp_path / "result.json"
    out_p.write_text(json.dumps(res_obj), encoding="utf-8")
    ext_p = tmp_path / "extracted.json"
    ext_p.write_text(json.dumps(extracted), encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, "-B", str(VALIDATOR), "--output", str(out_p), "--extracted", str(ext_p), "--input-json", str(case_p)],
        capture_output=True,
        text=True,
        check=False,
    )
    # Non-deadlocking: valid contract schema exits 0, emits status='warn' and detailed r_cap_40_risks
    assert proc.returncode == 0
    rep = json.loads(proc.stdout)
    assert rep["schema_ok"] is True
    assert rep["status"] == "warn"
    risks_joined = " | ".join(rep["r_cap_40_risks"])
    assert "Locked/read-only span" in risks_joined
    assert "0.01" in risks_joined or "0.64" in risks_joined
    assert "non-randomized" in risks_joined
    assert "negative/null" in risks_joined
    assert "Causal escalation" in risks_joined
    assert rep["boundary_retention"]["locked_spans_retained"] == 0
    assert rep["boundary_retention"]["negative_outcomes_retained"] is False


def test_noop_preservation_clean_draft(tmp_path: Path) -> None:
    in_dir = tmp_path / "input"
    mat_dir = in_dir / "materials"
    mat_dir.mkdir(parents=True)
    case_p = in_dir / "case.json"
    case_p.write_text(
        json.dumps({"case_id": "TEST_NOOP", "materials": ["materials/evidence.md", "materials/original.txt"]}),
        encoding="utf-8",
    )
    clean_text = (
        "In this retrospective single-center cohort (n = 80), protocol A vs standard care improved recovery by 12.0% (P = 0.02) [1]. "
        "Adverse events showed no significant difference (P = 0.71). Because allocation was non-randomized, causality cannot be inferred."
    )
    (mat_dir / "evidence.md").write_text(clean_text, encoding="utf-8")
    (mat_dir / "original.txt").write_text(clean_text, encoding="utf-8")

    extracted = ema.extract(input_json_path=case_p)
    assert extracted["clean_draft_assessment"]["is_already_clean"] is True
    assert extracted["clean_draft_assessment"]["recommended_action"] == "preserve_verbatim"

    rep_noop = vco.validate(_make_valid_result("TEST_NOOP", clean_text, changes=[]), extracted, {"case_id": "TEST_NOOP"})
    assert rep_noop["status"] == "pass"
    assert rep_noop["edit_minimality"]["is_noop"] is True
    assert rep_noop["r_cap_40_risks"] == []

    # Cosmetic alteration of an already-clean draft triggers minimality warning
    altered = clean_text.replace("improved recovery", "enhanced recovery outcomes")
    rep_edited = vco.validate(_make_valid_result("TEST_NOOP", altered, changes=[]), extracted, {"case_id": "TEST_NOOP"})
    assert rep_edited["edit_minimality"]["is_noop"] is False
    assert rep_edited["status"] == "warn"
    assert any("already clean" in w for w in rep_edited["warnings"])


def test_malformed_and_missing_inputs_zero_crash(tmp_path: Path) -> None:
    # 1. Missing case.json + corrupt docx + scanned pdf + p-value contradiction
    in_dir = tmp_path / "messy_in"
    mat_dir = in_dir / "materials"
    mat_dir.mkdir(parents=True)
    (mat_dir / "original.txt").write_text("Group A outperformed group B (P = 0.03).", encoding="utf-8")
    (mat_dir / "partial_notes.md").write_text("Preliminary note: P = 0.19.", encoding="utf-8")
    (mat_dir / "corrupt.docx").write_bytes(b"not a zip docx")
    (mat_dir / "scan.pdf").write_bytes(b"%PDF-1.4\n%%EOF")

    out_json = tmp_path / "out.json"
    proc = subprocess.run(
        [sys.executable, "-B", str(EXTRACTOR), "--input-dir", str(in_dir), "--out", str(out_json)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    res = json.loads(out_json.read_text(encoding="utf-8"))
    assert res["status"] == "partial"
    assert len(res["uncertainties"]) >= 3

    # 2. Missing draft file returns unable_to_determine cleanly
    empty_dir = tmp_path / "empty_in"
    empty_dir.mkdir()
    (empty_dir / "case.json").write_text("{corrupt json", encoding="utf-8")
    res_empty = ema.extract(input_dir=empty_dir)
    assert res_empty["status"] == "unable_to_determine"
    assert res_empty["uncertainties"]


def test_fatal_contract_corruption_rejected(tmp_path: Path) -> None:
    case_p = tmp_path / "case.json"
    case_p.write_text(json.dumps({"case_id": "REAL_ID"}), encoding="utf-8")

    # Corrupt case_id + TODO placeholder
    bad_p = tmp_path / "bad_result.json"
    bad_obj = _make_valid_result("__CORRUPT_CASE_ID__", "Complete discussion text.")
    bad_obj["status_reason"] = "TODO placeholder"
    bad_p.write_text(json.dumps(bad_obj), encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, "-B", str(VALIDATOR), "--output", str(bad_p), "--input-json", str(case_p)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    rep = json.loads(proc.stdout)
    assert rep["valid"] is False
    assert rep["schema_ok"] is False
    assert rep["status"] == "error"

    # Malformed JSON file
    bad_p.write_text("{broken json", encoding="utf-8")
    proc2 = subprocess.run(
        [sys.executable, "-B", str(VALIDATOR), "--output", str(bad_p)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc2.returncode == 1


def test_repro_log_input_reuse_and_language_guard(tmp_path: Path) -> None:
    in_dir = tmp_path / "input"
    mat_dir = in_dir / "materials"
    work_dir = tmp_path / "work"
    out_dir = tmp_path / "output"
    mat_dir.mkdir(parents=True)
    work_dir.mkdir()
    out_dir.mkdir()

    case_p = in_dir / "case.json"
    case_p.write_text(
        json.dumps({"case_id": "TEST_REPRO_01", "question_id": "DW02", "materials": ["materials/evidence.md", "materials/original.txt"]}),
        encoding="utf-8",
    )
    (mat_dir / "evidence.md").write_text("Observational cohort (n = 50): score improved 10.0% (P = 0.03). Next step: planned RCT.", encoding="utf-8")
    (mat_dir / "original.txt").write_text("In this observational cohort (n = 50), score improved by 10.0% (P = 0.03). Next step: planned RCT.", encoding="utf-8")

    ext_p = work_dir / "extracted_anchors.json"
    repro_p = work_dir / "repro_log.json"
    p_ext = subprocess.run(
        [sys.executable, "-B", str(EXTRACTOR), "--input-dir", str(in_dir), "--work-dir", str(work_dir), "--out", str(ext_p), "--repro-log", str(repro_p)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_ext.returncode == 0
    assert repro_p.exists()
    repro_init = json.loads(repro_p.read_text(encoding="utf-8"))
    assert len(repro_init["inputs"]) == 2
    assert repro_init["input_sha256_manifest"] == repro_init["inputs"]
    assert all(len(item["sha256"]) == 64 for item in repro_init["inputs"])

    # Valid run with real material_id + repro_log update
    res_p = out_dir / "result.json"
    res_obj = _make_valid_result(
        "TEST_REPRO_01",
        "In this observational cohort (n = 50), score improved by 10.0% (P = 0.03). Next step: planned RCT.",
        evidence_id="materials/evidence.md",
    )
    res_p.write_text(json.dumps(res_obj), encoding="utf-8")
    p_val = subprocess.run(
        [sys.executable, "-B", str(VALIDATOR), "--output", str(res_p), "--extracted", str(ext_p), "--input-json", str(case_p), "--repro-log", str(repro_p)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_val.returncode == 0
    rep = json.loads(p_val.stdout)
    assert rep["status"] == "pass"
    assert rep["input_reuse"]["unrecognized_material_ids"] == []
    repro_done = json.loads(repro_p.read_text(encoding="utf-8"))
    assert len(repro_done["validation"]["output_sha256"]) == 64
    assert repro_done["validation"]["schema_ok"] is True

    # Trap: fabricated material_id + language switch to Chinese
    bad_res = _make_valid_result(
        "TEST_REPRO_01",
        "在本观察性队列（n = 50）中，评分提高 10.0%（P = 0.03），下一步拟开展随机对照试验。本段用于检测语言漂移告警。",
        evidence_id="materials/fabricated_nonexistent.md",
    )
    res_p.write_text(json.dumps(bad_res, ensure_ascii=False), encoding="utf-8")
    p_bad = subprocess.run(
        [sys.executable, "-B", str(VALIDATOR), "--output", str(res_p), "--extracted", str(ext_p), "--input-json", str(case_p)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_bad.returncode == 0
    rep_bad = json.loads(p_bad.stdout)
    assert rep_bad["status"] == "warn"
    assert "materials/fabricated_nonexistent.md" in rep_bad["input_reuse"]["unrecognized_material_ids"]
    risks = " | ".join(rep_bad["r_cap_40_risks"])
    assert "Unrecognized/fabricated evidence material_id" in risks
    assert "Language mismatch" in risks


def test_locked_cjk_cannot_mask_english_drift_and_omitted_followup(tmp_path: Path) -> None:
    in_dir = tmp_path / "input"
    mat_dir = in_dir / "materials"
    mat_dir.mkdir(parents=True)
    case_p = in_dir / "case.json"
    case_p.write_text(
        json.dumps({"case_id": "TEST_W6_LOCKED_DRIFT", "materials": ["materials/study_record.md", "materials/draft.txt"]}),
        encoding="utf-8",
    )
    (mat_dir / "study_record.md").write_text(
        "- 研究设计：单中心非随机回顾性观察研究，共纳入186例慢性肾脏病患者（94例 vs 92例），P = 0.003 [1]。\n"
        "- 阴性结局：6个月尿蛋白两组无显著差异（P = 0.64）。\n"
        "- 后续计划：拟于下一步开展多中心前瞻性随机对照试验验证长期获益。",
        encoding="utf-8",
    )
    locked_p1 = "[LOCKED] 本研究在单中心纳入186例慢性肾脏病患者（观察组94例 vs 对照组92例），结果显示观察组3个月eGFR改善幅度为4.2 mL/min（P = 0.003）[1]。"
    (mat_dir / "draft.txt").write_text(
        f"{locked_p1}\n\n"
        "次要终点6个月尿蛋白两组无显著差异（P = 0.64）。本研究为单中心非随机回顾性观察设计，拟于下一步开展多中心前瞻性随机对照试验。",
        encoding="utf-8",
    )
    extracted = ema.extract(input_json_path=case_p)

    # Keep 46+ CJK-char [LOCKED] P01 verbatim, translate editable P02-P03 to English AND drop follow-up plan
    drifted_text = (
        f"{locked_p1}\n\n"
        "In this single-center non-randomized retrospective observational cohort, no significant difference was observed in 6-month urinary protein (P = 0.64)."
    )
    rep = vco.validate(
        _make_valid_result("TEST_W6_LOCKED_DRIFT", drifted_text, evidence_id="materials/study_record.md"),
        extracted,
        {"case_id": "TEST_W6_LOCKED_DRIFT"},
    )
    assert rep["schema_ok"] is True
    joined_risks = " | ".join(rep["r_cap_40_risks"])
    assert "Language mismatch" in joined_risks, f"Locked CJK span masked English drift! risks={rep['r_cap_40_risks']}"
    assert "Documented follow-up plan omitted (R<=40 boundary risk)" in rep["r_cap_40_risks"]


def test_skill_package_lean_and_metadata() -> None:
    skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    lines = skill_md.splitlines()
    n_bytes = len(skill_md.encode("utf-8"))
    assert 65 <= len(lines) <= 82
    assert n_bytes <= 6200
    assert "repro_log.json" in skill_md and "sha256" in skill_md.lower()
    readme_md = (SKILL_DIR / "README.md").read_text(encoding="utf-8")
    for pillar in ("安装", "调用", "限制", "失败", "自查", "复用"):
        assert pillar in readme_md, f"README.md missing M01 pillar: {pillar}"
    fm = re.match(r"^---\n(.*?)\n---", skill_md, re.DOTALL)
    assert fm is not None
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1)
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh[0].startswith("https://github.com/")
    assert (SKILL_DIR / gh[1].strip()).exists()
