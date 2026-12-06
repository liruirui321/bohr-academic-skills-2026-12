#!/usr/bin/env python3
"""
Figure pixel, DPI, grayscale/CVD contrast, margin, and vector/font auditor
for challenge-9562cc8d.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import struct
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


def _luminance(r: float, g: float, b: float) -> float:
    return (0.299 * r + 0.587 * g + 0.114 * b) * (100.0 / 255.0)


def _deuteranopia_rgb(r: float, g: float, b: float) -> tuple[float, float, float]:
    dr = 0.625 * r + 0.375 * g
    dg = 0.700 * r + 0.300 * g
    db = 0.300 * g + 0.700 * b
    return dr, dg, db


def _audit_palette_separation(sampled_rgb: list[tuple[int, int, int]]) -> dict[str, Any]:
    """Check grayscale luminance & deuteranopia separation across distinct chromatic clusters."""
    # Quantize to 16-level buckets to discover distinct non-neutral series colors cleanly
    buckets: dict[tuple[int, int, int], list[tuple[int, int, int]]] = {}
    for r, g, b in sampled_rgb:
        if max(r, g, b) > 245 and min(r, g, b) > 235:
            continue
        if max(r, g, b) - min(r, g, b) < 28:  # skip neutral black/gray ink
            continue
        key = (r // 24, g // 24, b // 24)
        buckets.setdefault(key, []).append((r, g, b))

    # Keep top distinct saturated clusters (>= 5 sampled pixels)
    centers: list[tuple[float, float, float]] = []
    for pts in sorted(buckets.values(), key=len, reverse=True):
        if len(pts) < 4:
            continue
        cr = sum(p[0] for p in pts) / len(pts)
        cg = sum(p[1] for p in pts) / len(pts)
        cb = sum(p[2] for p in pts) / len(pts)
        if all(math.dist((cr, cg, cb), c) > 38.0 for c in centers):
            centers.append((cr, cg, cb))
        if len(centers) >= 6:
            break

    if len(centers) < 2:
        return {"chromatic_clusters": len(centers), "min_gray_delta_l": None, "min_cvd_dist": None, "grayscale_distinguishable": True, "cvd_safe_ok": True}

    min_dl = min(abs(_luminance(*centers[i]) - _luminance(*centers[j])) for i in range(len(centers)) for j in range(i + 1, len(centers)))
    min_cvd = min(math.dist(_deuteranopia_rgb(*centers[i]), _deuteranopia_rgb(*centers[j])) for i in range(len(centers)) for j in range(i + 1, len(centers)))
    return {
        "chromatic_clusters": len(centers),
        "min_gray_delta_l": round(min_dl, 2),
        "min_cvd_dist": round(min_cvd, 2),
        "grayscale_distinguishable": bool(min_dl >= 8.0),
        "cvd_safe_ok": bool(min_cvd >= 22.0),
    }


def audit_png(path: Path, min_dpi: int) -> dict[str, Any]:
    w, h = read_png_header_dims(path)
    dx, dy = read_png_phys_dpi(path)
    non_white_ratio = None
    outer_margin_ok = True
    palette_audit: dict[str, Any] = {}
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
            # Downsample stride on large hi-res PNGs so pixel + palette check runs in <50ms
            stride = max(1, (w * h) // 120000)
            px = list(rgb.getdata())[::stride]
            total = len(px)
            non_white = sum(1 for r, g, b in px if (r < 248 or g < 248 or b < 248))
            non_white_ratio = round(non_white / max(total, 1), 4)
            if non_white == 0:
                errors.append("PNG canvas is completely blank/white")
            elif non_white_ratio < 0.005:
                warnings.append(f"Very low ink density ({non_white_ratio})")

            # Bounding box margin / clipping check on resized thumbnail
            tw, th = min(w, 400), max(1, int(round(h * min(w, 400) / max(w, 1))))
            thumb = rgb.resize((tw, th))
            tpx = thumb.load()
            min_x, max_x, min_y, max_y = tw, -1, th, -1
            for yy in range(th):
                for xx in range(tw):
                    r, g, b = tpx[xx, yy]
                    if r < 245 or g < 245 or b < 245:
                        if xx < min_x: min_x = xx
                        if xx > max_x: max_x = xx
                        if yy < min_y: min_y = yy
                        if yy > max_y: max_y = yy
            if max_x >= 0:
                margins = [min_x / tw, (tw - 1 - max_x) / tw, min_y / th, (th - 1 - max_y) / th]
                if max(margins) > 0.28:
                    outer_margin_ok = False
                    warnings.append(f"Excessive outer whitespace margin (max={max(margins):.2f})")

            palette_audit = _audit_palette_separation(px)
            if not palette_audit.get("grayscale_distinguishable", True):
                warnings.append(f"Low grayscale luminance separation across series (min ΔL*={palette_audit.get('min_gray_delta_l')})")
            if not palette_audit.get("cvd_safe_ok", True):
                warnings.append(f"Low deuteranopia separation across series (min dist={palette_audit.get('min_cvd_dist')})")

            if dx is None and isinstance(im.info.get("dpi"), tuple):
                dx, dy = float(im.info["dpi"][0]), float(im.info["dpi"][1])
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
        "outer_margin_ok": outer_margin_ok,
        "palette_audit": palette_audit,
        "errors": errors,
        "warnings": warnings,
    }


def audit_vector(path: Path) -> dict[str, Any]:
    sz = path.stat().st_size
    suf = path.suffix.lower()
    art_errs: list[str] = []
    art_warns: list[str] = []
    font_embedded = None
    width_mm = None

    if sz <= 50:
        art_errs.append("Vector file unexpectedly small/empty")
    if suf == ".svg":
        txt = path.read_text(encoding="utf-8", errors="replace")
        if "<svg" not in txt:
            art_errs.append("Missing <svg root element")
        m_w = re.search(r'\bwidth=["\']([0-9.]+)\s*(pt|mm|in|px)?["\']', txt)
        if m_w:
            val, unit = float(m_w.group(1)), (m_w.group(2) or "pt")
            width_mm = round(val if unit == "mm" else val * 25.4 if unit == "in" else val * 25.4 / 72.0 if unit == "pt" else val * 25.4 / 96.0, 1)
        has_paths = "<path" in txt or "<g id=\"text" in txt
        has_text = "<text" in txt
        if has_text and "<font-face" not in txt and "<style" not in txt:
            font_embedded = False
            art_warns.append("SVG contains live <text> without embedded @font-face (use svg.fonttype='path' for portability)")
        elif has_paths:
            font_embedded = True
    elif suf == ".pdf":
        raw = path.read_bytes()
        has_desc = b"/FontDescriptor" in raw
        has_text_stream = b"/Font" in raw
        font_embedded = bool(has_desc or not has_text_stream)
        if has_text_stream and not has_desc:
            art_warns.append("PDF references /Font without /FontDescriptor (check pdf.fonttype=42)")

    return {
        "path": str(path),
        "format": suf.lstrip("."),
        "bytes": sz,
        "width_mm": width_mm,
        "font_embedded": font_embedded,
        "errors": art_errs,
        "warnings": art_warns,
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
            info = audit_vector(p)
            artifacts.append(info)
            errors.extend(f"{p.name}: {e}" for e in info["errors"])
            warnings.extend(f"{p.name}: {w}" for w in info["warnings"])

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
