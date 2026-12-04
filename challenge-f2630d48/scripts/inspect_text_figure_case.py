#!/usr/bin/env python3
"""
Inspect a G04 scientific figure text-correction & bilingual typography case
(case.json, original.png / SVG, font_rules.json, terms.json, capability_scope.json, task.md).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]


def load_json_if(path: Path | None) -> Any:
    if not path or not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def find_case_assets(case_root: Path) -> dict[str, Any]:
    all_files = sorted(p for p in case_root.rglob("*") if p.is_file())
    by_name = {p.name.lower(): p for p in all_files}

    png = by_name.get("original.png") or next((p for p in all_files if p.suffix.lower() in (".png", ".jpg", ".jpeg") and "output" not in str(p)), None)
    svg = by_name.get("original.svg") or next((p for p in all_files if p.suffix.lower() == ".svg"), None)
    font_rules = by_name.get("font_rules.json")
    terms_json = by_name.get("terms.json")
    cap_scope = by_name.get("capability_scope.json")
    task_md = by_name.get("task.md")

    return {
        "png": png,
        "svg": svg,
        "font_rules": font_rules,
        "terms_json": terms_json,
        "capability_scope": cap_scope,
        "task_md": task_md,
    }


def inspect_png(png_path: Path | None) -> dict[str, Any] | None:
    if not png_path or not png_path.is_file():
        return None
    try:
        from PIL import Image  # type: ignore
        with Image.open(png_path) as im:
            w, h = im.size
            return {
                "file": png_path.name,
                "width": w,
                "height": h,
                "mode": im.mode,
                "orientation": "portrait" if h > w else "landscape",
            }
    except Exception:
        return {"file": png_path.name, "width": None, "height": None, "orientation": "unknown"}


def inspect_svg_texts(svg_path: Path | None) -> list[dict[str, str]]:
    if not svg_path or not svg_path.is_file():
        return []
    root = ET.fromstring(svg_path.read_text(encoding="utf-8", errors="replace"))
    out: list[dict[str, str]] = []
    for idx, el in enumerate(root.iter()):
        tag = el.tag.split("}", 1)[-1].lower()
        if tag == "text":
            full = "".join(el.itertext()).strip()
            if full:
                out.append({"id": el.attrib.get("id") or f"T{idx+1}", "text": full})
    return out


def detect_language_policy(task_text: str, terms_data: Any) -> str:
    low = task_text.lower()
    if any(k in low for k in ("双语", "bilingual", "中英对照")):
        return "bilingual"
    if any(k in low for k in ("转中文", "转为中文", "全部翻译为中文", "全中文", "translate to chinese")):
        return "zh"
    if (
        any(k in low for k in ("保持英文", "keep english", "english only", "英文图稿"))
        or re.search(r"(?:保持|保留|维持).{0,6}英文|英文.{0,6}(?:保持|保留|原样|不变)", low)
        or (not terms_data and re.search(r"[A-Za-z0-9_]+\s*[→\->]+\s*[A-Za-z0-9_]+", task_text))
    ):
        return "en"
    if terms_data:
        return "zh"
    return "preserve_original"


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect G04 figure text-correction case.")
    parser.add_argument("--case-json", required=True, type=Path, help="Path to case.json.")
    parser.add_argument("--out", type=Path, help="Optional output JSON path.")
    args = parser.parse_args()

    case_path = args.case_json.resolve()
    case_root = case_path.parent
    case_meta = json.loads(case_path.read_text(encoding="utf-8"))
    assets = find_case_assets(case_root)

    task_txt = assets["task_md"].read_text(encoding="utf-8", errors="replace") if assets["task_md"] else ""
    font_rules = load_json_if(assets["font_rules"]) or {}
    terms_data = load_json_if(assets["terms_json"])
    cap_scope = load_json_if(assets["capability_scope"]) or {}
    png_info = inspect_png(assets["png"])
    svg_texts = inspect_svg_texts(assets["svg"])

    available_fonts = [p for p in FONT_CANDIDATES if Path(p).is_file()]
    report = {
        "case_id": case_meta.get("case_id") or case_root.name,
        "title": case_meta.get("title") or "",
        "input_mode": "raster_png" if png_info else ("svg" if svg_texts else "unknown"),
        "language_policy": detect_language_policy(task_txt, terms_data),
        "output_contract": case_meta.get("output_contract") or {},
        "png_info": png_info,
        "svg_text_count": len(svg_texts),
        "svg_texts": svg_texts,
        "font_rules": font_rules,
        "terms_present": terms_data is not None,
        "terms_preview": terms_data if isinstance(terms_data, (dict, list)) else None,
        "capability_scope": cap_scope,
        "available_fonts": available_fonts,
        "rsvg_convert_available": shutil.which("rsvg-convert") is not None,
    }

    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(encoded + "\n", encoding="utf-8")
    else:
        print(encoded)
    return 0


if __name__ == "__main__":
    sys.exit(main())
