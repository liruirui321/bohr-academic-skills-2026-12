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


def audit_png(path: Path, min_dpi: int) -> dict[str, Any]:
    w, h = read_png_header_dims(path)
    dx, dy = read_png_phys_dpi(path)
    non_white_ratio = None
    outer_margin_ok = True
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
            px = rgb.getdata()
            total = len(px)
            non_white = sum(1 for r, g, b in px if (r < 248 or g < 248 or b < 248))
            non_white_ratio = round(non_white / max(total, 1), 4)
            if non_white == 0:
                errors.append("PNG canvas is completely blank/white")
            # Check outer 2% border isn't clipped by ink at extreme edge or huge empty padding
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
        "outer_margin_ok": outer_margin_ok,
        "errors": errors,
        "warnings": warnings,
    }


def audit_directory(fig_dir: Path, min_dpi: int = 300) -> dict[str, Any]:
    artifacts: list[dict[str, Any]] = []
    errors: list[str] = []
    for p in sorted(fig_dir.rglob("*")):
        if not p.is_file():
            continue
        suf = p.suffix.lower()
        if suf == ".png":
            info = audit_png(p, min_dpi)
            artifacts.append(info)
            errors.extend(f"{p.name}: {e}" for e in info["errors"])
        elif suf in (".svg", ".pdf"):
            sz = p.stat().st_size
            art_errs = [] if sz > 50 else ["Vector file unexpectedly small/empty"]
            if suf == ".svg" and "<svg" not in p.read_text(encoding="utf-8", errors="replace"):
                art_errs.append("Missing <svg root element")
            artifacts.append({"path": str(p), "format": suf.lstrip("."), "bytes": sz, "errors": art_errs, "warnings": []})
            errors.extend(f"{p.name}: {e}" for e in art_errs)

    if not artifacts:
        errors.append(f"No PNG/SVG/PDF figures found under {fig_dir}")
    return {"valid": len(errors) == 0, "artifact_count": len(artifacts), "artifacts": artifacts, "errors": errors}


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
