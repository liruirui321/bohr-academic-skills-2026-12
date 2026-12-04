#!/usr/bin/env python3
"""
Unit, >=8 negative integrity, and Harbor compliance tests for challenge-20870c35.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_presentation_skill.py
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


def run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, check=False)


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
    assert 1 <= len(files) <= 50
    total = 0
    for f in files:
        assert not f.is_symlink()
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx"))
        sz = f.stat().st_size
        assert sz <= 500 * 1024
        total += sz
        f.read_text(encoding="utf-8")
    assert total <= 2 * 1024 * 1024
    fm = re.match(r"^---\n(.*?)\n---", (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"), re.DOTALL)
    assert fm
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1)
    for s in ("config-schema.json", "output-schema.json", "narrative-templates.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-20870c35")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        # Create synthetic template.pptx
        prs = Presentation()
        tpl_path = in_dir / "template.pptx"
        prs.save(str(tpl_path))

        (in_dir / "paper.md").write_text(
            "# Synthetic Catalysis Study\n\nTable 1 shows 94.5% conversion at 320 K.\nLimitation: Catalyst stability drops after 48 hours.\n",
            encoding="utf-8",
        )
        case_payload = {
            "case_id": "SYN-PRES-UNIT",
            "audience": "review_committee",
            "duration_minutes": 6,
            "slide_count": 3,
            "template_path": str(tpl_path),
            "output_contract": {
                "result_json": {"type": "path", "required": True, "value": "result.json"},
                "deck_pptx": {"type": "path", "required": True, "value": "presentation.pptx"},
            },
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Organize a 3-slide review briefing from paper.md using template.pptx.", encoding="utf-8")

        brief_path = tmp / "brief.json"
        p_insp = run_py(INSPECTOR, ["--input-dir", str(in_dir), "--out", str(brief_path)])
        assert p_insp.returncode == 0, p_insp.stderr

        plan = {
            "clear_existing_slides": True,
            "slides": [
                {
                    "slide_number": 1,
                    "layout_name": "Title Slide",
                    "title": "Synthetic Catalysis Briefing",
                    "key_claim": "Novel porous catalyst reaches 94.5% conversion at 320 K.",
                    "evidence_strength": "framing",
                    "on_slide_bullets": ["Review Briefing (6 min)", "Core Activity & Stability"],
                    "speaker_notes": "Thank you for joining this review. I will walk through our catalyst activity metrics and then discuss durability boundaries observed after two days.",
                    "figure_table_refs": [],
                    "source_mappings": [{"source_document_id": "paper.md", "locator": "Section 1", "verbatim_excerpt": "Table 1 shows 94.5% conversion at 320 K."}],
                },
                {
                    "slide_number": 2,
                    "layout_name": "Title and Content",
                    "title": "Low-Temperature Activity Benchmark",
                    "key_claim": "Conversion reaches 94.5% at 320 K in Table 1.",
                    "evidence_strength": "strong",
                    "on_slide_bullets": ["94.5% conversion at 320 K", "Outperforms baseline under mild heat"],
                    "speaker_notes": "As summarized in Table 1 of the manuscript, reaction efficiency achieves 94.5 percent under mild thermal conditions without needing high-pressure compression.",
                    "figure_table_refs": ["Table 1"],
                    "source_mappings": [{"source_document_id": "paper.md", "locator": "Table 1", "verbatim_excerpt": "Table 1 shows 94.5% conversion at 320 K."}],
                },
                {
                    "slide_number": 3,
                    "layout_name": "Title and Content",
                    "title": "Durability Limits & Next Steps",
                    "key_claim": "Catalyst stability declines beyond 48 hours of continuous run.",
                    "evidence_strength": "limitation",
                    "on_slide_bullets": ["Stability drops after 48 h", "Regeneration cycle under study"],
                    "speaker_notes": "Importantly, our endurance test indicates performance decay past the 48-hour mark, which frames our upcoming regeneration experiments.",
                    "figure_table_refs": [],
                    "source_mappings": [{"source_document_id": "paper.md", "locator": "Limitation", "verbatim_excerpt": "Catalyst stability drops after 48 hours."}],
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
            "status": "partial" if render_rep["render_status"] != "rendered" else "success",
            "status_reason": "Built 3-slide editable PPTX mapped to paper.md; renderer status recorded honestly.",
            "result": {
                "presentation_brief_summary": {
                    "goal": "Demonstrate activity and durability limits",
                    "audience": "review_committee",
                    "duration_minutes": 6,
                    "target_slide_count": 3,
                    "actual_slide_count": 3,
                },
                "slides": plan["slides"],
                "qa_prep": [
                    {"question": "Why does activity drop after 48 h?", "target_slide": 3, "answer_points": ["Likely surface fouling; regeneration protocol queued."]}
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
                    "verbatim_excerpt": "Table 1 shows 94.5% conversion at 320 K.",
                }
            ],
            "uncertainties": (
                [{"issue_type": "renderer_unavailable", "description": render_rep["reason"], "manual_review_target": "presentation.pptx"}]
                if render_rep["render_status"] != "rendered"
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
        expect_fail("N4_duplicate_notes_and_bullets", lambda d: d["result"]["slides"][1].__setitem__("speaker_notes", "94.5% conversion at 320 K Outperforms baseline under mild heat"))
        expect_fail("N5_nonexistent_template_layout", lambda d: d["result"]["slides"][1].__setitem__("layout_name", "NonExistentMasterLayout"))
        expect_fail("N6_missing_source_mappings", lambda d: d["result"]["slides"][1].__setitem__("source_mappings", []))
        expect_fail("N7_empty_qa_prep", lambda d: d["result"].__setitem__("qa_prep", []))
        expect_fail("N8_fake_rendered_status", lambda d: d["result"]["render_artifacts"].update({"render_status": "rendered", "pdf_preview_path": "/nonexistent/fake.pdf", "png_previews": []}))
        expect_fail("N9_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Completely fabricated 99.9% conversion claim"))
        expect_fail("N10_placeholder_text", lambda d: d.__setitem__("status_reason", "TBD polish slides later"))

        print("ALL challenge-20870c35 TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
