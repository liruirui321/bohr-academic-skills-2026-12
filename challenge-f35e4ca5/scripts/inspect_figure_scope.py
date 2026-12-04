#!/usr/bin/env python3
"""
Multi-source figure scope, caption/legend/error-bar binder, and literal table
inspector (V2) for challenge-f35e4ca5 (Reading 02 | Scientific Figure & Table Parsing).

Auto-discovers /input, /app/input, ./input, or cwd (works with or without case.json).
Inventories required_actual_image_files (SHA-256, dimensions, color/grayscale),
extracts literal tables from material.json / XML / CSV verbatim, binds captions,
panel labels, sample sizes (n=...), error bar types (SD/SEM/CI), and p-values
from text, and separates unprovided caption-only figure gaps.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

try:
    from PIL import Image  # type: ignore
except ImportError:  # pragma: no cover
    Image = None

FIG_REF_RE = re.compile(r"\b(Fig(?:ure)?\.?\s*\d+[A-Za-z]?)\b")
SAMPLE_N_RE = re.compile(r"\bn\s*[=≈]\s*\d+(?:\s*[-–,]\s*\d+)*", re.I)
ERR_BAR_RE = re.compile(r"\b(?:SD|S\.D\.|SEM|S\.E\.M\.|standard\s+deviation|standard\s+error|95%\s*CI|confidence\s+interval|IQR)\b", re.I)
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
    """Enumerate input files safely without running rglob over cwd or /app."""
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


def probe_image_metadata(path: Path) -> dict[str, Any]:
    info: dict[str, Any] = {"exists": path.exists(), "bytes": path.stat().st_size if path.exists() else 0}
    if not path.exists():
        return info
    info["sha256"] = file_sha256(path)
    if path.suffix.lower() == ".svg":
        info["format"] = "SVG"
        return info
    if Image is not None:
        try:
            with Image.open(path) as im:
                info["width_px"], info["height_px"] = im.size
                info["mode"] = im.mode
                info["format"] = im.format
                info["is_grayscale"] = im.mode in ("L", "1", "LA")
                if isinstance(im.info.get("dpi"), tuple):
                    info["dpi"] = [round(float(im.info["dpi"][0]), 1), round(float(im.info["dpi"][1]), 1)]
                return info
        except Exception:
            pass
    data = path.read_bytes()[:32]
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        info["width_px"], info["height_px"] = int(w), int(h)
        info["format"] = "PNG"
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
        if refs or re.search(r"\b(?:error\s+bars?|legend|panel)\b", txt, re.I):
            figure_context_bindings.append(
                {
                    "location_id": nid,
                    "figure_refs": sorted(set(refs)),
                    "sample_sizes_detected": SAMPLE_N_RE.findall(txt),
                    "error_bar_terms_detected": ERR_BAR_RE.findall(txt),
                    "p_values_detected": PVAL_RE.findall(txt),
                    "excerpt": re.sub(r"\s+", " ", txt).strip()[:400],
                }
            )

    def walk(node: Any, parent_id: str = "") -> None:
        if isinstance(node, dict):
            nid = str(node.get("id") or node.get("paragraph_id") or node.get("table_id") or parent_id)
            txt = node.get("text") or node.get("content") or node.get("caption")
            if isinstance(txt, str) and txt.strip():
                scan_text(nid, txt)
            is_table = bool(node.get("headers") or node.get("rows") or node.get("table") or (nid and nid in required_ids))
            if is_table and (nid or node.get("rows") or node.get("headers") or node.get("table")):
                tbl_data = node.get("table") if isinstance(node.get("table"), dict) else node
                found_tables.append(
                    {
                        "table_id": nid or f"TBL-{len(found_tables) + 1}",
                        "caption": str(node.get("caption") or tbl_data.get("caption") or ""),
                        "headers": tbl_data.get("headers", []),
                        "rows": tbl_data.get("rows", []),
                        "footnotes": tbl_data.get("footnotes", node.get("footnotes", "")),
                        "raw_text": str(txt or ""),
                        "in_required_scope": nid in required_ids,
                    }
                )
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


def extract_xml_context(input_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    xml_tables: list[dict[str, Any]] = []
    xml_bindings: list[dict[str, Any]] = []
    for xp in [p for p in iter_input_files(input_dir) if p.suffix.lower() == ".xml"]:
        try:
            root = ET.parse(xp).getroot()
        except Exception:
            continue
        for el in root.iter():
            lt = el.tag.split("}", 1)[-1]
            if lt in ("fig", "p", "caption"):
                txt = re.sub(r"\s+", " ", "".join(el.itertext())).strip()
                if txt and (lt == "fig" or FIG_REF_RE.search(txt)):
                    xml_bindings.append(
                        {
                            "location_id": f"{xp.name}#{el.attrib.get('id', lt)}",
                            "figure_refs": sorted(set(FIG_REF_RE.findall(txt))),
                            "sample_sizes_detected": SAMPLE_N_RE.findall(txt),
                            "error_bar_terms_detected": ERR_BAR_RE.findall(txt),
                            "p_values_detected": PVAL_RE.findall(txt),
                            "excerpt": txt[:400],
                        }
                    )
            elif lt == "table-wrap":
                tid = el.attrib.get("id") or f"{xp.name}-tbl-{len(xml_tables) + 1}"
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
                    xml_tables.append({"table_id": tid, "caption": cap, "headers": rows[0], "rows": rows[1:], "raw_text": cap, "in_required_scope": False})
    return xml_tables, xml_bindings


def inspect_scope(input_dir: Path) -> dict[str, Any]:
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
        meta = probe_image_metadata(img_path)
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
                meta = probe_image_metadata(p)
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
    xml_tables, xml_bindings = extract_xml_context(input_dir)
    tables_found.extend(xml_tables)
    bindings.extend(xml_bindings)

    unprovided_captions: list[str] = []
    for cap in captions_found:
        m = re.search(r"(\d+)", cap)
        if m and m.group(1) not in provided_fig_nums:
            unprovided_captions.append(cap)

    return {
        "case_id": str(case_data.get("case_id") or ""),
        "input_dir": str(input_dir),
        "has_case_json": case_path.exists(),
        "output_contract": case_data.get("output_contract", {}),
        "required_actual_image_files": images_audit,
        "required_literal_source_table_ids": req_tbl_ids,
        "extracted_literal_tables": tables_found,
        "figure_context_bindings": bindings,
        "captions_detected_in_material": captions_found,
        "unprovided_caption_only_figures": unprovided_captions,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect figure scope, bindings, and literal tables (V2).")
    ap.add_argument("--input-dir", type=Path, default=None)
    ap.add_argument("--case-json", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--md-out", type=Path, default=None)
    args = ap.parse_args()

    in_dir = discover_input_dir(args.input_dir, args.case_json)
    wdir = default_work_dir()
    out_path = args.out or (wdir / "figure_scope_inventory.json")
    md_path = args.md_out or (wdir / "figure_scope_inventory.md")

    payload = inspect_scope(in_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [f"# Figure & Table Scope Inventory (`case_id={payload['case_id']}`)", ""]
    lines.append(f"- Input dir: `{in_dir}`")
    lines.append(f"- Images: {len(payload['required_actual_image_files'])}, Tables: {len(payload['extracted_literal_tables'])}")
    lines.append(f"- Caption/legend/n/error-bar bindings: {len(payload['figure_context_bindings'])}")
    lines.append(f"- Unprovided caption-only figure gaps: {payload['unprovided_caption_only_figures']}")
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(json.dumps({
        "case_id": payload["case_id"],
        "images": len(payload["required_actual_image_files"]),
        "tables": len(payload["extracted_literal_tables"]),
        "bindings": len(payload["figure_context_bindings"]),
        "unprovided_gaps": payload["unprovided_caption_only_figures"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
