#!/usr/bin/env python3
"""Inspect G04 scientific figure text-correction & bilingual typography cases."""
from __future__ import annotations

import argparse, json, re, shutil, sys, xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

CJK_FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansSC-Regular.otf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc",
]
LATIN_FONT_CANDIDATES = ["/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/System/Library/Fonts/Helvetica.ttc"]
FONT_CANDIDATES = CJK_FONT_CANDIDATES + [p for p in LATIN_FONT_CANDIDATES if p not in CJK_FONT_CANDIDATES]
CJK_FALLBACK_STACK = ["Noto Sans CJK SC", "SimSun", "Arial Unicode MS", "Arial", "sans-serif"]
CJK_STACK_KEYS = ("noto sans cjk", "source han", "simsun", "simhei", "pingfang", "hiragino", "wqy", "wenquanyi", "arial unicode", "microsoft yahei")
IGNORED_DIRS = {"__pycache__", ".pytest_cache", ".git", "output", "work"}

CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
UNIT_NOSPACE_RE = re.compile(r"(?<![A-Za-z0-9_.])\d+(?:\.\d+)?(?:mg/mL|mg/L|ug/mL|μg/mL|mM|μM|nM|nm|μm|mm|cm|mL|uL|μL|kg|g/L|kDa|kHz|MHz|Hz|min|ms|mol/L)\b")
MIXED_SPACE_RE = re.compile(r"[\u4e00-\u9fff][A-Za-z0-9]{2,}|[A-Za-z0-9]{2,}[\u4e00-\u9fff]")
RANGE_HYPHEN_RE = re.compile(r"\b\d+(?:\.\d+)?-\d+(?:\.\d+)?\b")
HALF_PUNCT_IN_CJK_RE = re.compile(r"[\u4e00-\u9fff][,;:\(\)][\u4e00-\u9fff\u0020-\u007e]?|[\u4e00-\u9fff\u0020-\u007e]?[,;:\(\)][\u4e00-\u9fff]")
FULL_PUNCT_IN_ASCII_RE = re.compile(r"[A-Za-z0-9][，；：（）][A-Za-z0-9]")


def _is_clean_rel(rel: Path) -> bool:
    return not any(part.startswith(".") or part in IGNORED_DIRS for part in rel.parts)

def _has_visible_files(d: Path) -> bool:
    try:
        return d.is_dir() and any(not p.name.startswith(".") and p.name not in IGNORED_DIRS for p in d.iterdir())
    except OSError:
        return False

