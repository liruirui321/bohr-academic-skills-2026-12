#!/usr/bin/env python3
"""
Inspect a G04 scientific figure text-correction & bilingual typography case.
Auto-discovers inputs across [explicit, case_json.parent, /input, /app/input,
./input, ./materials, .], skipping empty or hidden-only directories.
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

CJK_FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansSC-Regular.otf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
]
LATIN_FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
]
FONT_CANDIDATES = CJK_FONT_CANDIDATES + [p for p in LATIN_FONT_CANDIDATES if p not in CJK_FONT_CANDIDATES]
IGNORED_DIRS = {"__pycache__", ".pytest_cache", ".git", "output", "work"}


def _has_visible_files(d: Path) -> bool:
    try:
        return d.is_dir() and any(not p.name.startswith(".") for p in d.iterdir())
    except OSError:
        return False


def discover_input_dir(explicit: Path | str | None = None, case_json: Path | str | None = None) -> Path:
    """Resolve input dir across [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .], skipping empty/hidden-only dirs."""
    if explicit is not None and str(explicit).strip() and Path(explicit).is_dir():
        return Path(explicit).resolve()
    if case_json is not None and str(case_json).strip():
        cp = Path(case_json)
        if cp.exists() and cp.parent.is_dir():
            return cp.parent.resolve()
    for cand in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")):
        if _has_visible_files(cand):
            return cand.resolve()
    return Path(".").resolve()


def discover_case_json(explicit: Path | str | None = None, input_dir: Path | str | None = None) -> Path | None:
    """Locate case.json or input.json across standard Harbor locations."""
    if explicit is not None and str(explicit).strip() and Path(explicit).is_file():
        return Path(explicit).resolve()
    cands = [Path(input_dir)] if (input_dir is not None and str(input_dir).strip() and _has_visible_files(Path(input_dir))) else []
    cands.extend(d for d in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")) if _has_visible_files(d))
    for d in cands:
        for name in ("case.json", "input.json"):
            if (p := d / name).is_file():
                return p.resolve()
    return None


def load_json_if(path: Path | None) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig")) if path and path.is_file() else None


def load_case_meta(case_json_path: Path | None, case_root: Path) -> dict[str, Any]:
    if isinstance(data := load_json_if(case_json_path), dict):
        return data
    return {
        "case_id": case_root.name,
        "output_contract": {
            "figure": {"type": "path", "required": True, "value": "figure.png"},
            "labels_check": {"type": "path", "required": True, "value": "labels_check.json"},
        },
    }


def find_case_assets(case_root: Path) -> dict[str, Any]:
    all_files = sorted(
        p for p in case_root.rglob("*")
        if p.is_file() and not p.name.startswith(".") and not (set(p.relative_to(case_root).parts) & IGNORED_DIRS)
    )
    by_name = {p.name.lower(): p for p in all_files}
    png = by_name.get("original.png") or next((p for p in all_files if p.suffix.lower() in (".png", ".jpg", ".jpeg")), None)
    svg = by_name.get("original.svg") or next((p for p in all_files if p.suffix.lower() == ".svg"), None)
    return {
        "png": png, "svg": svg, "font_rules": by_name.get("font_rules.json"),
        "terms_json": by_name.get("terms.json"), "capability_scope": by_name.get("capability_scope.json"),
        "task_md": by_name.get("task.md"),
    }


def inspect_png(png_path: Path | None) -> dict[str, Any] | None:
    if not png_path or not png_path.is_file():
        return None
    try:
        from PIL import Image  # type: ignore
        with Image.open(png_path) as im:
            w, h = im.size
            return {"file": png_path.name, "width": w, "height": h, "mode": im.mode, "orientation": "portrait" if h > w else "landscape"}
    except Exception:
        return {"file": png_path.name, "width": None, "height": None, "orientation": "unknown"}


def inspect_svg_texts(svg_path: Path | None) -> list[dict[str, str]]:
    if not svg_path or not svg_path.is_file():
        return []
    root = ET.fromstring(svg_path.read_text(encoding="utf-8", errors="replace"))
    out: list[dict[str, str]] = []
    for idx, el in enumerate(root.iter()):
        if el.tag.split("}", 1)[-1].lower() == "text" and (full := "".join(el.itertext()).strip()):
            out.append({"id": el.attrib.get("id") or f"T{idx+1}", "text": full})
    return out


def detect_language_policy(
    task_text: str, terms_data: Any, case_meta: dict[str, Any] | None = None, font_rules: dict[str, Any] | None = None,
) -> str:
    for obj in (case_meta or {}, font_rules or {}):
        explicit = str(obj.get("language_policy") or obj.get("target_language") or "").strip().lower()
        if explicit in ("zh", "en", "bilingual"):
            return explicit

    low = task_text.lower()
    en_lock = bool(
        not re.search(r"(?:不要|切勿|无需|禁止|请勿|避免)[^，。,;\n]{0,6}(?:保持|保留|维持)[^，。,;\n]{0,8}英文", low)
        and (
            any(k in low for k in (
                "保持英文", "保留英文", "维持英文", "英文图稿", "全图英文",
                "keep english", "keep original english", "preserve english", "english only",
            ))
            or re.search(r"(?:保持|保留|维持)[^，。,;\n]{0,12}(?:原图)?英文(?:不变|原样)?|英文(?:图稿|版本|标签|语言)?(?:保持|保留|维持)(?:原样|不变)", low)
        )
    )
    if en_lock:
        return "en"

    if any(k in low for k in ("双语", "中英双语", "中英对照", "bilingual")) and not re.search(r"(?:不要|无需|切勿|请勿|避免|非)[^，。,;\n]{0,6}(?:输出|使用)?(?:中英)?双语", low):
        return "bilingual"

    if re.search(r"(?:请勿|不要|切勿|勿|禁止|避免|无需)[^，。,;\n]{0,8}(?:输出|转为|改为|翻译为|生成)?[ ]*中文", low):
        return "en"

    cleaned_low = re.sub(r"(?:请勿|不要|切勿|勿|禁止|避免|无需)[^，。,;\n]{0,10}中文(?:版本|图题)?", " ", low)
    zh_explicit = bool(
        re.search(
            r"(?:转|改|译|翻译)(?:为|成)?中文|(?:输出|制作|生成|换成)中文(?:版本|图题)?|全中文|中文图题|translate to chinese|chinese only",
            cleaned_low,
        )
    )
    if zh_explicit:
        return "zh"
    if not terms_data and re.search(r"[A-Za-z0-9_]+\s*[→\->]+\s*[A-Za-z0-9_]+", task_text):
        return "en"
    if terms_data:
        return "zh"
    return "preserve_original"


def inspect_case(case_json_path: Path | None = None, input_dir: Path | None = None) -> dict[str, Any]:
    resolved_case = discover_case_json(case_json_path, input_dir)
    case_root = resolved_case.parent if resolved_case else discover_input_dir(input_dir, case_json_path)
    case_meta = load_case_meta(resolved_case, case_root)
    assets = find_case_assets(case_root)
    task_txt = assets["task_md"].read_text(encoding="utf-8", errors="replace") if assets["task_md"] else ""
    font_rules = load_json_if(assets["font_rules"]) or {}
    terms_data = load_json_if(assets["terms_json"])
    cap_scope = load_json_if(assets["capability_scope"]) or {}
    png_info = inspect_png(assets["png"])
    svg_texts = inspect_svg_texts(assets["svg"])
    lang_policy = detect_language_policy(task_txt, terms_data, case_meta, font_rules)

    return {
        "case_id": case_meta.get("case_id") or case_root.name,
        "title": case_meta.get("title") or "",
        "input_dir": str(case_root),
        "case_json": str(resolved_case) if resolved_case else None,
        "input_mode": "raster_png" if png_info else ("svg" if svg_texts else "unknown"),
        "language_policy": lang_policy,
        "output_contract": case_meta.get("output_contract") or {},
        "png_info": png_info,
        "svg_text_count": len(svg_texts),
        "svg_texts": svg_texts,
        "font_rules": font_rules,
        "terms_present": terms_data is not None,
        "terms_preview": terms_data if isinstance(terms_data, (dict, list)) else None,
        "capability_scope": cap_scope,
        "available_fonts": [p for p in FONT_CANDIDATES if Path(p).is_file()],
        "rsvg_convert_available": shutil.which("rsvg-convert") is not None,
        "draft_plan": {"case_id": case_meta.get("case_id") or case_root.name, "language_policy": lang_policy, "patches": []},
        "task_excerpt": task_txt[:800],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect G04 figure text-correction case.")
    parser.add_argument("--case-json", type=Path, help="Optional path to case.json (auto-discovered if omitted).")
    parser.add_argument("--input-dir", type=Path, help="Optional input directory override.")
    parser.add_argument("--out", type=Path, help="Optional output JSON path.")
    parser.add_argument("--write-plan", type=Path, help="Optional draft edit_plan.json path.")
    args = parser.parse_args()

    report = inspect_case(args.case_json, args.input_dir)
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(encoded + "\n", encoding="utf-8")
    if args.write_plan:
        args.write_plan.parent.mkdir(parents=True, exist_ok=True)
        args.write_plan.write_text(json.dumps(report["draft_plan"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(encoded)
    return 0


if __name__ == "__main__":
    sys.exit(main())
