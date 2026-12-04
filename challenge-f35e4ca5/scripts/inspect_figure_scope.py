#!/usr/bin/env python3
"""
Scope, image SHA-256, dimension, and literal source-table inspector for
challenge-f35e4ca5 (Reading 02 | Scientific Figure & Table Parsing).

Zero-dependency stdlib core with optional Pillow image dimension/DPI/color stats.
Inventories /input/case.json, task.md, material.json, and required_actual_image_files,
extracts literal tables matching required_literal_source_table_ids, and detects
unprovided caption-only figures mentioned in paper text.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
from pathlib import Path
from typing import Any

try:
    from PIL import Image  # type: ignore
except ImportError:  # pragma: no cover
    Image = None

FIG_CAPTION_RE = re.compile(r"\b(?:Fig(?:ure)?\.?\s*\d+[A-Za-z]?)\b")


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
    if Image is not None:
        try:
            with Image.open(path) as im:
                info["width_px"], info["height_px"] = im.size
                info["mode"] = im.mode
                info["format"] = im.format
                if isinstance(im.info.get("dpi"), tuple):
                    info["dpi"] = [round(float(im.info["dpi"][0]), 1), round(float(im.info["dpi"][1]), 1)]
                return info
        except Exception:
            pass
    # PNG header fallback
    data = path.read_bytes()[:32]
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        info["width_px"], info["height_px"] = int(w), int(h)
        info["format"] = "PNG"
    return info


def extract_material_items(material_obj: Any, required_ids: set[str]) -> tuple[list[dict[str, Any]], list[str]]:
    found_tables: list[dict[str, Any]] = []
    captions_in_text: list[str] = []

    def walk(node: Any, parent_id: str = "") -> None:
        if isinstance(node, dict):
            nid = str(node.get("id") or node.get("paragraph_id") or node.get("table_id") or parent_id)
            txt = node.get("text") or node.get("content") or node.get("caption")
            if isinstance(txt, str):
                for m in FIG_CAPTION_RE.findall(txt):
                    if m not in captions_in_text:
                        captions_in_text.append(m)
            is_table = bool(node.get("headers") or node.get("rows") or node.get("table") or nid in required_ids)
            if is_table and (nid or node.get("rows") or node.get("headers") or node.get("table")):
                tbl_data = node.get("table") if isinstance(node.get("table"), dict) else node
                found_tables.append({
                    "table_id": nid or f"TBL-{len(found_tables)+1}",
                    "caption": str(node.get("caption") or tbl_data.get("caption") or ""),
                    "headers": tbl_data.get("headers", []),
                    "rows": tbl_data.get("rows", []),
                    "raw_text": str(txt or ""),
                    "in_required_scope": nid in required_ids,
                })
            for k, v in node.items():
                if k not in ("rows", "headers"):
                    walk(v, nid)
        elif isinstance(node, list):
            for item in node:
                walk(item, parent_id)
        elif isinstance(node, str):
            for m in FIG_CAPTION_RE.findall(node):
                if m not in captions_in_text:
                    captions_in_text.append(m)

    walk(material_obj)
    return found_tables, captions_in_text


def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect figure scope and literal source tables for challenge-f35e4ca5.")
    ap.add_argument("--input-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--md-out", required=False, type=Path)
    args = ap.parse_args()

    case_path = args.input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    scope = case_data.get("organizer_supplied_scope", {})
    req_imgs = scope.get("required_actual_image_files", [])
    req_tbl_ids = [str(x) for x in scope.get("required_literal_source_table_ids", [])]

    images_audit: list[dict[str, Any]] = []
    provided_fig_nums: set[str] = set()
    for item in req_imgs if isinstance(req_imgs, list) else []:
        rel = str(item.get("file") or "")
        expected_sha = str(item.get("sha256") or "")
        img_path = args.input_dir / rel
        meta = probe_image_metadata(img_path)
        meta["file"] = rel
        meta["expected_sha256"] = expected_sha
        meta["sha256_match"] = (not expected_sha) or (meta.get("sha256") == expected_sha)
        images_audit.append(meta)
        m = re.search(r"fig(?:ure)?[-_ ]*(\d+)", rel, re.I)
        if m:
            provided_fig_nums.add(m.group(1))

    # Also list any unreferenced image files in /input
    known_rels = {i["file"] for i in images_audit}
    for p in sorted(args.input_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"):
            rel = p.relative_to(args.input_dir).as_posix()
            if rel not in known_rels:
                meta = probe_image_metadata(p)
                meta["file"] = rel
                meta["expected_sha256"] = ""
                meta["sha256_match"] = True
                images_audit.append(meta)

    mat_path = args.input_dir / "material.json"
    mat_obj = json.loads(mat_path.read_text(encoding="utf-8")) if mat_path.exists() else {}
    tables_found, captions_found = extract_material_items(mat_obj, set(req_tbl_ids))

    unprovided_captions: list[str] = []
    for cap in captions_found:
        m = re.search(r"(\d+)", cap)
        if m and m.group(1) not in provided_fig_nums:
            unprovided_captions.append(cap)

    payload = {
        "case_id": case_data.get("case_id", ""),
        "output_contract": case_data.get("output_contract", {}),
        "required_actual_image_files": images_audit,
        "required_literal_source_table_ids": req_tbl_ids,
        "extracted_literal_tables": tables_found,
        "captions_detected_in_material": captions_found,
        "unprovided_caption_only_figures": unprovided_captions,
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.md_out:
        lines = [f"# Figure & Table Scope Inventory (`case_id={payload['case_id']}`)", ""]
        lines.append(f"- Required images: {len(images_audit)}, Required table IDs: {req_tbl_ids}")
        lines.append(f"- Unprovided caption-only figure gaps: {unprovided_captions}")
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text("\n".join(lines), encoding="utf-8")

    print(f"Inspected {len(images_audit)} image(s) and {len(tables_found)} table(s) for case_id={payload['case_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