def discover_input_dir(explicit: Path | str | None = None, case_json: Path | str | None = None) -> Path:
    if explicit is not None and str(explicit).strip() and Path(explicit).is_dir():
        return Path(explicit).resolve()
    if case_json is not None and str(case_json).strip() and (cp := Path(case_json)).exists() and cp.parent.is_dir():
        return cp.parent.resolve()
    return next((c.resolve() for c in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")) if _has_visible_files(c)), Path(".").resolve())

def discover_case_json(explicit: Path | str | None = None, input_dir: Path | str | None = None) -> Path | None:
    if explicit is not None and str(explicit).strip() and Path(explicit).is_file():
        return Path(explicit).resolve()
    cands = [Path(input_dir)] if (input_dir is not None and str(input_dir).strip() and _has_visible_files(Path(input_dir))) else []
    cands.extend(d for d in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")) if _has_visible_files(d))
    return next(((d / n).resolve() for d in cands for n in ("case.json", "input.json") if (d / n).is_file()), None)

def load_json_if(path: Path | None) -> Any:
    if not path or not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"__corrupt_json__": str(exc)}

def load_case_meta(case_json_path: Path | None, case_root: Path) -> dict[str, Any]:
    data = load_json_if(case_json_path)
    if isinstance(data, dict) and "__corrupt_json__" not in data:
        return data
    meta: dict[str, Any] = {"case_id": case_root.name, "output_contract": {"figure": {"type": "path", "required": True, "value": "figure.png"}, "labels_check": {"type": "path", "required": True, "value": "labels_check.json"}}}
    if isinstance(data, dict) and "__corrupt_json__" in data:
        meta["__corrupt_case_json__"] = data["__corrupt_json__"]
    elif data is not None:
        meta["__corrupt_case_json__"] = f"{case_json_path.name if case_json_path else 'case.json'}: expected JSON object"
    return meta

def find_case_assets(case_root: Path) -> dict[str, Any]:
    all_files = sorted(p for p in case_root.rglob("*") if p.is_file() and _is_clean_rel(p.relative_to(case_root)))
    by_name = {p.name.lower(): p for p in all_files}
    png = by_name.get("original.png") or next((p for p in all_files if p.suffix.lower() in (".png", ".jpg", ".jpeg")), None)
    svg = by_name.get("original.svg") or next((p for p in all_files if p.suffix.lower() == ".svg"), None)
    return {"png": png, "svg": svg, "font_rules": by_name.get("font_rules.json"), "terms_json": by_name.get("terms.json"), "capability_scope": by_name.get("capability_scope.json"), "task_md": by_name.get("task.md"), "all_files": [str(p.relative_to(case_root)) for p in all_files]}

def inspect_png(png_path: Path | None) -> dict[str, Any] | None:
    if not png_path or not png_path.is_file():
        return None
    try:
        from PIL import Image  # type: ignore
        with Image.open(png_path) as im:
            im.verify()
        with Image.open(png_path) as im:
            w, h = im.size
            return {"path": str(png_path), "width": w, "height": h, "mode": im.mode, "orientation": "landscape" if w >= h else "portrait", "aspect_ratio": round(w / max(1, h), 4)}
    except Exception as exc:
        return {"path": str(png_path), "corrupt": True, "error": str(exc)}


def estimate_text_width(text: str, font_size: float = 14.0) -> float:
    return round(max((sum((1.0 if CJK_CHAR_RE.match(ch) else 0.55) * font_size for ch in ln) for ln in (text.splitlines() or [text])), default=0.0), 2)


def _num(val: str | None, default: float = 0.0) -> float:
    m = re.search(r"-?\d+(?:\.\d+)?", str(val)) if val else None
    return float(m.group(0)) if m else default

def _parse_svg_canvas(root: ET.Element) -> tuple[float, float]:
    vb = (root.attrib.get("viewBox") or "").replace(",", " ").split()
    return (max(1.0, _num(vb[2], 800.0)), max(1.0, _num(vb[3], 600.0))) if len(vb) == 4 else (max(1.0, _num(root.attrib.get("width"), 800.0)), max(1.0, _num(root.attrib.get("height"), 600.0)))

def inspect_svg_dom(svg_path: Path | None) -> dict[str, Any]:
    empty = {"present": False, "texts": [], "obstacles": [], "overflows": [], "overlaps": [], "font_stack_gaps": []}
    if not svg_path or not svg_path.is_file():
        return empty
    try:
        root = ET.fromstring(svg_path.read_text(encoding="utf-8", errors="replace"))
    except ET.ParseError as exc:
        return {**empty, "present": True, "corrupt": True, "error": str(exc)}
    cw, ch = _parse_svg_canvas(root)
    texts, obstacles = [], []
    for idx, el in enumerate(root.iter()):
        tag = el.tag.split("}", 1)[-1].lower()
        if tag == "text":
            tspans = [c for c in el if c.tag.split("}", 1)[-1].lower() == "tspan"]
            lines = [ln for c in tspans for ln in ("".join(c.itertext()).splitlines() or ["".join(c.itertext())]) if ln.strip()] if tspans else [ln for ln in "".join(el.itertext()).strip().splitlines() if ln.strip()]
            if not lines:
                continue
            full, tid, fs = "\n".join(lines), el.attrib.get("id") or f"T{idx+1}", _num(el.attrib.get("font-size"), 14.0)
            x, y, anchor = _num(el.attrib.get("x"), 0.0), _num(el.attrib.get("y"), fs), (el.attrib.get("text-anchor") or "start").lower()
            est_w = max((estimate_text_width(ln, fs) for ln in lines), default=0.0)
            x1 = x - est_w / 2.0 if anchor == "middle" else (x - est_w if anchor == "end" else x)
            y1 = y - fs * 0.85
            bbox = [round(x1, 1), round(y1, 1), round(x1 + est_w, 1), round(y1 + len(lines) * fs * 1.25, 1)]
            texts.append({"id": tid, "text": full, "x": x, "y": y, "font_size": fs, "font_family": el.attrib.get("font-family") or "", "textLength": _num(el.attrib.get("textLength")), "max_width": _num(el.attrib.get("data-max-width")), "estimated_width": est_w, "bbox": bbox})
        elif tag == "rect" and el.attrib.get("data-obstacle", "").lower() in ("1", "true", "yes"):
            rx, ry, rw, rh = _num(el.attrib.get("x")), _num(el.attrib.get("y")), _num(el.attrib.get("width")), _num(el.attrib.get("height"))
            if rw > 0 and rh > 0:
                obstacles.append([rx, ry, rx + rw, ry + rh])
    overflows, overlaps, font_gaps = [], [], []
    for i, t in enumerate(texts):
        lim, ba = t["textLength"] or t["max_width"], t["bbox"]
        if (lim > 0 and t["estimated_width"] > lim) or ba[0] < 0 or ba[2] > cw or ba[1] < 0 or ba[3] > ch:
            overflows.append({"id": t["id"], "estimated_width": t["estimated_width"], "limit": lim or cw, "bbox": ba})
        if CJK_CHAR_RE.search(t["text"]) and not any(k in t["font_family"].lower() for k in CJK_STACK_KEYS):
            font_gaps.append({"id": t["id"], "font_family": t["font_family"] or "<unset>", "recommended": ", ".join(CJK_FALLBACK_STACK)})
        for b in texts[i + 1 :]:
            bb = b["bbox"]
            if ba[0] < bb[2] and ba[2] > bb[0] and ba[1] < bb[3] and ba[3] > bb[1]:
                overlaps.append({"a": t["id"], "b": b["id"], "type": "text-text"})
        for ob in obstacles:
            if ba[0] < ob[2] and ba[2] > ob[0] and ba[1] < ob[3] and ba[3] > ob[1]:
                overlaps.append({"a": t["id"], "b": "obstacle_rect", "type": "text-element"})
    return {"present": True, "canvas": [cw, ch], "texts": texts, "obstacles": obstacles, "overflows": overflows, "overlaps": overlaps, "font_stack_gaps": font_gaps}

def inspect_svg_texts(svg_path: Path | None) -> list[dict[str, str]]:
    return [{"id": t["id"], "text": t["text"]} for t in inspect_svg_dom(svg_path).get("texts", [])]

def analyze_typography(texts: list[str], terms_data: Any, font_rules: Any, lang_policy: str) -> dict[str, Any]:
    joined, fr = "\n".join(t for t in texts if t), font_rules if isinstance(font_rules, dict) else {}
    ff_str = str(fr.get("font_family") or ",".join(fr.get("font_stack") or []))
    cjk_gap = bool((lang_policy in ("zh", "bilingual") or CJK_CHAR_RE.search(joined)) and ff_str and not any(k in ff_str.lower() for k in CJK_STACK_KEYS))
    drift = []
    if isinstance(terms_data, dict):
        for item in (terms_data.get("terms") or terms_data.get("mappings") or []):
            if isinstance(item, dict):
                en_v, zh_v = str(item.get("en") or item.get("source") or "").strip(), str(item.get("zh") or item.get("target") or "").strip()
                drift.extend({"found": str(f).strip(), "expected_zh": zh_v, "expected_en": en_v} for f in (item.get("forbidden") or []) if str(f).strip() and str(f).strip() in joined)
    return {"unit_spacing_issues": UNIT_NOSPACE_RE.findall(joined)[:12], "mixed_spacing_issues": MIXED_SPACE_RE.findall(joined)[:12], "punctuation_issues": (HALF_PUNCT_IN_CJK_RE.findall(joined) + FULL_PUNCT_IN_ASCII_RE.findall(joined))[:12], "dash_issues": RANGE_HYPHEN_RE.findall(joined)[:12], "cjk_font_stack_gap": cjk_gap, "glossary_drift": drift}

def detect_language_policy(task_text: str, terms_data: Any, case_meta: dict[str, Any] | None = None, font_rules: dict[str, Any] | None = None) -> str:
    for obj in (case_meta or {}, font_rules or {}):
        explicit = str(obj.get("language_policy") or obj.get("target_language") or "").strip().lower()
        if explicit in ("zh", "en", "bilingual"):
            return explicit
    low = task_text.lower()
    en_lock = not re.search(r"(?:不要|切勿|无需|禁止|请勿|避免)[^，。,;\n]{0,6}(?:保持|保留|维持)[^，。,;\n]{0,8}英文", low) and (
        any(k in low for k in ("保持英文", "保留英文", "维持英文", "英文图稿", "全图英文", "keep english", "keep original english", "preserve english", "english only"))
        or re.search(r"(?:保持|保留|维持)[^，。,;\n]{0,12}(?:原图)?英文(?:不变|原样)?|英文(?:图稿|版本|标签|语言)?(?:保持|保留|维持)(?:原样|不变)", low)
    )
    if en_lock:
        return "en"
    if any(k in low for k in ("双语", "中英双语", "中英对照", "bilingual")) and not re.search(r"(?:不要|无需|切勿|请勿|避免|非)[^，。,;\n]{0,6}(?:输出|使用)?(?:中英)?双语", low):
        return "bilingual"
    if re.search(r"(?:请勿|不要|切勿|勿|禁止|避免|无需)[^，。,;\n]{0,8}(?:输出|转为|改为|翻译为|生成)?[ ]*中文", low):
        return "en"
    cleaned = re.sub(r"(?:请勿|不要|切勿|勿|禁止|避免|无需)[^，。,;\n]{0,10}中文(?:版本|图题)?", " ", low)
    if re.search(r"(?:转|改|译|翻译)(?:为|成)?中文|(?:输出|制作|生成|换成)中文(?:版本|图题)?|全中文|中文图题|translate to chinese|chinese only", cleaned):
        return "zh"
    if not terms_data and re.search(r"[A-Za-z0-9_]+\s*[→\->]+\s*[A-Za-z0-9_]+", task_text):
        return "en"
    return "zh" if (isinstance(terms_data, dict) and "__corrupt_json__" not in terms_data) else "preserve_original"

def inspect_case(case_json_path: Path | None = None, input_dir: Path | None = None) -> dict[str, Any]:
    resolved_case = discover_case_json(case_json_path, input_dir)
    case_root = resolved_case.parent if resolved_case else discover_input_dir(input_dir, case_json_path)
    case_meta, assets = load_case_meta(resolved_case, case_root), find_case_assets(case_root)
    task_txt = assets["task_md"].read_text(encoding="utf-8", errors="replace") if assets["task_md"] else ""
    corrupt_inputs = [f"case_json: {case_meta['__corrupt_case_json__']}"] if case_meta.get("__corrupt_case_json__") else []

    def _clean(key: str, allow_list: bool = False) -> Any:
        val = load_json_if(assets[key])
        if isinstance(val, dict) and "__corrupt_json__" in val:
            corrupt_inputs.append(f"{key}: {val['__corrupt_json__']}")
            return None
        if val is not None and not isinstance(val, (dict, list) if allow_list else dict):
            corrupt_inputs.append(f"{key}: expected JSON object")
            return None
        return val
    font_rules, terms_data, cap_scope = _clean("font_rules") or {}, _clean("terms_json", True), _clean("capability_scope") or {}
    raw_png = inspect_png(assets["png"])
    png_info = None if (isinstance(raw_png, dict) and raw_png.get("corrupt")) else raw_png
    if isinstance(raw_png, dict) and raw_png.get("corrupt"):
        corrupt_inputs.append(f"png: {raw_png.get('error')}")
    svg_dom = inspect_svg_dom(assets["svg"])
    if svg_dom.get("corrupt"):
        corrupt_inputs.append(f"svg: {svg_dom.get('error')}")
    svg_texts = [{"id": t["id"], "text": t["text"]} for t in svg_dom.get("texts", [])]
    lang_policy = detect_language_policy(task_txt, terms_data, case_meta, font_rules)
    return {
        "case_id": case_meta.get("case_id") or case_root.name, "title": case_meta.get("title") or "", "input_dir": str(case_root),
        "case_json": str(resolved_case) if resolved_case else None, "input_mode": "raster_png" if png_info else ("svg" if svg_dom.get("present") else "unknown"),
        "language_policy": lang_policy, "output_contract": case_meta.get("output_contract") or {}, "png_info": png_info,
        "svg_text_count": len(svg_texts), "svg_texts": svg_texts, "svg_dom": svg_dom if svg_dom.get("present") else None,
        "typography_diagnostics": analyze_typography([t["text"] for t in svg_texts], terms_data, font_rules, lang_policy),
        "corrupt_inputs": corrupt_inputs, "font_rules": font_rules, "terms_present": terms_data is not None,
        "terms_preview": terms_data if isinstance(terms_data, (dict, list)) else None, "capability_scope": cap_scope,
        "available_fonts": [p for p in FONT_CANDIDATES if Path(p).is_file()], "rsvg_convert_available": shutil.which("rsvg-convert") is not None,
        "draft_plan": {"case_id": case_meta.get("case_id") or case_root.name, "language_policy": lang_policy, "patches": []}, "task_excerpt": task_txt[:800],
    }

def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect G04 figure text-correction case.")
    for f in ("--case-json", "--input-dir", "--out", "--write-plan"):
        parser.add_argument(f, type=Path)
    args = parser.parse_args()
    report = inspect_case(args.case_json, args.input_dir)
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    for target, content in ((args.out, encoded + "\n"), (args.write_plan, json.dumps(report["draft_plan"], ensure_ascii=False, indent=2) + "\n")):
        if target:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
    print(encoded)
    return 1 if report.get("corrupt_inputs") else 0

if __name__ == "__main__":
    sys.exit(main())
