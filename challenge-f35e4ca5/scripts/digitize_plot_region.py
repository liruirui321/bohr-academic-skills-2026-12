#!/usr/bin/env python3
"""
Deterministic pixel-to-data coordinate calibration and scale-bar converter
for challenge-f35e4ca5 (Reading 02 | Scientific Figure Parsing).

Supports linear and log10 axes plus physical scale-bar length conversion,
always tagging digitized readings with is_approximate=true and +/- error margins
derived from +/- 1.5 px digitization resolution.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any


def calibrate_axis(px0: float, v0: float, px1: float, v1: float, scale: str, px: float) -> tuple[float, float]:
    if px1 == px0:
        raise ValueError("Calibration anchor pixels must be distinct")
    frac = (px - px0) / (px1 - px0)
    err_frac = abs(1.5 / (px1 - px0))
    if scale == "linear":
        val = v0 + frac * (v1 - v0)
        err = abs(v1 - v0) * err_frac
        return round(val, 6), round(err, 6)
    if scale == "log10":
        if v0 <= 0 or v1 <= 0:
            raise ValueError("log10 calibration values must be strictly positive")
        l0, l1 = math.log10(v0), math.log10(v1)
        lv = l0 + frac * (l1 - l0)
        val = 10.0 ** lv
        hi = 10.0 ** (lv + abs(l1 - l0) * err_frac)
        return round(val, 6), round(abs(hi - val), 6)
    raise ValueError(f"Unsupported axis scale: {scale}")


def run_calibration(spec: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"is_approximate": True, "digitized_points": [], "scale_bar_measurements": []}

    axes = spec.get("axes")
    if isinstance(axes, dict) and spec.get("points_px"):
        ax = axes["x"]
        ay = axes["y"]
        for pt in spec["points_px"]:
            xv, dx = calibrate_axis(ax["px0"], ax["val0"], ax["px1"], ax["val1"], ax.get("scale", "linear"), pt["px"])
            yv, dy = calibrate_axis(ay["px0"], ay["val0"], ay["px1"], ay["val1"], ay.get("scale", "linear"), pt["py"])
            out["digitized_points"].append({
                "label": pt.get("label", ""),
                "px": [pt["px"], pt["py"]],
                "x": xv,
                "y": yv,
                "uncertainty_margin": {"dx": dx, "dy": dy},
                "is_approximate": True,
            })

    sb = spec.get("scale_bar")
    if isinstance(sb, dict) and sb.get("bar_px", 0) > 0:
        ratio = float(sb["physical_value"]) / float(sb["bar_px"])
        for m in spec.get("features_px", []):
            val = float(m["length_px"]) * ratio
            err = 1.5 * ratio
            out["scale_bar_measurements"].append({
                "feature": m.get("label", ""),
                "length_px": m["length_px"],
                "physical_length": round(val, 6),
                "unit": sb.get("unit", "unit_not_reported"),
                "uncertainty_margin": round(err, 6),
                "is_approximate": True,
            })

    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Calibrate pixel coordinates or scale bars for challenge-f35e4ca5.")
    ap.add_argument("--spec", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()

    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    res = run_calibration(spec)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
