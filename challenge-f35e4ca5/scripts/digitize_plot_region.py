#!/usr/bin/env python3
"""
Multi-modal figure inspector, region cropper, pixel-ruler overlay generator,
SVG vector geometry/legend/error-bar extractor, and calibrated digitizer (V3)
for challenge-f35e4ca5 (Reading 02 | Scientific Figure & Table Parsing).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any

try:
    from PIL import Image, ImageDraw  # type: ignore
except ImportError:  # pragma: no cover
    Image = None
    ImageDraw = None

try:
    import numpy as np  # type: ignore
except ImportError:  # pragma: no cover
    np = None

CSS_COLORS = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000", "blue": "#0000ff", "green": "#008000",
    "orange": "#ffa500", "purple": "#800080", "gray": "#808080", "grey": "#808080", "cyan": "#00ffff",
    "magenta": "#ff00ff", "navy": "#000080", "teal": "#008080", "crimson": "#dc143c", "gold": "#ffd700",
    "brown": "#a52a2a", "steelblue": "#4682b4", "darkorange": "#ff8c00", "royalblue": "#4169e1",
}

NUM_TICK_RE = re.compile(r"^([+\-−]?\d[\d,]*(?:\.\d+)?(?:[eE][+\-−]?\d+)?)$")
POW_TICK_RE = re.compile(r"^(10|2)\^\{?([+\-−]?\d+)\}?$")
SAMPLE_N_RE = re.compile(r"\bn\s*[=≈]\s*\d+(?:\s*[-–,]\s*\d+)*", re.I)
ERR_DEF_RE = re.compile(r"\b(?:SD|S\.D\.|SEM|S\.E\.M\.|standard\s+deviation|standard\s+error|95%\s*CI|confidence\s+interval|IQR)\b", re.I)
ERR_NEG_PREFIX_RE = re.compile(
    r"\b(?:no|without(?:\s+(?:stating|specifying|reporting|showing|plotting))?|not\s+(?:stated|specified|reported|given|plotted|shown|included|provided)|neither|lacks?|missing|absent|omitted|unspecified)\b",
    re.I,
)
ERR_NEG_SUFFIX_RE = re.compile(
    r"^\s*(?:[/,;]\s*[A-Za-z.%-]+\s*)*(?:is|are|was|were)?\s*(?:not\s+(?:reported|stated|specified|plotted|shown|included|provided|given)|unspecified|omitted|absent|missing|unavailable)\b",
    re.I,
)
ERR_BAR_OMITTED_RE = re.compile(
    r"\b(?:no\s+error\s+bars?\s+(?:plotted|shown|included|provided)|without\s+error\s+bars?|error\s+bars?\s+(?:omitted|not\s+plotted|not\s+shown|absent|missing))\b",
    re.I,
)
PVAL_RE = re.compile(r"\bp\s*[<≤=>]\s*0?\.\d+", re.I)


def extract_positive_err_terms(txt: str) -> list[str]:
    """Return error-bar definition terms (SD/SEM/CI/IQR) excluding negated/omitted contexts."""
    terms: list[str] = []
    for m in ERR_DEF_RE.finditer(txt or ""):
        clause_pre = re.split(r"[.;\n]|\b(?:but|whereas|however)\b", txt[max(0, m.start() - 60):m.start()], flags=re.I)[-1]
        clause_suf = re.split(r"[.;\n]", txt[m.end():min(len(txt), m.end() + 45)])[0]
        if ERR_NEG_PREFIX_RE.search(clause_pre) or ERR_NEG_SUFFIX_RE.search(clause_suf):
            continue
        terms.append(m.group(0))
    return terms


def has_negated_error_bars(txt: str) -> bool:
    """Detect explicit statements that error bars or SD/SEM are omitted / not plotted."""
    if not txt:
        return False
    if ERR_BAR_OMITTED_RE.search(txt):
        return True
    return bool(ERR_DEF_RE.search(txt) and not extract_positive_err_terms(txt))


def default_work_dir() -> Path:
    if Path("/app/work").is_dir() or (Path("/app").is_dir() and os.access("/app", os.W_OK)):
        return Path("/app/work")
    return Path("work")


def normalize_color_hex(color: str) -> str:
    c = (color or "").strip().lower()
    if not c or c in ("none", "transparent"):
        return ""
    if c in CSS_COLORS:
        return CSS_COLORS[c]
    if re.match(r"^#[0-9a-f]{3}$", c):
        return f"#{c[1]*2}{c[2]*2}{c[3]*2}"
    if re.match(r"^#[0-9a-f]{6}$", c):
        return c
    m = re.match(r"^rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)$", c)
    return f"#{max(0,min(255,int(m.group(1)))):02x}{max(0,min(255,int(m.group(2)))):02x}{max(0,min(255,int(m.group(3)))):02x}" if m else c


def parse_numeric_tick(text: str) -> float | None:
    s = (text or "").strip().replace("−", "-")
    if not s:
        return None
    pm = POW_TICK_RE.match(s)
    if pm:
        return float(int(pm.group(1)) ** int(pm.group(2)))
    nm = NUM_TICK_RE.match(s)
    if not nm:
        return None
    try:
        return float(nm.group(1).replace(",", ""))
    except ValueError:
        return None


def parse_axis_label_and_unit(text: str) -> dict[str, Any]:
    raw = re.sub(r"\s+", " ", (text or "")).strip()
    low = raw.lower()
    scale_hint = "log10" if re.search(r"\blog(?:10)?\b", low) else ("log2" if "log2" in low else None)
    unit = "unit_not_reported"
    m = re.search(r"[\(\[]\s*([^()\[\]]{1,24})\s*[\)\]]\s*$", raw)
    if m:
        cand = m.group(1).strip()
        if not re.match(r"^(?:n\s*=|mean|sd|sem|log)", cand, re.I):
            unit = cand
    elif "," in raw:
        tail = raw.split(",")[-1].strip()
        if 1 <= len(tail) <= 16 and not any(w in tail.lower() for w in ("mean", "n=", "fig")):
            unit = tail
    label = re.sub(r"\s*[\(\[][^()\[\]]+[\)\]]\s*$", "", raw).strip()
    pm = re.match(r"^(m|μ|u|n|p|k|M|G)(?=[A-Za-zΩ])", unit) if unit != "unit_not_reported" else None
    prefix = pm.group(1) if (pm and len(unit) >= 2) else ""
    return {"raw": raw, "label": label or raw, "unit": unit, "si_prefix": prefix, "scale_hint": scale_hint}


def _r2_linear(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx <= 1e-12 or syy <= 1e-12:
        return 1.0 if syy <= 1e-12 else 0.0
    return (sxy * sxy) / (sxx * syy)


def detect_axis_scale(
    tick_values: list[float],
    tick_positions_px: list[float] | None = None,
    declared_scale: str | None = None,
) -> dict[str, Any]:
    if len(tick_values) < 2:
        return {"detected_scale": declared_scale or "unknown", "confidence": 0.0, "scale_mismatch": False}
    all_pos = all(v > 0 for v in tick_values)
    scores: dict[str, float] = {}
    if tick_positions_px and len(tick_positions_px) == len(tick_values) and len(tick_values) >= 3:
        scores["linear"] = round(_r2_linear(tick_positions_px, tick_values), 6)
        if all_pos:
            scores["log10"] = round(_r2_linear(tick_positions_px, [math.log10(v) for v in tick_values]), 6)
            scores["log2"] = round(_r2_linear(tick_positions_px, [math.log2(v) for v in tick_values]), 6)
        best = max(scores, key=lambda k: scores[k])
        if best in ("log10", "log2") and scores["linear"] >= max(0.999, scores[best] - 0.005):
            best = "linear"
        if all_pos and scores.get("log10", 0.0) >= 0.995 and scores["linear"] < 0.96:
            decades = sum(1 for v in tick_values if abs(math.log10(v) - round(math.log10(v))) < 1e-6)
            best = "log10" if decades >= 2 or declared_scale != "log2" else "log2"
        conf = scores[best]
    else:
        ordered = sorted(tick_values)
        diffs = [ordered[i + 1] - ordered[i] for i in range(len(ordered) - 1)]
        lin_cv = (max(diffs) - min(diffs)) / max(abs(sum(diffs) / len(diffs)), 1e-9) if diffs else 1.0
        best, conf = ("linear", max(0.0, 1.0 - lin_cv)) if lin_cv < 0.05 else ("unknown", max(0.0, 1.0 - lin_cv))
        if all_pos and len(ordered) >= 3:
            ratios = [ordered[i + 1] / ordered[i] for i in range(len(ordered) - 1)]
            if all(abs(r - 10.0) < 0.1 for r in ratios):
                best, conf = "log10", 0.99
            elif all(abs(r - 2.0) < 0.05 for r in ratios):
                best, conf = "log2", 0.99
        scores[best] = round(conf, 4)
    return {"detected_scale": best, "confidence": round(float(conf), 4), "r2_scores": scores,
            "scale_mismatch": bool(declared_scale and best != "unknown" and declared_scale != best)}


def _recommended_decimals(err: float) -> int:
    if err >= 0.5:
        return 1
    return 2 if err >= 0.05 else 3


def calibrate_axis(
    px0: float, v0: float, px1: float, v1: float, scale: str, px: float, px_err: float = 1.5
) -> tuple[float, float]:
    if px1 == px0:
        raise ValueError("Calibration anchor pixels must be distinct")
    frac = (px - px0) / (px1 - px0)
    err_frac = abs(px_err / (px1 - px0))
    if scale == "linear":
        return round(v0 + frac * (v1 - v0), 6), round(abs(v1 - v0) * err_frac, 6)
    if scale in ("log10", "log2"):
        if v0 <= 0 or v1 <= 0:
            raise ValueError(f"{scale} calibration values must be strictly positive")
        base = 10.0 if scale == "log10" else 2.0
        l0, l1 = math.log(v0, base), math.log(v1, base)
        lv = l0 + frac * (l1 - l0)
        val = base ** lv
        hi = base ** (lv + abs(l1 - l0) * err_frac)
        return round(val, 6), round(abs(hi - val), 6)
    raise ValueError(f"Unsupported axis scale: {scale}")


def classify_trend(points: list[tuple[float, float]], rel_tol: float = 1e-4) -> dict[str, Any]:
    if len(points) < 2:
        return {"trend_direction": "insufficient_points", "monotonic": None, "n_points": len(points)}
    pts = sorted(points, key=lambda p: p[0])
    ys = [p[1] for p in pts]
    tol = rel_tol * max(abs(max(ys) - min(ys)), 1e-9)
    non_zero = [1 if pts[i + 1][1] - pts[i][1] > tol else -1 for i in range(len(pts) - 1) if abs(pts[i + 1][1] - pts[i][1]) > tol]
    if not non_zero:
        direction, mono = "flat", True
    elif all(s > 0 for s in non_zero):
        direction, mono = "monotonically_increasing", True
    elif all(s < 0 for s in non_zero):
        direction, mono = "monotonically_decreasing", True
    else:
        mono = False
        turns = sum(1 for i in range(len(non_zero) - 1) if non_zero[i] != non_zero[i + 1])
        if turns == 1 and non_zero[0] > 0 and non_zero[-1] < 0:
            direction = "non_monotonic_peak"
        elif turns == 1 and non_zero[0] < 0 and non_zero[-1] > 0:
            direction = "non_monotonic_trough"
        else:
            direction = "non_monotonic_oscillating"
    min_p, max_p = min(pts, key=lambda p: p[1]), max(pts, key=lambda p: p[1])
    return {"trend_direction": direction, "monotonic": mono, "n_points": len(pts),
            "min_point": {"x": round(min_p[0], 6), "y": round(min_p[1], 6)}, "max_point": {"x": round(max_p[0], 6), "y": round(max_p[1], 6)}}


def _parse_svg_points(pts_str: str) -> list[tuple[float, float]]:
    nums = [float(x) for x in re.findall(r"[+\-]?\d+(?:\.\d+)?(?:[eE][+\-]?\d+)?", pts_str or "")]
    return [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]


def _parse_svg_path_points(d_str: str) -> list[tuple[float, float]]:
    tokens = re.findall(r"[A-Za-z]|[+\-]?\d+(?:\.\d+)?(?:[eE][+\-]?\d+)?", d_str or "")
    pts: list[tuple[float, float]] = []
    cmd, i, cx, cy = "", 0, 0.0, 0.0
    while i < len(tokens):
        t = tokens[i]
        if t.isalpha():
            cmd, i = t, i + 1
        elif cmd in ("M", "L", "m", "l") and i + 1 < len(tokens) and not tokens[i + 1].isalpha():
            nx, ny = float(t), float(tokens[i + 1])
            cx, cy = (cx + nx, cy + ny) if cmd.islower() else (nx, ny)
            pts.append((cx, cy))
            i += 2
        elif cmd in ("H", "V"):
            if cmd == "H":
                cx = float(t)
            else:
                cy = float(t)
            pts.append((cx, cy))
            i += 1
        else:
            i += 1
    return pts


def _parse_translate(tr: str) -> tuple[float, float]:
    m = re.search(r"translate\(\s*([+\-]?\d+(?:\.\d+)?)(?:[\s,]+([+\-]?\d+(?:\.\d+)?))?\s*\)", tr or "")
    return (float(m.group(1)), float(m.group(2) or 0.0)) if m else (0.0, 0.0)


def _snap_tick_pos(px: float, tick_lines: list[dict[str, Any]], coord_key: str) -> float:
    if tick_lines:
        nearest = min(tick_lines, key=lambda ln: abs(ln[coord_key] - px))
        if abs(nearest[coord_key] - px) <= 10.0:
            return nearest[coord_key]
    return round(px, 4)


def inspect_svg(svg_path: Path) -> dict[str, Any]:
    root = ET.parse(svg_path).getroot()
    vb_nums = [float(x) for x in re.findall(r"[+\-]?\d+(?:\.\d+)?", root.attrib.get("viewBox", ""))]
    vw = vb_nums[2] if len(vb_nums) >= 4 else float(re.sub(r"[^0-9.]", "", root.attrib.get("width", "800")) or 800)
    vh = vb_nums[3] if len(vb_nums) >= 4 else float(re.sub(r"[^0-9.]", "", root.attrib.get("height", "600")) or 600)

    texts_raw, rects, lines, polylines, circles = [], [], [], [], []

    def _num(el: ET.Element, attr: str) -> float:
        return float(re.sub(r"[^0-9.\-]", "", el.attrib.get(attr, "0")) or 0)

    def walk(el: ET.Element, dx: float = 0.0, dy: float = 0.0, gid: str = "") -> None:
        tx, ty = _parse_translate(el.attrib.get("transform", ""))
        nx, ny, cur_gid, lt = dx + tx, dy + ty, el.attrib.get("id") or el.attrib.get("class") or gid, el.tag.split("}", 1)[-1]
        if lt == "text":
            t = re.sub(r"\s+", " ", "".join(el.itertext())).strip()
            if t:
                fs_m = re.search(r"(\d+(?:\.\d+)?)", el.attrib.get("font-size", "12"))
                texts_raw.append({"text": t, "x": _num(el, "x") + nx, "y": _num(el, "y") + ny, "font_size": float(fs_m.group(1)) if fs_m else 12.0,
                                  "baseline": (el.attrib.get("dominant-baseline") or el.attrib.get("alignment-baseline") or "").lower(),
                                  "fill": normalize_color_hex(el.attrib.get("fill", "#000000")), "group_id": cur_gid, "transform": el.attrib.get("transform", "")})
        elif lt == "rect":
            rec = {k: el.attrib.get(k) for k in ("x", "y", "width", "height", "fill", "stroke") if k in el.attrib}
            rec.update({"x_f": _num(el, "x") + nx, "y_f": _num(el, "y") + ny, "w_f": _num(el, "width"), "h_f": _num(el, "height"),
                        "fill_hex": normalize_color_hex(el.attrib.get("fill", "")), "stroke_hex": normalize_color_hex(el.attrib.get("stroke", "")), "group_id": cur_gid})
            rects.append(rec)
        elif lt == "line":
            lines.append({"x1": _num(el, "x1") + nx, "y1": _num(el, "y1") + ny, "x2": _num(el, "x2") + nx, "y2": _num(el, "y2") + ny,
                          "stroke": normalize_color_hex(el.attrib.get("stroke", "#000000")), "group_id": cur_gid})
        elif (lt in ("polyline", "polygon") and "points" in el.attrib) or (lt == "path" and "d" in el.attrib):
            raw_pts = _parse_svg_points(el.attrib["points"]) if lt != "path" else _parse_svg_path_points(el.attrib["d"])
            pts = [(px + nx, py + ny) for px, py in raw_pts]
            if lt != "path" or len(pts) >= 2:
                polylines.append({"tag": lt, "points_preview": (el.attrib.get("points") or el.attrib.get("d", ""))[:200], "points_xy": pts,
                                  "stroke": el.attrib.get("stroke", ""), "stroke_hex": normalize_color_hex(el.attrib.get("stroke", "")),
                                  "fill_hex": normalize_color_hex(el.attrib.get("fill", "")), "group_id": cur_gid})
        elif lt == "circle":
            circles.append({"cx": _num(el, "cx") + nx, "cy": _num(el, "cy") + ny, "r": float(el.attrib.get("r", 2)),
                            "fill_hex": normalize_color_hex(el.attrib.get("fill", "")), "stroke_hex": normalize_color_hex(el.attrib.get("stroke", "")), "group_id": cur_gid})
        for ch in el:
            walk(ch, nx, ny, cur_gid)

    walk(root)

    h_spines = [ln for ln in lines if abs(ln["y2"] - ln["y1"]) < 2.0 and abs(ln["x2"] - ln["x1"]) > 0.25 * vw]
    v_spines = [ln for ln in lines if abs(ln["x2"] - ln["x1"]) < 2.0 and abs(ln["y2"] - ln["y1"]) > 0.25 * vh]
    x_spine = max(h_spines, key=lambda ln: (abs(ln["x2"] - ln["x1"]), ln["y1"])) if h_spines else None
    y_spine = min(v_spines, key=lambda ln: (ln["x1"], -abs(ln["y2"] - ln["y1"]))) if v_spines else None
    right_cands = [ln for ln in v_spines if y_spine and ln["x1"] > y_spine["x1"] + 0.3 * vw]
    y2_spine = max(right_cands, key=lambda ln: ln["x1"]) if right_cands else None

    x_min = min(x_spine["x1"], x_spine["x2"]) if x_spine else (y_spine["x1"] if y_spine else 0.1 * vw)
    x_max = max(x_spine["x1"], x_spine["x2"]) if x_spine else (y2_spine["x1"] if y2_spine else 0.9 * vw)
    y_top = min(y_spine["y1"], y_spine["y2"]) if y_spine else 0.1 * vh
    y_bot = max(y_spine["y1"], y_spine["y2"]) if y_spine else (x_spine["y1"] if x_spine else 0.85 * vh)

    def _horiz_ticks(target_x: float) -> list[dict[str, Any]]:
        return [ln for ln in lines if abs(ln["y2"] - ln["y1"]) < 1.5 and 2.0 <= abs(ln["x2"] - ln["x1"]) <= 14.0
                and min(abs(ln["x1"] - target_x), abs(ln["x2"] - target_x)) <= 4.0 and y_top - 4 <= ln["y1"] <= y_bot + 4]

    y_tick_lines = _horiz_ticks(x_min) if y_spine else []
    y2_tick_lines = _horiz_ticks(x_max) if y2_spine else []
    x_tick_lines = [ln for ln in lines if x_spine and abs(ln["x2"] - ln["x1"]) < 1.5 and 2.0 <= abs(ln["y2"] - ln["y1"]) <= 14.0
                    and min(abs(ln["y1"] - y_bot), abs(ln["y2"] - y_bot)) <= 4.0 and x_min - 4 <= ln["x1"] <= x_max + 4]

    x_ticks, y_ticks, y2_ticks = [], [], []
    non_num_texts, annotations = [], []
    for t in texts_raw:
        num = parse_numeric_tick(t["text"])
        py_adj = t["y"] if t.get("baseline") in ("middle", "central") else t["y"] - 0.35 * float(t.get("font_size", 12.0))
        if num is not None and y_spine and x_min - 95 <= t["x"] <= x_min + 2 and y_top - 20 <= t["y"] <= y_bot + 10 and (t["x"] < x_min - 2 or t["y"] < y_bot + 4):
            y_ticks.append((_snap_tick_pos(py_adj, y_tick_lines, "y1"), num, t["text"]))
        elif num is not None and y2_spine and x_max - 2 <= t["x"] <= x_max + 95 and y_top - 20 <= t["y"] <= y_bot + 10 and t["x"] > x_max + 2:
            y2_ticks.append((_snap_tick_pos(py_adj, y2_tick_lines, "y1"), num, t["text"]))
        elif num is not None and x_spine and y_bot + 4 <= t["y"] <= y_bot + 48 and x_min - 8 <= t["x"] <= x_max + 25:
            x_ticks.append((_snap_tick_pos(t["x"], x_tick_lines, "x1"), num, t["text"]))
        else:
            non_num_texts.append(t)
            if SAMPLE_N_RE.search(t["text"]) or extract_positive_err_terms(t["text"]) or PVAL_RE.search(t["text"]):
                annotations.append(t)

    x_label_cand = [t for t in non_num_texts if t["y"] > y_bot + 12 and x_min - 30 <= t["x"] <= x_max + 30]
    y_label_cand = [t for t in non_num_texts if t["x"] < x_min - 15 or ("rotate" in t["transform"] and t["x"] < x_min + 20)]
    y2_label_cand = [t for t in non_num_texts if y2_spine and t["x"] > x_max + 15]
    x_axis_info = parse_axis_label_and_unit(x_label_cand[0]["text"]) if x_label_cand else {"label": "", "unit": "unit_not_reported", "scale_hint": None}
    y_axis_info = parse_axis_label_and_unit(y_label_cand[0]["text"]) if y_label_cand else {"label": "", "unit": "unit_not_reported", "scale_hint": None}
    y2_axis_info = parse_axis_label_and_unit(y2_label_cand[0]["text"]) if y2_label_cand else None

    x_ticks.sort(key=lambda item: item[0])
    y_ticks.sort(key=lambda item: item[0], reverse=True)
    y2_ticks.sort(key=lambda item: item[0], reverse=True)

    def _axis_block(info: dict[str, Any] | None, ticks: list[tuple[float, float, str]]) -> dict[str, Any] | None:
        if info is None:
            return None
        sres = detect_axis_scale([v for _, v, _ in ticks], [px for px, _, _ in ticks], info.get("scale_hint"))
        sc = info.get("scale_hint") or (sres["detected_scale"] if sres["detected_scale"] != "unknown" else "linear")
        return {**info, "scale": sc, "scale_detection": sres, "ticks": [{"val": v, "label": lbl, "px": px} for px, v, lbl in ticks]}

    x_axis_blk = _axis_block(x_axis_info, x_ticks)
    y_axis_blk = _axis_block(y_axis_info, y_ticks)
    y2_axis_blk = _axis_block(y2_axis_info, y2_ticks)
    x_scale, y_scale = x_axis_blk["scale"], y_axis_blk["scale"]

    def _cal(ticks: list[tuple[float, float, str]], scale: str, px: float) -> float:
        return calibrate_axis(ticks[0][0], ticks[0][1], ticks[-1][0], ticks[-1][1], scale, px, px_err=0.0)[0] if len(ticks) >= 2 else round(px, 4)

    legend_entries: list[dict[str, Any]] = []
    swatch_rects = [r for r in rects if 4 <= r["w_f"] <= 28 and 4 <= r["h_f"] <= 28 and r["fill_hex"] not in ("", "#ffffff")]
    swatch_lines = [ln for ln in lines if abs(ln["y2"] - ln["y1"]) < 2.0 and 6 <= abs(ln["x2"] - ln["x1"]) <= 45 and ln["stroke"] not in ("", "#000000")]
    label_set = {id(t) for grp in (x_label_cand, y_label_cand, y2_label_cand) for t in grp}
    swatches = (
        [(sr["x_f"] + sr["w_f"] / 2.0, sr["y_f"] + sr["h_f"] / 2.0, sr["fill_hex"], "rect_bar") for sr in swatch_rects]
        + [(max(sl["x1"], sl["x2"]), sl["y1"], sl["stroke"], "line") for sl in swatch_lines]
        + [(sc["cx"], sc["cy"], sc["fill_hex"], "circle") for sc in circles if sc["fill_hex"] not in ("", "#ffffff")]
    )
    for t in non_num_texts:
        if id(t) in label_set:
            continue
        for sx, sy, col_hex, mtype in swatches:
            if 0 < t["x"] - sx < 45 and abs(t["y"] - sy) < 12:
                legend_entries.append({"series_name": t["text"], "color_hex": col_hex, "marker_type": mtype})
                break

    legend_colors = {le["color_hex"]: le["series_name"] for le in legend_entries}
    series_list: list[dict[str, Any]] = []
    def _add_series(sid: str, name: str, col: str, kind: str, pts: list[dict[str, Any]]) -> None:
        series_list.append({"series_id": sid, "series_name": name, "color_hex": col, "geometry_kind": kind,
                            "points": pts, "trend": classify_trend([(p["x"], p["y"]) for p in pts])})

    for idx, pl in enumerate(polylines):
        if len(pl["points_xy"]) >= 2:
            col = pl["stroke_hex"] or pl["fill_hex"] or "#000000"
            cal_pts = [{"px": [round(x, 2), round(y, 2)], "x": _cal(x_ticks, x_scale, x), "y": _cal(y_ticks, y_scale, y), "is_approximate": True, "pixel_uncertainty_bound": 0.0} for x, y in pl["points_xy"]]
            _add_series(f"S-{idx + 1}", legend_colors.get(col, f"series_{col}"), col, pl["tag"], cal_pts)

    by_col: dict[str, list[dict[str, Any]]] = {}
    for r in rects:
        if r not in swatch_rects and 8 < r["w_f"] < 0.8 * vw and r["h_f"] > 4 and r["fill_hex"] not in ("", "#ffffff"):
            by_col.setdefault(r["fill_hex"], []).append(r)
    for col, rlist in by_col.items():
        rlist.sort(key=lambda r: r["x_f"])
        cal_bars = [{"px": [round(r["x_f"] + r["w_f"] / 2.0, 2), round(r["y_f"], 2)], "x": _cal(x_ticks, x_scale, r["x_f"] + r["w_f"] / 2.0), "y": _cal(y_ticks, y_scale, r["y_f"]), "is_approximate": True, "pixel_uncertainty_bound": 0.0} for r in rlist]
        _add_series(f"BAR-{col}", legend_colors.get(col, f"bars_{col}"), col, "bar_rect", cal_bars)

    error_bars: list[dict[str, Any]] = []
    for ln in lines:
        if ln in h_spines or ln in v_spines or ln in swatch_lines:
            continue
        in_plot = (x_min - 2 <= ln["x1"] <= x_max + 2) and (y_top - 2 <= min(ln["y1"], ln["y2"])) and (max(ln["y1"], ln["y2"]) <= y_bot + 2)
        if abs(ln["x2"] - ln["x1"]) < 1.5 and 4.0 <= abs(ln["y2"] - ln["y1"]) <= 0.6 * (y_bot - y_top) and in_plot:
            py_top, py_bot = min(ln["y1"], ln["y2"]), max(ln["y1"], ln["y2"])
            y_hi, y_lo = _cal(y_ticks, y_scale, py_top), _cal(y_ticks, y_scale, py_bot)
            error_bars.append({"x": _cal(x_ticks, x_scale, ln["x1"]), "px_x": round(ln["x1"], 2), "center_y": _cal(y_ticks, y_scale, (py_top + py_bot) / 2.0),
                               "lower_y": min(y_lo, y_hi), "upper_y": max(y_lo, y_hi), "half_width_pm": round(abs(y_hi - y_lo) / 2.0, 6), "group_id": ln["group_id"]})

    err_defs = [term for t in texts_raw for term in extract_positive_err_terms(t["text"])]
    return {
        "file": str(svg_path), "format": "SVG", "viewbox_wh": [vw, vh], "texts": [t["text"] for t in texts_raw],
        "rect_count": len(rects), "rects": [{k: v for k, v in r.items() if k in ("x", "y", "width", "height", "fill")} for r in rects[:50]],
        "polylines": [{"tag": p["tag"], "points_preview": p["points_preview"], "stroke": p["stroke"]} for p in polylines[:20]],
        "axes_and_units": {"applicable": bool(len(y_ticks) >= 2 and (x_spine or y_spine)), "x_axis": x_axis_blk, "y_axis": y_axis_blk, "y2_axis": y2_axis_blk},
        "legend_series": legend_entries, "series_data": series_list, "error_bars": error_bars,
        "error_bar_definition": err_defs[0] if err_defs else ("unreported" if error_bars else "none"),
        "sample_sizes_detected": [m for t in texts_raw for m in SAMPLE_N_RE.findall(t["text"])],
        "annotations": [a["text"] for a in annotations],
        "pixel_uncertainty_bound": {"px_err": 0.0, "vector_exact": True, "recommended_decimals": 3},
    }


def _write_crops_and_ruler(rgb: Any, w: int, h: int, stem: str, crop_dir: Path, splits: dict[str, list[int]]) -> dict[str, str]:
    crops: dict[str, str] = {}
    crop_dir.mkdir(parents=True, exist_ok=True)
    for cname, box in (
        ("y_axis_strip", (0, 0, max(20, int(0.25 * w)), h)),
        ("x_axis_strip", (0, max(0, int(0.75 * h)), w, h)),
        ("top_legend_strip", (0, 0, w, max(20, int(0.25 * h)))),
    ):
        cpath = crop_dir / f"{stem}_{cname}.png"
        rgb.crop(box).save(cpath)
        crops[cname] = str(cpath)
    xb, yb = [0, *splits["x_gutters"], w], [0, *splits["y_gutters"], h]
    if len(xb) > 2 or len(yb) > 2:
        for p_idx, (yi, xi) in enumerate(((yi, xi) for yi in range(len(yb) - 1) for xi in range(len(xb) - 1)), 1):
            pbox = (xb[xi], yb[yi], xb[xi + 1], yb[yi + 1])
            if pbox[2] - pbox[0] > 10 and pbox[3] - pbox[1] > 10:
                ppath = crop_dir / f"{stem}_panel_{p_idx}.png"
                rgb.crop(pbox).save(ppath)
                crops[f"panel_{p_idx}"] = str(ppath)
    if ImageDraw is not None and w >= 40 and h >= 40:
        ov = rgb.copy()
        draw = ImageDraw.Draw(ov)
        for gx in range(0, w, max(50, (w // 8 // 10) * 10 or 50)):
            draw.line([(gx, 0), (gx, h)], fill=(200, 220, 255), width=1)
            draw.text((gx + 2, 2), str(gx), fill=(220, 30, 30))
        for gy in range(0, h, max(50, (h // 8 // 10) * 10 or 50)):
            draw.line([(0, gy), (w, gy)], fill=(200, 220, 255), width=1)
            draw.text((2, gy + 2), str(gy), fill=(220, 30, 30))
        rpath = crop_dir / f"{stem}_ruler_overlay.png"
        ov.save(rpath)
        crops["ruler_overlay"] = str(rpath)
    return crops


def detect_plot_structure_and_crop(img_path: Path, crop_dir: Path, write_crops: bool = True) -> dict[str, Any]:
    if Image is None:
        return {"file": str(img_path), "note": "PIL not installed; structural image crop skipped."}
    with Image.open(img_path) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        result: dict[str, Any] = {
            "file": str(img_path), "width_px": w, "height_px": h, "crops": {},
            "dominant_non_bg_colors": [], "detected_plot_bbox": None,
            "panel_splits": {"x_gutters": [], "y_gutters": []},
            "pixel_uncertainty_bound": {"px_err": 1.5, "is_low_res_or_blurry": w < 200 or h < 150, "recommended_decimals": 2},
        }
        if np is not None:
            arr = np.asarray(rgb, dtype=np.uint8)
            gray = arr.mean(axis=2)
            bg_luma = float(np.median(gray))
            dark = gray < max(40.0, bg_luma - 35.0)
            h_rows, v_cols = np.where(dark.mean(axis=1) > 0.35)[0], np.where(dark.mean(axis=0) > 0.35)[0]
            if h_rows.size and v_cols.size:
                result["detected_plot_bbox"] = [int(v_cols.min()), int(h_rows.min()), int(v_cols.max()), int(h_rows.max())]
            gx = np.abs(np.diff(gray, axis=1))
            edge_vals = gx[gx > 8.0]
            sharpness = float(edge_vals.mean()) if edge_vals.size > 0 else 0.0
            is_blurry = bool(w < 200 or h < 150 or sharpness < 22.0)
            result["pixel_uncertainty_bound"] = {"px_err": 3.5 if is_blurry else 1.5, "sharpness_score": round(sharpness, 2),
                                                 "is_low_res_or_blurry": is_blurry, "recommended_decimals": 1 if is_blurry else 2}
            ink_any = np.abs(gray - bg_luma) > 18.0
            mid_x = [x for x in range(int(0.2 * w), int(0.8 * w)) if ink_any.mean(axis=0)[x] < 0.01]
            mid_y = [y for y in range(int(0.2 * h), int(0.8 * h)) if ink_any.mean(axis=1)[y] < 0.01]
            if len(mid_x) >= max(8, int(0.02 * w)):
                result["panel_splits"]["x_gutters"] = [int(sum(mid_x) / len(mid_x))]
            if len(mid_y) >= max(8, int(0.02 * h)):
                result["panel_splits"]["y_gutters"] = [int(sum(mid_y) / len(mid_y))]
            counts = Counter(map(tuple, ((arr.reshape(-1, 3)[::max(1, (w * h) // 30000)] // 16) * 16).tolist()))
            result["dominant_non_bg_colors"] = [
                {"hex": f"#{r:02x}{g:02x}{b:02x}", "rgb": [r, g, b], "sample_pixels": int(cnt)}
                for (r, g, b), cnt in counts.most_common(12) if abs((r + g + b) / 3.0 - bg_luma) >= 25
            ][:6]
        if write_crops:
            result["crops"] = _write_crops_and_ruler(rgb, w, h, img_path.stem, crop_dir, result["panel_splits"])
        return result


def _sample_color_series(
    arr: Any, ax: dict[str, Any], ay: dict[str, Any], color_rgb: list[int], x_pxs: list[float],
    tol: float, px_err: float, mode: str = "curve", series_name: str = "", err_rgb: list[int] | None = None,
) -> list[dict[str, Any]]:
    target = np.array(color_rgb, dtype=np.float32)
    err_arr = np.array(err_rgb, dtype=np.float32) if err_rgb else None
    pts: list[dict[str, Any]] = []
    for x_px in x_pxs:
        xi = max(0, min(arr.shape[1] - 1, int(x_px)))
        ys = np.where(np.sqrt(((arr[:, xi, :] - target) ** 2).sum(axis=1)) <= tol)[0]
        if len(ys) == 0:
            continue
        py_val = float(ys.min()) if mode == "bar" else float(np.median(ys))
        xv, dx = calibrate_axis(ax["px0"], ax["val0"], ax["px1"], ax["val1"], ax.get("scale", "linear"), xi, px_err=px_err)
        yv, dy = calibrate_axis(ay["px0"], ay["val0"], ay["px1"], ay["val1"], ay.get("scale", "linear"), py_val, px_err=px_err)
        entry: dict[str, Any] = {
            "px": [xi, round(py_val, 1)], "x": xv, "y": yv,
            "uncertainty_margin": {"dx": dx, "dy": dy},
            "pixel_uncertainty_bound": {"px_err": px_err, "dx": dx, "dy": dy, "recommended_decimals_y": _recommended_decimals(dy)},
            "is_approximate": True,
        }
        if series_name:
            entry["series"] = series_name
        if err_arr is not None:
            edist = np.sqrt(((arr[:, xi, :] - err_arr) ** 2).sum(axis=1))
            eys = np.where((edist <= tol) & (np.arange(arr.shape[0]) < ay["px0"] - 2) & (np.arange(arr.shape[0]) > ay["px1"] - 5))[0]
            if len(eys) >= 2:
                y_hi, _ = calibrate_axis(ay["px0"], ay["val0"], ay["px1"], ay["val1"], ay.get("scale", "linear"), float(eys.min()), px_err=px_err)
                y_lo, _ = calibrate_axis(ay["px0"], ay["val0"], ay["px1"], ay["val1"], ay.get("scale", "linear"), float(eys.max()), px_err=px_err)
                entry["error_bar"] = {"lower_y": min(y_lo, y_hi), "upper_y": max(y_lo, y_hi), "half_width_pm": round(abs(y_hi - y_lo) / 2.0, 6)}
        pts.append(entry)
    return pts


def run_calibration(spec: dict[str, Any]) -> dict[str, Any]:
    px_err = float(spec.get("px_err", 1.5))
    out: dict[str, Any] = {
        "is_approximate": True,
        "pixel_uncertainty_bound": {"px_err": px_err, "recommended_decimals": 2 if px_err <= 2.0 else 1},
        "scale_verification": {}, "digitized_points": [], "scale_bar_measurements": [],
        "sampled_series": [], "series_trends": {},
    }
    axes = spec.get("axes")
    if isinstance(axes, dict):
        for axis_name in ("x", "y", "y2"):
            ax_cfg = axes.get(axis_name)
            if isinstance(ax_cfg, dict) and isinstance(ax_cfg.get("ticks"), list) and len(ax_cfg["ticks"]) >= 3:
                out["scale_verification"][axis_name] = detect_axis_scale([float(t["val"]) for t in ax_cfg["ticks"]], [float(t["px"]) for t in ax_cfg["ticks"]], ax_cfg.get("scale"))
        ax, ay, ay2 = axes.get("x"), axes.get("y"), axes.get("y2")
        if ax and ay and spec.get("points_px"):
            for pt in spec["points_px"]:
                xv, dx = calibrate_axis(ax["px0"], ax["val0"], ax["px1"], ax["val1"], ax.get("scale", "linear"), pt["px"], px_err=px_err)
                uy = ay2 if (pt.get("axis") == "y2" and isinstance(ay2, dict)) else ay
                yv, dy = calibrate_axis(uy["px0"], uy["val0"], uy["px1"], uy["val1"], uy.get("scale", "linear"), pt["py"], px_err=px_err)
                out["digitized_points"].append({"label": pt.get("label", ""), "axis": pt.get("axis", "y"), "px": [pt["px"], pt["py"]], "x": xv, "y": yv,
                                                "uncertainty_margin": {"dx": dx, "dy": dy}, "is_approximate": True,
                                                "pixel_uncertainty_bound": {"px_err": px_err, "dx": dx, "dy": dy, "recommended_decimals_y": _recommended_decimals(dy)}})
            if len(out["digitized_points"]) >= 2:
                out["series_trends"]["digitized_points"] = classify_trend([(p["x"], p["y"]) for p in out["digitized_points"]])
    img_p = Path(spec["image_path"]) if spec.get("image_path") else None
    arr = np.asarray(Image.open(img_p).convert("RGB"), dtype=np.float32) if (img_p and img_p.exists() and Image is not None and np is not None) else None
    if arr is not None and isinstance(axes, dict):
        tol = float(spec.get("color_tolerance", 45))
        if spec.get("sample_color_rgb") and spec.get("sample_x_px"):
            pts = _sample_color_series(arr, axes["x"], axes["y"], spec["sample_color_rgb"], spec["sample_x_px"], tol, px_err)
            out["sampled_series"].extend(pts)
            if len(pts) >= 2:
                out["series_trends"]["sampled_series"] = classify_trend([(p["x"], p["y"]) for p in pts])
        for sspec in spec.get("series_specs") or []:
            sname = str(sspec.get("name", "series"))
            pts = _sample_color_series(arr, axes["x"], axes["y"], sspec["color_rgb"], sspec.get("x_px", []), tol, px_err, mode=sspec.get("mode", "curve"), series_name=sname, err_rgb=sspec.get("error_bar_rgb"))
            out["sampled_series"].extend(pts)
            out["series_trends"][sname] = classify_trend([(p["x"], p["y"]) for p in pts])

    sb = spec.get("scale_bar")
    if isinstance(sb, dict) and sb.get("bar_px", 0) > 0:
        ratio = float(sb["physical_value"]) / float(sb["bar_px"])
        out["scale_bar_measurements"] = [{
            "feature": m.get("label", ""), "length_px": m["length_px"],
            "physical_length": round(float(m["length_px"]) * ratio, 6), "unit": sb.get("unit", "unit_not_reported"),
            "uncertainty_margin": round(px_err * ratio, 6), "is_approximate": True,
            "pixel_uncertainty_bound": {"px_err": px_err, "physical_err": round(px_err * ratio, 6)},
        } for m in spec.get("features_px", [])]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect, crop, and calibrate scientific figures (V3).")
    ap.add_argument("--inspect-image", type=Path, default=None, help="Inspect an image/SVG and generate axis/panel/ruler crops")
    ap.add_argument("--crop-dir", type=Path, default=None, help="Directory for cropped inspection images (must be in /app/work, never /app/output)")
    ap.add_argument("--spec", type=Path, default=None, help="Calibration JSON spec for linear/log10/log2/dual_y/scale_bar")
    ap.add_argument("--out", type=Path, default=None, help="Output JSON path")
    args = ap.parse_args()

    wdir = default_work_dir()
    crop_dir = args.crop_dir or (wdir / "figure_crops")
    if args.inspect_image:
        res = inspect_svg(args.inspect_image) if args.inspect_image.suffix.lower() == ".svg" else detect_plot_structure_and_crop(args.inspect_image, crop_dir, write_crops=True)
        out_p = args.out or (wdir / f"{args.inspect_image.stem}_inspection.json")
    elif args.spec:
        res = run_calibration(json.loads(args.spec.read_text(encoding="utf-8")))
        out_p = args.out or (wdir / "digitized_points.json")
    else:
        ap.print_help()
        return 0
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
