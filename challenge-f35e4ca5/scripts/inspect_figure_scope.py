#!/usr/bin/env python3
"""
Multi-source figure scope, caption/legend/error-bar binder, SVG/raster structure
analyzer, and literal table inspector (V3) for challenge-f35e4ca5 (Reading 02).

Auto-discovers /input, /app/input, ./input, or cwd (works with or without case.json).
Debug crops/overlays are written strictly under --crop-dir (/app/work/figure_crops),
never inside /app/output/.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from digitize_plot_region import (  # noqa: E402
    detect_plot_structure_and_crop,
    extract_positive_err_terms,
    has_negated_error_bars,
    inspect_svg,
)

try:
    from PIL import Image  # type: ignore
except ImportError:  # pragma: no cover
    Image = None

FIG_REF_RE = re.compile(r"\b(Fig(?:ure)?\.?\s*\d+[A-Za-z]?)\b")
SAMPLE_N_RE = re.compile(r"\bn\s*[=≈]\s*\d+(?:\s*[-–,]\s*\d+)*", re.I)
PVAL_RE = re.compile(r"\bp\s*[<≤=>]\s*0?\.\d+", re.I)


def discover_input_dir(explicit: Path | None, case_json: Path | None = None) -> Path:
    if explicit is not None:
        return explicit
    if case_json is not None:
        return case_json.parent
    for cand in (Path("/input"), Path("/app/input"), Path("input")):
        if cand.is_dir() and any(cand.iterdir()):
            return cand
    return Path(".")


def iter_input_files(input_dir: Path) -> list[Path]:
    resolved = input_dir.resolve()
    is_dedicated = input_dir.name == "input" or resolved in (Path("/input"), Path("/app/input"))
    if is_dedicated:
        return sorted(p for p in input_dir.rglob("*") if p.is_file())
    files = [p for p in sorted(input_dir.iterdir()) if p.is_file()]
    art = input_dir / "artifacts"
    if art.is_dir():
        files.extend(p for p in sorted(art.rglob("*")) if p.is_file())
    return files


def default_work_dir() -> Path:
    if Path("/app/work").is_dir() or (Path("/app").is_dir() and os.access("/app", os.W_OK)):
        return Path("/app/work")
    return Path("work")


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def probe_image_metadata(path: Path, crop_dir: Path | None = None) -> dict[str, Any]:
    info: dict[str, Any] = {"exists": path.exists(), "bytes": path.stat().st_size if path.exists() else 0, "readable": False}
    if not path.exists() or info["bytes"] == 0:
        return info
    info["sha256"] = file_sha256(path)
    if path.suffix.lower() == ".svg":
        info["format"] = "SVG"
        try:
            svg_res = inspect_svg(path)
            info["readable"] = True
            info["svg_analysis"] = svg_res
            info["pixel_uncertainty_bound"] = svg_res.get("pixel_uncertainty_bound", {"px_err": 0.0, "vector_exact": True})
        except Exception as exc:
            info["readable"] = False
            info["parse_error"] = str(exc)
        return info

    if Image is not None:
        try:
            with Image.open(path) as im:
                im.verify()
            with Image.open(path) as im:
                info["width_px"], info["height_px"] = im.size
                info["mode"] = im.mode
                info["format"] = im.format
                info["is_grayscale"] = im.mode in ("L", "1", "LA")
                info["readable"] = True
                if isinstance(im.info.get("dpi"), tuple):
                    info["dpi"] = [round(float(im.info["dpi"][0]), 1), round(float(im.info["dpi"][1]), 1)]
            struct_res = detect_plot_structure_and_crop(path, crop_dir or (default_work_dir() / "figure_crops"), write_crops=crop_dir is not None)
            info["dominant_non_bg_colors"] = struct_res.get("dominant_non_bg_colors", [])
            info["detected_plot_bbox"] = struct_res.get("detected_plot_bbox")
            info["panel_splits"] = struct_res.get("panel_splits", {"x_gutters": [], "y_gutters": []})
            info["pixel_uncertainty_bound"] = struct_res.get("pixel_uncertainty_bound", {"px_err": 1.5})
            if struct_res.get("crops"):
                info["work_crops"] = struct_res["crops"]
            return info
        except Exception as exc:
            info["readable"] = False
            info["parse_error"] = str(exc)
            return info

    data = path.read_bytes()[:32]
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        info["width_px"], info["height_px"] = int(w), int(h)
        info["format"] = "PNG"
        info["readable"] = True
    return info


def extract_material_items(material_obj: Any, required_ids: set[str]) -> tuple[list[dict[str, Any]], list[str], list[dict[str, Any]]]:
    found_tables: list[dict[str, Any]] = []
    captions_in_text: list[str] = []
    figure_context_bindings: list[dict[str, Any]] = []

    def scan_text(nid: str, txt: str) -> None:
        refs = FIG_REF_RE.findall(txt)
        for m in refs:
            if m not in captions_in_text:
                captions_in_text.append(m)
        if refs or re.search(r"\b(?:error\s+bars?|legend|panel|scale\s+bar)\b", txt, re.I):
            figure_context_bindings.append({
                "location_id": nid,
                "figure_refs": sorted(set(refs)),
                "sample_sizes_detected": SAMPLE_N_RE.findall(txt),
                "error_bar_terms_detected": extract_positive_err_terms(txt),
                "negated_error_bars": has_negated_error_bars(txt),
                "p_values_detected": PVAL_RE.findall(txt),
                "excerpt": re.sub(r"\s+", " ", txt).strip()[:400],
            })

    def walk(node: Any, parent_id: str = "") -> None:
        if isinstance(node, dict):
            nid = str(node.get("id") or node.get("paragraph_id") or node.get("table_id") or parent_id)
            txt = node.get("text") or node.get("content") or node.get("caption")
            if isinstance(txt, str) and txt.strip():
                scan_text(nid, txt)
            is_table = bool(node.get("headers") or node.get("rows") or node.get("table") or (nid and nid in required_ids))
            if is_table and (nid or node.get("rows") or node.get("headers") or node.get("table")):
                tbl_data = node.get("table") if isinstance(node.get("table"), dict) else node
                found_tables.append({
                    "table_id": nid or f"TBL-{len(found_tables) + 1}",
                    "caption": str(node.get("caption") or tbl_data.get("caption") or ""),
                    "headers": tbl_data.get("headers", []),
                    "rows": tbl_data.get("rows", []),
                    "footnotes": tbl_data.get("footnotes", node.get("footnotes", "")),
                    "raw_text": str(txt or ""),
                    "in_required_scope": nid in required_ids,
                })
            for k, v in node.items():
                if k not in ("rows", "headers"):
                    walk(v, nid)
        elif isinstance(node, list):
            for item in node:
                walk(item, parent_id)
        elif isinstance(node, str) and node.strip():
            scan_text(parent_id, node)

    walk(material_obj)
    return found_tables, captions_in_text, figure_context_bindings


def extract_xml_and_delimited_tables(input_dir: Path, required_ids: set[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    tables: list[dict[str, Any]] = []
    bindings: list[dict[str, Any]] = []
    for fpath in iter_input_files(input_dir):
        suf = fpath.suffix.lower()
        if suf == ".xml":
            try:
                root = ET.parse(fpath).getroot()
            except Exception:
                continue
            for el in root.iter():
                lt = el.tag.split("}", 1)[-1]
                if lt in ("fig", "p", "caption"):
                    txt = re.sub(r"\s+", " ", "".join(el.itertext())).strip()
                    if txt and (lt == "fig" or FIG_REF_RE.search(txt)):
                        bindings.append({
                            "location_id": f"{fpath.name}#{el.attrib.get('id', lt)}",
                            "figure_refs": sorted(set(FIG_REF_RE.findall(txt))),
                            "sample_sizes_detected": SAMPLE_N_RE.findall(txt),
                            "error_bar_terms_detected": extract_positive_err_terms(txt),
                            "negated_error_bars": has_negated_error_bars(txt),
                            "p_values_detected": PVAL_RE.findall(txt),
                            "excerpt": txt[:400],
                        })
                elif lt == "table-wrap":
                    tid = el.attrib.get("id") or f"{fpath.name}-tbl-{len(tables) + 1}"
                    cap = ""
                    rows: list[list[str]] = []
                    for sub in el.iter():
                        slt = sub.tag.split("}", 1)[-1]
                        if slt == "caption" and not cap:
                            cap = re.sub(r"\s+", " ", "".join(sub.itertext())).strip()
                        elif slt == "tr":
                            cells = [re.sub(r"\s+", " ", "".join(c.itertext())).strip() for c in sub if c.tag.split("}", 1)[-1] in ("th", "td")]
                            if cells:
                                rows.append(cells)
                    if rows:
                        tables.append({"table_id": tid, "caption": cap, "headers": rows[0], "rows": rows[1:], "raw_text": cap, "in_required_scope": tid in required_ids})
        elif suf in (".csv", ".tsv"):
            delim = "\t" if suf == ".tsv" else ","
            try:
                with fpath.open("r", encoding="utf-8", errors="replace", newline="") as f:
                    rows = [[c.strip() for c in r] for r in csv.reader(f, delimiter=delim) if any(c.strip() for c in r)]
                if rows:
                    tid = fpath.stem
                    tables.append({"table_id": tid, "caption": "", "headers": rows[0], "rows": rows[1:], "raw_text": "", "in_required_scope": tid in required_ids})
            except Exception:
                continue
    return tables, bindings


def inspect_scope(input_dir: Path, crop_dir: Path | None = None) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    scope = case_data.get("organizer_supplied_scope", {})
    req_imgs = scope.get("required_actual_image_files", [])
    req_tbl_ids = [str(x) for x in scope.get("required_literal_source_table_ids", [])]

    images_audit: list[dict[str, Any]] = []
    provided_fig_nums: set[str] = set()
    for item in req_imgs if isinstance(req_imgs, list) else []:
        rel = str(item.get("file") or "")
        expected_sha = str(item.get("sha256") or "")
        img_path = input_dir / rel
        meta = probe_image_metadata(img_path, crop_dir=crop_dir)
        meta["file"] = rel
        meta["expected_sha256"] = expected_sha
        meta["sha256_match"] = (not expected_sha) or (meta.get("sha256") == expected_sha)
        images_audit.append(meta)
        m = re.search(r"fig(?:ure)?[-_ ]*(\d+)", rel, re.I)
        if m:
            provided_fig_nums.add(m.group(1))

    known_rels = {i["file"] for i in images_audit}
    for p in iter_input_files(input_dir):
        if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".svg"):
            rel = p.relative_to(input_dir).as_posix()
            if rel not in known_rels:
                meta = probe_image_metadata(p, crop_dir=crop_dir)
                meta["file"] = rel
                meta["expected_sha256"] = ""
                meta["sha256_match"] = True
                images_audit.append(meta)
                m = re.search(r"fig(?:ure)?[-_ ]*(\d+)", rel, re.I)
                if m:
                    provided_fig_nums.add(m.group(1))

    mat_path = input_dir / "material.json"
    mat_obj = json.loads(mat_path.read_text(encoding="utf-8")) if mat_path.exists() else {}
    tables_found, captions_found, bindings = extract_material_items(mat_obj, set(req_tbl_ids))
    extra_tables, xml_bindings = extract_xml_and_delimited_tables(input_dir, set(req_tbl_ids))
    tables_found.extend(extra_tables)
    bindings.extend(xml_bindings)

    # Also scan markdown/txt files for figure context bindings if present
    for p in iter_input_files(input_dir):
        if p.suffix.lower() in (".md", ".txt") and p.name != "task.md":
            txt = p.read_text(encoding="utf-8", errors="replace")
            _, md_caps, md_binds = extract_material_items({"id": p.name, "text": txt}, set(req_tbl_ids))
            for c in md_caps:
                if c not in captions_found:
                    captions_found.append(c)
            bindings.extend(md_binds)

    unprovided_captions: list[str] = []
    for cap in captions_found:
        m = re.search(r"(\d+)", cap)
        if m and m.group(1) not in provided_fig_nums:
            unprovided_captions.append(cap)

    per_fig_err_terms: dict[str, list[str]] = {}
    unbound_err_terms: list[str] = []
    per_fig_neg_err: dict[str, bool] = {}
    unbound_neg_err = False
    for b in bindings:
        terms = b.get("error_bar_terms_detected") or []
        neg = bool(b.get("negated_error_bars"))
        refs = b.get("figure_refs") or []
        if refs:
            for ref in refs:
                rm = re.search(r"(\d+)", str(ref))
                if rm:
                    if terms:
                        per_fig_err_terms.setdefault(rm.group(1), []).extend(terms)
                    if neg:
                        per_fig_neg_err[rm.group(1)] = True
        else:
            unbound_err_terms.extend(terms)
            unbound_neg_err = unbound_neg_err or neg
    uncertainties: list[dict[str, str]] = []
    has_blocking_issue = False

    for im in images_audit:
        fname = im.get("file", "")
        fm = re.search(r"fig(?:ure)?[-_ ]*(\d+)", fname, re.I)
        fig_num = fm.group(1) if fm else ""
        fig_ctx_err_terms = per_fig_err_terms.get(fig_num, []) if fig_num else []
        fig_ctx_neg_err = per_fig_neg_err.get(fig_num, False) if fig_num else False
        if not fig_ctx_err_terms and len(images_audit) == 1:
            fig_ctx_err_terms = unbound_err_terms
        if not fig_ctx_neg_err and len(images_audit) == 1:
            fig_ctx_neg_err = unbound_neg_err
        if not im.get("exists") or not im.get("readable"):
            has_blocking_issue = True
            uncertainties.append({"issue_type": "corrupt_or_missing_image", "description": f"Provided image {fname} is missing or unreadable."})
            continue
        if not im.get("sha256_match"):
            has_blocking_issue = True
            uncertainties.append({"issue_type": "sha256_mismatch", "description": f"SHA-256 mismatch for {fname}."})
        pub = im.get("pixel_uncertainty_bound", {})
        if pub.get("is_low_res_or_blurry"):
            has_blocking_issue = True
            uncertainties.append({"issue_type": "low_resolution_or_blurry_raster", "description": f"{fname} is low-resolution/blurry (px_err={pub.get('px_err')}); restricting precision."})
        svg_a = im.get("svg_analysis")
        if isinstance(svg_a, dict) and svg_a.get("axes_and_units", {}).get("applicable"):
            ax_u = svg_a["axes_and_units"]
            for axk in ("x_axis", "y_axis"):
                if ax_u.get(axk, {}).get("unit") == "unit_not_reported":
                    has_blocking_issue = True
                    uncertainties.append({"issue_type": "unit_not_reported", "description": f"{fname} {axk} lacks an explicit unit label."})
            if svg_a.get("error_bars") and svg_a.get("error_bar_definition") == "unreported" and not fig_ctx_err_terms:
                has_blocking_issue = True
                uncertainties.append({"issue_type": "error_definition_unreported", "description": f"{fname} contains error bars without SD/SEM/CI definition."})
        if fig_ctx_neg_err and not fig_ctx_err_terms and not (isinstance(svg_a, dict) and svg_a.get("error_bars")):
            has_blocking_issue = True
            uncertainties.append({"issue_type": "error_bars_not_plotted", "description": f"{fname} explicitly notes no error bars plotted / SD omitted; dispersion cannot be digitized."})

    seen_tbl_ids = {t.get("table_id") for t in tables_found}
    missing_req_tbls = [tid for tid in req_tbl_ids if tid not in seen_tbl_ids]
    if missing_req_tbls:
        has_blocking_issue = True
        uncertainties.append({"issue_type": "missing_required_table", "description": f"Missing required source tables: {missing_req_tbls}"})

    if not images_audit and not tables_found:
        has_blocking_issue = True
        uncertainties.append({"issue_type": "no_readable_figures_or_tables", "description": "No readable figures or literal tables found in input."})

    if not req_imgs:
        for uc in unprovided_captions:
            uncertainties.append({"issue_type": "unprovided_figure_pixels", "description": f"{uc} referenced in text without provided image pixels."})

    status = "partial" if has_blocking_issue else "success"
    return {
        "case_id": str(case_data.get("case_id") or ""),
        "status": status,
        "input_dir": str(input_dir),
        "has_case_json": case_path.exists(),
        "output_contract": case_data.get("output_contract", {}),
        "required_actual_image_files": images_audit,
        "required_literal_source_table_ids": req_tbl_ids,
        "extracted_literal_tables": tables_found,
        "figure_context_bindings": bindings,
        "captions_detected_in_material": captions_found,
        "unprovided_caption_only_figures": unprovided_captions,
        "uncertainties": uncertainties,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect figure scope, SVG/raster structure, bindings, and literal tables (V3).")
    ap.add_argument("--input-dir", type=Path, default=None)
    ap.add_argument("--case-json", type=Path, default=None)
    ap.add_argument("--crop-dir", type=Path, default=None, help="Optional work dir for diagnostic crops (never /app/output)")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--md-out", type=Path, default=None)
    args = ap.parse_args()

    in_dir = discover_input_dir(args.input_dir, args.case_json)
    wdir = default_work_dir()
    out_path = args.out or (wdir / "figure_scope_inventory.json")
    md_path = args.md_out or (wdir / "figure_scope_inventory.md")
    crop_dir = args.crop_dir or (out_path.parent / "figure_crops")

    payload = inspect_scope(in_dir, crop_dir=crop_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [f"# Figure & Table Scope Inventory (`case_id={payload['case_id']}`)", ""]
    lines.append(f"- Input dir: `{in_dir}` | status: `{payload['status']}`")
    lines.append(f"- Images: {len(payload['required_actual_image_files'])}, Tables: {len(payload['extracted_literal_tables'])}")
    lines.append(f"- Caption/legend/n/error-bar bindings: {len(payload['figure_context_bindings'])}")
    lines.append(f"- Unprovided caption-only figure gaps: {payload['unprovided_caption_only_figures']}")
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(json.dumps({
        "case_id": payload["case_id"],
        "status": payload["status"],
        "images": len(payload["required_actual_image_files"]),
        "tables": len(payload["extracted_literal_tables"]),
        "bindings": len(payload["figure_context_bindings"]),
        "unprovided_gaps": payload["unprovided_caption_only_figures"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
