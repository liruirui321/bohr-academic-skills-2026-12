#!/usr/bin/env python3
"""Pytest suite for challenge-f2630d48 (G04): Harbor compliance, hidden-dir fallback, language locks, bilingual/symbol reflow, and negative QA."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from PIL import Image, ImageDraw  # type: ignore

SKILL_DIR = Path(__file__).resolve().parent.parent
INSPECT = SKILL_DIR / "scripts" / "inspect_text_figure_case.py"
APPLY = SKILL_DIR / "scripts" / "apply_text_and_bilingual_layout.py"
AUDIT = SKILL_DIR / "scripts" / "audit_text_figure_output.py"

CONTRACT = {
    "figure": {"type": "path", "required": True, "value": "figure.png"},
    "labels_check": {"type": "path", "required": True, "value": "labels_check.json"},
}


def run_cli(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


def make_panel_png(path: Path, boxes: list[tuple[list[int], str]], w: int = 860, h: int = 440) -> None:
    im = Image.new("RGB", (w, h), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    for bbox, txt in boxes:
        x1, y1, x2, y2 = bbox
        draw.rectangle([x1, y1, x2, y2], fill=(242, 247, 252), outline=(30, 41, 59), width=2)
        draw.text((x1 + 12, y1 + 14), txt, fill=(20, 24, 31))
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
    for s in ("config-schema.json", "output-schema.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-f2630d48"]
    py_lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in (SKILL_DIR / "scripts").glob("*.py"))
    assert py_lines <= 880, f"scripts/*.py total lines={py_lines} > 880"


def test_hidden_only_input_fallback_and_en_lock(tmp_path: Path) -> None:
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
    mat = tmp_path / "materials"
    mat.mkdir()
    make_panel_png(mat / "original.png", [([50, 70, 320, 150], "MAPs activation"), ([420, 70, 760, 150], "Collagen cleavage")])
    (mat / "font_rules.json").write_text(json.dumps({"padding_px": 4, "min_font_size": 11}), encoding="utf-8")
    (mat / "task.md").write_text("请将 MAPs 修正为 MMPs，全图英文语言与右侧图形保持不变，不要转为中文。", encoding="utf-8")
    (mat / "case.json").write_text(json.dumps({"case_id": "SYN-G04-ENLOCK", "output_contract": CONTRACT}), encoding="utf-8")

    work, out = tmp_path / "work", tmp_path / "output"
    insp_p, plan_p = work / "inspection.json", work / "edit_plan.json"
    assert run_cli(INSPECT, ["--out", str(insp_p), "--write-plan", str(plan_p)], cwd=tmp_path).returncode == 0
    insp = json.loads(insp_p.read_text(encoding="utf-8"))
    assert insp["language_policy"] == "en"

    plan = json.loads(plan_p.read_text(encoding="utf-8"))
    plan["patches"] = [{"id": "P1", "action": "replace", "original_text": "MAPs", "target_text": "MMPs activation", "bbox": [54, 74, 316, 146]}]
    plan_p.write_text(json.dumps(plan, indent=2), encoding="utf-8")

    assert run_cli(APPLY, ["--plan-json", str(plan_p), "--out-dir", str(out)], cwd=tmp_path).returncode == 0
    assert run_cli(AUDIT, ["--plan-json", str(plan_p), "--out-dir", str(out)], cwd=tmp_path).returncode == 0
    assert sorted(p.name for p in out.iterdir() if p.is_file()) == ["figure.png", "labels_check.json", "result.json"]
    assert Image.open(mat / "original.png").crop((420, 70, 760, 150)).tobytes() == Image.open(out / "figure.png").crop((420, 70, 760, 150)).tobytes()


def test_zh_bilingual_wrapping_atomic_units_and_negative_qa(tmp_path: Path) -> None:
    # 1. Bilingual case with terms.json
    c_bi = tmp_path / "c_bi"
    c_bi.mkdir()
    make_panel_png(c_bi / "original.png", [([40, 60, 360, 160], "Batch Normalization"), ([420, 60, 760, 160], "Residual Block")])
    (c_bi / "font_rules.json").write_text(json.dumps({"padding_px": 4, "min_font_size": 10}), encoding="utf-8")
    (c_bi / "terms.json").write_text(json.dumps({"terms": [{"en": "Batch Normalization", "zh": "批归一化"}, {"en": "Residual Block", "zh": "残差模块"}]}, ensure_ascii=False), encoding="utf-8")
    (c_bi / "task.md").write_text("请按 terms.json 输出中英双语对照标签。", encoding="utf-8")
    (c_bi / "case.json").write_text(json.dumps({"case_id": "SYN-G04-BI", "output_contract": CONTRACT}), encoding="utf-8")
    plan_bi = c_bi / "plan_bi.json"
    plan_bi.write_text(json.dumps({
        "language_policy": "bilingual",
        "patches": [
            {"id": "B1", "action": "translate", "original_text": "Batch Normalization", "target_text": "Batch Normalization\n批归一化", "bbox": [44, 64, 356, 156]},
            {"id": "B2", "action": "translate", "original_text": "Residual Block", "target_text": "Residual Block\n残差模块", "bbox": [424, 64, 756, 156]},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    out_bi = tmp_path / "out_bi"
    assert run_cli(APPLY, ["--case-json", str(c_bi / "case.json"), "--plan-json", str(plan_bi), "--out-dir", str(out_bi)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c_bi / "case.json"), "--plan-json", str(plan_bi), "--out-dir", str(out_bi)]).returncode == 0

    # 2. Long ZH title with atomic scientific units (37°C ± 0.5°C, 100 μm) + delete threshold
    c_zh = tmp_path / "c_zh"
    c_zh.mkdir()
    make_panel_png(c_zh / "original.png", [([30, 20, 420, 105], "Old Title"), ([480, 150, 720, 220], "Cutoff > 0.5")])
    (c_zh / "font_rules.json").write_text(json.dumps({"padding_px": 4, "min_font_size": 10, "max_font_size": 18}), encoding="utf-8")
    (c_zh / "task.md").write_text("转为中文图题并保留限定语（仅适用于退火后样品，37°C ± 0.5°C，100 μm），删除右下角旧阈值。", encoding="utf-8")
    (c_zh / "case.json").write_text(json.dumps({"case_id": "SYN-G04-ZH", "output_contract": CONTRACT}), encoding="utf-8")
    plan_zh = c_zh / "plan_zh.json"
    plan_zh.write_text(json.dumps({
        "language_policy": "zh",
        "patches": [
            {
                "id": "TITLE", "action": "replace", "original_text": "Old Title",
                "target_text": "跨尺度多孔薄膜筛选路线（仅适用于退火后样品，37°C ± 0.5°C，100 μm）",
                "bbox": [34, 24, 416, 101], "required_symbols": ["°C", "±", "μm"], "required_qualifiers": ["仅适用于退火后样品"],
            },
            {"id": "DEL1", "action": "delete", "original_text": "Cutoff > 0.5", "target_text": "", "bbox": [484, 154, 716, 216]},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    out_zh = tmp_path / "out_zh"
    assert run_cli(APPLY, ["--case-json", str(c_zh / "case.json"), "--plan-json", str(plan_zh), "--out-dir", str(out_zh)]).returncode == 0
    assert run_cli(AUDIT, ["--case-json", str(c_zh / "case.json"), "--plan-json", str(plan_zh), "--out-dir", str(out_zh)]).returncode == 0
    wrapped = json.loads((out_zh / "labels_check.json").read_text(encoding="utf-8"))["labels"][0]["wrapped_lines"]
    assert len(wrapped) >= 2
    # Atomic unit integrity: 37°C, 0.5°C, and 100 must never be broken mid-token across lines
    joined_no_space = "\n".join(wrapped)
    assert "37°C" in joined_no_space and "0.5°C" in joined_no_space and "μm" in joined_no_space

    # 3. 12 Negative QA checks
    def expect_fail(name: str, case_j: Path, base_out: Path, plan_j: Path, mutator) -> None:
        nd = tmp_path / f"neg_{name}"
        shutil.copytree(base_out, nd)
        mutator(nd)
        r = run_cli(AUDIT, ["--case-json", str(case_j), "--plan-json", str(plan_j), "--out-dir", str(nd)])
        assert r.returncode == 1, f"{name} passed unexpectedly: {r.stdout}"

    def mut_json(p: Path, fn) -> None:
        obj = json.loads(p.read_text(encoding="utf-8"))
        fn(obj)
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")

    expect_fail("1_wrong_case_id", c_zh / "case.json", out_zh, plan_zh, lambda d: mut_json(d / "result.json", lambda o: o.__setitem__("case_id", "BAD")))
    expect_fail("2_todo_placeholder", c_zh / "case.json", out_zh, plan_zh, lambda d: mut_json(d / "result.json", lambda o: o.__setitem__("status_reason", "TODO")))
    expect_fail("3_unrequested_sidecar", c_zh / "case.json", out_zh, plan_zh, lambda d: (d / "figure.svg").write_text("<svg/>", encoding="utf-8"))
    expect_fail("4_copied_path_spec", c_zh / "case.json", out_zh, plan_zh, lambda d: mut_json(d / "result.json", lambda o: o.__setitem__("result_json", "result.json")))
    expect_fail("5_corrupt_png", c_zh / "case.json", out_zh, plan_zh, lambda d: (d / "figure.png").write_bytes(b"BAD"))
    expect_fail("6_flipped_orientation", c_zh / "case.json", out_zh, plan_zh, lambda d: Image.new("RGB", (440, 860)).save(d / "figure.png"))
    expect_fail("7_outside_pixel_drift", c_zh / "case.json", out_zh, plan_zh, lambda d: _flip_pixel(d / "figure.png", 5, 5))
    expect_fail("8_missing_symbol", c_zh / "case.json", out_zh, plan_zh, lambda d: mut_json(d / "labels_check.json", lambda o: o["labels"][0].__setitem__("target_text", "仅适用于退火后样品 37C 100 um")))
    expect_fail("9_dropped_qualifier", c_zh / "case.json", out_zh, plan_zh, lambda d: mut_json(d / "labels_check.json", lambda o: o["labels"][0].__setitem__("target_text", "简化标题 37°C ± 0.5°C，100 μm")))
    expect_fail("10_bilingual_missing_en", c_bi / "case.json", out_bi, plan_bi, lambda d: mut_json(d / "labels_check.json", lambda o: o["labels"][0].__setitem__("target_text", "批归一化")))
    expect_fail("11_overlapping_bboxes", c_bi / "case.json", out_bi, plan_bi, lambda d: mut_json(d / "labels_check.json", lambda o: o["labels"][1].__setitem__("bbox", [50, 64, 360, 156])))
    expect_fail("12_bbox_overflow", c_zh / "case.json", out_zh, plan_zh, lambda d: mut_json(d / "labels_check.json", lambda o: o["labels"][0].__setitem__("fits_bbox", False)))


def test_atomic_units_and_prompt_hijack_regressions(tmp_path: Path) -> None:
    # 1. Atomic unit wrapping across whitespace in narrow CJK + pure-English boxes
    c_u = tmp_path / "c_units"
    c_u.mkdir()
    make_panel_png(c_u / "original.png", [([20, 20, 210, 170], "Box A"), ([240, 20, 430, 170], "Box B")])
    (c_u / "font_rules.json").write_text(json.dumps({"padding_px": 4, "min_font_size": 10, "max_font_size": 13}), encoding="utf-8")
    (c_u / "task.md").write_text("测试科学单位在换行时不拆断，输出中英双语标签。", encoding="utf-8")
    (c_u / "case.json").write_text(json.dumps({"case_id": "SYN-G04-UNITS", "output_contract": CONTRACT}), encoding="utf-8")
    plan_u = c_u / "plan_u.json"
    plan_u.write_text(json.dumps({
        "language_policy": "bilingual",
        "patches": [
            {"id": "U1", "action": "translate", "original_text": "Box A", "target_text": "退火多孔薄膜厚度 100 μm 孔径 50 nm 温控 37 °C ± 0.5°C 浓度 5 %", "bbox": [24, 24, 206, 166]},
            {"id": "U2", "action": "translate", "original_text": "Box B", "target_text": "Porous membrane 100 μm pore 50 nm at 37 °C ± 0.5°C and 5 %", "bbox": [244, 24, 426, 166]},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    out_u = tmp_path / "out_u"
    assert run_cli(APPLY, ["--case-json", str(c_u / "case.json"), "--plan-json", str(plan_u), "--out-dir", str(out_u)]).returncode == 0
    lbls = json.loads((out_u / "labels_check.json").read_text(encoding="utf-8"))["labels"]
    for lbl in lbls:
        lines_txt = "\n".join(lbl["wrapped_lines"])
        assert len(lbl["wrapped_lines"]) >= 2
        for atomic in ("100 μm", "50 nm", "37 °C", "± 0.5°C", "5 %"):
            assert atomic in lines_txt, f"Atomic unit {atomic!r} split across lines in {lbl['wrapped_lines']}"

    # 2. Chinese prompt-hijack precedence regression checks
    sys.path.insert(0, str(SKILL_DIR / "scripts"))
    import inspect_text_figure_case as itfc  # noqa: E402

    assert itfc.detect_language_policy("请检查中文版本或英文版本，但保持原图英文不变", None) == "en"
    assert itfc.detect_language_policy("请勿输出中文版本，保持原图英文不变", None) == "en"
    assert itfc.detect_language_policy("请勿输出中文版本，保持原图内容不变", None) == "en"
    assert itfc.detect_language_policy("不要输出中文，请输出中英双语对照", None) == "bilingual"
    assert itfc.detect_language_policy("请输出中文版本，不要保留英文", None) == "zh"


def _flip_pixel(p: Path, x: int, y: int) -> None:
    im = Image.open(p).convert("RGB")
    r, g, b = im.getpixel((x, y))
    im.putpixel((x, y), ((r + 50) % 255, g, b))
    im.save(p, format="PNG")
