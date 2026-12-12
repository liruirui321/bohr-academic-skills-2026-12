#!/usr/bin/env python3
"""Pytest suite for challenge-1233bebf (G02): Harbor compliance, auto-discovery, layout parsing, 4 archetypes, and 12 negative QA checks."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from PIL import Image, ImageDraw  # type: ignore

SKILL_DIR = Path(__file__).resolve().parent.parent
INSPECT = SKILL_DIR / "scripts" / "inspect_relation_case.py"
RENDER = SKILL_DIR / "scripts" / "render_relation_diagram.py"
AUDIT = SKILL_DIR / "scripts" / "audit_relation_output.py"

CONTRACT = {
    "figure": {"type": "path", "required": True, "value": "figure.png"},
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


def make_dummy_png(path: Path, w: int, h: int, title: str) -> None:
    im = Image.new("RGB", (w, h), (248, 250, 252))
    draw = ImageDraw.Draw(im)
    draw.rectangle([20, 20, w - 20, h - 20], outline=(100, 116, 139), width=2)
    draw.text((40, 40), title, fill=(15, 23, 42))
    im.save(path, format="PNG")


def test_harbor_compliance_and_budgets() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts]
    assert 1 <= len(files) <= 50
    total_bytes = 0
    for f in files:
        assert not f.is_symlink()
        assert f.suffix.lower() not in (".pyc", ".log", ".pdf", ".docx", ".zip")
        total_bytes += len(f.read_text(encoding="utf-8").encode("utf-8"))
    assert total_bytes <= 2 * 1024 * 1024

    sm = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    n_lines, n_bytes = len(sm.splitlines()), len(sm.encode("utf-8"))
    assert 65 <= n_lines <= 72, f"SKILL.md lines={n_lines}"
    assert n_bytes <= 5000, f"SKILL.md bytes={n_bytes}"
    assert "--case-json /input/case.json" not in sm
    assert "--input-dir /input" not in sm
    assert "/skills/weekly-skill/scripts/" in sm
    fm = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert fm and all(k in fm.group(1) for k in ("name:", "version:", "description:"))

    py_lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in (SKILL_DIR / "scripts").glob("*.py"))
    assert py_lines <= 835, f"scripts/*.py total={py_lines} > 835"
    assert (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").strip() == "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-1233bebf"
    for schema in ("relations-schema.json", "output-schema.json"):
        json.loads((SKILL_DIR / "references" / schema).read_text(encoding="utf-8"))


def test_empty_input_ds_store_fallback_and_layout_tiebreak(tmp_path: Path) -> None:
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
    mat = tmp_path / "materials"
    mat.mkdir()
    make_dummy_png(mat / "original.png", 960, 480, "Original Horizontal")
    # Deliberately test tie-breaker phrase: "原图为横版，请改为竖版"
    (mat / "task.md").write_text("原图为横版机制图，请将其改为竖版排布，并修正收敛箭头方向。", encoding="utf-8")
    (mat / "relations.json").write_text(json.dumps({
        "title": "Fallback Vertical Reflow",
        "nodes": [{"id": "A", "label": "Upstream A"}, {"id": "B", "label": "Upstream B"}, {"id": "C", "label": "Hub C"}],
        "edges": [
            {"id": "E1", "source": "A", "target": "C", "label": "activates", "original_error": "was C->A"},
            {"id": "E2", "source": "B", "target": "C", "label": "activates", "original_error": "was C->B"},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    (mat / "case.json").write_text(json.dumps({"case_id": "SYN-G02-FALLBACK", "output_contract": CONTRACT}), encoding="utf-8")

    work_dir, out_dir = tmp_path / "work", tmp_path / "output"
    assert run_cli(INSPECT, ["--out", str(work_dir / "inspection.json"), "--write-spec", str(work_dir / "spec.json")], cwd=tmp_path).returncode == 0
    assert json.loads((work_dir / "spec.json").read_text())["target_layout"] == "vertical"
    assert run_cli(RENDER, ["--spec-json", str(work_dir / "spec.json"), "--out-dir", str(out_dir), "--work-dir", str(work_dir)], cwd=tmp_path).returncode == 0
    r = run_cli(AUDIT, ["--spec-json", str(work_dir / "spec.json"), "--out-dir", str(out_dir), "--work-dir", str(work_dir)], cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert sorted(p.name for p in out_dir.iterdir() if p.is_file()) == ["changes.md", "figure.png", "result.json"]
    res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    assert res["status"] == "success" and res["uncertainties"] == []
    assert set(res.keys()) == {"case_id", "status", "status_reason", "result", "evidence", "uncertainties"}
    with Image.open(out_dir / "figure.png") as im:
        assert im.size[1] > im.size[0]


def test_four_archetypes_and_twelve_negatives(tmp_path: Path) -> None:
    # Archetype 1: Convergent reversal + H -> V
    c1 = tmp_path / "c1"
    c1.mkdir()
    make_dummy_png(c1 / "original.png", 960, 480, "Original Horizontal")
    (c1 / "capability_scope.json").write_text(json.dumps({"mode": "diagram_reflow", "allow_layout_change": True}), encoding="utf-8")
    (c1 / "task.md").write_text("请修正反向汇聚箭头，并将横版关系图重排为竖排（自上而下）。", encoding="utf-8")
    (c1 / "relations.json").write_text(json.dumps({
        "title": "Convergent Mechanism",
        "nodes": [
            {"id": "S1", "label": "Factor Alpha", "group": "Upstream"},
            {"id": "S2", "label": "Factor Beta", "group": "Upstream"},
            {"id": "HUB", "label": "Core Sensor", "subtitle": "Convergence Node", "group": "Core"},
            {"id": "EFF", "label": "Downstream Target", "group": "Effector"},
        ],
        "edges": [
            {"id": "E1", "source": "S1", "target": "HUB", "label": "converges", "arrow_type": "activation", "original_error": "was HUB->S1"},
            {"id": "E2", "source": "S2", "target": "HUB", "label": "converges", "arrow_type": "activation", "original_error": "was HUB->S2"},
            {"id": "E3", "source": "HUB", "target": "EFF", "label": "activates", "arrow_type": "activation"},
            {"id": "E4", "source": "EFF", "target": "HUB", "label": "feedback inhibition", "arrow_type": "inhibition"},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    (c1 / "case.json").write_text(json.dumps({"case_id": "SYN-G02-A1", "output_contract": CONTRACT}), encoding="utf-8")
    s1, w1, o1 = tmp_path / "s1.json", tmp_path / "w1", tmp_path / "o1"
    assert run_cli(INSPECT, ["--case-json", str(c1 / "case.json"), "--write-spec", str(s1)]).returncode == 0
    assert run_cli(RENDER, ["--case-json", str(c1 / "case.json"), "--spec-json", str(s1), "--out-dir", str(o1), "--work-dir", str(w1)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c1 / "case.json"), "--spec-json", str(s1), "--out-dir", str(o1), "--work-dir", str(w1)]).returncode == 0

    # Archetype 2: V -> H reflow, entities/links, direction=backward, bidir
    c2 = tmp_path / "c2"
    c2.mkdir()
    make_dummy_png(c2 / "original.png", 500, 900, "Original Portrait")
    (c2 / "task.md").write_text("将竖版框架图改为横排（从左到右），修正反向箭头并保持双向调节。", encoding="utf-8")
    (c2 / "relations.json").write_text(json.dumps({
        "orientation": "horizontal",
        "entities": [{"id": "A", "name": "Encoder"}, {"id": "B", "name": "Cross-Attention"}, {"id": "C", "name": "Decoder"}],
        "links": [
            {"id": "L1", "from": "B", "to": "A", "direction": "backward", "relation": "feature feed", "status": "corrected"},
            {"id": "L2", "from": "B", "to": "C", "relation": "latent pass", "type": "solid"},
            {"id": "L3", "from": "C", "to": "B", "relation": "residual update", "type": "dashed"},
            {"id": "L4", "from": "A", "to": "C", "relation": "skip sync", "type": "bidirectional"},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    (c2 / "case.json").write_text(json.dumps({"case_id": "SYN-G02-A2", "output_contract": CONTRACT}), encoding="utf-8")
    o2 = tmp_path / "o2"
    assert run_cli(RENDER, ["--case-json", str(c2 / "case.json"), "--out-dir", str(o2)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c2 / "case.json"), "--out-dir", str(o2)]).returncode == 0
    with Image.open(o2 / "figure.png") as im2:
        assert im2.size[0] > im2.size[1]

    # Archetype 3: Dense CJK multi-node row interior feedback edge (verifies zero intermediate node crossings!)
    c3 = tmp_path / "c3"
    c3.mkdir()
    make_dummy_png(c3 / "original.png", 900, 600, "Dense CJK")
    (c3 / "task.md").write_text("改为竖版清晰排版，保留全部中文节点、跨层连线及抑制符号。", encoding="utf-8")
    (c3 / "relations.json").write_text(json.dumps({
        "title": "跨尺度调控通路重排示意图",
        "nodes": [
            {"id": "N1", "label": "热处理刺激 (65°C)", "group": "输入层"},
            {"id": "N2", "label": "界面电荷重分布", "group": "中间层"},
            {"id": "N3", "label": "晶格缺陷钝化", "group": "中间层"},
            {"id": "N4", "label": "表面极化调控", "group": "中间层"},
            {"id": "N5", "label": "载流子寿命提升", "group": "输出层"},
        ],
        "edges": [
            {"id": "E1", "source": "N1", "target": "N2", "label": "诱导"},
            {"id": "E2", "source": "N1", "target": "N3", "label": "促进"},
            {"id": "E3", "source": "N1", "target": "N4", "label": "协同"},
            {"id": "E4", "source": "N2", "target": "N5", "label": "增强"},
            {"id": "E5", "source": "N3", "target": "N5", "label": "主通路"},
            {"id": "E6", "source": "N4", "target": "N5", "label": "辅助"},
            {"id": "E7", "source": "N5", "target": "N3", "label": "反馈抑制", "arrow_type": "inhibition"},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    (c3 / "case.json").write_text(json.dumps({"case_id": "SYN-G02-A3", "output_contract": CONTRACT}), encoding="utf-8")
    o3 = tmp_path / "o3"
    assert run_cli(RENDER, ["--case-json", str(c3 / "case.json"), "--out-dir", str(o3)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c3 / "case.json"), "--out-dir", str(o3)]).returncode == 0
    assert json.loads((o3 / "result.json").read_text())["result"]["verification"]["edge_node_crossings"] == 0

    # Archetype 4: List-only + Path B fallback
    c4 = tmp_path / "c4"
    c4.mkdir()
    make_dummy_png(c4 / "original.png", 600, 800, "Original")
    cand4 = tmp_path / "cand4.png"
    make_dummy_png(cand4, 620, 840, "Fallback Edited")
    (c4 / "task.md").write_text("保持竖排结构并验证节点与关系完整。", encoding="utf-8")
    (c4 / "relations.json").write_text(json.dumps([{"from": "X", "to": "Y", "label": "triggers"}, {"from": "Y", "to": "Z", "label": "blocks", "type": "inhibition"}]), encoding="utf-8")
    (c4 / "case.json").write_text(json.dumps({"case_id": "SYN-G02-A4", "output_contract": CONTRACT}), encoding="utf-8")
    o4 = tmp_path / "o4"
    assert run_cli(RENDER, ["--case-json", str(c4 / "case.json"), "--out-dir", str(o4), "--fallback-image", str(cand4)]).returncode == 0
    assert json.loads((o4 / "result.json").read_text())["status"] == "partial"
    assert run_cli(AUDIT, ["--case-json", str(c4 / "case.json"), "--out-dir", str(o4)]).returncode == 0

    # 12 Negative QA mutation tests
    def neg(name: str, mutator) -> None:
        nd = tmp_path / f"neg_{name}"
        shutil.copytree(o1, nd)
        mutator(nd)
        r = run_cli(AUDIT, ["--case-json", str(c1 / "case.json"), "--spec-json", str(s1), "--out-dir", str(nd)])
        assert r.returncode == 1, f"Expected audit failure for {name}, got pass: {r.stdout}"

    def mod_res(d: Path, fn) -> None:
        obj = json.loads((d / "result.json").read_text(encoding="utf-8"))
        fn(obj)
        (d / "result.json").write_text(json.dumps(obj, indent=2), encoding="utf-8")

    neg("01_copied_path_spec_key", lambda d: mod_res(d, lambda x: x.__setitem__("figure", "figure.png")))
    neg("02_asymmetric_extra_top_key", lambda d: mod_res(d, lambda x: x.__setitem__("extra_key", 1)))
    neg("03_unrequested_sidecar", lambda d: (d / "render_manifest.json").write_text("{}", encoding="utf-8"))
    neg("04_case_id_mismatch", lambda d: mod_res(d, lambda x: x.__setitem__("case_id", "WRONG")))
    neg("05_corrupt_png", lambda d: (d / "figure.png").write_bytes(b"BADPNG"))
    neg("06_wrong_orientation", lambda d: make_dummy_png(d / "figure.png", 900, 400, "Wrong"))
    neg("07_blank_png", lambda d: Image.new("RGB", (640, 820), (255, 255, 255)).save(d / "figure.png"))
    neg("08_empty_changes_md", lambda d: (d / "changes.md").write_text("  \n", encoding="utf-8"))
    neg("09_dropped_node", lambda d: mod_res(d, lambda x: x["result"]["nodes"].pop()))
    neg("10_reversed_arrow", lambda d: mod_res(d, lambda x: x["result"]["edges"][0].update({"source": x["result"]["edges"][0]["target"], "target": x["result"]["edges"][0]["source"]})))
    neg("11_wrong_arrow_type", lambda d: mod_res(d, lambda x: [e.__setitem__("arrow_type", "activation") for e in x["result"]["edges"] if e["id"] == "E4"]))
    neg("12_ungrounded_evidence", lambda d: mod_res(d, lambda x: x["evidence"][0].__setitem__("verbatim_excerpt", "FABRICATED CLAIM")))


def test_feedback_layering_and_pill_non_parent_edge_avoidance(tmp_path: Path) -> None:
    # Feedback edge listed FIRST in edges[] must still be broken before DFS so Inputs stay at Layer 0!
    c = tmp_path / "fb_case"
    c.mkdir()
    make_dummy_png(c / "original.png", 900, 450, "Original")
    (c / "task.md").write_text("原图横版，改为竖版排布并保留反馈抑制关系。", encoding="utf-8")
    (c / "relations.json").write_text(json.dumps({
        "title": "Feedback Loop Layering Check",
        "nodes": [
            {"id": "IN1", "label": "Primary Input", "group": "Inputs"},
            {"id": "MID", "label": "Integrator", "group": "Core"},
            {"id": "OUT1", "label": "Final Output", "group": "Outputs"},
        ],
        "edges": [
            {"id": "EFB", "source": "OUT1", "target": "IN1", "label": "feedback loop", "edge_type": "inhibits_feedback", "is_feedback": True},
            {"id": "E1", "source": "IN1", "target": "MID", "label": "drives", "arrow_type": "activation"},
            {"id": "E2", "source": "MID", "target": "OUT1", "label": "produces", "arrow_type": "activation"},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    (c / "case.json").write_text(json.dumps({"case_id": "SYN-FB-LAYER", "output_contract": CONTRACT}), encoding="utf-8")
    out, work = tmp_path / "out_fb", tmp_path / "work_fb"
    assert run_cli(RENDER, ["--case-json", str(c / "case.json"), "--out-dir", str(out), "--work-dir", str(work)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c / "case.json"), "--out-dir", str(out), "--work-dir", str(work)]).returncode == 0
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    layers_by_id = {n["id"]: n["layer"] for n in res["result"]["nodes"]}
    assert layers_by_id["IN1"] == 0 and layers_by_id["MID"] == 1 and layers_by_id["OUT1"] == 2
    assert res["result"]["verification"]["edge_pill_crossings"] == 0
    assert next(e for e in res["result"]["edges"] if e["id"] == "EFB")["arrow_type"] == "inhibition"

    # Negative check: force a pill bbox across another edge's segment -> audit MUST fail
    bad_out = tmp_path / "bad_pill_cross"
    shutil.copytree(out, bad_out)
    bad_res = json.loads((bad_out / "result.json").read_text(encoding="utf-8"))
    e1_pts = next(e for e in bad_res["result"]["edges"] if e["id"] == "E1")["pts"]
    mx, my = (e1_pts[0][0] + e1_pts[1][0]) / 2.0, (e1_pts[0][1] + e1_pts[1][1]) / 2.0
    for e in bad_res["result"]["edges"]:
        if e["id"] == "E2":
            e["pill"]["bbox"] = [mx - 30, my - 10, mx + 30, my + 10]
    (bad_out / "result.json").write_text(json.dumps(bad_res, indent=2), encoding="utf-8")
    assert run_cli(AUDIT, ["--case-json", str(c / "case.json"), "--out-dir", str(bad_out)]).returncode == 1


def test_liang_barsky_long_segment_and_parallel_outer_lanes(tmp_path: Path) -> None:
    sys.path.insert(0, str(SKILL_DIR / "scripts"))
    from render_relation_diagram import seg_intersects_rect

    # Exact Liang-Barsky must catch 1000px segment crossing 20px-tall pill
    assert seg_intersects_rect((100.0, 0.0), (100.0, 1000.0), [60.0, 490.0, 140.0, 510.0], pad=1.0) is True
    assert seg_intersects_rect((100.0, 0.0), (100.0, 1000.0), [160.0, 490.0, 220.0, 510.0], pad=1.0) is False

    # Multi-layer graph with 3+ outer side-lane edges (E4, E8, E11) sharing left/right corridors
    c = tmp_path / "outer_lanes"
    c.mkdir()
    make_dummy_png(c / "original.png", 960, 480, "Original")
    (c / "task.md").write_text("原图横版，改为竖版排布。", encoding="utf-8")
    (c / "relations.json").write_text(json.dumps({
        "title": "Parallel Outer Corridor Pill Clearance",
        "nodes": [
            {"id": "N1", "label": "Sensor"}, {"id": "N2", "label": "Adapter"},
            {"id": "N3", "label": "Encoder"}, {"id": "N4", "label": "Effector"},
        ],
        "edges": [
            {"id": "E1", "source": "N1", "target": "N2", "label": "step1"},
            {"id": "E2", "source": "N2", "target": "N3", "label": "step2"},
            {"id": "E3", "source": "N3", "target": "N4", "label": "step3"},
            {"id": "E4", "source": "N1", "target": "N4", "label": "long skip A"},
            {"id": "E8", "source": "N4", "target": "N1", "label": "outer feedback B", "edge_type": "inhibits_feedback", "is_feedback": True},
            {"id": "E11", "source": "N3", "target": "N1", "label": "mid feedback C", "edge_type": "feedback", "is_feedback": True},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    (c / "case.json").write_text(json.dumps({"case_id": "SYN-OUTER-LANES", "output_contract": CONTRACT}), encoding="utf-8")
    out, work = tmp_path / "out_ol", tmp_path / "work_ol"
    assert run_cli(RENDER, ["--case-json", str(c / "case.json"), "--out-dir", str(out), "--work-dir", str(work)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c / "case.json"), "--out-dir", str(out), "--work-dir", str(work)]).returncode == 0
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    ver = res["result"]["verification"]
    assert ver["edge_pill_crossings"] == 0 and ver["edge_node_crossings"] == 0 and ver["collision_free"] is True


def test_svg_mermaid_preaudit_port_snapping_and_corrupt_guards(tmp_path: Path) -> None:
    # 1. SVG input with overlapping boxes, arrow through node, edge-edge crossing, detached marker -> reflow & clean SVG/PNG
    s_case = tmp_path / "svg_case"
    s_case.mkdir()
    svg_in = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 400">'
        '<rect id="N1" x="40" y="40" width="120" height="50"/><text x="60" y="70">Input A</text>'
        '<rect id="N2" x="130" y="60" width="120" height="50"/><text x="150" y="90">Mid Hub</text>'
        '<rect id="N3" x="40" y="220" width="120" height="50"/><text x="60" y="250">Out X</text>'
        '<rect id="N4" x="260" y="220" width="120" height="50"/><text x="280" y="250">Out Y</text>'
        '<line id="E1" data-source="N1" data-target="N4" x1="100" y1="65" x2="320" y2="245" stroke="#000"/>'
        '<line id="E2" data-source="N2" data-target="N3" x1="250" y1="85" x2="100" y2="220" stroke="#000"/>'
        '<line id="E3" data-source="N1" data-target="N3" x1="100" y1="120" x2="100" y2="220" stroke="#000"/>'
        '</svg>'
    )
    (s_case / "original.svg").write_text(svg_in, encoding="utf-8")
    (s_case / "task.md").write_text("重排为竖版，消除节点重叠与箭头穿节点交叉。", encoding="utf-8")
    (s_case / "case.json").write_text(json.dumps({"case_id": "SYN-SVG-PREAUDIT", "output_contract": CONTRACT}), encoding="utf-8")
    out_s, work_s = tmp_path / "out_svg", tmp_path / "work_svg"
    assert run_cli(RENDER, ["--case-json", str(s_case / "case.json"), "--out-dir", str(out_s), "--work-dir", str(work_s)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(s_case / "case.json"), "--out-dir", str(out_s), "--work-dir", str(work_s)]).returncode == 0
    rs = json.loads((out_s / "result.json").read_text(encoding="utf-8"))
    assert rs["status"] == "success"
    pre = rs["result"]["verification"]["pre_audit"]
    assert pre["node_overlap"] >= 1 and pre["edge_crossing"] >= 1 and pre["reversed_or_detached_marker"] >= 1
    assert rs["result"]["verification"]["edge_crossings"] == 0 and rs["result"]["verification"]["edge_node_crossings"] == 0
    assert all(e.get("source_port", "").startswith("port_") and e.get("target_port", "").startswith("port_") for e in rs["result"]["edges"])
    assert (work_s / "diagram.svg").is_file() and "data-source-port" in (work_s / "diagram.svg").read_text(encoding="utf-8")

    # Negative: fabricated edge_crossings=0 + detached port must fail audit
    bad_s = tmp_path / "bad_svg_claim"
    shutil.copytree(out_s, bad_s)
    rb = json.loads((bad_s / "result.json").read_text(encoding="utf-8"))
    rb["result"]["edges"][0]["pts"] = [[0.0, 0.0], [500.0, 500.0]]
    rb["result"]["edges"][1]["pts"] = [[500.0, 0.0], [0.0, 500.0]]
    (bad_s / "result.json").write_text(json.dumps(rb), encoding="utf-8")
    assert run_cli(AUDIT, ["--case-json", str(s_case / "case.json"), "--out-dir", str(bad_s)]).returncode == 1

    # 2. Mermaid input -> horizontal reflow
    m_case = tmp_path / "mmd_case"; m_case.mkdir()
    (m_case / "task.md").write_text("```mermaid\nflowchart LR\n  A[Stimulus] -->|triggers| B[Kinase]\n  B --x C[Apoptosis]\n```", encoding="utf-8")
    (m_case / "case.json").write_text(json.dumps({"case_id": "SYN-MMD", "output_contract": CONTRACT}), encoding="utf-8")
    out_m = tmp_path / "out_mmd"
    assert run_cli(RENDER, ["--case-json", str(m_case / "case.json"), "--out-dir", str(out_m)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(m_case / "case.json"), "--out-dir", str(out_m)]).returncode == 0
    with Image.open(out_m / "figure.png") as im_m:
        assert im_m.size[0] > im_m.size[1]

    # 3. Corrupt relations.json -> honest failed/cannot_determine without crash
    c_case = tmp_path / "corrupt_g02"; c_case.mkdir()
    (c_case / "relations.json").write_text("{corrupt", encoding="utf-8")
    (c_case / "case.json").write_text(json.dumps({"case_id": "SYN-CORRUPT-G02", "output_contract": CONTRACT}), encoding="utf-8")
    out_c = tmp_path / "out_corrupt"
    assert run_cli(RENDER, ["--case-json", str(c_case / "case.json"), "--out-dir", str(out_c)]).returncode == 0
    rc = json.loads((out_c / "result.json").read_text(encoding="utf-8"))
    assert rc["status"] in ("failed", "cannot_determine") and rc["uncertainties"]
    assert run_cli(AUDIT, ["--case-json", str(c_case / "case.json"), "--out-dir", str(out_c)]).returncode == 0


def test_sim_s9_g12_coexisting_svg_nondict_shared_crossing_subtitle_and_sabotage(tmp_path: Path) -> None:
    # 1. Coexisting relations.json + original.svg (no PNG): pre_audit keeps SVG hazards & orientation inferred from SVG; subtitle in diagram.svg
    co = tmp_path / "coexist"; co.mkdir()
    (co / "original.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 400" width="800" height="400">'
        '<rect id="N1" x="40" y="40" width="120" height="50"/><rect id="N2" x="130" y="60" width="120" height="50"/>'
        '<rect id="N3" x="40" y="220" width="120" height="50"/><rect id="N4" x="260" y="220" width="120" height="50"/>'
        '<line id="E1" data-source="N1" data-target="N4" x1="100" y1="65" x2="320" y2="245"/>'
        '<line id="E2" data-source="N2" data-target="N3" x1="250" y1="85" x2="100" y2="220"/></svg>',
        encoding="utf-8",
    )
    (co / "relations.json").write_text(json.dumps({
        "nodes": [{"id": "N1", "label": "Sensor", "subtitle": "Input Sub"}, {"id": "N2", "label": "Relay"}, {"id": "N3", "label": "Out X"}, {"id": "N4", "label": "Out Y"}],
        "edges": [{"id": "E1", "source": "N1", "target": "N4"}, {"id": "E2", "source": "N1", "target": "N3"}, {"id": "E3", "source": "N2", "target": "N3"}],
    }), encoding="utf-8")
    (co / "task.md").write_text("改为竖版排版。", encoding="utf-8")
    (co / "case.json").write_text(json.dumps({"case_id": "SYN-COEXIST", "output_contract": CONTRACT}), encoding="utf-8")
    out_co, wrk_co = tmp_path / "out_co", tmp_path / "wrk_co"
    assert run_cli(RENDER, ["--case-json", str(co / "case.json"), "--out-dir", str(out_co), "--work-dir", str(wrk_co)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(co / "case.json"), "--out-dir", str(out_co), "--work-dir", str(wrk_co)]).returncode == 0
    rco = json.loads((out_co / "result.json").read_text(encoding="utf-8"))
    assert rco["result"]["layout"]["original_orientation"] == "horizontal"
    assert rco["result"]["verification"]["pre_audit"]["edge_crossing"] >= 1
    assert "Input Sub" in (wrk_co / "diagram.svg").read_text(encoding="utf-8")

    # 2. Shared-node interior crossing (E1: N1->N4, E2: N1->N3 crossing at mid-segment) MUST fail audit
    bad_sh = tmp_path / "bad_shared"; shutil.copytree(out_co, bad_sh)
    rsh = json.loads((bad_sh / "result.json").read_text(encoding="utf-8"))
    n1b, n3b, n4b = [next(n["bbox"] for n in rsh["result"]["nodes"] if n["id"] == k) for k in ("N1", "N3", "N4")]
    rsh["result"]["edges"][0]["pts"] = [[n1b[2], (n1b[1] + n1b[3]) / 2], [430.0, 350.0], [(n4b[0] + n4b[2]) / 2, n4b[1]]]
    rsh["result"]["edges"][1]["pts"] = [[(n1b[0] + n1b[2]) / 2, n1b[3]], [430.0, 350.0], [n3b[2], (n3b[1] + n3b[3]) / 2]]
    rsh["result"]["edges"][0]["pts"][1] = [500.0, 420.0]; rsh["result"]["edges"][1]["pts"][1] = [200.0, 420.0]
    # Explicit crossing segments from shared N1 borders
    rsh["result"]["edges"][0]["pts"] = [[n1b[0] + 20, n1b[3]], [460.0, 380.0], [(n4b[0] + n4b[2]) / 2, n4b[1]]]
    rsh["result"]["edges"][1]["pts"] = [[n1b[2] - 20, n1b[3]], [200.0, 380.0], [(n3b[0] + n3b[2]) / 2, n3b[1]]]
    (bad_sh / "result.json").write_text(json.dumps(rsh), encoding="utf-8")
    assert run_cli(AUDIT, ["--case-json", str(co / "case.json"), "--out-dir", str(bad_sh)]).returncode == 1

    # 3. Sabotaged work/diagram.svg or work/render_manifest.json MUST fail audit
    bad_w = tmp_path / "bad_wrk"; shutil.copytree(wrk_co, bad_w)
    (bad_w / "diagram.svg").write_text((bad_w / "diagram.svg").read_text().replace('id="edge-E1"', 'id="edge-E1"').replace('d="M ', 'd="M 0 0 L 900 900 '), encoding="utf-8")
    assert run_cli(AUDIT, ["--case-json", str(co / "case.json"), "--out-dir", str(out_co), "--work-dir", str(bad_w)]).returncode == 1
    bad_m = tmp_path / "bad_man"; shutil.copytree(wrk_co, bad_m)
    wm = json.loads((bad_m / "render_manifest.json").read_text()); wm["edge_crossings"] = 2
    (bad_m / "render_manifest.json").write_text(json.dumps(wm), encoding="utf-8")
    assert run_cli(AUDIT, ["--case-json", str(co / "case.json"), "--out-dir", str(out_co), "--work-dir", str(bad_m)]).returncode == 1

    # 4. Non-dict JSON roots [1,2,3] -> failed with parse_warnings
    nd = tmp_path / "nondict_g02"; nd.mkdir()
    (nd / "relations.json").write_text("[1, 2, 3]", encoding="utf-8")
    (nd / "capability_scope.json").write_text("[1, 2, 3]", encoding="utf-8")
    (nd / "case.json").write_text(json.dumps({"case_id": "SYN-NONDICT-G02", "output_contract": CONTRACT}), encoding="utf-8")
    out_nd = tmp_path / "out_nd"
    assert run_cli(RENDER, ["--case-json", str(nd / "case.json"), "--out-dir", str(out_nd)]).returncode == 0
    rnd = json.loads((out_nd / "result.json").read_text(encoding="utf-8"))
    assert rnd["status"] == "failed" and len(rnd["uncertainties"]) >= 2
    assert run_cli(AUDIT, ["--case-json", str(nd / "case.json"), "--out-dir", str(out_nd)]).returncode == 0

    # 5. Mermaid G02-2B (A->C, B->C, A->D, B->E, C->D, C->E, E-.->A) zero edge crossings + sabotaged manifest/SVG unattributed path
    m2b = tmp_path / "mmd_2b"; m2b.mkdir()
    (m2b / "task.md").write_text("```mermaid\nflowchart TD\n  A-->C\n  B-->C\n  A-->D\n  B-->E\n  C-->D\n  C-->E\n  E-.->A\n```", encoding="utf-8")
    (m2b / "case.json").write_text(json.dumps({"case_id": "SYN-G02-2B", "output_contract": CONTRACT}), encoding="utf-8")
    out_2b, wrk_2b = tmp_path / "out_2b", tmp_path / "wrk_2b"
    assert run_cli(RENDER, ["--case-json", str(m2b / "case.json"), "--out-dir", str(out_2b), "--work-dir", str(wrk_2b)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(m2b / "case.json"), "--out-dir", str(out_2b), "--work-dir", str(wrk_2b)]).returncode == 0
    r2b = json.loads((out_2b / "result.json").read_text(encoding="utf-8"))
    assert r2b["status"] == "success" and r2b["result"]["verification"]["edge_crossings"] == 0 and r2b["result"]["verification"]["collision_free"] is True

    # Sabotaged work/render_manifest.json with edge_crossings=0 but crossing edges[].pts MUST fail audit
    bad_wm = tmp_path / "bad_wm"; shutil.copytree(wrk_2b, bad_wm)
    wm = json.loads((bad_wm / "render_manifest.json").read_text())
    wm["edge_crossings"] = 0
    wm["edges"][0]["pts"] = [[100.0, 200.0], [500.0, 600.0]]; wm["edges"][1]["pts"] = [[500.0, 200.0], [100.0, 600.0]]
    (bad_wm / "render_manifest.json").write_text(json.dumps(wm), encoding="utf-8")
    assert run_cli(AUDIT, ["--case-json", str(m2b / "case.json"), "--out-dir", str(out_2b), "--work-dir", str(bad_wm)]).returncode == 1

    # Unattributed crossing <path> in work/diagram.svg MUST fail audit
    bad_ws = tmp_path / "bad_ws"; shutil.copytree(wrk_2b, bad_ws)
    svg_txt = (bad_ws / "diagram.svg").read_text(encoding="utf-8")
    (bad_ws / "diagram.svg").write_text(svg_txt.replace("</svg>", '<path id="edge-fake1" d="M 50 50 L 550 750" fill="none" stroke="#000"/></svg>'), encoding="utf-8")
    assert run_cli(AUDIT, ["--case-json", str(m2b / "case.json"), "--out-dir", str(out_2b), "--work-dir", str(bad_ws)]).returncode == 1
