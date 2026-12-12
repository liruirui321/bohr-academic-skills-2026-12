#!/usr/bin/env python3
"""10-point deterministic QA, style-consistency & contract validator for G01 (challenge-c6011c12)."""

from __future__ import annotations
import argparse, json, re, sys, xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path: sys.path.insert(0, str(SCRIPT_DIR))
import inspect_series_case as isc  # noqa: E402

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
TRANSLATE_RE = re.compile(r"translate\(\s*([+-]?\d+(?:\.\d+)?)\s*[,\s]\s*([+-]?\d+(?:\.\d+)?)\s*\)")

def count_base_nodes(svg_path: Path) -> tuple[int, int]:
    root = ET.fromstring(svg_path.read_text(encoding="utf-8-sig", errors="replace"))
    shapes = connectors = 0
    def walk(node: ET.Element, in_asset: bool) -> None:
        nonlocal shapes, connectors
        is_asset = in_asset or ("data-asset-id" in node.attrib)
        tag = isc.strip_ns(node.tag).lower()
        if not is_asset:
            shapes += int(tag in isc.SHAPE_TAGS)
            connectors += int(tag in ("line", "polyline") or (tag == "path" and ("marker-end" in node.attrib or "arrow" in node.attrib.get("id", "").lower())))
        for child in node: walk(child, is_asset)
    walk(root, False)
    return shapes, connectors

def _check_png_visual(png_p: Path, expected_orient: str) -> str | None:
    if not png_p.is_file() or png_p.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n": return f"Corrupt or missing PNG preview: {png_p.name}"
    dims = isc.read_png_dims(png_p)
    if not dims or dims[0] <= 0 or dims[1] <= 0: return f"Invalid PNG IHDR dimensions: {png_p.name}"
    png_orient = "portrait" if dims[1] > dims[0] else "landscape"
    if png_orient != expected_orient: return f"PNG orientation {png_orient} ({dims[0]}x{dims[1]}) mismatches SVG {expected_orient}: {png_p.name}"
    try:
        from PIL import Image, ImageStat  # type: ignore
        with Image.open(png_p) as im:
            if all(lo == hi for lo, hi in ImageStat.Stat(im.convert("RGB")).extrema): return f"Blank uniform PNG rendered: {png_p.name}"
    except ImportError: pass
    except Exception as exc: return f"Unreadable PNG {png_p.name}: {exc}"
    return None

def _referenced_asset_files(assets_map_path: Path | None) -> set[str]:
    if not assets_map_path or not assets_map_path.is_file(): return set()
    blob = assets_map_path.read_text(encoding="utf-8-sig", errors="replace")
    return {Path(m.group(1)).name for m in re.finditer(r"([A-Za-z0-9_./-]+\.svg)", blob, re.I) if not Path(m.group(1)).name.lower().startswith("series_")}

def _unapplied_terms(root: ET.Element, terms: list[dict[str, str]]) -> list[str]:
    joined = "\n".join(s for el in root.iter() if isc.strip_ns(el.tag).lower() in ("text", "tspan") for s in (el.text, el.tail) if s)
    cleaned = joined
    for tv in sorted({m["to"] for m in terms if m["from"] != m["to"]}, key=len, reverse=True):
        cleaned = cleaned.replace(tv, " ")
    return [f"'{m['from']}' -> '{m['to']}'" for m in terms if m["from"] != m["to"] and re.search(isc.term_pattern(m["from"]), cleaned)]

