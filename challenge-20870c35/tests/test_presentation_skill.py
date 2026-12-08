#!/usr/bin/env python3
"""
Unit, V2 rigor & >=14 negative integrity, and Harbor compliance tests for challenge-20870c35.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q tests/test_presentation_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from pptx import Presentation

SKILL_DIR = Path(__file__).resolve().parent.parent
INSPECTOR = SKILL_DIR / "scripts" / "inspect_presentation_inputs.py"
BUILDER = SKILL_DIR / "scripts" / "build_and_render_deck.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_presentation_output.py"


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], cwd=str(cwd) if cwd else None, capture_output=True, text=True, check=False)


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    assert 1 <= len(files) <= 50
    total = 0
    for f in files:
        assert not f.is_symlink()
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert not rel.endswith((".pyc", ".log", ".pdf", ".docx"))
        sz = f.stat().st_size
        assert sz <= 500 * 1024
        total += sz
        f.read_text(encoding="utf-8")
    assert total <= 2 * 1024 * 1024
    sm_txt = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert 65 <= len(sm_txt.splitlines()) <= 72
    assert len(sm_txt.encode("utf-8")) <= 5529
    assert "--input-dir /input" not in sm_txt and "--case-json /input/case.json" not in sm_txt
    fm = re.match(r"^---\n(.*?)\n---", sm_txt, re.DOTALL)
    assert fm
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1)
    for s in ("config-schema.json", "output-schema.json", "narrative-templates.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-20870c35")


def test_positive_v2_rigor_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        prs = Presentation()
        tpl_path = in_dir / "template.pptx"
        prs.save(str(tpl_path))

        (in_dir / "paper.md").write_text(
            "# Synthetic Catalysis Study\n\n"
            "Table 1 shows 94.5% conversion at 320 K across 120 samples.\n"
            "Limitation: Catalyst stability drops after 48 hours.\n"
            "Appendix Table S1 reports sensitivity sweep across 5 temperatures.\n",
            encoding="utf-8",
        )
        case_payload = {
            "case_id": "SYN-PRES-UNIT",
            "audience": "review_committee",
            "audience_level": "thesis_defense",
            "talk_duration_minutes": 6,
            "duration_minutes": 6,
            "slide_count": 4,
            "template_path": str(tpl_path),
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "deck_pptx": {"type": "path", "required": True, "value": "presentation.pptx"},
            },
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Organize a 4-slide thesis defense briefing (6 min live + backup) from paper.md.", encoding="utf-8")

        brief_path = tmp / "brief.json"
        p_insp = run_py(INSPECTOR, ["--input-dir", str(in_dir), "--out", str(brief_path)])
        assert p_insp.returncode == 0, p_insp.stderr
        brief_data = json.loads(brief_path.read_text(encoding="utf-8"))
        assert brief_data["status"] == "success"
        assert brief_data["pacing_budget"]["audience_level"] == "thesis_defense"
        assert brief_data["pacing_budget"]["backup_triage_recommended"] is True
        assert "94.5%" in brief_data["source_metrics"]

        plan = {
            "clear_existing_slides": True,
            "slides": [
                {
                    "slide_number": 1,
                    "layout_name": "Title Slide",
                    "title": "Synthetic Catalysis Briefing",
                    "narrative_stage": "hook_gap",
                    "slide_role": "core_text",
                    "is_backup": False,
                    "allocated_minutes": 1.5,
                    "key_claim": "Novel porous catalyst reaches 94.5% conversion at 320 K.",
                    "evidence_strength": "framing",
                    "on_slide_bullets": ["Defense Briefing (6 min)", "Core Activity & Stability"],
                    "speaker_notes": "Thank you for joining this defense. I will walk through our catalyst activity metrics and then discuss durability boundaries observed after two days.",
                    "figure_table_refs": [],
                    "evidence_refs": [{"source_document_id": "paper.md", "locator": "Section 1", "verbatim_excerpt": "Table 1 shows 94.5% conversion at 320 K across 120 samples."}],
                    "source_mappings": [{"source_document_id": "paper.md", "locator": "Section 1", "verbatim_excerpt": "Table 1 shows 94.5% conversion at 320 K across 120 samples."}],
                },
                {
                    "slide_number": 2,
                    "layout_name": "Title and Content",
                    "title": "Low-Temperature Activity Benchmark",
                    "narrative_stage": "quantitative_evidence",
                    "slide_role": "core_visual",
                    "is_backup": False,
                    "allocated_minutes": 2.5,
                    "key_claim": "Conversion reaches 94.5% at 320 K across 120 samples in Table 1.",
                    "evidence_strength": "strong",
                    "on_slide_bullets": ["94.5% conversion at 320 K", "Table 1 benchmark (120 samples)"],
                    "speaker_notes": "As summarized in Table 1 of the manuscript, reaction efficiency achieves ninety-four point five percent under mild thermal conditions without needing high-pressure compression.",
                    "figure_table_refs": ["Table 1"],
                    "evidence_refs": [{"source_document_id": "paper.md", "locator": "Table 1", "verbatim_excerpt": "Table 1 shows 94.5% conversion at 320 K across 120 samples."}],
                    "source_mappings": [{"source_document_id": "paper.md", "locator": "Table 1", "verbatim_excerpt": "Table 1 shows 94.5% conversion at 320 K across 120 samples."}],
                },
                {
                    "slide_number": 3,
                    "layout_name": "Title and Content",
                    "title": "Durability Limits & Takeaway",
                    "narrative_stage": "ablation_limitation",
                    "slide_role": "core_text",
                    "is_backup": False,
                    "allocated_minutes": 1.5,
                    "key_claim": "Catalyst stability declines beyond 48 hours of continuous run.",
                    "evidence_strength": "limitation",
                    "on_slide_bullets": ["Stability drops after 48 hours", "Regeneration cycle under study"],
                    "speaker_notes": "Importantly, our endurance test indicates performance decay past the two-day mark, which frames our upcoming regeneration experiments.",
                    "figure_table_refs": [],
                    "evidence_refs": [{"source_document_id": "paper.md", "locator": "Limitation", "verbatim_excerpt": "Catalyst stability drops after 48 hours."}],
                    "source_mappings": [{"source_document_id": "paper.md", "locator": "Limitation", "verbatim_excerpt": "Catalyst stability drops after 48 hours."}],
                },
                {
                    "slide_number": 4,
                    "layout_name": "Title and Content",
                    "title": "Temperature Sensitivity Sweep",
                    "narrative_stage": "backup_qa",
                    "slide_role": "backup_qa",
                    "is_backup": True,
                    "allocated_minutes": 0,
                    "key_claim": "Appendix Table S1 checks stability across 5 temperature points.",
                    "evidence_strength": "moderate",
                    "on_slide_bullets": ["Appendix Table S1 sweep", "5 temperatures evaluated"],
                    "speaker_notes": "For committee questions regarding thermal sensitivity, Appendix Table S1 documents stability across five distinct operating temperatures.",
                    "figure_table_refs": ["Table S1"],
                    "evidence_refs": [{"source_document_id": "paper.md", "locator": "Appendix Table S1", "verbatim_excerpt": "Appendix Table S1 reports sensitivity sweep across 5 temperatures."}],
                    "source_mappings": [{"source_document_id": "paper.md", "locator": "Appendix Table S1", "verbatim_excerpt": "Appendix Table S1 reports sensitivity sweep across 5 temperatures."}],
                },
            ],
        }
        plan_path = tmp / "slide_plan.json"
        plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")
        out_pptx = out_dir / "presentation.pptx"
        render_rep_path = tmp / "render_report.json"

        p_bld = run_py(
            BUILDER,
            [
                "--brief", str(brief_path),
                "--plan", str(plan_path),
                "--input-dir", str(in_dir),
                "--out-pptx", str(out_pptx),
                "--preview-dir", str(out_dir / "previews"),
                "--render-report", str(render_rep_path),
            ],
        )
        assert p_bld.returncode == 0, p_bld.stderr
        render_rep = json.loads(render_rep_path.read_text(encoding="utf-8"))

        valid_res = {
            "case_id": "SYN-PRES-UNIT",
            "status": "success",
            "status_reason": "Built 4-slide editable PPTX mapped to paper.md; renderer status recorded honestly.",
            "result": {
                "presentation_brief_summary": {
                    "goal": "Demonstrate activity and durability limits",
                    "audience": "review_committee",
                    "audience_level": "thesis_defense",
                    "duration_minutes": 6,
                    "talk_duration_minutes": 6,
                    "allocated_live_minutes": 5.5,
                    "target_slide_count": 4,
                    "actual_slide_count": 4,
                    "core_slide_count": 3,
                    "backup_slide_count": 1,
                },
                "slides": plan["slides"],
                "qa_prep": [
                    {"question": "How sensitive is conversion to temperature?", "target_slide": 4, "answer_points": ["See Appendix Table S1 backup slide."]}
                ],
                "render_artifacts": {
                    "pptx_path": "presentation.pptx",
                    "pdf_preview_path": render_rep["pdf_preview_path"],
                    "png_previews": render_rep["png_previews"],
                    "render_status": render_rep["render_status"],
                },
            },
            "evidence": [
                {
                    "element_id": "EV1",
                    "source_document_id": "paper.md",
                    "locator": "Table 1",
                    "verbatim_excerpt": "Table 1 shows 94.5% conversion at 320 K across 120 samples.",
                }
            ],
            "uncertainties": (
                [{"issue_type": "render_failed", "description": render_rep["reason"], "manual_review_target": "presentation.pptx"}]
                if render_rep["render_status"] == "render_failed"
                else []
            ),
        }
        (out_dir / "result.json").write_text(json.dumps(valid_res, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--brief-json", str(brief_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_res))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--brief-json", str(brief_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative test '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_slide_count_mismatch", lambda d: d["result"]["slides"].pop())
        expect_fail("N3_empty_speaker_notes", lambda d: d["result"]["slides"][1].__setitem__("speaker_notes", ""))
        expect_fail("N4_duplicate_notes_and_bullets", lambda d: d["result"]["slides"][1].__setitem__("speaker_notes", "94.5% conversion at 320 K Table 1 benchmark (120 samples)"))
        expect_fail("N5_nonexistent_template_layout", lambda d: d["result"]["slides"][1].__setitem__("layout_name", "NonExistentMasterLayout"))
        expect_fail("N6_missing_source_mappings", lambda d: d["result"]["slides"][1].update({"source_mappings": [], "evidence_refs": []}))
        expect_fail("N7_empty_qa_prep", lambda d: d["result"].__setitem__("qa_prep", []))
        expect_fail("N8_fake_rendered_status", lambda d: d["result"]["render_artifacts"].update({"render_status": "rendered", "pdf_preview_path": "/nonexistent/fake.pdf", "png_previews": []}))
        expect_fail("N9_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Completely fabricated 99.9% conversion claim"))
        expect_fail("N10_placeholder_text", lambda d: d.__setitem__("status_reason", "TBD polish slides later"))
        expect_fail("N11_time_budget_overrun", lambda d: d["result"]["slides"][1].__setitem__("allocated_minutes", 5.0))
        expect_fail("N12_ungrounded_metric_claim", lambda d: d["result"]["slides"][1]["on_slide_bullets"].append("99.9% precision gain"))
        expect_fail("N13_duplicate_key_claim", lambda d: d["result"]["slides"][2].__setitem__("key_claim", d["result"]["slides"][1]["key_claim"]))
        expect_fail("N14_overstuffed_bullets", lambda d: d["result"]["slides"][1].__setitem__("on_slide_bullets", ["b1", "b2", "b3", "b4", "b5", "b6"]))
        expect_fail("N15_vague_hype", lambda d: d["result"]["slides"][0].__setitem__("key_claim", "This method revolutionizes catalysis completely."))
        expect_fail("N16_backup_live_time_nonzero", lambda d: d["result"]["slides"][3].__setitem__("allocated_minutes", 1.0))
        expect_fail("N17_contract_path_key_leaked", lambda d: d.__setitem__("result_json", "result.json"))

        (out_dir / "result.json").write_text(json.dumps(valid_res, indent=2), encoding="utf-8")
        sidecar = out_dir / "unrequested_dump.tar.gz"
        sidecar.write_bytes(b"junk")
        v_sidecar = run_py(VALIDATOR, ["--case-json", str(case_path), "--brief-json", str(brief_path), "--out-dir", str(out_dir)])
        sidecar.unlink()
        assert v_sidecar.returncode == 1, f"Unrequested sidecar passed unexpectedly: {v_sidecar.stdout}"

        print("ALL challenge-20870c35 TESTS PASSED (Harbor + V2 Positive + 18 Negative Checks)")


def test_w6_blind_sim2_regressions(tmp_path: Path) -> None:
    import struct
    in_dir = tmp_path / "input"
    out_dir = tmp_path / "output"
    in_dir.mkdir()
    (out_dir / "previews").mkdir(parents=True)
    Presentation().save(str(in_dir / "template.pptx"))

    # Minimal valid SOF0 JPEG headers (120x80 low-res vs 480x360 hi-res)
    def make_jpeg_sof0(w: int, h: int) -> bytes:
        sof0 = b"\xff\xc0\x00\x0b\x08" + struct.pack(">HH", h, w) + b"\x01\x01\x11\x00"
        return b"\xff\xd8" + sof0 + b"\xff\xd9"

    (in_dir / "fig_low.jpg").write_bytes(make_jpeg_sof0(120, 80))
    (in_dir / "fig_hi.jpeg").write_bytes(make_jpeg_sof0(480, 360))
    (in_dir / "paper.md").write_text(
        "# Membrane Study\n\nFig. 1 shows 94.6% rejection at 70 g/L and 18.5 ms response across 100 samples.\n",
        encoding="utf-8",
    )
    case_p = in_dir / "case.json"
    case_p.write_text(json.dumps({
        "case_id": "W6_REG",
        "audience_level": "interdisciplinary",
        "talk_duration_minutes": 10,
        "duration_minutes": 10,
        "slide_count": 2,
        "template_path": "template.pptx",
    }), encoding="utf-8")
    (in_dir / "task.md").write_text("10-minute talk from paper.md.", encoding="utf-8")

    brief_p = tmp_path / "brief.json"
    p_insp = run_py(INSPECTOR, ["--input-dir", str(in_dir), "--out", str(brief_p)])
    assert p_insp.returncode == 0
    brief = json.loads(brief_p.read_text(encoding="utf-8"))
    # Regression 2: "Fig. 1 shows" must NOT produce "1 s"
    assert "1 s" not in brief["source_metrics"], f"False positive '1 s' in {brief['source_metrics']}"
    # Regression 3b: JPEG dimensions audited
    img_map = {a["path"]: a for a in brief["image_assets"]}
    assert img_map["fig_low.jpg"]["width_px"] == 120 and img_map["fig_low.jpg"]["low_resolution_warning"] is True
    assert img_map["fig_hi.jpeg"]["width_px"] == 480 and img_map["fig_hi.jpeg"]["low_resolution_warning"] is False

    # Build matching 2-slide PPTX + relative preview files inside out_dir/previews/
    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[0])
    prs.slides.add_slide(prs.slide_layouts[1])
    prs.save(str(out_dir / "presentation.pptx"))
    (out_dir / "previews" / "presentation.pdf").write_bytes(b"%PDF-1.4\n%%EOF")
    (out_dir / "previews" / "slide-1.png").write_bytes(b"\x89PNG\r\n\x1a\n")

    res_obj = {
        "case_id": "W6_REG",
        "status": "partial",
        "status_reason": "Low-res JPEG warning logged; previews rendered cleanly.",
        "result": {
            "presentation_brief_summary": {
                "goal": "Present rejection results",
                "audience": "interdisciplinary",
                "audience_level": "interdisciplinary",
                "duration_minutes": 10,
                "talk_duration_minutes": 10,
                "target_slide_count": 2,
                "actual_slide_count": 2,
            },
            "slides": [
                {
                    "slide_number": 1,
                    "layout_name": "Title Slide",
                    "title": "Membrane Study",
                    "narrative_stage": "hook_gap",
                    "slide_role": "core_text",
                    "is_backup": False,
                    "allocated_minutes": 3.0,
                    "key_claim": "Membrane reaches 94.6% rejection under 70 g/L brine.",
                    "evidence_strength": "framing",
                    "on_slide_bullets": ["94.6% rejection at 70 g/L"],
                    "speaker_notes": "Opening framing for our membrane separation benchmark across one hundred samples.",
                    "evidence_refs": [{"source_document_id": "paper.md", "locator": "Section 1", "verbatim_excerpt": "Fig. 1 shows 94.6% rejection at 70 g/L and 18.5 ms response across 100 samples."}],
                },
                {
                    "slide_number": 2,
                    "layout_name": "Title and Content",
                    "title": "Response Benchmark",
                    "narrative_stage": "quantitative_evidence",
                    "slide_role": "core_visual",
                    "is_backup": False,
                    "allocated_minutes": 6.0,
                    "key_claim": "Response time averages 18.5 ms across 100 samples in Fig. 1.",
                    "evidence_strength": "strong",
                    "on_slide_bullets": ["18.5 ms response (Fig. 1)", "100 samples tested"],
                    "speaker_notes": "Detailed kinetics show fast eighteen point five millisecond response in Fig. 1.",
                    "figure_table_refs": ["Fig. 1"],
                    "evidence_refs": [{"source_document_id": "paper.md", "locator": "Fig. 1", "verbatim_excerpt": "Fig. 1 shows 94.6% rejection at 70 g/L and 18.5 ms response across 100 samples."}],
                },
            ],
            "qa_prep": [{"question": "How fast is response?", "target_slide": 2, "answer_points": ["18.5 ms in Fig. 1"]}],
            "render_artifacts": {
                "pptx_path": "presentation.pptx",
                "pdf_preview_path": "previews/presentation.pdf",
                "png_previews": ["previews/slide-1.png"],
                "render_status": "rendered",
            },
        },
        "evidence": [{"element_id": "E1", "source_document_id": "paper.md", "locator": "Fig. 1", "verbatim_excerpt": "Fig. 1 shows 94.6% rejection at 70 g/L and 18.5 ms response across 100 samples."}],
        "uncertainties": [{"issue_type": "low_resolution_figure", "description": "fig_low.jpg is 120x80px", "manual_review_target": "fig_low.jpg"}],
    }
    (out_dir / "result.json").write_text(json.dumps(res_obj), encoding="utf-8")

    # Regression 3a: Relative preview paths resolve against out_dir even from another cwd
    vp_rel = run_py(VALIDATOR, ["--case-json", str(case_p), "--brief-json", str(brief_p), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
    assert vp_rel.returncode == 0, vp_rel.stdout

    # Regression 1: "10% selectivity gain" must NOT match duration_minutes=10 or substring "10" in "100"
    bad_obj = json.loads(json.dumps(res_obj))
    bad_obj["result"]["slides"][1]["on_slide_bullets"].append("10% selectivity gain")
    (out_dir / "result.json").write_text(json.dumps(bad_obj), encoding="utf-8")
    vp_bad = run_py(VALIDATOR, ["--case-json", str(case_p), "--brief-json", str(brief_p), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
    assert vp_bad.returncode == 1
    assert "10%" in vp_bad.stdout


def test_empty_input_dir_falls_back_to_materials(tmp_path: Path) -> None:
    """Empty ./input/ (even with hidden dotfiles) must cleanly fall back to ./materials/."""
    empty_in = tmp_path / "input"
    empty_in.mkdir()
    (empty_in / ".DS_Store").write_text("hidden", encoding="utf-8")
    mat_dir = tmp_path / "materials"
    mat_dir.mkdir()
    out_dir = tmp_path / "output"
    out_dir.mkdir()

    Presentation().save(str(mat_dir / "template.pptx"))
    (mat_dir / "paper.md").write_text("# Fallback Study\n\nTable 1 shows 88.2% accuracy across 50 samples.\n", encoding="utf-8")
    (mat_dir / "task.md").write_text("4-minute briefing from paper.md.", encoding="utf-8")
    (mat_dir / "case.json").write_text(json.dumps({
        "case_id": "FALLBACK-PRES-01",
        "audience_level": "specialist_conference",
        "talk_duration_minutes": 4,
        "slide_count": 2,
        "template_path": "template.pptx",
        "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
    }), encoding="utf-8")

    brief_p = tmp_path / "brief.json"
    p_insp = run_py(INSPECTOR, ["--out", str(brief_p)], cwd=tmp_path)
    assert p_insp.returncode == 0, p_insp.stderr
    brief = json.loads(brief_p.read_text(encoding="utf-8"))
    assert brief["case_id"] == "FALLBACK-PRES-01"
    assert brief["status"] == "success"
    assert "88.2%" in brief["source_metrics"]

    plan = {
        "slides": [
            {
                "slide_number": 1, "layout_name": "Title Slide", "title": "Fallback Study",
                "narrative_stage": "hook_gap", "slide_role": "core_text", "is_backup": False,
                "allocated_minutes": 1.5, "key_claim": "Fallback study benchmarks accuracy at 88.2%.",
                "evidence_strength": "framing", "on_slide_bullets": ["Conference Briefing (4 min)"],
                "speaker_notes": "Opening framing for our conference briefing based on materials discovered automatically.",
                "evidence_refs": [{"source_document_id": "paper.md", "locator": "Table 1", "verbatim_excerpt": "Table 1 shows 88.2% accuracy across 50 samples."}],
            },
            {
                "slide_number": 2, "layout_name": "Title and Content", "title": "Accuracy Benchmark",
                "narrative_stage": "quantitative_evidence", "slide_role": "core_text", "is_backup": False,
                "allocated_minutes": 2.0, "key_claim": "Table 1 achieves 88.2% accuracy across 50 samples.",
                "evidence_strength": "strong", "on_slide_bullets": ["88.2% accuracy (Table 1)", "50 samples evaluated"],
                "speaker_notes": "Turning to Table 1, our protocol reaches eighty-eight point two percent across fifty evaluated samples.",
                "figure_table_refs": ["Table 1"],
                "evidence_refs": [{"source_document_id": "paper.md", "locator": "Table 1", "verbatim_excerpt": "Table 1 shows 88.2% accuracy across 50 samples."}],
            },
        ],
    }
    plan_p = tmp_path / "plan.json"
    plan_p.write_text(json.dumps(plan), encoding="utf-8")
    p_bld = run_py(BUILDER, ["--brief", str(brief_p), "--plan", str(plan_p), "--out-pptx", str(out_dir / "presentation.pptx"), "--preview-dir", str(out_dir / "previews")], cwd=tmp_path)
    assert p_bld.returncode == 0, p_bld.stderr

    (out_dir / "result.json").write_text(json.dumps({
        "case_id": "FALLBACK-PRES-01",
        "status": "success",
        "status_reason": "Built 2-slide deck via empty-input fallback to ./materials/.",
        "result": {
            "presentation_brief_summary": {"goal": "Present accuracy", "audience": "specialist_conference", "audience_level": "specialist_conference", "duration_minutes": 4, "talk_duration_minutes": 4, "target_slide_count": 2, "actual_slide_count": 2},
            "slides": plan["slides"],
            "qa_prep": [{"question": "Sample size?", "target_slide": 2, "answer_points": ["50 samples in Table 1."]}],
            "render_artifacts": {"pptx_path": "presentation.pptx", "pdf_preview_path": None, "png_previews": [], "render_status": "renderer_unavailable"},
        },
        "evidence": [{"element_id": "E1", "source_document_id": "paper.md", "locator": "Table 1", "verbatim_excerpt": "Table 1 shows 88.2% accuracy across 50 samples."}],
        "uncertainties": [],
    }), encoding="utf-8")
    vp = run_py(VALIDATOR, ["--brief-json", str(brief_p), "--out-dir", str(out_dir)], cwd=tmp_path)
    assert vp.returncode == 0, vp.stdout + vp.stderr


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_v2_rigor_and_negatives()
