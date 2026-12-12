#!/usr/bin/env python3
"""Pytest suite for challenge-0000dcf9 (G03): Harbor compliance, hidden-dir fallback, 4 archetypes, and negative QA."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from PIL import Image, ImageDraw  # type: ignore

SKILL_DIR = Path(__file__).resolve().parent.parent
INSPECT = SKILL_DIR / "scripts" / "inspect_versioned_edit_case.py"
APPLY = SKILL_DIR / "scripts" / "apply_local_versioned_edit.py"
AUDIT = SKILL_DIR / "scripts" / "audit_versioned_edit_output.py"

CONTRACT = {
    "figure": {"type": "path", "required": True, "value": "figure.png"},
    "comparison": {"type": "path", "required": True, "value": "before_after.png"},
    "changes": {"type": "path", "required": True, "value": "changes.md"},
}


def run_cli(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


def make_fig(path: Path, header_col=(30, 64, 175), obj_col=(220, 38, 38), legend_txt="Legend A") -> None:
    im = Image.new("RGB", (800, 500), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    draw.rectangle([30, 20, 480, 75], fill=header_col, outline=(15, 23, 42), width=2)
    draw.text((48, 40), "Round 1 Confirmed Header", fill=(255, 255, 255))
    draw.rectangle([30, 100, 480, 440], fill=(241, 245, 249), outline=(71, 85, 105), width=2)
    draw.ellipse([100, 160, 260, 320], fill=obj_col, outline=(15, 23, 42), width=2)
    draw.line([(300, 380), (440, 150)], fill=(5, 150, 105), width=4)
    draw.rectangle([530, 100, 760, 240], fill=(248, 250, 252), outline=(51, 65, 85), width=2)
    draw.text((550, 155), legend_txt, fill=(15, 23, 42))
    im.save(path, format="PNG")


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts]
    assert 1 <= len(files) <= 50
    total = 0
    for f in files:
        assert not f.is_symlink()
        assert f.suffix not in (".pyc", ".log", ".pdf", ".docx", ".bak")
        assert f.stat().st_size <= 500 * 1024
        total += f.stat().st_size
        f.read_text(encoding="utf-8")
    assert total <= 2 * 1024 * 1024

    sm = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert 65 <= len(sm.splitlines()) <= 72, f"SKILL.md lines={len(sm.splitlines())}"
    assert len(sm.encode("utf-8")) <= 5400, f"SKILL.md bytes={len(sm.encode('utf-8'))}"
    assert "--case-json /input/case.json" not in sm
    assert "--input-dir /input" not in sm
    fm = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert fm and all(k in fm.group(1) for k in ("name:", "version:", "description:"))
    for s in ("edit-plan-schema.json", "output-schema.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-0000dcf9"]
    py_lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in (SKILL_DIR / "scripts").glob("*.py"))
    assert py_lines <= 835, f"scripts/*.py total lines={py_lines} > 835"


def test_hidden_only_input_fallback_and_zero_sidecars(tmp_path: Path) -> None:
    # Simulate empty/hidden-only ./input/.DS_Store falling back to ./materials/ without explicit --case-json
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
    mat = tmp_path / "materials"
    mat.mkdir()
    make_fig(mat / "reference.png", header_col=(30, 64, 175), legend_txt="Old Legend v2")
    make_fig(mat / "current.png", header_col=(180, 83, 9), legend_txt="Drifted v3")
    sw = Image.new("RGB", (230, 140), (248, 250, 252))
    ImageDraw.Draw(sw).rectangle([10, 10, 220, 130], outline=(37, 99, 235), width=3)
    sw.save(mat / "new_legend.png", format="PNG")
    (mat / "versions.json").write_text(json.dumps({
        "base_version": "v2", "target_base_file": "reference.png", "reference_role": "historical_base",
        "versions": [{"id": "v2", "file": "reference.png", "confirmed_edits": [{"id": "R1_HDR", "round": 1, "description": "Blue header", "bbox": [30, 20, 480, 75]}]}, {"id": "v3", "file": "current.png", "status": "reverted"}],
        "protected_regions": [{"id": "PLOT_MAIN", "description": "Main plot", "bbox": [30, 100, 480, 440]}],
    }), encoding="utf-8")
    (mat / "task.md").write_text("基于历史版本 v2 (reference.png) 替换右上角图例，保留主图区域。", encoding="utf-8")
    (mat / "case.json").write_text(json.dumps({"case_id": "SYN-G03-FALLBACK", "output_contract": CONTRACT}), encoding="utf-8")

    work = tmp_path / "work"
    out = tmp_path / "output"
    insp_p = work / "inspection.json"
    plan_p = work / "edit_plan.json"
    r1 = run_cli(INSPECT, ["--out", str(insp_p), "--write-plan", str(plan_p)], cwd=tmp_path)
    assert r1.returncode == 0, r1.stderr
    insp = json.loads(insp_p.read_text(encoding="utf-8"))
    assert insp["version_lineage"]["base_image"] == "reference.png"
    assert insp["version_lineage"]["base_version"] == "v2"

    plan = json.loads(plan_p.read_text(encoding="utf-8"))
    plan["edits"] = [{"id": "E_LEG", "action": "composite_crop", "description": "Replace legend", "bbox": [530, 100, 760, 240], "source_image": "new_legend.png", "source_bbox": [0, 0, 230, 140]}]
    plan_p.write_text(json.dumps(plan, indent=2), encoding="utf-8")

    assert run_cli(APPLY, ["--plan-json", str(plan_p), "--out-dir", str(out)], cwd=tmp_path).returncode == 0
    assert run_cli(AUDIT, ["--plan-json", str(plan_p), "--out-dir", str(out)], cwd=tmp_path).returncode == 0

    out_files = sorted(p.name for p in out.iterdir() if p.is_file())
    assert out_files == ["before_after.png", "changes.md", "figure.png", "result.json"]
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert res["verification"]["outside_changed_pixels"] == 0
    assert res["verification"]["pixel_invariance_outside_edit_pct"] == 100.0


def test_archetypes_and_negative_qa(tmp_path: Path) -> None:
    # Archetype A: recolor + material_finish
    c2 = tmp_path / "c2"
    c2.mkdir()
    make_fig(c2 / "current.png", obj_col=(220, 38, 38))
    make_fig(c2 / "reference.png", obj_col=(16, 185, 129))
    (c2 / "versions.json").write_text(json.dumps({"base_version": "v2_cur", "base_image": "current.png", "reference_role": "replacement_asset", "prior_confirmed_edits": [{"id": "R1_LEG", "round": 1, "description": "Legend ok"}]}), encoding="utf-8")
    (c2 / "task.md").write_text("将圆球改为翠绿金属质感，保留图例与标题。", encoding="utf-8")
    (c2 / "case.json").write_text(json.dumps({"case_id": "SYN-G03-A2", "output_contract": CONTRACT}), encoding="utf-8")
    plan2 = c2 / "plan2.json"
    plan2.write_text(json.dumps({
        "case_id": "SYN-G03-A2", "base_version": "v2_cur", "base_image": "current.png",
        "prior_confirmed_edits": [{"id": "R1_LEG", "round": 1, "description": "Legend ok"}],
        "edits": [
            {"id": "E_COL", "action": "recolor", "bbox": [95, 155, 265, 325], "target_color": "#10B981"},
            {"id": "E_MAT", "action": "material_finish", "bbox": [95, 155, 265, 325], "material_style": "metallic"},
        ],
    }), encoding="utf-8")
    out2 = tmp_path / "out2"
    assert run_cli(APPLY, ["--case-json", str(c2 / "case.json"), "--plan-json", str(plan2), "--out-dir", str(out2)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c2 / "case.json"), "--plan-json", str(plan2), "--out-dir", str(out2)]).returncode == 0

    # Archetype B: restore_region + shape_replace + apply_candidate_patch
    c3 = tmp_path / "c3"
    c3.mkdir()
    make_fig(c3 / "v1.png", header_col=(30, 64, 175))
    make_fig(c3 / "current.png", header_col=(185, 28, 28))
    make_fig(c3 / "cand.png", obj_col=(124, 58, 237))
    (c3 / "versions.json").write_text(json.dumps({"base_version": "current", "base_image": "current.png", "protected_regions": [{"id": "LINE_CURVE", "bbox": [290, 140, 450, 390]}]}), encoding="utf-8")
    (c3 / "task.md").write_text("恢复 v1.png 蓝色标题栏，图例改为菱形，引入 cand.png 紫球。", encoding="utf-8")
    (c3 / "case.json").write_text(json.dumps({"case_id": "SYN-G03-A3", "output_contract": CONTRACT}), encoding="utf-8")
    plan3 = c3 / "plan3.json"
    plan3.write_text(json.dumps({
        "case_id": "SYN-G03-A3", "base_version": "current", "base_image": "current.png",
        "protected_regions": [{"id": "LINE_CURVE", "bbox": [290, 140, 450, 390]}],
        "edits": [
            {"id": "E_REST", "action": "restore_region", "bbox": [30, 20, 480, 75], "source_image": "v1.png"},
            {"id": "E_SHP", "action": "shape_replace", "bbox": [540, 110, 700, 220], "shape": "diamond", "target_color": "#2563EB", "label": "Node"},
            {"id": "E_CAND", "action": "apply_candidate_patch", "bbox": [95, 155, 265, 325], "candidate_image": "cand.png", "feather_px": 2},
        ],
    }), encoding="utf-8")
    out3 = tmp_path / "out3"
    assert run_cli(APPLY, ["--case-json", str(c3 / "case.json"), "--plan-json", str(plan3), "--out-dir", str(out3)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c3 / "case.json"), "--plan-json", str(plan3), "--out-dir", str(out3)]).returncode == 0
    assert Image.open(c3 / "v1.png").crop((30, 20, 480, 75)).tobytes() == Image.open(out3 / "figure.png").crop((30, 20, 480, 75)).tobytes()

    # 10 negative QA mutations
    def expect_fail(name: str, mutator) -> None:
        nd = tmp_path / f"neg_{name}"
        shutil.copytree(out2, nd)
        mutator(nd)
        r = run_cli(AUDIT, ["--case-json", str(c2 / "case.json"), "--plan-json", str(plan2), "--out-dir", str(nd)])
        assert r.returncode == 1, f"{name} passed unexpectedly: {r.stdout}"

    def mut_res(d: Path, fn) -> None:
        obj = json.loads((d / "result.json").read_text(encoding="utf-8"))
        fn(obj)
        (d / "result.json").write_text(json.dumps(obj), encoding="utf-8")

    expect_fail("1_wrong_case_id", lambda d: mut_res(d, lambda o: o.__setitem__("case_id", "WRONG")))
    expect_fail("2_todo_placeholder", lambda d: mut_res(d, lambda o: o.__setitem__("status_reason", "TODO placeholder")))
    expect_fail("3_unrequested_sidecar", lambda d: (d / "extra_junk.json").write_text("{}", encoding="utf-8"))
    expect_fail("4_copied_spec_key", lambda d: mut_res(d, lambda o: o.__setitem__("result_json", "result.json")))
    expect_fail("5_wrong_base_image", lambda d: mut_res(d, lambda o: o["version_lineage"].__setitem__("base_image", "reference.png")))
    expect_fail("6_dimension_mismatch", lambda d: Image.new("RGB", (400, 250)).save(d / "figure.png"))
    expect_fail("7_corrupt_before_after", lambda d: (d / "before_after.png").write_bytes(b"BAD"))
    expect_fail("8_outside_pixel_drift", lambda d: _flip_pixel(d / "figure.png", 5, 5))
    expect_fail("9_noop_edit", lambda d: shutil.copyfile(c2 / "current.png", d / "figure.png"))
    expect_fail("10_dropped_prior_edit", lambda d: mut_res(d, lambda o: o["version_lineage"].__setitem__("prior_confirmed_edits_preserved", False)))

    # 11. Regression: protected_regions overlap blind spot (edit bbox overlapping protected_regions + pixel tampering)
    nd_ov = tmp_path / "neg_protected_overlap"
    shutil.copytree(out3, nd_ov)
    _flip_pixel(nd_ov / "figure.png", 350, 200)
    ov_plan = c3 / "ov_plan.json"
    ov_plan.write_text(json.dumps({
        "case_id": "SYN-G03-A3", "base_version": "current", "base_image": "current.png",
        "protected_regions": [{"id": "LINE_CURVE", "bbox": [290, 140, 450, 390]}],
        "edits": [{"id": "E_BAD", "action": "recolor", "bbox": [280, 130, 460, 400], "target_color": "#2563EB"}],
    }), encoding="utf-8")
    r_ov = run_cli(AUDIT, ["--case-json", str(c3 / "case.json"), "--plan-json", str(ov_plan), "--out-dir", str(nd_ov)])
    assert r_ov.returncode == 1
    rep_ov = json.loads(r_ov.stdout)
    assert any("LINE_CURVE" in e and "altered" in e for e in rep_ov["errors"])
    assert any("overlaps protected region" in e for e in rep_ov["errors"])

    # Also verify apply_local_versioned_edit preserves protected_regions pixels even if edit bbox overlaps
    out_prot_guard = tmp_path / "out_prot_guard"
    ov_plan2 = c3 / "ov_plan2.json"
    ov_plan2.write_text(json.dumps({
        "case_id": "SYN-G03-A3", "base_version": "current", "base_image": "current.png",
        "protected_regions": [{"id": "LINE_CURVE", "bbox": [290, 140, 450, 390]}],
        "edits": [{"id": "E_SHP2", "action": "shape_replace", "bbox": [260, 140, 560, 220], "shape": "diamond", "target_color": "#2563EB"}],
    }), encoding="utf-8")
    assert run_cli(APPLY, ["--case-json", str(c3 / "case.json"), "--plan-json", str(ov_plan2), "--out-dir", str(out_prot_guard)]).returncode == 0
    assert Image.open(c3 / "current.png").crop((290, 140, 450, 390)).tobytes() == Image.open(out_prot_guard / "figure.png").crop((290, 140, 450, 390)).tobytes()
    assert run_cli(AUDIT, ["--case-json", str(c3 / "case.json"), "--plan-json", str(ov_plan2), "--out-dir", str(out_prot_guard)]).returncode == 1


def test_svg_dom_multiturn_dishonesty_and_corrupt_guards(tmp_path: Path) -> None:
    # 1. SVG DOM surgical edit + freeze-zone guard + v1->v2->v3 chain + rollback snapshot
    c_svg = tmp_path / "c_svg"
    c_svg.mkdir()
    v1_svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 400" width="600" height="400"><defs><style>.lbl{font-size:14px}</style></defs><rect id="bg_panel" x="10" y="10" width="580" height="380" fill="#F8FAFC" stroke="#CBD5E1"/><rect id="hdr_v1" x="20" y="20" width="300" height="40" fill="#1E40AF"/><circle id="target_node" cx="180" cy="200" r="50" fill="#DC2626" stroke="#0F172A" stroke-width="2"/><text id="locked_lbl" x="340" y="200" font-size="14" fill="#0F172A">Protected</text></svg>'
    (c_svg / "v1.svg").write_text(v1_svg, encoding="utf-8")
    (c_svg / "v2.svg").write_text(v1_svg, encoding="utf-8")
    (c_svg / "versions.json").write_text(json.dumps({
        "base_version": "v2", "base_image": "v2.svg", "locked_ids": ["locked_lbl"],
        "versions": [{"id": "v1", "file": "v1.svg", "confirmed_edits": [{"id": "R1_HDR", "round": 1, "target_id": "hdr_v1", "description": "Blue header"}]}],
    }), encoding="utf-8")
    (c_svg / "task.md").write_text("基于 v2.svg 仅将 target_node 改为翠绿 #10B981，locked_lbl 与 hdr_v1 禁止改动。", encoding="utf-8")
    (c_svg / "case.json").write_text(json.dumps({"case_id": "SYN-G03-SVG", "output_contract": CONTRACT}), encoding="utf-8")
    plan_svg = c_svg / "plan_svg.json"
    plan_svg.write_text(json.dumps({
        "case_id": "SYN-G03-SVG", "base_version": "v2", "base_image": "v2.svg", "locked_ids": ["locked_lbl"],
        "edits": [{"id": "E_SVG_COL", "action": "recolor", "target_ids": ["target_node"], "target_color": "#10B981", "description": "Recolor node"}],
    }), encoding="utf-8")
    out_svg = tmp_path / "out_svg"
    assert run_cli(APPLY, ["--case-json", str(c_svg / "case.json"), "--plan-json", str(plan_svg), "--out-dir", str(out_svg)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c_svg / "case.json"), "--plan-json", str(plan_svg), "--out-dir", str(out_svg)]).returncode == 0
    assert (tmp_path / "work" / "rollback_snapshot.svg").is_file()
    diff_rep = json.loads((tmp_path / "work" / "version_diff_report.json").read_text(encoding="utf-8"))
    assert diff_rep["dom_diff"]["modified_ids"] == ["target_node"]
    assert diff_rep["dom_diff"]["locked_ids_intact"] is True
    assert diff_rep["dom_diff"]["global_invariants_preserved"] is True

    # Negative: unauthorized mutation of non-target node in revised.svg must fail audit
    bad_svg = tmp_path / "work" / "revised.svg"
    orig_rev = bad_svg.read_text(encoding="utf-8")
    bad_svg.write_text(orig_rev.replace('fill="#0F172A"', 'fill="#999999"'), encoding="utf-8")
    assert run_cli(AUDIT, ["--case-json", str(c_svg / "case.json"), "--plan-json", str(plan_svg), "--out-dir", str(out_svg)]).returncode == 1
    bad_svg.write_text(orig_rev, encoding="utf-8")

    # Negative: dishonest preserved=true when v1 prior edit drifted
    bad_svg.write_text(orig_rev.replace('fill="#1E40AF"', 'fill="#000000"'), encoding="utf-8")
    r_dish = run_cli(AUDIT, ["--case-json", str(c_svg / "case.json"), "--plan-json", str(plan_svg), "--out-dir", str(out_svg)])
    assert r_dish.returncode == 1 and "Dishonest preserved=true" in r_dish.stdout

    # 2. Corrupt XML/JSON guard (must fail cleanly without crash)
    bad_dir = tmp_path / "corrupt_case"
    bad_dir.mkdir()
    (bad_dir / "versions.json").write_text("{bad json", encoding="utf-8")
    (bad_dir / "case.json").write_text(json.dumps({"case_id": "BAD-JSON", "output_contract": CONTRACT}), encoding="utf-8")
    r_cor = run_cli(APPLY, ["--case-json", str(bad_dir / "case.json"), "--plan-json", str(plan_svg), "--out-dir", str(tmp_path / "out_bad")])
    assert r_cor.returncode == 1
    assert "Corrupt" in r_cor.stderr or "versions.json" in r_cor.stderr

    # 3. Regression: corrupt SVG KeyError('width'), missing base_image, non-dict JSON root [1,2,3], output_contract.figure_svg
    bad_svg_dir = tmp_path / "corrupt_svg_case"
    bad_svg_dir.mkdir()
    (bad_svg_dir / "v_prev.svg").write_text("<svg><broken", encoding="utf-8")
    (bad_svg_dir / "case.json").write_text(json.dumps({"case_id": "BAD-SVG", "output_contract": CONTRACT}), encoding="utf-8")
    r_ins = run_cli(INSPECT, ["--case-json", str(bad_svg_dir / "case.json")])
    assert r_ins.returncode == 0 and json.loads(r_ins.stdout)["images"]["v_prev.svg"]["width"] is None
    assert run_cli(AUDIT, ["--case-json", str(bad_svg_dir / "case.json"), "--out-dir", str(out_svg)]).returncode == 1

    miss_dir = tmp_path / "missing_base_case"
    miss_dir.mkdir()
    (miss_dir / "case.json").write_text(json.dumps({"case_id": "MISS-BASE", "output_contract": CONTRACT}), encoding="utf-8")
    miss_plan = tmp_path / "miss_plan.json"
    miss_plan.write_text(json.dumps({"base_image": "does_not_exist.png", "edits": []}), encoding="utf-8")
    r_miss = run_cli(APPLY, ["--case-json", str(miss_dir / "case.json"), "--plan-json", str(miss_plan), "--out-dir", str(tmp_path / "out_miss")])
    assert r_miss.returncode == 1 and json.loads(r_miss.stderr)["status"] == "failed"

    list_plan = tmp_path / "list_plan.json"
    list_plan.write_text("[1, 2, 3]", encoding="utf-8")
    r_lp = run_cli(APPLY, ["--case-json", str(c_svg / "case.json"), "--plan-json", str(list_plan), "--out-dir", str(tmp_path / "out_lp")])
    assert r_lp.returncode == 1 and json.loads(r_lp.stderr)["status"] == "failed"

    nondict_dir = tmp_path / "nondict_case"
    nondict_dir.mkdir()
    (nondict_dir / "case.json").write_text("[1, 2, 3]", encoding="utf-8")
    (nondict_dir / "versions.json").write_text("[1, 2, 3]", encoding="utf-8")
    r_nd = run_cli(INSPECT, ["--case-json", str(nondict_dir / "case.json")])
    assert r_nd.returncode == 0 and len(json.loads(r_nd.stdout)["corrupt_inputs"]) >= 2
    assert run_cli(AUDIT, ["--case-json", str(nondict_dir / "case.json"), "--out-dir", str(out_svg)]).returncode == 1

    c_fsvg = tmp_path / "c_fsvg"
    shutil.copytree(c_svg, c_fsvg)
    (c_fsvg / "case.json").write_text(json.dumps({"case_id": "SYN-G03-FSVG", "output_contract": {**CONTRACT, "figure_svg": {"type": "path", "required": True, "value": "figure.svg"}}}), encoding="utf-8")
    out_fsvg = tmp_path / "out_fsvg"
    assert run_cli(APPLY, ["--case-json", str(c_fsvg / "case.json"), "--plan-json", str(plan_svg), "--out-dir", str(out_fsvg)]).returncode == 0
    assert json.loads((out_fsvg / "result.json").read_text(encoding="utf-8")).get("figure_svg") == "figure.svg"
    assert run_cli(AUDIT, ["--case-json", str(c_fsvg / "case.json"), "--plan-json", str(plan_svg), "--out-dir", str(out_fsvg)]).returncode == 0


def _flip_pixel(p: Path, x: int, y: int) -> None:
    im = Image.open(p).convert("RGB")
    r, g, b = im.getpixel((x, y))
    im.putpixel((x, y), ((r + 50) % 255, g, b))
    im.save(p, format="PNG")