def audit_output(out_dir: Path, input_dir: Path | str | None = None, case_json: Path | str | None = None) -> dict[str, Any]:
    errors: list[str] = []
    case_root, _, case_meta = isc.resolve_case_inputs(input_dir, case_json)
    disc = isc.find_case_files(case_root, case_meta)
    res_path = out_dir / "result.json"
    if not res_path.is_file(): return {"valid": False, "checks_run": 1, "errors": [f"Missing {res_path}"], "warnings": []}
    try: res = json.loads(res_path.read_text(encoding="utf-8"))
    except Exception as exc: return {"valid": False, "checks_run": 2, "errors": [f"Invalid result.json: {exc}"], "warnings": []}

    expected_cid = case_meta.get("case_id")
    if expected_cid and res.get("case_id") != expected_cid: errors.append(f"result.json case_id mismatch: {res.get('case_id')!r} != {expected_cid!r}")
    for req in ("case_id", "status", "status_reason", "result", "evidence", "uncertainties"):
        if req not in res: errors.append(f"Missing required top-level field '{req}' in result.json")
    status = res.get("status")
    if status not in ALLOWED_STATUS: errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip(): errors.append("status_reason must be a non-empty string")
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)): errors.append("Output contains forbidden placeholder text")

    contract = case_meta.get("output_contract") or {}
    allowed_top = {"case_id", "status", "status_reason", "result", "evidence", "uncertainties"}
    allowed_files = {"result.json", "unified_style_config.json"}
    if isinstance(contract, dict):
        for k, spec in contract.items():
            is_path = isinstance(spec, str) or (isinstance(spec, dict) and spec.get("type") == "path")
            req = spec.get("required", True) if isinstance(spec, dict) else True
            val = spec if isinstance(spec, str) else (spec.get("value") if isinstance(spec, dict) else None)
            if is_path:
                if k in res and k not in allowed_top: errors.append(f"output_contract path spec '{k}' copied as top-level key in result.json")
                if isinstance(val, str) and val.strip():
                    allowed_files.add(val.strip())
                    if req and not (out_dir / val.strip()).exists(): errors.append(f"Missing output_contract file '{val.strip()}' for key '{k}'")
            else:
                allowed_top.add(k)
                if req and k not in res and k not in (res.get("result") or {}): errors.append(f"Missing required output_contract field '{k}'")
    if extra := sorted(k for k in res if k not in allowed_top): errors.append(f"Unexpected asymmetric top-level key(s) in result.json: {extra}")

    body = res.get("result") if isinstance(res.get("result"), dict) else {}
    if not isinstance(res.get("result"), dict): errors.append("result.json 'result' must be an object")
    cfg_rel = str(body.get("style_config") or "unified_style_config.json"); allowed_files.add(cfg_rel)
    if amap := body.get("asset_mapping"): allowed_files.add(str(amap))
    cfg_path, allowed_palette, expected_font = out_dir / cfg_rel, set(), ""
    if not cfg_path.is_file(): errors.append(f"Missing reusable style config: {cfg_rel}")
    elif isinstance(cfg := isc.safe_load_json(cfg_path), dict):
        allowed_palette = {c.lower() for c in cfg.get("palette", [])} | {str(cfg.get(k, "")).lower() for k in ("stroke_color", "text_color", "background_color")} | {"#ffffff", "#fff"}
        expected_font = str(cfg.get("font_family") or "").strip().lower()
    else: errors.append(f"Invalid JSON in style config: {cfg_rel}")

    figs = body.get("unified_figures") or []
    is_non_svg_honest = (status == "partial" and not disc["series_svgs"] and bool(disc["raster_files"])) or (status in ("cannot_determine", "failed") and not disc["series_svgs"])
    if not figs and not is_non_svg_honest: errors.append("result.unified_figures is empty")

    in_by_name, terms, out_infos, series_fonts = {p.name: p for p in disc["series_svgs"]}, isc.parse_terms_csv(disc["terms_csv_path"]), [], set()
    for fig in figs:
        if svg_rel := fig.get("svg_path"): allowed_files.add(str(svg_rel))
        if png_rel := fig.get("png_path"): allowed_files.add(str(png_rel))
        if not svg_rel or not (out_dir / svg_rel).is_file(): errors.append(f"Missing unified SVG file: {svg_rel}"); continue
        out_svg = out_dir / svg_rel
        try: out_info = isc.analyze_svg(out_svg); out_infos.append(out_info)
        except Exception as exc: errors.append(f"Invalid SVG XML in {svg_rel}: {exc}"); continue
        src_name = fig.get("source_file") or out_svg.name
        if src_name in in_by_name:
            try:
                in_info = isc.analyze_svg(in_by_name[src_name]); in_s, in_c = count_base_nodes(in_by_name[src_name]); out_s, out_c = count_base_nodes(out_svg)
                if out_s < in_s: errors.append(f"Dropped nodes in {svg_rel}: {out_s} < {in_s}")
                if out_c < in_c: errors.append(f"Dropped connectors in {svg_rel}: {out_c} < {in_c}")
                if out_info["orientation"] != in_info["orientation"]: errors.append(f"Orientation flipped in {svg_rel}: {out_info['orientation']} != {in_info['orientation']}")
            except Exception: pass
        for fnt in out_info["fonts"]: series_fonts.add(fnt.lower())
        if expected_font and expected_font not in {f.lower() for f in out_info["fonts"]}: errors.append(f"Expected unified font_family '{expected_font}' missing in {svg_rel}")
        if allowed_palette and (off := [c for c in out_info["colors"] if c.lower() not in allowed_palette]): errors.append(f"Off-palette color(s) in {svg_rel}: {off}")

        root_el = ET.fromstring(out_svg.read_text(encoding="utf-8", errors="replace"))
        vx, vy, fw, fh = out_info["vb_x"], out_info["vb_y"], out_info["width"] or 800.0, out_info["height"] or 400.0
        for g in root_el.iter():
            if "data-asset-id" in g.attrib and (m := TRANSLATE_RE.search(g.attrib.get("transform", ""))):
                tx, ty = float(m.group(1)), float(m.group(2))
                if tx < vx or ty < vy or tx > vx + fw or ty > vy + fh: errors.append(f"Embedded asset {g.attrib['data-asset-id']} out of viewBox bounds in {svg_rel}")
        if terms and (missed := _unapplied_terms(root_el, terms)): errors.append(f"Unapplied terms.csv label(s) in {svg_rel}: {missed}")
        if (png_rel := fig.get("png_path")) and (png_err := _check_png_visual(out_dir / png_rel, out_info["orientation"])): errors.append(png_err)

    if len(series_fonts) > 1: errors.append(f"Inconsistent font families across series: {sorted(series_fonts)}")
    if status == "success" and out_infos:
        re_cons = isc.compute_series_consistency(out_infos, allowed_palette or None)
        if re_cons["disparities"]: errors.append(f"status='success' rejected due to remaining style disparities: {re_cons['disparities']}")
        claimed_after = (body.get("consistency_metrics") or {}).get("after") if isinstance(body.get("consistency_metrics"), dict) else None
        if isinstance(claimed_after, (int, float)) and claimed_after > re_cons["overall_score"] + 5.0:
            errors.append(f"Claimed consistency_after={claimed_after} contradicts actual={re_cons['overall_score']}")
        in_warns: list[dict[str, str]] = []
        isc.safe_load_json(disc["style_path"], in_warns, expect_dict=True); isc.safe_load_json(disc["assets_map_path"], in_warns, expect_dict=True)
        for sp in disc["series_svgs"]:
            try: isc.analyze_svg(sp)
            except Exception as exc: in_warns.append({"file": sp.name, "issue": str(exc)})
        if in_warns: errors.append(f"status='success' cannot mask unreadable/corrupt input files: {in_warns}")

    if disc["assets_map_path"] and figs:
        all_txt = "\n".join((out_dir / f["svg_path"]).read_text(encoding="utf-8", errors="replace") for f in figs if f.get("svg_path") and (out_dir / f["svg_path"]).is_file())
        disk_assets = {p.name.lower() for p in disc["asset_svgs"]}
        for ref_name in sorted(_referenced_asset_files(disc["assets_map_path"])):
            if ref_name.lower() not in disk_assets:
                if status == "success": errors.append(f"Referenced asset '{ref_name}' missing on disk; status cannot be 'success'")
            elif ref_name not in all_txt: errors.append(f"Required asset icon '{ref_name}' from assets_map.json not embedded in output SVGs")

    if sidecars := sorted(p.relative_to(out_dir).as_posix() for p in out_dir.rglob("*") if p.is_file() and not p.name.startswith(".") and p.relative_to(out_dir).as_posix() not in allowed_files):
        errors.append(f"Unrequested sidecar file(s) in output dir: {sidecars}")
    ev_list = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(ev_list, list) or not ev_list): errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = re.sub(r"\s+", " ", " ".join(p.read_text(encoding="utf-8-sig", errors="replace") for p in disc["all_files"] if p.suffix.lower() in (".json", ".csv", ".txt", ".md", ".svg"))).strip().lower()
    for idx, ev in enumerate(ev_list if isinstance(ev_list, list) else []):
        if not isinstance(ev, dict): errors.append(f"evidence[{idx}] must be an object"); continue
        for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
            if not str(ev.get(req, "")).strip(): errors.append(f"evidence[{idx}] missing '{req}'")
        ex = re.sub(r"\s+", " ", str(ev.get("verbatim_excerpt", ""))).strip().lower()
        if ex and corpus_norm and ex not in corpus_norm: errors.append(f"evidence[{idx}] verbatim_excerpt not grounded in local inputs")
    if status == "success" and res.get("uncertainties"): errors.append("status='success' cannot coexist with non-empty uncertainties")
    return {"valid": len(errors) == 0, "checks_run": 10, "errors": errors, "warnings": []}

def main() -> int:
    ap = argparse.ArgumentParser(description="Audit G01 series figure deliverables.")
    ap.add_argument("--input-dir", default=""); ap.add_argument("--case-json", default="")
    ap.add_argument("--out-dir", type=Path, default=Path("/app/output")); ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    rep = audit_output(args.out_dir.resolve(), args.input_dir or None, args.case_json or None)
    enc = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out: args.out.parent.mkdir(parents=True, exist_ok=True); args.out.write_text(enc + "\n", encoding="utf-8")
    else: print(enc)
    return 0 if rep["valid"] else 1

if __name__ == "__main__":
    sys.exit(main())
