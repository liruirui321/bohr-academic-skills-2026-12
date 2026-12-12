#!/usr/bin/env python3
"""Pytest suite for challenge-c6011c12 (G01): Harbor compliance, auto-discovery, 4 archetypes, edge cases, and 12 negative QA checks."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
INSPECT = SKILL_DIR / "scripts" / "inspect_series_case.py"
UNIFY = SKILL_DIR / "scripts" / "unify_svg_series.py"
AUDIT = SKILL_DIR / "scripts" / "audit_series_output.py"

STYLE_OBJ = {
    "palette": ["#0072B2", "#D55E00", "#009E73"],
    "font_family": "Arial, Helvetica, sans-serif",
    "stroke_color": "#1E293B",
    "text_color": "#1E293B",
    "background": "#FFFFFF",
    "stroke_width": 2,
}


def run_cli(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


def make_svg(title: str, nodes: list[tuple[str, str]], fill1: str, fill2: str, font: str, landscape: bool = True, bg_pct: bool = False) -> str:
    w, h = (720, 320) if landscape else (320, 720)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">']
    if bg_pct:
        parts.append('<rect id="canvas_bg" x="0" y="0" width="100%" height="100%" fill="#ffffff"/>')
    parts.append('<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="#222222"/></marker></defs>')
    parts.append(f'<text x="20" y="30" font-family="{font}" font-size="16" fill="#222222">{title}</text>')
    for i, (nid, label) in enumerate(nodes):
        x = 30 + i * 210
        color = fill1 if i % 2 == 0 else fill2
        parts.append(f'<rect id="{nid}" x="{x}" y="70" width="160" height="80" rx="6" fill="{color}" stroke="#333333" stroke-width="1.5"/>')
        parts.append(f'<text x="{x+14}" y="115" font-family="{font}" font-size="13" fill="#111111">{label}</text>')
        if i + 1 < len(nodes):
            parts.append(f'<line id="arrow_{i}" x1="{x+160}" y1="110" x2="{x+210}" y2="110" stroke="#333333" stroke-width="1.5" marker-end="url(#arrow)"/>')
    parts.append("</svg>")
    return "\n".join(parts)


def make_icon(label: str, vb: int = 512) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb} {vb}" width="{vb}" height="{vb}">'
        f'<rect x="64" y="64" width="{vb-128}" height="{vb-128}" rx="48" fill="#FF00AA" stroke="black" stroke-width="16"/>'
        f'<circle cx="{vb//2}" cy="{vb//2}" r="{vb//6}" fill="white" stroke="#000000" stroke-width="12"/>'
        f"<title>{label}</title></svg>"
    )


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
    assert (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").strip() == "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-c6011c12"
    for schema in ("config-schema.json", "output-schema.json"):
        json.loads((SKILL_DIR / "references" / schema).read_text(encoding="utf-8"))


def test_empty_input_ds_store_fallback_to_materials(tmp_path: Path) -> None:
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
    mat = tmp_path / "materials"
    (mat / "series").mkdir(parents=True)
    (mat / "series" / "style.json").write_text(json.dumps(STYLE_OBJ), encoding="utf-8")
    (mat / "series" / "series_a.svg").write_text(make_svg("Panel A", [("s1", "Collect"), ("s2", "Read")], "rgb(255,85,0)", "orange", "Times New Roman", bg_pct=True), encoding="utf-8")
    (mat / "series" / "series_b.svg").write_text(make_svg("Panel B", [("s3", "Filter"), ("s4", "Export")], "#9933cc", "#ccbb44", "Courier New"), encoding="utf-8")
    (mat / "case.json").write_text(json.dumps({"case_id": "SYN-FALLBACK-01", "output_contract": {"style_config": {"type": "path", "value": "unified_style_config.json"}}}), encoding="utf-8")

    out_dir = tmp_path / "output"
    work_dir = tmp_path / "work"
    assert run_cli(INSPECT, ["--out", str(work_dir / "inspection.json")], cwd=tmp_path).returncode == 0
    assert run_cli(UNIFY, ["--out-dir", str(out_dir), "--work-dir", str(work_dir)], cwd=tmp_path).returncode == 0
    r = run_cli(AUDIT, ["--out-dir", str(out_dir), "--out", str(work_dir / "audit.json")], cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    assert res["case_id"] == "SYN-FALLBACK-01"
    assert res["status"] == "success"
    assert set(res.keys()) == {"case_id", "status", "status_reason", "result", "evidence", "uncertainties"}
    assert res["uncertainties"] == []


def test_four_archetypes_raster_and_twelve_negatives(tmp_path: Path) -> None:
    # Archetype 1: 2 series + pct background
    c1 = tmp_path / "c1"
    (c1 / "inputs" / "series").mkdir(parents=True)
    (c1 / "inputs" / "series" / "style.json").write_text(json.dumps(STYLE_OBJ), encoding="utf-8")
    (c1 / "inputs" / "series" / "series_a.svg").write_text(make_svg("Panel A", [("stage-sample", "Sample Prep"), ("stage-assay", "Assay Read")], "#ff5500", "#44aa99", "Times New Roman", bg_pct=True), encoding="utf-8")
    (c1 / "inputs" / "series" / "series_b.svg").write_text(make_svg("Panel B", [("stage-qc", "QC Filter"), ("stage-norm", "Normalization")], "#9933cc", "#ccbb44", "Courier New"), encoding="utf-8")
    (c1 / "case.json").write_text(json.dumps({"case_id": "SYN-01-01", "output_contract": {"style_config": {"type": "path", "value": "unified_style_config.json"}}}), encoding="utf-8")
    o1 = tmp_path / "o1"
    assert run_cli(UNIFY, ["--input-dir", str(c1), "--out-dir", str(o1)]).returncode == 0
    assert run_cli(AUDIT, ["--input-dir", str(c1), "--out-dir", str(o1)]).returncode == 0

    # Archetype 2: 3 series with portrait panel
    c2 = tmp_path / "c2"
    (c2 / "inputs" / "series").mkdir(parents=True)
    (c2 / "inputs" / "series" / "style.json").write_text(json.dumps(STYLE_OBJ), encoding="utf-8")
    (c2 / "inputs" / "series" / "series_a.svg").write_text(make_svg("A", [("n1", "Input"), ("n2", "Split")], "#ff0000", "#00ff00", "Georgia"), encoding="utf-8")
    (c2 / "inputs" / "series" / "series_b.svg").write_text(make_svg("B", [("n3", "Align"), ("n4", "Score")], "#0000ff", "#ffaa00", "Verdana"), encoding="utf-8")
    (c2 / "inputs" / "series" / "series_c.svg").write_text(make_svg("C", [("n5", "Verify")], "#123456", "#654321", "Tahoma", landscape=False), encoding="utf-8")
    (c2 / "case.json").write_text(json.dumps({"case_id": "SYN-01-02", "output_contract": {"figure_c": {"type": "path", "value": "series_c.svg"}}}), encoding="utf-8")
    o2 = tmp_path / "o2"
    assert run_cli(UNIFY, ["--case-json", str(c2 / "case.json"), "--out-dir", str(o2)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c2 / "case.json"), "--out-dir", str(o2)]).returncode == 0

    # Archetype 3: 512x512 icon embedding + viewBox clamping
    c3 = tmp_path / "c3"
    (c3 / "inputs" / "series").mkdir(parents=True)
    (c3 / "inputs" / "series" / "style.json").write_text(json.dumps(STYLE_OBJ), encoding="utf-8")
    (c3 / "inputs" / "series" / "series_a.svg").write_text(make_svg("Flow A", [("stage-tube", "Collection"), ("stage-inc", "Incubation")], "#ff8800", "#336699", "Times"), encoding="utf-8")
    (c3 / "inputs" / "series" / "series_b.svg").write_text(make_svg("Flow B", [("stage-read", "Optical Read"), ("stage-out", "Export")], "#aa2244", "#22aa88", "Courier"), encoding="utf-8")
    for icon in ("sample_tube.svg", "incubator.svg", "plate_reader.svg"):
        (c3 / "inputs" / "series" / icon).write_text(make_icon(icon, vb=512), encoding="utf-8")
    (c3 / "inputs" / "series" / "assets_map.json").write_text(json.dumps({"mappings": [
        {"id": "sample_tube", "figure": "series_a.svg", "target": "stage-tube", "asset": "sample_tube.svg"},
        {"id": "incubator", "figure": "series_a.svg", "target": "stage-inc", "asset": "incubator.svg"},
        {"id": "plate_reader", "figure": "series_b.svg", "target": "stage-read", "asset": "plate_reader.svg"},
    ]}), encoding="utf-8")
    (c3 / "case.json").write_text(json.dumps({"case_id": "SYN-01-03", "output_contract": {"asset_mapping": {"type": "path", "value": "asset_mapping.json"}}}), encoding="utf-8")
    o3 = tmp_path / "o3"
    assert run_cli(UNIFY, ["--case-json", str(c3 / "case.json"), "--out-dir", str(o3)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c3 / "case.json"), "--out-dir", str(o3)]).returncode == 0
    assert "scale(0.0469)" in (o3 / "series_a.svg").read_text(encoding="utf-8")

    # Archetype 4: terms.csv longest-first
    c4 = tmp_path / "c4"
    (c4 / "inputs" / "series").mkdir(parents=True)
    (c4 / "inputs" / "series" / "style.json").write_text(json.dumps(STYLE_OBJ), encoding="utf-8")
    (c4 / "inputs" / "series" / "series_a.svg").write_text(make_svg("PA", [("s1", "Raw Read"), ("s2", "Old Metric Extended")], "#ee4422", "#66ccff", "Times"), encoding="utf-8")
    (c4 / "inputs" / "series" / "series_b.svg").write_text(make_svg("PB", [("s3", "Old Metric"), ("s4", "Final Call")], "#999900", "#008877", "Helvetica"), encoding="utf-8")
    (c4 / "inputs" / "series" / "terms.csv").write_text("source,target\nOld Metric,Normalized Index\nOld Metric Extended,Extended Index\nRaw Read,Validated Read\n", encoding="utf-8")
    (c4 / "case.json").write_text(json.dumps({"case_id": "SYN-01-04", "output_contract": {}}), encoding="utf-8")
    o4 = tmp_path / "o4"
    assert run_cli(UNIFY, ["--case-json", str(c4 / "case.json"), "--out-dir", str(o4)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c4 / "case.json"), "--out-dir", str(o4)]).returncode == 0
    assert "Extended Index" in (o4 / "series_a.svg").read_text(encoding="utf-8")

    # Raster-only partial honesty
    c5 = tmp_path / "c5"
    c5.mkdir()
    (c5 / "panel_a.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
    (c5 / "case.json").write_text(json.dumps({"case_id": "SYN-RASTER"}), encoding="utf-8")
    o5 = tmp_path / "o5"
    assert run_cli(UNIFY, ["--case-json", str(c5 / "case.json"), "--out-dir", str(o5)]).returncode == 0
    assert json.loads((o5 / "result.json").read_text())["status"] == "partial"
    assert run_cli(AUDIT, ["--case-json", str(c5 / "case.json"), "--out-dir", str(o5)]).returncode == 0

    # 12 Negative QA checks
    def check_neg(name: str, base_case: Path, base_out: Path, mutator) -> None:
        nd = tmp_path / f"neg_{name}"
        shutil.copytree(base_out, nd)
        mutator(nd)
        r = run_cli(AUDIT, ["--case-json", str(base_case), "--out-dir", str(nd)])
        assert r.returncode == 1, f"Expected failure on {name}, got pass: {r.stdout}"

    def mod_json(p: Path, fn) -> None:
        d = json.loads(p.read_text(encoding="utf-8"))
        fn(d)
        p.write_text(json.dumps(d, indent=2), encoding="utf-8")

    check_neg("01_copied_path_spec_key", c1 / "case.json", o1, lambda d: mod_json(d / "result.json", lambda x: x.__setitem__("style_config", "unified_style_config.json")))
    check_neg("02_asymmetric_extra_top_key", c1 / "case.json", o1, lambda d: mod_json(d / "result.json", lambda x: x.__setitem__("extra_junk", 1)))
    check_neg("03_unrequested_sidecar", c1 / "case.json", o1, lambda d: (d / "debug_sidecar.txt").write_text("junk", encoding="utf-8"))
    check_neg("04_missing_svg_file", c1 / "case.json", o1, lambda d: (d / "series_a.svg").unlink())
    check_neg("05_dropped_node", c1 / "case.json", o1, lambda d: (d / "series_a.svg").write_text((d / "series_a.svg").read_text().replace('<rect id="stage-assay"', '<g id="dropped"').replace('rx="8" fill="#d55e00" stroke="#1e293b" stroke-width="2" />', '><'), encoding="utf-8"))
    check_neg("06_flipped_orientation", c1 / "case.json", o1, lambda d: (d / "series_a.svg").write_text((d / "series_a.svg").read_text().replace('viewBox="0 0 720 320"', 'viewBox="0 0 320 720"').replace('width="720" height="320"', 'width="320" height="720"'), encoding="utf-8"))
    check_neg("07_inconsistent_font", c1 / "case.json", o1, lambda d: (d / "series_b.svg").write_text((d / "series_b.svg").read_text().replace("Arial, Helvetica, sans-serif", "Comic Sans MS"), encoding="utf-8"))
    check_neg("08_off_palette_color", c1 / "case.json", o1, lambda d: (d / "series_a.svg").write_text((d / "series_a.svg").read_text().replace("#0072b2", "#ff00ff"), encoding="utf-8"))
    check_neg("09_missing_asset_icon", c3 / "case.json", o3, lambda d: (d / "series_b.svg").write_text((d / "series_b.svg").read_text().replace("plate_reader.svg", "omitted_icon.svg"), encoding="utf-8"))
    check_neg("10_unapplied_terms_csv", c4 / "case.json", o4, lambda d: (d / "series_b.svg").write_text((d / "series_b.svg").read_text().replace("Normalized Index", "Old Metric"), encoding="utf-8"))
    check_neg("11_ungrounded_evidence", c1 / "case.json", o1, lambda d: mod_json(d / "result.json", lambda x: x["evidence"][0].__setitem__("verbatim_excerpt", "FABRICATED TEXT")))
    check_neg("12_placeholder_text", c1 / "case.json", o1, lambda d: mod_json(d / "result.json", lambda x: x.__setitem__("status_reason", "TODO finish later")))


def test_css3_colors_target_id_bg_skip_missing_asset_and_plain_contract(tmp_path: Path) -> None:
    # 1. CSS3 named colors (steelblue, coral in style="...", crimson in <style>), #bg skip, target_id, distinct palette icon colors, plain-string contract
    c = tmp_path / "css3_case"
    (c / "series").mkdir(parents=True)
    (c / "series" / "style.json").write_text(json.dumps(STYLE_OBJ), encoding="utf-8")
    svg_a = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 300" width="600" height="300">'
        '<style>.cls1 { fill: crimson; font-family: Georgia; }</style>'
        '<rect id="bg" x="0" y="0" width="600" height="300" fill="#ffffff"/>'
        '<rect id="stage-a" x="40" y="60" width="160" height="80" fill="steelblue" stroke="forestgreen" stroke-width="2"/>'
        '<rect id="stage-b" x="260" y="60" width="160" height="80" style="fill: coral; stroke: #222222; stroke-width: 1"/>'
        '<text x="55" y="105" class="cls1" font-family="Georgia">Alpha</text></svg>'
    )
    svg_b = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 300" width="600" height="300"><rect id="stage-c" x="40" y="60" width="160" height="80" fill="steelblue"/><text x="55" y="105" font-family="Times">Beta</text></svg>'
    (c / "series" / "series_a.svg").write_text(svg_a, encoding="utf-8")
    (c / "series" / "series_b.svg").write_text(svg_b, encoding="utf-8")
    icon_svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64"><rect x="4" y="4" width="24" height="24" fill="#0072b2"/><circle cx="44" cy="44" r="12" fill="#009e73"/></svg>'
    (c / "series" / "multi_icon.svg").write_text(icon_svg, encoding="utf-8")
    (c / "series" / "assets_map.json").write_text(json.dumps({"mappings": [{"id": "mi", "figure": "series_a.svg", "target_id": "stage-b", "asset": "multi_icon.svg"}]}), encoding="utf-8")
    (c / "case.json").write_text(json.dumps({"case_id": "SYN-CSS3", "output_contract": {"result_json": "result.json", "style_config": "unified_style_config.json"}}), encoding="utf-8")

    out = tmp_path / "out_css3"
    assert run_cli(UNIFY, ["--case-json", str(c / "case.json"), "--out-dir", str(out)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c / "case.json"), "--out-dir", str(out)]).returncode == 0
    out_txt = (out / "series_a.svg").read_text(encoding="utf-8")
    for named in ("steelblue", "coral", "crimson", "forestgreen"):
        assert named not in out_txt.lower(), f"Named color {named} remained unharmonized!"
    assert "#0072b2" in out_txt and "#009e73" in out_txt  # Distinct in-palette icon colors preserved
    assert "translate(390." in out_txt  # Anchored to stage-b (x=260, w=160 -> ~390), NOT #bg (x=0, w=600 -> 570)

    # 2. Missing assets_map.json file -> honest partial + uncertainties[] (and audit rejects forced success)
    cm = tmp_path / "missing_asset_case"
    (cm / "series").mkdir(parents=True)
    (cm / "series" / "style.json").write_text(json.dumps(STYLE_OBJ), encoding="utf-8")
    (cm / "series" / "series_a.svg").write_text(make_svg("A", [("s1", "Node 1")], "#ff5500", "#44aa99", "Times"), encoding="utf-8")
    (cm / "series" / "assets_map.json").write_text(json.dumps({"mappings": [{"id": "miss", "figure": "series_a.svg", "target_id": "s1", "asset": "missing_icon.svg"}]}), encoding="utf-8")
    (cm / "case.json").write_text(json.dumps({"case_id": "SYN-MISS-ASSET"}), encoding="utf-8")
    om = tmp_path / "out_miss"
    assert run_cli(UNIFY, ["--case-json", str(cm / "case.json"), "--out-dir", str(om)]).returncode == 0
    rm = json.loads((om / "result.json").read_text(encoding="utf-8"))
    assert rm["status"] == "partial" and any(u["issue_type"] == "missing_asset_file" for u in rm["uncertainties"])
    assert run_cli(AUDIT, ["--case-json", str(cm / "case.json"), "--out-dir", str(om)]).returncode == 0
    rm["status"] = "success"; rm["uncertainties"] = []
    (om / "result.json").write_text(json.dumps(rm), encoding="utf-8")
    assert run_cli(AUDIT, ["--case-json", str(cm / "case.json"), "--out-dir", str(om)]).returncode == 1


def test_mplstyle_fontsize_consistency_corrupt_guards_and_substring_terms(tmp_path: Path) -> None:
    # 1. mplstyle + role-based font-size drift + gridline + substring terms.csv
    c = tmp_path / "mpl_case"
    (c / "series").mkdir(parents=True)
    (c / "series" / "pub.mplstyle").write_text("font.family: Helvetica\nfont.size: 12\nlines.linewidth: 2\naxes.prop_cycle: cycler('color', ['0072B2', 'D55E00', '009E73'])\n", encoding="utf-8")
    (c / "series" / "series_a.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 300" width="600" height="300">'
        '<line id="grid_1" x1="20" y1="60" x2="580" y2="60" stroke="#999999" stroke-dasharray="5,5"/>'
        '<rect id="n1" x="40" y="70" width="160" height="80" fill="#ff00aa" stroke="#222222" stroke-width="1"/>'
        '<text id="panel_title" x="20" y="25" font-family="Times" font-size="22" fill="#111111">Panel A</text>'
        '<text id="axis_tick" x="40" y="260" font-family="Times" font-size="8" fill="#111111">Old Metric</text></svg>',
        encoding="utf-8",
    )
    (c / "series" / "series_b.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 300" width="600" height="300">'
        '<rect id="n2" x="40" y="70" width="160" height="80" fill="#33cc33" stroke="#222222" stroke-width="4"/>'
        '<text id="panel_title_b" x="20" y="25" font-family="Courier" font-size="16" fill="#111111">Panel B</text>'
        '<text id="axis_tick_b" x="40" y="260" font-family="Courier" font-size="14" fill="#111111">0.5</text></svg>',
        encoding="utf-8",
    )
    (c / "series" / "terms.csv").write_text("source,target\nOld Metric,Old Metric (Normalized)\n", encoding="utf-8")
    (c / "case.json").write_text(json.dumps({"case_id": "SYN-MPL-01"}), encoding="utf-8")

    out, work = tmp_path / "out_mpl", tmp_path / "work_mpl"
    assert run_cli(UNIFY, ["--case-json", str(c / "case.json"), "--out-dir", str(out), "--work-dir", str(work)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c / "case.json"), "--out-dir", str(out)]).returncode == 0
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert res["status"] == "success"
    cm = res["result"]["consistency_metrics"]
    assert cm["before"] < 100.0 and cm["after"] == 100.0 and cm["delta"] > 0
    assert (work / "style_sheet.json").is_file()
    assert "Old Metric (Normalized)" in (out / "series_a.svg").read_text(encoding="utf-8")

    # 2. Corrupt style.json + corrupt SVG -> honest partial (and audit rejects forced success)
    bad = tmp_path / "corrupt_case"
    (bad / "series").mkdir(parents=True)
    (bad / "series" / "style.json").write_text("{corrupt json", encoding="utf-8")
    (bad / "series" / "series_a.svg").write_text(make_svg("A", [("s1", "Valid")], "#ff5500", "#44aa99", "Times"), encoding="utf-8")
    (bad / "series" / "series_b.svg").write_text("<svg><broken", encoding="utf-8")
    (bad / "case.json").write_text(json.dumps({"case_id": "SYN-CORRUPT"}), encoding="utf-8")
    out_b = tmp_path / "out_bad"
    assert run_cli(UNIFY, ["--case-json", str(bad / "case.json"), "--out-dir", str(out_b)]).returncode == 0
    rb = json.loads((out_b / "result.json").read_text(encoding="utf-8"))
    assert rb["status"] == "partial" and len(rb["uncertainties"]) >= 2
    assert run_cli(AUDIT, ["--case-json", str(bad / "case.json"), "--out-dir", str(out_b)]).returncode == 0
    rb["status"] = "success"; rb["uncertainties"] = []
    (out_b / "result.json").write_text(json.dumps(rb), encoding="utf-8")
    assert run_cli(AUDIT, ["--case-json", str(bad / "case.json"), "--out-dir", str(out_b)]).returncode == 1

    # 3. Empty dir -> honest cannot_determine
    emp = tmp_path / "empty_case"; emp.mkdir()
    (emp / "case.json").write_text(json.dumps({"case_id": "SYN-EMPTY"}), encoding="utf-8")
    out_e = tmp_path / "out_empty"
    assert run_cli(UNIFY, ["--case-json", str(emp / "case.json"), "--out-dir", str(out_e)]).returncode == 0
    assert json.loads((out_e / "result.json").read_text(encoding="utf-8"))["status"] == "cannot_determine"
    assert run_cli(AUDIT, ["--case-json", str(emp / "case.json"), "--out-dir", str(out_e)]).returncode == 0


def test_sim_s9_g12_regressions_boundaries_quoted_css_and_nondict_json(tmp_path: Path) -> None:
    # 1. Identifier boundaries (Loss -> Objective_Loss must NOT corrupt Loss_Total) + quoted CSS font-family + CSS font-size/stroke-width
    c = tmp_path / "s9_g01"
    (c / "series").mkdir(parents=True)
    (c / "series" / "style.json").write_text(json.dumps(STYLE_OBJ), encoding="utf-8")
    (c / "series" / "series_a.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 300" width="600" height="300">'
        '<style>.t { font-family: "Times New Roman", serif; font-size: 19px; stroke-width: 5; fill: crimson; }</style>'
        '<rect id="s1" class="t" x="40" y="60" width="160" height="80"/>'
        '<text x="50" y="100" class="t">Loss</text>'
        '<text x="50" y="130" class="t">Loss_Total</text></svg>',
        encoding="utf-8",
    )
    (c / "series" / "terms.csv").write_text("source,target\nLoss,Objective_Loss\nLoss_Total,Aggregate_Loss_Total\n", encoding="utf-8")
    (c / "case.json").write_text(json.dumps({"case_id": "SYN-S9-G01"}), encoding="utf-8")
    out = tmp_path / "out_s9"
    assert run_cli(UNIFY, ["--case-json", str(c / "case.json"), "--out-dir", str(out)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c / "case.json"), "--out-dir", str(out)]).returncode == 0
    out_svg = (out / "series_a.svg").read_text(encoding="utf-8")
    assert "Times New Roman" not in out_svg and "19px" not in out_svg and "stroke-width: 2" in out_svg
    assert "Objective_Loss" in out_svg and "Aggregate_Loss_Total" in out_svg

    # 2. Non-dict JSON roots (style.json = [1,2,3], assets_map.json = [1,2,3]) -> honest partial + rejects forced success
    nd = tmp_path / "nondict_g01"; (nd / "series").mkdir(parents=True)
    (nd / "series" / "style.json").write_text("[1, 2, 3]", encoding="utf-8")
    (nd / "series" / "assets_map.json").write_text("[1, 2, 3]", encoding="utf-8")
    (nd / "series" / "series_a.svg").write_text(make_svg("A", [("s1", "Node")], "#ff5500", "#44aa99", "Times"), encoding="utf-8")
    (nd / "case.json").write_text(json.dumps({"case_id": "SYN-NONDICT-G01"}), encoding="utf-8")
    out_nd = tmp_path / "out_nd"
    assert run_cli(UNIFY, ["--case-json", str(nd / "case.json"), "--out-dir", str(out_nd)]).returncode == 0
    rnd = json.loads((out_nd / "result.json").read_text(encoding="utf-8"))
    assert rnd["status"] == "partial" and any(u.get("issue") == "not_json_object" for u in rnd["uncertainties"])
    assert run_cli(AUDIT, ["--case-json", str(nd / "case.json"), "--out-dir", str(out_nd)]).returncode == 0
    rnd["status"] = "success"; rnd["uncertainties"] = []
    (out_nd / "result.json").write_text(json.dumps(rnd), encoding="utf-8")
    assert run_cli(AUDIT, ["--case-json", str(nd / "case.json"), "--out-dir", str(out_nd)]).returncode == 1
