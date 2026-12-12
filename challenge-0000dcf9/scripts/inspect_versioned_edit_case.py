#!/usr/bin/env python3
"""Inspect G03 local modification & continuous version protection cases (PNG, SVG DOM, JSON)."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansSC-Regular.otf", "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Helvetica.ttc",
]
IGNORED_DIRS = {"__pycache__", ".pytest_cache", ".git", "output", "work"}
STD_DIRS = (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path("."))


def _has_visible(d: Path) -> bool:
    try:
        return d.is_dir() and any(not p.name.startswith(".") for p in d.iterdir())
    except OSError:
        return False

def _is_clean(p: Path, root: Path) -> bool:
    return not any(part.startswith(".") or part in IGNORED_DIRS for part in (p.relative_to(root).parts if p.is_relative_to(root) else p.parts))

def discover_input_dir(explicit: Path | str | None = None, case_json: Path | str | None = None) -> Path:
    if explicit and str(explicit).strip() and Path(explicit).is_dir():
        return Path(explicit).resolve()
    if case_json and str(case_json).strip() and (cp := Path(case_json)).exists() and cp.parent.is_dir():
        return cp.parent.resolve()
    return next((c.resolve() for c in STD_DIRS if _has_visible(c)), Path(".").resolve())

def discover_case_json(explicit: Path | str | None = None, input_dir: Path | str | None = None) -> Path | None:
    if explicit and str(explicit).strip() and Path(explicit).is_file():
        return Path(explicit).resolve()
    cands = ([Path(input_dir)] if input_dir and str(input_dir).strip() and _has_visible(Path(input_dir)) else []) + [c for c in STD_DIRS if _has_visible(c)]
    return next((p.resolve() for d in cands for name in ("case.json", "input.json") if (p := d / name).is_file()), None)

def load_json_if(path: Path | None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig")) if path and path.is_file() else None
    except Exception as exc:
        return {"__corrupt_json__": f"{path.name}: {exc}"}

def load_case_meta(case_json_path: Path | None, case_root: Path) -> dict[str, Any]:
    data = load_json_if(case_json_path)
    if isinstance(data, dict) and "__corrupt_json__" not in data:
        return data
    fb: dict[str, Any] = {"case_id": case_root.name, "output_contract": {"figure": {"type": "path", "required": True, "value": "figure.png"}, "comparison": {"type": "path", "required": True, "value": "before_after.png"}, "changes": {"type": "path", "required": True, "value": "changes.md"}}}
    if isinstance(data, dict) and "__corrupt_json__" in data:
        fb["__corrupt_json__"] = data["__corrupt_json__"]
    elif data is not None:
        fb["__corrupt_json__"] = f"{case_json_path.name if case_json_path else 'case.json'}: expected JSON object"
    return fb


def clamp_bbox(bbox: list[int | float], w: int, h: int) -> tuple[int, int, int, int]:
    x1, y1 = max(0, min(w - 1, int(bbox[0]))), max(0, min(h - 1, int(bbox[1])))
    return x1, y1, max(x1 + 1, min(w, int(bbox[2]))), max(y1 + 1, min(h, int(bbox[3])))

def resolve_case_file(name: str, case_root: Path) -> Path | None:
    if not name:
        return None
    if (direct := case_root / name).is_file() and _is_clean(direct, case_root):
        return direct
    return next((p for p in sorted(case_root.rglob("*")) if p.is_file() and _is_clean(p, case_root) and p.name.lower() == Path(name).name.lower()), None)

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            h.update(chunk)
    return h.hexdigest()

def _num(val: str | None, default: float = 0.0) -> float:
    return float(m.group(0)) if (m := re.search(r"-?\d+(?:\.\d+)?", val or "")) else default

def _svg_hash(el: ET.Element) -> str:
    return hashlib.sha256(json.dumps({"tag": el.tag.split("}", 1)[-1], "attrs": sorted((k.split("}", 1)[-1], v) for k, v in el.attrib.items()), "text": (el.text or "").strip(), "tail": (el.tail or "").strip(), "children": [_svg_hash(c) for c in el]}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

def _svg_bbox(el: ET.Element, tx: float = 0.0, ty: float = 0.0) -> list[float] | None:
    if m := re.search(r"translate\(\s*(-?\d+(?:\.\d+)?)(?:[\s,]+(-?\d+(?:\.\d+)?))?\s*\)", el.attrib.get("transform", "")):
        tx, ty = tx + float(m.group(1)), ty + float(m.group(2) or 0.0)
    tag, a, box = el.tag.split("}", 1)[-1].lower(), el.attrib, None
    if tag == "rect":
        box = [_num(a.get("x")), _num(a.get("y")), _num(a.get("x")) + _num(a.get("width")), _num(a.get("y")) + _num(a.get("height"))]
    elif tag in ("circle", "ellipse"):
        cx, cy = _num(a.get("cx")), _num(a.get("cy"))
        rx, ry = (_num(a.get("r")), _num(a.get("r"))) if tag == "circle" else (_num(a.get("rx")), _num(a.get("ry")))
        box = [cx - rx, cy - ry, cx + rx, cy + ry]
    elif tag == "line":
        box = [min(_num(a.get("x1")), _num(a.get("x2"))), min(_num(a.get("y1")), _num(a.get("y2"))), max(_num(a.get("x1")), _num(a.get("x2"))), max(_num(a.get("y1")), _num(a.get("y2")))]
    elif tag in ("polygon", "polyline", "path") and (pts := [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", a.get("points" if tag != "path" else "d", ""))]) and pts[1::2]:
        box = [min(pts[0::2]), min(pts[1::2]), max(pts[0::2]), max(pts[1::2])]
    elif tag == "text":
        x, y, fs = _num(a.get("x")), _num(a.get("y")), _num(a.get("font-size"), 14.0)
        box = [x, y - fs, x + max(fs, sum(1.0 if "\u4e00" <= c <= "\u9fff" else 0.55 for c in "".join(el.itertext()).strip()) * fs), y + fs * 0.25]
    elif tag == "g" and (cb := [b for c in el if (b := _svg_bbox(c)) is not None]):
        box = [min(b[0] for b in cb), min(b[1] for b in cb), max(b[2] for b in cb), max(b[3] for b in cb)]
    return [round(box[0] + tx, 2), round(box[1] + ty, 2), round(box[2] + tx, 2), round(box[3] + ty, 2)] if box else None

def inspect_svg_dom(svg_path: Path) -> dict[str, Any]:
    try:
        root = ET.fromstring(svg_path.read_text(encoding="utf-8", errors="replace"))
    except Exception as exc:
        return {"file": svg_path.name, "corrupt": True, "error": str(exc), "width": None, "height": None, "viewBox": "", "elements": {}, "global_hashes": {}}
    vb = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", root.attrib.get("viewBox", ""))]
    w, h = (int(vb[2]), int(vb[3])) if len(vb) == 4 else (int(_num(root.attrib.get("width"), 800)), int(_num(root.attrib.get("height"), 500)))
    elements, gh = {}, {"root_attrs": hashlib.sha256(json.dumps(sorted((k.split("}", 1)[-1], v) for k, v in root.attrib.items())).encode()).hexdigest()}
    for idx, el in enumerate(root.iter()):
        if el is not root:
            tag, eid = el.tag.split("}", 1)[-1].lower(), el.attrib.get("id")
            if tag in ("defs", "style") and not eid:
                gh[f"{tag}_{idx}"] = _svg_hash(el)
            if eid:
                elements[eid] = {"id": eid, "tag": tag, "sha256": _svg_hash(el), "bbox": _svg_bbox(el), "fill": el.attrib.get("fill"), "stroke": el.attrib.get("stroke"), "text": "".join(el.itertext()).strip() or None}
    return {"file": svg_path.name, "corrupt": False, "width": w, "height": h, "viewBox": root.attrib.get("viewBox", ""), "elements": elements, "global_hashes": gh}

def inspect_scene_json(json_path: Path) -> dict[str, Any]:
    data = load_json_if(json_path)
    if not isinstance(data, dict) or "__corrupt_json__" in data:
        return {"file": json_path.name, "corrupt": True, "error": data.get("__corrupt_json__") if isinstance(data, dict) else "expected JSON object", "elements": {}, "global_hashes": {}}
    raw = data.get("elements") or data.get("nodes") or []
    items = list(raw.values()) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    elems = {str(it.get("id") or f"N{i+1}"): {"id": str(it.get("id") or f"N{i+1}"), "sha256": hashlib.sha256(json.dumps(it, sort_keys=True, ensure_ascii=False).encode()).hexdigest(), "bbox": it.get("bbox")} for i, it in enumerate(items) if isinstance(it, dict)}
    return {"file": json_path.name, "corrupt": False, "width": int(data.get("width") or 800), "height": int(data.get("height") or 500), "elements": elems, "global_hashes": {"canvas": hashlib.sha256(json.dumps({k: v for k, v in data.items() if k not in ("elements", "nodes")}, sort_keys=True).encode()).hexdigest()}}

def inspect_image(img_path: Path) -> dict[str, Any]:
    if img_path.suffix.lower() == ".svg":
        dom = inspect_svg_dom(img_path)
        return {"file": img_path.name, "path": str(img_path), "bytes": img_path.stat().st_size, "sha256": sha256_file(img_path), "width": dom.get("width"), "height": dom.get("height"), "format": "svg", "corrupt": dom["corrupt"], "error": dom.get("error"), "element_count": len(dom["elements"])}
    info: dict[str, Any] = {"file": img_path.name, "path": str(img_path), "bytes": img_path.stat().st_size, "sha256": sha256_file(img_path), "format": "raster", "corrupt": False}
    try:
        from PIL import Image  # type: ignore
        with Image.open(img_path) as im:
            info.update({"width": im.size[0], "height": im.size[1], "mode": im.mode, "orientation": "vertical" if im.size[1] > im.size[0] else "horizontal"})
    except Exception as exc:
        info.update({"width": None, "height": None, "mode": None, "orientation": "unknown", "corrupt": True, "error": str(exc)})
    return info

def find_case_assets(case_root: Path) -> dict[str, Any]:
    all_files = sorted(p for p in case_root.rglob("*") if p.is_file() and _is_clean(p, case_root))
    by_name = {p.name.lower(): p for p in all_files}
    return {"versions_json": by_name.get("versions.json") or by_name.get("version.json"), "capability_scope": by_name.get("capability_scope.json"), "task_md": by_name.get("task.md"), "current_png": by_name.get("current.png") or by_name.get("current.svg"), "reference_png": by_name.get("reference.png") or by_name.get("reference.svg"), "scene_json": next((by_name[n] for n in ("scene.json", "figure_spec.json", "diagram.json") if n in by_name), None), "images": [p for p in all_files if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".svg")], "svgs": [p for p in all_files if p.suffix.lower() == ".svg"], "by_name": by_name}

def _match_img(cand: str, by_name: dict[str, Path], images: list[Path]) -> str | None:
    return (by_name[b].name if (b := Path(cand).name.lower()) in by_name else next((i.name for i in images if i.stem.lower() == b or b in i.name.lower()), None)) if cand else None

def resolve_version_lineage(vdata: Any, task_text: str, assets: dict[str, Any]) -> dict[str, Any]:
    by_name, images = assets["by_name"], assets["images"]
    ver_list, prior_edits, prot_regions, excluded, locked_ids = [], [], [], [], []
    base_ver, base_img, ref_role, repl_src = "", "", "unknown", ""
    if isinstance(vdata, dict) and "__corrupt_json__" not in vdata:
        rv = vdata.get("versions") or vdata.get("history") or vdata.get("rounds") or []
        ver_list = [v for v in rv if isinstance(v, dict)] if isinstance(rv, list) else ([{**(v if isinstance(v, dict) else {"file": str(v)}), "id": str((v if isinstance(v, dict) else {}).get("id") or k)} for k, v in rv.items()] if isinstance(rv, dict) else [])
        base_img = next((m for k in ("target_base_file", "pinned_base_image", "base_image", "selected_file", "active_base", "v_prev") if isinstance(val := vdata.get(k), str) and (m := _match_img(val.strip(), by_name, images))), "")
        base_ver = next((val.strip() for k in ("base_version", "target_version", "pinned_version", "parent_version", "active_version") if isinstance(val := vdata.get(k), str) and val.strip()), "")
        if base_ver and not base_img:
            base_img = next((m for v in ver_list if str(v.get("id") or v.get("version") or v.get("name") or "").strip() == base_ver and (m := _match_img(str(v.get("file") or v.get("path") or v.get("image") or "").strip(), by_name, images))), _match_img(base_ver, by_name, images) or "")
        if not base_img:
            for v in ver_list:
                if (v.get("use_as_base") is True or str(v.get("status") or "").lower() in ("pinned", "target_base", "active_base")) and (m := _match_img(str(v.get("file") or v.get("path") or v.get("image") or "").strip(), by_name, images)):
                    base_img, base_ver = m, base_ver or str(v.get("id") or v.get("version") or Path(m).stem)
                    break
        repl_src = next((m for k in ("replacement_source", "asset_file", "reference_asset", "legend_source") if isinstance(val := vdata.get(k), str) and (m := _match_img(val.strip(), by_name, images))), "")
        ref_role, locked_ids = str(vdata.get("reference_role") or ref_role).strip(), [str(x) for x in (vdata.get("locked_ids") or []) if str(x).strip()]
        seen: set[str] = set()
        for src_r, items in [("prior", vdata.get("prior_confirmed_edits") or vdata.get("confirmed_edits") or vdata.get("preserved_edits") or [])] + [(v, v.get("confirmed_edits") or v.get("edits") or []) for v in ver_list if str(v.get("status") or "").lower() not in ("rejected", "reverted", "corrupted", "drifted")]:
            for idx, item in enumerate(items if isinstance(items, list) else []):
                d = item if isinstance(item, dict) else {"description": str(item)}
                prefix = "PRIOR" if src_r == "prior" else src_r.get("id", "V")
                if (pid := str(d.get("id") or f"{prefix}_{idx+1}")) not in seen:
                    seen.add(pid)
                    prior_edits.append({"id": pid, "round": d.get("round") or (idx + 1 if src_r == "prior" else src_r.get("id") or "prior"), "description": str(d.get("description") or d.get("summary") or d.get("edit") or ""), "bbox": d.get("bbox"), "target_id": d.get("target_id"), "source_image": d.get("source_image") or (None if src_r == "prior" else src_r.get("file"))})
        excluded = [str(v.get("id") or v.get("version") or v.get("file")).strip() for v in ver_list if str(v.get("status") or "").lower() in ("rejected", "reverted", "corrupted", "drifted") and (v.get("id") or v.get("version") or v.get("file"))]
        for idx, p in enumerate((vdata.get("protected_regions") or []) + (vdata.get("frozen_regions") or []) + (vdata.get("locked_regions") or [])):
            d = p if isinstance(p, dict) else {"id": str(p), "description": str(p)}
            prot_regions.append({"id": str(d.get("id") or f"PROT_{idx+1}"), "description": str(d.get("description") or d.get("label") or ""), "bbox": d.get("bbox"), "target_id": d.get("target_id")})
            if d.get("target_id"):
                locked_ids.append(str(d["target_id"]))
    low_t = task_text.lower()
    if not base_img:
        if re.search(r"(?:基于|以|回退到|使用|based on).{0,24}reference\.(?:png|svg)", low_t) and assets["reference_png"]:
            base_img, ref_role = assets["reference_png"].name, "historical_base"
        elif (m := re.search(r"(?:基于|以|使用|based on).{0,16}(v\d+\.(?:png|svg))", low_t)):
            base_img = _match_img(m.group(1), by_name, images) or ""
        elif assets["current_png"] and not re.search(r"(?:不要使用|勿用|避免使用|do not use).{0,12}current\.(?:png|svg)", low_t):
            base_img = assets["current_png"].name
        elif assets["reference_png"] or images:
            base_img = (assets["reference_png"] or images[0]).name
    base_ver = base_ver or next((str(v.get("id") or v.get("version") or Path(base_img).stem) for v in ver_list if Path(str(v.get("file") or v.get("path") or v.get("image") or "")).name == base_img), Path(base_img).stem if base_img else "unknown")
    if ref_role == "unknown" and assets["reference_png"]:
        rn = assets["reference_png"].name
        ref_role = "historical_base" if base_img == rn else ("replacement_asset" if (repl_src == rn or any(k in low_t for k in ("替换", "图例", "reference", "素材", "replace", "legend"))) else "unknown")
    return {"base_version": base_ver, "base_image": base_img, "reference_role": ref_role, "replacement_source": repl_src or (assets["reference_png"].name if ref_role == "replacement_asset" and assets["reference_png"] else ""), "excluded_versions": excluded, "versions_catalog": ver_list, "prior_confirmed_edits": prior_edits, "protected_regions": prot_regions, "locked_ids": sorted(set(locked_ids))}

def inspect_case(case_json_path: Path | None = None, input_dir: Path | None = None) -> dict[str, Any]:
    resolved_case = discover_case_json(case_json_path, input_dir)
    case_root = resolved_case.parent if resolved_case else discover_input_dir(input_dir, case_json_path)
    case_meta, assets = load_case_meta(resolved_case, case_root), find_case_assets(case_root)
    task_text = assets["task_md"].read_text(encoding="utf-8", errors="replace") if assets["task_md"] else ""
    img_infos = {img.name: inspect_image(img) for img in assets["images"]}
    ver_raw, cap_raw = load_json_if(assets["versions_json"]), load_json_if(assets["capability_scope"])
    scene_dom = inspect_scene_json(assets["scene_json"]) if assets["scene_json"] else None
    corrupt = [x for x in ([case_meta.get("__corrupt_json__")] + [v.get("__corrupt_json__") if isinstance(v, dict) else f"{k}: expected JSON object" for k, v in (("versions.json", ver_raw), ("capability_scope.json", cap_raw)) if v is not None and (not isinstance(v, dict) or "__corrupt_json__" in v)] + [f"{k}: {v.get('error')}" for k, v in img_infos.items() if v.get("corrupt")] + ([f"scene_json: {scene_dom.get('error')}"] if scene_dom and scene_dom.get("corrupt") else [])) if x]
    lineage = resolve_version_lineage(ver_raw, task_text, assets)
    svg_dom = inspect_svg_dom(sp) if (lineage["base_image"].lower().endswith(".svg") and (sp := resolve_case_file(lineage["base_image"], case_root))) else (inspect_svg_dom(assets["svgs"][0]) if assets["svgs"] else None)
    return {"case_id": case_meta.get("case_id"), "topic_id": case_meta.get("topic_id", "G03"), "title": case_meta.get("title", ""), "input_dir": str(case_root), "case_json": str(resolved_case) if resolved_case else None, "corrupt_inputs": corrupt, "output_contract": case_meta.get("output_contract", {}), "capability_scope": cap_raw if isinstance(cap_raw, dict) and "__corrupt_json__" not in cap_raw else None, "images": img_infos, "svg_dom": svg_dom, "scene_dom": scene_dom, "version_lineage": lineage, "draft_plan": {"case_id": case_meta.get("case_id"), "base_version": lineage["base_version"], "base_image": lineage["base_image"], "prior_confirmed_edits": lineage["prior_confirmed_edits"], "protected_regions": lineage["protected_regions"], "locked_ids": lineage["locked_ids"], "edits": []}, "task_excerpt": task_text[:800]}

def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect G03 versioned local figure editing case")
    for flg in ("--case-json", "--input-dir", "--out", "--write-plan"):
        ap.add_argument(flg, type=Path)
    args = ap.parse_args()
    info = inspect_case(args.case_json, args.input_dir)
    payload = json.dumps(info, ensure_ascii=False, indent=2)
    for dest, obj in ((args.out, info), (args.write_plan, info["draft_plan"])):
        if dest:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(payload)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
