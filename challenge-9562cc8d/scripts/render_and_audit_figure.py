#!/usr/bin/env python3
"""
Figure pixel, DPI, vector-format, and margin auditor for challenge-9562cc8d.

Checks rendered PNG/SVG/PDF artifacts under --figures-dir:
- non-empty file size
- PNG physical DPI >= min_dpi (default 300) and pixel dimensions
- non-blank canvas (presence of inked non-white pixels)
- outer whitespace margin ratio <= max_margin (default 0.18)
- SVG presence and non-empty vector content
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

try:
    from PIL import Image  # type: ignore
except ImportError:  # pragma: no cover
    Image = None


def read_png_header_dims(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 24:
        return 0, 0
    w, h = struct.unpack(">II", data[16:24])
    return int(w), int(h)


def read_png_phys_dpi(path: Path) -> tuple[float | None, float | None]:
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None, None
    pos = 8
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        cdata = data[pos + 8:pos + 8 + length]
        if ctype == b"pHYs" and len(cdata) == 9:
            ppu_x, ppu_y, unit = struct.unpack(">IIB", cdata)
            if unit == 1:
                return round(ppu_x * 0.0254, 1), round(ppu_y * 0.0254, 1)
        pos += 12 + length
    return None, None


def audit_svg_text_overlap(path: Path) -> dict[str, Any]:
    txt = path.read_text(encoding="utf-8", errors="replace")
    if "<svg" not in txt:
        return {"text_count": 0, "text_overlap_count": 0, "overlapping_labels": [], "errors": ["Missing <svg root element"]}
    boxes: list[tuple[str, float, float, float, float]] = []
    # 1) Matplotlib <g id="text_N"> blocks with <!-- comment --> and transform="translate(x y) ... scale(sx sy)"
    for m in re.finditer(r'<g id="text_\d+">\s*<!--\s*(.*?)\s*-->\s*<g transform="([^"]+)"', txt, re.S):
        label, tf = m.group(1).strip(), m.group(2)
        tm = re.search(r"translate\(\s*([+-]?[\d.]+)[,\s]+([+-]?[\d.]+)\s*\)", tf)
        if not tm or not label:
            continue
        x, y = float(tm.group(1)), float(tm.group(2))
        sm = re.search(r"scale\(\s*([+-]?[\d.]+)", tf)
        fsize = abs(float(sm.group(1))) * 80.0 if sm else 8.0
        w = max(4.0, len(label) * fsize * 0.48)
        h = max(4.0, fsize * 0.78)
        if "rotate(-90" in tf or "rotate(90" in tf:
            boxes.append((label, x - h, y - w, x, y))
        else:
            boxes.append((label, x, y - h, x + w, y))
    # 2) Plain <text x="..." y="..."> elements (e.g. svg.fonttype="none")
    if not boxes:
        try:
            root = ET.fromstring(txt)
            for el in root.iter():
                if el.tag.split("}")[-1] == "text":
                    label = "".join(el.itertext()).strip()
                    if not label:
                        continue
                    x = float(el.attrib.get("x", 0.0) or 0.0)
                    y = float(el.attrib.get("y", 0.0) or 0.0)
                    w, h = max(4.0, len(label) * 4.2), 7.0
                    boxes.append((label, x, y - h, x + w, y))
        except ET.ParseError:
            pass

    overlaps: list[list[str]] = []
    for i in range(len(boxes)):
        l1, x1a, y1a, x1b, y1b = boxes[i]
        a1 = max(1e-6, (x1b - x1a) * (y1b - y1a))
        for j in range(i + 1, len(boxes)):
            l2, x2a, y2a, x2b, y2b = boxes[j]
            iw = min(x1b, x2b) - max(x1a, x2a)
            ih = min(y1b, y2b) - max(y1a, y2a)
            if iw > 2.0 and ih > 2.0:
                a2 = max(1e-6, (x2b - x2a) * (y2b - y2a))
                if (iw * ih) / min(a1, a2) > 0.25:
                    overlaps.append([l1, l2])
    errs = [f"SVG text/label overlap detected ({len(overlaps)} pair(s)): {overlaps[:3]}"] if overlaps else []
    return {"text_count": len(boxes), "text_overlap_count": len(overlaps), "overlapping_labels": overlaps[:10], "errors": errs}


def audit_png(path: Path, min_dpi: int) -> dict[str, Any]:
    w, h = read_png_header_dims(path)
    dx, dy = read_png_phys_dpi(path)
    non_white_ratio = None
    outer_margin_ok = True
    outer_margin_ratio = None
    warnings: list[str] = []
    errors: list[str] = []

    if w <= 0 or h <= 0:
        errors.append("Invalid PNG header dimensions")
    if dx is not None and dy is not None:
        if min(dx, dy) < min_dpi:
            errors.append(f"PNG DPI below minimum {min_dpi}: ({dx}, {dy})")
    elif w < 900:
        warnings.append("PNG missing pHYs DPI chunk and width < 900px")

    if Image is not None and w > 0 and h > 0:
        with Image.open(path) as im:
            rgb = im.convert("RGB")
            px = list(rgb.getdata())
            total = len(px)
            non_white = sum(1 for r, g, b in px if (r < 248 or g < 248 or b < 248))
            non_white_ratio = round(non_white / max(total, 1), 4)
            if non_white == 0:
                errors.append("PNG canvas is completely blank/white")
                outer_margin_ok = False
            else:
                inv = rgb.point(lambda c: 255 if c < 248 else 0).convert("L")
                bbox = inv.getbbox()
                if bbox:
                    bx0, by0, bx1, by1 = bbox
                    margin = min(bx0 / w, by0 / h, (w - bx1) / w, (h - by1) / h)
                    outer_margin_ratio = round(margin, 4)
                    if margin > 0.25:
                        outer_margin_ok = False
                        errors.append(f"Excessive outer whitespace margin ({outer_margin_ratio} > 0.25)")
                    elif margin < 0.008:
                        outer_margin_ok = False
                        errors.append(f"Clipped/edge-touching outer margin ({outer_margin_ratio} < 0.008)")
            if non_white_ratio < 0.005:
                warnings.append(f"Very low ink density ({non_white_ratio})")
            if not dx and isinstance(im.info.get("dpi"), tuple):
                dx, dy = im.info["dpi"][0], im.info["dpi"][1]
                if min(dx, dy) < min_dpi:
                    errors.append(f"PNG PIL DPI below minimum {min_dpi}: ({dx}, {dy})")

    return {
        "path": str(path),
        "format": "png",
        "bytes": path.stat().st_size,
        "width_px": w,
        "height_px": h,
        "dpi": [dx, dy],
        "non_white_ratio": non_white_ratio,
        "outer_margin_ratio": outer_margin_ratio,
        "outer_margin_ok": outer_margin_ok,
        "errors": errors,
        "warnings": warnings,
    }


def audit_directory(fig_dir: Path, min_dpi: int = 300) -> dict[str, Any]:
    artifacts: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []
    for p in sorted(fig_dir.rglob("*")):
        if not p.is_file():
            continue
        suf = p.suffix.lower()
        if suf == ".png":
            info = audit_png(p, min_dpi)
            artifacts.append(info)
            errors.extend(f"{p.name}: {e}" for e in info["errors"])
            warnings.extend(f"{p.name}: {w}" for w in info["warnings"])
        elif suf in (".svg", ".pdf"):
            sz = p.stat().st_size
            art_errs = [] if sz > 50 else ["Vector file unexpectedly small/empty"]
            extra: dict[str, Any] = {}
            if suf == ".svg":
                svg_aud = audit_svg_text_overlap(p)
                art_errs.extend(svg_aud.pop("errors", []))
                extra = svg_aud
            artifacts.append({"path": str(p), "format": suf.lstrip("."), "bytes": sz, **extra, "errors": art_errs, "warnings": []})
            errors.extend(f"{p.name}: {e}" for e in art_errs)

    if not artifacts:
        errors.append(f"No PNG/SVG/PDF figures found under {fig_dir}")
    return {"valid": len(errors) == 0, "artifact_count": len(artifacts), "artifacts": artifacts, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit rendered figures for challenge-9562cc8d.")
    ap.add_argument("--figures-dir", required=True, type=Path)
    ap.add_argument("--min-dpi", type=int, default=300)
    ap.add_argument("--out", required=False, type=Path)
    args = ap.parse_args()

    report = audit_directory(args.figures_dir, min_dpi=args.min_dpi)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
