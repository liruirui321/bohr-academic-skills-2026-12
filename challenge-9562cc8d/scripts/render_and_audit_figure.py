#!/usr/bin/env python3
"""
Figure Visual Audit QC (pixel, edge-clipping, whitespace coverage, DPI, vector-format)
for challenge-9562cc8d (V2).

Checks rendered PNG/SVG/PDF artifacts under --out-dir / --figures-dir:
- Critical errors (exit 1): missing figures directory/artifacts, empty/corrupt file,
  blank PNG canvas, or invalid SVG/PDF header.
- Advisory warnings (exit 0): PNG DPI < min_dpi (300), missing pHYs DPI chunk,
  edge ink clipping on outermost 2px border, low ink bounding-box coverage /
  excessive outer whitespace, or SVG missing viewBox / <text>.
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import zlib
from pathlib import Path
from typing import Any

try:
    from PIL import Image, ImageChops  # type: ignore
except ImportError:  # pragma: no cover
    Image = None
    ImageChops = None


def discover_out_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    return Path("/app/output") if Path("/app").exists() else Path("./output")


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


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _pure_png_scan_metrics(path: Path) -> dict[str, Any] | None:
    """Pure-Python fallback pixel auditor for standard 8-bit non-interlaced PNGs."""
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos = 8
    ihdr = None
    idat_chunks: list[bytes] = []
    plte: bytes = b""
    while pos + 12 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        cdata = data[pos + 8:pos + 8 + length]
        if ctype == b"IHDR" and len(cdata) == 13:
            ihdr = struct.unpack(">IIBBBBB", cdata)
        elif ctype == b"PLTE":
            plte = cdata
        elif ctype == b"IDAT":
            idat_chunks.append(cdata)
        elif ctype == b"IEND":
            break
        pos += 12 + length
    if ihdr is None or not idat_chunks:
        return None
    w, h, bit_depth, color_type, _comp, _filt, interlace = ihdr
    if bit_depth != 8 or interlace != 0 or color_type not in (0, 2, 3, 4, 6):
        return None
    bpp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color_type]
    raw = zlib.decompress(b"".join(idat_chunks))
    stride = w * bpp
    if len(raw) < h * (1 + stride):
        return None

    prev_row = bytearray(stride)
    ink_count = 0
    min_x, min_y, max_x, max_y = w, h, -1, -1
    clipped_edges: set[str] = set()

    for y in range(h):
        row_start = y * (1 + stride)
        ftype = raw[row_start]
        row = bytearray(raw[row_start + 1:row_start + 1 + stride])
        if ftype == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                row[i] = (row[i] + prev_row[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((a + prev_row[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev_row[i]
                c = prev_row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + _paeth(a, b, c)) & 0xFF
        prev_row = row

        for x in range(w):
            idx = x * bpp
            if color_type == 0:
                r = g = b = row[idx]
                a = 255
            elif color_type == 2:
                r, g, b = row[idx], row[idx + 1], row[idx + 2]
                a = 255
            elif color_type == 3:
                pidx = row[idx] * 3
                if pidx + 2 < len(plte):
                    r, g, b = plte[pidx], plte[pidx + 1], plte[pidx + 2]
                else:
                    r = g = b = 255
                a = 255
            elif color_type == 4:
                r = g = b = row[idx]
                a = row[idx + 1]
            else:
                r, g, b, a = row[idx], row[idx + 1], row[idx + 2], row[idx + 3]

            if a > 10 and (r < 248 or g < 248 or b < 248):
                ink_count += 1
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
                if y < 2:
                    clipped_edges.add("top")
                if y >= h - 2:
                    clipped_edges.add("bottom")
                if x < 2:
                    clipped_edges.add("left")
                if x >= w - 2:
                    clipped_edges.add("right")

    return _finalize_pixel_metrics(w, h, ink_count, min_x, min_y, max_x, max_y, sorted(clipped_edges))


def _pil_scan_metrics(im: Any, w: int, h: int) -> dict[str, Any]:
    """Fast C-level PIL pixel scan for ink bbox, edge clipping, and coverage."""
    rgba = im.convert("RGBA")
    bg = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    comp = Image.alpha_composite(bg, rgba).convert("RGB")
    gray = comp.convert("L")
    # Ink mask: 255 where gray < 248 else 0
    ink_mask = gray.point(lambda v: 255 if v < 248 else 0)
    bbox = ink_mask.getbbox()
    if bbox is None:
        return _finalize_pixel_metrics(w, h, 0, w, h, -1, -1, [])

    min_x, min_y, max_x_ex, max_y_ex = bbox
    hist = ink_mask.histogram()
    ink_count = hist[255] if len(hist) > 255 else 0

    clipped_edges: list[str] = []
    if w >= 4 and h >= 4:
        if ink_mask.crop((0, 0, w, 2)).getbbox() is not None:
            clipped_edges.append("top")
        if ink_mask.crop((0, h - 2, w, h)).getbbox() is not None:
            clipped_edges.append("bottom")
        if ink_mask.crop((0, 0, 2, h)).getbbox() is not None:
            clipped_edges.append("left")
        if ink_mask.crop((w - 2, 0, w, h)).getbbox() is not None:
            clipped_edges.append("right")

    return _finalize_pixel_metrics(
        w, h, ink_count, min_x, min_y, max_x_ex - 1, max_y_ex - 1, clipped_edges
    )


def _finalize_pixel_metrics(
    w: int,
    h: int,
    ink_count: int,
    min_x: int,
    min_y: int,
    max_x: int,
    max_y: int,
    clipped_edges: list[str],
) -> dict[str, Any]:
    total = max(w * h, 1)
    non_white_ratio = round(ink_count / total, 4)
    if ink_count == 0 or max_x < min_x or max_y < min_y:
        return {
            "non_white_ratio": 0.0,
            "ink_bbox": None,
            "bbox_coverage_ratio": 0.0,
            "outer_margins": {"left": 1.0, "right": 1.0, "top": 1.0, "bottom": 1.0},
            "edge_clipped_2px": [],
        }
    bbox_w = max_x - min_x + 1
    bbox_h = max_y - min_y + 1
    bbox_cov = round((bbox_w * bbox_h) / total, 4)
    margins = {
        "left": round(min_x / w, 4),
        "right": round((w - 1 - max_x) / w, 4),
        "top": round(min_y / h, 4),
        "bottom": round((h - 1 - max_y) / h, 4),
    }
    return {
        "non_white_ratio": non_white_ratio,
        "ink_bbox": [min_x, min_y, max_x, max_y],
        "bbox_coverage_ratio": bbox_cov,
        "outer_margins": margins,
        "edge_clipped_2px": clipped_edges,
    }


def audit_png(path: Path, min_dpi: int) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    sz = path.stat().st_size
    if sz == 0:
        critical_errors.append("Empty PNG file (0 bytes)")
        return {
            "path": str(path), "format": "png", "bytes": 0,
            "width_px": 0, "height_px": 0, "dpi": [None, None],
            "critical_errors": critical_errors, "warnings": warnings,
        }

    w, h = read_png_header_dims(path)
    dx, dy = read_png_phys_dpi(path)
    if w <= 0 or h <= 0:
        critical_errors.append("Corrupt or invalid PNG header dimensions")

    metrics: dict[str, Any] | None = None
    if Image is not None and w > 0 and h > 0:
        try:
            with Image.open(path) as im:
                if not dx and isinstance(im.info.get("dpi"), tuple) and len(im.info["dpi"]) >= 2:
                    dx = round(float(im.info["dpi"][0]), 1)
                    dy = round(float(im.info["dpi"][1]), 1)
                metrics = _pil_scan_metrics(im, w, h)
        except Exception as exc:
            critical_errors.append(f"Corrupt PNG image unreadable by PIL: {exc}")
    elif w > 0 and h > 0:
        try:
            metrics = _pure_png_scan_metrics(path)
        except Exception:
            metrics = None

    if dx is not None and dy is not None:
        if min(dx, dy) < min_dpi:
            warnings.append(f"PNG physical DPI below recommended {min_dpi}: ({dx}, {dy})")
    elif w < 900:
        warnings.append("PNG missing pHYs DPI chunk and width < 900px")

    if metrics is not None:
        if metrics["non_white_ratio"] == 0.0:
            critical_errors.append("PNG canvas is completely blank/white")
        else:
            if metrics["edge_clipped_2px"]:
                warnings.append(
                    f"Edge ink clipping detected on outermost 2px border ({', '.join(metrics['edge_clipped_2px'])}); "
                    "labels or titles may be clipped (use bbox_inches='tight')"
                )
            if metrics["bbox_coverage_ratio"] < 0.35 or max(metrics["outer_margins"].values()) > 0.28:
                warnings.append(
                    f"Low ink bounding-box coverage ({metrics['bbox_coverage_ratio']}) / excessive outer whitespace "
                    f"{metrics['outer_margins']}"
                )
            if metrics["non_white_ratio"] < 0.005:
                warnings.append(f"Very low ink density ({metrics['non_white_ratio']})")

    return {
        "path": str(path),
        "format": "png",
        "bytes": sz,
        "width_px": w,
        "height_px": h,
        "dpi": [dx, dy],
        "non_white_ratio": metrics["non_white_ratio"] if metrics else None,
        "ink_bbox": metrics["ink_bbox"] if metrics else None,
        "bbox_coverage_ratio": metrics["bbox_coverage_ratio"] if metrics else None,
        "outer_margins": metrics["outer_margins"] if metrics else None,
        "edge_clipped_2px": metrics["edge_clipped_2px"] if metrics else [],
        "critical_errors": critical_errors,
        "warnings": warnings,
    }


def audit_svg(path: Path) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []
    sz = path.stat().st_size
    if sz <= 50:
        critical_errors.append("SVG file unexpectedly small/empty")
        return {"path": str(path), "format": "svg", "bytes": sz, "critical_errors": critical_errors, "warnings": warnings}

    text = path.read_text(encoding="utf-8", errors="replace")
    has_svg = "<svg" in text
    has_viewbox = bool(re.search(r'\bviewBox\s*=\s*["\']', text))
    has_text = "<text" in text
    if not has_svg:
        critical_errors.append("Missing <svg root element")
    if has_svg and not has_viewbox:
        warnings.append("SVG missing viewBox attribute (may scale inconsistently)")
    if has_svg and not has_text:
        warnings.append("SVG contains no <text> elements (labels missing or converted to glyph paths)")

    return {
        "path": str(path),
        "format": "svg",
        "bytes": sz,
        "has_viewbox": has_viewbox,
        "has_text_elements": has_text,
        "critical_errors": critical_errors,
        "warnings": warnings,
    }


def audit_pdf(path: Path) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []
    sz = path.stat().st_size
    if sz <= 50:
        critical_errors.append("PDF file unexpectedly small/empty")
    else:
        head = path.read_bytes()[:8]
        if not head.startswith(b"%PDF"):
            critical_errors.append("Invalid PDF header")
    return {
        "path": str(path),
        "format": "pdf",
        "bytes": sz,
        "critical_errors": critical_errors,
        "warnings": warnings,
    }


def audit_directory(fig_dir: Path, min_dpi: int = 300) -> dict[str, Any]:
    artifacts: list[dict[str, Any]] = []
    critical_errors: list[str] = []
    warnings: list[str] = []

    if not fig_dir.exists():
        critical_errors.append(f"Figures directory does not exist: {fig_dir}")
        return {
            "valid": False,
            "artifact_count": 0,
            "artifacts": [],
            "critical_errors": critical_errors,
            "warnings": warnings,
            "advisory_count": 0,
        }

    for p in sorted(fig_dir.rglob("*")):
        if not p.is_file():
            continue
        suf = p.suffix.lower()
        if suf == ".png":
            info = audit_png(p, min_dpi)
        elif suf == ".svg":
            info = audit_svg(p)
        elif suf == ".pdf":
            info = audit_pdf(p)
        else:
            continue
        artifacts.append(info)
        critical_errors.extend(f"{p.name}: {e}" for e in info["critical_errors"])
        warnings.extend(f"{p.name}: {w}" for w in info["warnings"])

    if not artifacts:
        critical_errors.append(f"No PNG/SVG/PDF figures found under {fig_dir}")

    return {
        "valid": len(critical_errors) == 0,
        "artifact_count": len(artifacts),
        "artifacts": artifacts,
        "critical_errors": critical_errors,
        "warnings": warnings,
        "advisory_count": len(warnings),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Visual Audit QC for rendered figures (challenge-9562cc8d, V2).")
    ap.add_argument("--figures-dir", required=False, type=Path, default=None)
    ap.add_argument("--out-dir", required=False, type=Path, default=None)
    ap.add_argument("--input-dir", required=False, type=Path, default=None)
    ap.add_argument("--case-json", required=False, type=Path, default=None)
    ap.add_argument("--min-dpi", type=int, default=300)
    ap.add_argument("--out", required=False, type=Path, default=None)
    args = ap.parse_args()

    fig_dir = args.figures_dir or discover_out_dir(args.out_dir)
    report = audit_directory(fig_dir, min_dpi=args.min_dpi)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
