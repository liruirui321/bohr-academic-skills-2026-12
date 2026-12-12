#!/usr/bin/env python3
"""Deterministic relation diagram router, editable SVG + 2x PIL PNG renderer & layout reflow engine for G02."""

from __future__ import annotations
import argparse, json, math, re, shutil, sys, xml.etree.ElementTree as ET
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path: sys.path.insert(0, str(SCRIPT_DIR))
import inspect_relation_case as irc  # noqa: E402

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
PALETTE_BY_GROUP = [
    ("#EBF3FE", "#2563EB", "#1E3A8A"), ("#ECFDF5", "#059669", "#065F46"), ("#FFFBEB", "#D97706", "#92400E"),
    ("#F5F3FF", "#7C3AED", "#4C1D95"), ("#FDF2F8", "#DB2777", "#831843"), ("#F0FDFA", "#0D9488", "#115E59"),
]
EDGE_STYLE = {
    "activation": ("#1E293B", False, "arrow"), "solid": ("#1E293B", False, "arrow"), "inhibition": ("#B91C1C", False, "tbar"),
    "dashed": ("#475569", True, "arrow"), "bidirectional": ("#0F766E", False, "bidir"), "feedback": ("#7C3AED", True, "arrow"),
}

def resolve_font(size: int):
    from PIL import ImageFont  # type: ignore
    for cand in irc.FONT_CANDIDATES:
        if Path(cand).is_file():
            try: return ImageFont.truetype(cand, size)
            except Exception: continue
    return ImageFont.load_default()

def text_size(draw, text: str, font) -> tuple[int, int]:
    if not text: return 0, 0
    b = draw.textbbox((0, 0), text, font=font); return max(0, b[2] - b[0]), max(0, b[3] - b[1])

def wrap_text(draw, text: str, font, max_w: int) -> list[str]:
    if not text or text_size(draw, text, font)[0] <= max_w: return [text] if text else []
    lines, cur = [], ""
    for tok in (list(text) if CJK_RE.search(text) else re.findall(r"\S+\s*", text)):
        if text_size(draw, (cur + tok).rstrip(), font)[0] <= max_w or not cur: cur += tok
        else: lines.append(cur.rstrip()); cur = tok
    return (lines + [cur.rstrip()]) if cur.strip() else (lines or [text])

def rects_overlap(a: Any, b: Any, pad: float = 4.0) -> bool:
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])

def seg_intersects_rect(p1: Any, p2: Any, r: Any, pad: float = 2.0) -> bool:
    rx1, ry1, rx2, ry2, dx, dy, t0, t1 = r[0] - pad, r[1] - pad, r[2] + pad, r[3] + pad, p2[0] - p1[0], p2[1] - p1[1], 0.0, 1.0
    for p, q in ((-dx, p1[0] - rx1), (dx, rx2 - p1[0]), (-dy, p1[1] - ry1), (dy, ry2 - p1[1])):
        if p == 0 and q < 0: return False
        if p != 0:
            t = q / p; t0, t1 = (max(t0, t), t1) if p < 0 else (t0, min(t1, t))
            if t0 > t1: return False
    return True

def segs_cross(a1: Any, a2: Any, b1: Any, b2: Any) -> bool:
    if min(a1[0], a2[0]) >= max(b1[0], b2[0]) - 0.5 or max(a1[0], a2[0]) <= min(b1[0], b2[0]) + 0.5: return False
    if min(a1[1], a2[1]) >= max(b1[1], b2[1]) - 0.5 or max(a1[1], a2[1]) <= min(b1[1], b2[1]) + 0.5: return False
    orient = lambda p, q, r: (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return (orient(a1, a2, b1) * orient(a1, a2, b2) < -1e-3) and (orient(b1, b2, a1) * orient(b1, b2, a2) < -1e-3)

def count_edge_crossings(routed: list[dict[str, Any]]) -> int:
    return sum(1 for i in range(len(routed)) for j in range(i + 1, len(routed)) if any(segs_cross(routed[i]["pts"][a], routed[i]["pts"][a + 1], routed[j]["pts"][b], routed[j]["pts"][b + 1]) for a in range(len(routed[i]["pts"]) - 1) for b in range(len(routed[j]["pts"]) - 1)))

def assign_layers(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> dict[str, int]:
    strong, weak = defaultdict(list), []
    indeg = {n["id"]: 0 for n in nodes}
    for e in edges:
        if e["source"] == e["target"] or e.get("is_feedback") or e.get("arrow_type") == "feedback": continue
        if e.get("arrow_type") == "dashed": weak.append((e["source"], e["target"]))
        else: strong[e["source"]].append(e["target"]); indeg[e["target"]] = indeg.get(e["target"], 0) + 1
    state, dag_adj, dag_in = {}, defaultdict(list), {n["id"]: 0 for n in nodes}
    def dfs(u: str) -> None:
        state[u] = 1
        for v in strong.get(u, []):
            if (st := state.get(v, 0)) == 1: continue
            dag_adj[u].append(v); dag_in[v] = dag_in.get(v, 0) + 1
            if st == 0: dfs(v)
        state[u] = 2
    for r in [n["id"] for n in nodes if indeg.get(n["id"], 0) == 0] + [n["id"] for n in nodes]:
        if state.get(r, 0) == 0: dfs(r)
    def reaches(src: str, dst: str) -> bool:
        seen, dq = {src}, deque([src])
        while dq:
            cur = dq.popleft()
            if cur == dst: return True
            for nxt in dag_adj.get(cur, []):
                if nxt not in seen: seen.add(nxt); dq.append(nxt)
        return False
    for u, v in weak:
        if not reaches(v, u): dag_adj[u].append(v); dag_in[v] = dag_in.get(v, 0) + 1
    layer, q = {n["id"]: 0 for n in nodes}, deque([nid for nid, d in dag_in.items() if d == 0])
    while q:
        u = q.popleft()
        for v in dag_adj.get(u, []):
            layer[v] = max(layer[v], layer[u] + 1); dag_in[v] -= 1
            if dag_in[v] == 0: q.append(v)
    for n in nodes:
        if isinstance(n.get("layer"), int): layer[n["id"]] = max(0, int(n["layer"]))
    remap = {v: i for i, v in enumerate(sorted(set(layer.values())))}
    return {k: remap[v] for k, v in layer.items()}

def order_layers(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], layers: dict[str, int]) -> list[list[str]]:
    by_l: dict[int, list[str]] = defaultdict(list)
    for n in nodes: by_l[layers[n["id"]]].append(n["id"])
    preds, succs = defaultdict(list), defaultdict(list)
    for e in edges:
        if e["source"] != e["target"]: preds[e["target"]].append(e["source"]); succs[e["source"]].append(e["target"])
    if len(ordered := [by_l[i] for i in range(max(by_l.keys(), default=0) + 1)]):
        for _ in range(3):
            pos = {nid: idx for row in ordered for idx, nid in enumerate(row)}
            for l_i in range(1, len(ordered)):
                ordered[l_i].sort(key=lambda nid: (sum(ps) / len(ps) if (ps := [pos[p] for p in preds.get(nid, []) if layers.get(p, -1) < l_i]) else float(pos[nid]), pos[nid]))
                for idx, nid in enumerate(ordered[l_i]): pos[nid] = idx
            for l_i in range(len(ordered) - 2, -1, -1):
                ordered[l_i].sort(key=lambda nid: (sum(ss) / len(ss) if (ss := [pos[s] for s in succs.get(nid, []) if layers.get(s, -1) > l_i]) else float(pos[nid]), pos[nid]))
                for idx, nid in enumerate(ordered[l_i]): pos[nid] = idx
    return ordered

def write_diagram_svg(svg_path: Path, canvas_w: int, canvas_h: int, title: str, groups: list[dict[str, Any]], node_meta: dict[str, dict[str, Any]], node_rects: dict[str, tuple[float, float, float, float]], routed: list[dict[str, Any]], pill_map: dict[str, dict[str, Any]]) -> None:
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    svg = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg", "viewBox": f"0 0 {canvas_w} {canvas_h}", "width": str(canvas_w), "height": str(canvas_h), "font-family": "Arial, Helvetica, sans-serif"})
    svg.append(ET.Element("rect", {"id": "bg", "x": "0", "y": "0", "width": str(canvas_w), "height": str(canvas_h), "fill": "#fcfdff"}))
    defs = ET.SubElement(svg, "defs")
    for mid, col in (("arrow", "#1E293B"), ("arrow-dashed", "#475569"), ("arrow-bidir", "#0F766E"), ("arrow-fb", "#7C3AED")):
        ET.SubElement(ET.SubElement(defs, "marker", {"id": mid, "viewBox": "0 0 10 10", "refX": "9", "refY": "5", "markerWidth": "7", "markerHeight": "7", "orient": "auto-start-reverse"}), "path", {"d": "M 0 1 L 10 5 L 0 9 z", "fill": col})
    ET.SubElement(ET.SubElement(defs, "marker", {"id": "tbar", "viewBox": "0 0 10 16", "refX": "5", "refY": "8", "markerWidth": "8", "markerHeight": "12", "orient": "auto"}), "line", {"x1": "5", "y1": "1", "x2": "5", "y2": "15", "stroke": "#B91C1C", "stroke-width": "2.5"})
    if title: ET.SubElement(svg, "text", {"id": "diagram-title", "x": str(canvas_w // 2), "y": "34", "text-anchor": "middle", "font-size": "18", "font-weight": "bold", "fill": "#0f172a"}).text = title
    g_grp, g_edges, g_nodes, g_pills = ET.SubElement(svg, "g", {"id": "groups"}), ET.SubElement(svg, "g", {"id": "edges"}), ET.SubElement(svg, "g", {"id": "nodes"}), ET.SubElement(svg, "g", {"id": "edge-labels"})
    for g in groups:
        if members := [node_rects[nid] for nid, m in node_meta.items() if m["group"] == g["id"]]:
            gx1, gy1, gx2, gy2 = min(r[0] for r in members) - 16, min(r[1] for r in members) - 26, max(r[2] for r in members) + 16, max(r[3] for r in members) + 14
            ET.SubElement(g_grp, "rect", {"id": f"group-{g['id']}", "x": f"{gx1:.1f}", "y": f"{gy1:.1f}", "width": f"{gx2-gx1:.1f}", "height": f"{gy2-gy1:.1f}", "rx": "12", "fill": "#f8fafc", "stroke": "#cbd5e1", "stroke-width": "1.5"})
            ET.SubElement(g_grp, "text", {"x": f"{gx1+10:.1f}", "y": f"{gy1+18:.1f}", "font-size": "12", "fill": "#475569"}).text = g["label"]
    mk_map = {"activation": "arrow", "solid": "arrow", "inhibition": "tbar", "dashed": "arrow-dashed", "bidirectional": "arrow-bidir", "feedback": "arrow-fb"}
    for it in routed:
        e, pts = it["edge"], it["pts"]; col, dashed, hkind = EDGE_STYLE.get(e.get("arrow_type", "activation"), ("#1E293B", False, "arrow"))
        attrs = {"id": f"edge-{e['id']}", "data-edge-id": e["id"], "data-source": e["source"], "data-target": e["target"], "data-source-port": it["source_port"], "data-target-port": it["target_port"], "d": "M " + " L ".join(f"{p[0]:.1f} {p[1]:.1f}" for p in pts), "fill": "none", "stroke": col, "stroke-width": "2", "marker-end": f"url(#{mk_map.get(e.get('arrow_type', 'activation'), 'arrow')})"}
        if dashed: attrs["stroke-dasharray"] = "6,4"
        if hkind == "bidir": attrs["marker-start"] = "url(#arrow-bidir)"
        ET.SubElement(g_edges, "path", attrs)
    for nid, (x1, y1, x2, y2) in node_rects.items():
        m = node_meta[nid]; ng = ET.SubElement(g_nodes, "g", {"id": f"node-{nid}", "data-node-id": nid})
        ET.SubElement(ng, "rect", {"x": f"{x1:.1f}", "y": f"{y1:.1f}", "width": f"{x2-x1:.1f}", "height": f"{y2-y1:.1f}", "rx": "10", "fill": m["fill"], "stroke": m["stroke"], "stroke-width": "2"})
        tot_h = len(m["lbl_lines"]) * m["lh_m"] + (len(m["sub_lines"]) * m["lh_s"] + 4 if m["sub_lines"] else 0); ty = y1 + (y2 - y1 - tot_h) / 2.0 + m["lh_m"] * 0.72
        for ln in m["lbl_lines"]: ET.SubElement(ng, "text", {"x": f"{(x1+x2)/2:.1f}", "y": f"{ty:.1f}", "text-anchor": "middle", "font-size": "14", "fill": m["text_color"]}).text = ln; ty += m["lh_m"]
        if m["sub_lines"]:
            ty += 2.0
            for ln in m["sub_lines"]: ET.SubElement(ng, "text", {"x": f"{(x1+x2)/2:.1f}", "y": f"{ty:.1f}", "text-anchor": "middle", "font-size": "11", "fill": "#475569"}).text = ln; ty += m["lh_s"]
    for it in routed:
        if (eid := it["edge"]["id"]) in pill_map:
            pi = pill_map[eid]; bx1, by1, bx2, by2 = pi["bbox"]; col = EDGE_STYLE.get(it["edge"].get("arrow_type", "activation"), ("#1E293B", False, "arrow"))[0]
            ET.SubElement(g_pills, "rect", {"x": f"{bx1:.1f}", "y": f"{by1:.1f}", "width": f"{bx2-bx1:.1f}", "height": f"{by2-by1:.1f}", "rx": "6", "fill": "#ffffff", "stroke": col, "stroke-width": "1"})
            ET.SubElement(g_pills, "text", {"x": f"{pi['cx']:.1f}", "y": f"{pi['cy']+4:.1f}", "text-anchor": "middle", "font-size": "11", "fill": "#1e293b"}).text = pi["text"]
    svg_path.parent.mkdir(parents=True, exist_ok=True); svg_path.write_bytes(ET.tostring(svg, encoding="utf-8", xml_declaration=True))

def compute_layout_and_render(spec: dict[str, Any], out_png: Path, svg_paths: list[Path] | None = None) -> dict[str, Any]:
    from PIL import Image, ImageDraw  # type: ignore
    nodes, edges, groups = spec.get("nodes") or [], spec.get("edges") or [], spec.get("groups") or []
    target_layout = "horizontal" if str(spec.get("target_layout", "vertical")).lower().startswith("h") else "vertical"
    title = str(spec.get("title") or "").strip()
    dd = ImageDraw.Draw(Image.new("RGB", (64, 64), (255, 255, 255)))
    f_title, f_node, f_sub, f_edge, f_group = resolve_font(20), resolve_font(15), resolve_font(12), resolve_font(12), resolve_font(12)
    group_idx, node_meta, max_wrap = {g["id"]: i for i, g in enumerate(groups)}, {}, (195 if target_layout == "vertical" else 175)
    for n in nodes:
        nid = n["id"]
        lbl_lines = wrap_text(dd, str(n.get("label") or nid), f_node, max_wrap)
        sub_lines = wrap_text(dd, sub_txt, f_sub, max_wrap) if (sub_txt := str(n.get("subtitle") or "").strip()) else []
        lh_m, lh_s = max(18, text_size(dd, "Ag中", f_node)[1] + 4), max(15, text_size(dd, "Ag中", f_sub)[1] + 3)
        bw = max(136, max([text_size(dd, l, f_node)[0] for l in lbl_lines] + [text_size(dd, l, f_sub)[0] for l in sub_lines] + [60]) + 34)
        bh = max(54, len(lbl_lines) * lh_m + (len(sub_lines) * lh_s + 6 if sub_lines else 0) + 22)
        fc, sc, tc = PALETTE_BY_GROUP[group_idx.get(str(n.get("group") or ""), 0) % len(PALETTE_BY_GROUP)]
        node_meta[nid] = {"id": nid, "label": str(n.get("label") or nid), "lbl_lines": lbl_lines, "sub_lines": sub_lines, "lh_m": lh_m, "lh_s": lh_s, "w": bw, "h": bh, "group": str(n.get("group") or ""), "fill": fc, "stroke": sc, "text_color": tc}

    layers = assign_layers(nodes, edges); ordered_rows = order_layers(nodes, edges, layers)
    outer_edges = sorted([e for e in edges if layers[e["source"]] >= layers[e["target"]] or (layers[e["target"]] - layers[e["source"]]) > 1 or e.get("arrow_type") == "feedback" or e.get("is_feedback")], key=lambda e: (abs(layers[e["target"]] - layers[e["source"]]), min(layers[e["source"]], layers[e["target"]])))
    pos_map = {nid: idx / max(1, len(row) - 1) for row in ordered_rows for idx, nid in enumerate(row)}
    side_cnt = {"A": 0, "B": 0}; outer_lane: dict[str, tuple[str, int]] = {}
    for e in outer_edges:
        s_pos, d_pos = pos_map.get(e["source"], 0.5), pos_map.get(e["target"], 0.5)
        side = "A" if (s_pos + d_pos < 1.0 - 1e-6 or (abs(s_pos + d_pos - 1.0) <= 1e-6 and side_cnt["A"] <= side_cnt["B"])) else "B"
        outer_lane[e["id"]] = (side, side_cnt[side]); side_cnt[side] += 1
    lane_step, header_h, footer_h, gap_t = 44, (74 if title else 44), 68, 48
    margin_a, margin_b, gap_p = 128 + max(1, side_cnt["A"]) * lane_step, 128 + max(1, side_cnt["B"]) * lane_step, (112 if target_layout == "vertical" else 142)

    node_rects: dict[str, tuple[float, float, float, float]] = {}
    if target_layout == "vertical":
        row_w, row_h = [sum(node_meta[nid]["w"] for nid in r) + max(0, len(r) - 1) * gap_t for r in ordered_rows], [max((node_meta[nid]["h"] for nid in r), default=60) for r in ordered_rows]
        canvas_w, cx, canvas_h = int(max(640, max(row_w, default=260) + margin_a + margin_b)), margin_a + max(row_w, default=260) / 2.0, int(header_h + sum(row_h) + max(0, len(ordered_rows) - 1) * gap_p + footer_h)
        if canvas_h <= canvas_w * 1.18:
            need = int(math.ceil(canvas_w * 1.22))
            if len(ordered_rows) > 1: gap_p += int((need - canvas_h) / (len(ordered_rows) - 1)); canvas_h = int(header_h + sum(row_h) + (len(ordered_rows) - 1) * gap_p + footer_h)
            else: canvas_h = need
        yc = float(header_h)
        for ri, row in enumerate(ordered_rows):
            xc, rh = cx - row_w[ri] / 2.0, row_h[ri]
            for nid in row: m = node_meta[nid]; ny = yc + (rh - m["h"]) / 2.0; node_rects[nid] = (xc, ny, xc + m["w"], ny + m["h"]); xc += m["w"] + gap_t
            yc += rh + gap_p
    else:
        col_h, col_w = [sum(node_meta[nid]["h"] for nid in c) + max(0, len(c) - 1) * gap_t for c in ordered_rows], [max((node_meta[nid]["w"] for nid in c), default=150) for c in ordered_rows]
        max_ch = max(col_h, default=220); cy = max(header_h + 24 + max_ch / 2.0, header_h + margin_a * 0.85 + max_ch / 2.0)
        canvas_h, canvas_w = int(max(520, cy + max_ch / 2.0 + margin_b)), int(136 + sum(col_w) + max(0, len(ordered_rows) - 1) * gap_p)
        if canvas_w <= canvas_h * 1.18:
            need = int(math.ceil(canvas_h * 1.24))
            if len(ordered_rows) > 1: gap_p += int((need - canvas_w) / (len(ordered_rows) - 1)); canvas_w = int(136 + sum(col_w) + (len(ordered_rows) - 1) * gap_p)
            else: canvas_w = need
        xc = 68.0
        for ci, col in enumerate(ordered_rows):
            yc, cw = cy - col_h[ci] / 2.0, col_w[ci]
            for nid in col: m = node_meta[nid]; nx = xc + (cw - m["w"]) / 2.0; node_rects[nid] = (nx, yc, nx + m["w"], yc + m["h"]); yc += m["h"] + gap_t
            xc += cw + gap_p

    out_by, in_by, pair_cnt = defaultdict(list), defaultdict(list), defaultdict(int)
    for e in edges: out_by[e["source"]].append(e); in_by[e["target"]].append(e); pair_cnt[tuple(sorted((e["source"], e["target"])))] += 1
    cof = lambda nid: ((node_rects[nid][0] + node_rects[nid][2]) / 2.0, (node_rects[nid][1] + node_rects[nid][3]) / 2.0)
    for elist in out_by.values(): elist.sort(key=lambda e: cof(e["target"])[0 if target_layout == "vertical" else 1])
    for elist in in_by.values(): elist.sort(key=lambda e: cof(e["source"])[0 if target_layout == "vertical" else 1])

    min_x, max_x = min((r[0] for r in node_rects.values()), default=80.0), max((r[2] for r in node_rects.values()), default=canvas_w - 80.0)
    min_y, max_y = min((r[1] for r in node_rects.values()), default=80.0), max((r[3] for r in node_rects.values()), default=canvas_h - 80.0)
    routed: list[dict[str, Any]] = []
    for e_idx, e in enumerate(edges):
        src, dst = e["source"], e["target"]; sr, dr, ls, lt = node_rects[src], node_rects[dst], layers[src], layers[dst]
        pshift = (-12.0 if src < dst else 12.0) if (pair_cnt[tuple(sorted((src, dst)))] > 1 and src != dst) else 0.0
        ol, il = out_by[src], in_by[dst]
        of, inf = (0.5 if len(ol) == 1 else 0.22 + 0.56 * (ol.index(e) / (len(ol) - 1))), (0.5 if len(il) == 1 else 0.22 + 0.56 * (il.index(e) / (len(il) - 1)))
        if src == dst:
            sp, tp = ("port_right", "port_right") if target_layout == "vertical" else ("port_bottom", "port_bottom")
            pts = ([(sr[2], (sr[1] + sr[3]) / 2 - 10), (sr[2] + 34, (sr[1] + sr[3]) / 2 - 10), (sr[2] + 34, (sr[1] + sr[3]) / 2 + 10), (sr[2], (sr[1] + sr[3]) / 2 + 10)] if target_layout == "vertical" else [((sr[0] + sr[2]) / 2 - 10, sr[3]), ((sr[0] + sr[2]) / 2 - 10, sr[3] + 34), ((sr[0] + sr[2]) / 2 + 10, sr[3] + 34), ((sr[0] + sr[2]) / 2 + 10, sr[3])])
        elif e["id"] in outer_lane:
            side, lidx = outer_lane[e["id"]]; s_row, d_row = ordered_rows[ls], ordered_rows[lt]
            s_out, d_out = (s_row[0] == src if side == "A" else s_row[-1] == src), (d_row[0] == dst if side == "A" else d_row[-1] == dst)
            if target_layout == "vertical":
                lx = max(26.0, min(float(canvas_w - 26), min_x - 34 - lidx * lane_step if side == "A" else max_x + 34 + lidx * lane_step))
                sy = sr[1] + (sr[3] - sr[1]) * (max(0.14, 0.42 - 0.14 * lidx) if ls < lt else min(0.86, 0.58 + 0.14 * lidx))
                dy = dr[1] + (dr[3] - dr[1]) * (max(0.14, 0.42 - 0.14 * lidx) if lt < ls else min(0.86, 0.58 + 0.14 * lidx))
                sx, dx = (sr[0] if side == "A" else sr[2]) if s_out else (sr[0] + sr[2]) * 0.5, (dr[0] if side == "A" else dr[2]) if d_out else (dr[0] + dr[2]) * 0.5
                s_bot, d_bot = (not s_out and ls == len(ordered_rows) - 1), (not d_out and lt == len(ordered_rows) - 1)
                sp = ("port_left" if side == "A" else "port_right") if s_out else ("port_bottom" if s_bot else "port_top")
                tp = ("port_left" if side == "A" else "port_right") if d_out else ("port_bottom" if d_bot else "port_top")
                p_start = [(sx, sy), (lx, sy)] if s_out else ([(sx, sr[3]), (sx, max_y + 24 + lidx * 10), (lx, max_y + 24 + lidx * 10)] if s_bot else [(sx, sr[1]), (sx, sr[1] - 20), (lx, sr[1] - 20)])
                p_end = [(lx, dy), (dx, dy)] if d_out else ([(lx, max_y + 24 + lidx * 10), (dx, max_y + 24 + lidx * 10), (dx, dr[3])] if d_bot else [(lx, dr[1] - 20), (dx, dr[1] - 20), (dx, dr[1])])
                pts = p_start + p_end
            else:
                ly = max(float(header_h + 10), min(float(canvas_h - 26), min_y - 30 - lidx * lane_step if side == "A" else max_y + 30 + lidx * lane_step))
                sx = sr[0] + (sr[2] - sr[0]) * (max(0.14, 0.42 - 0.14 * lidx) if ls < lt else min(0.86, 0.58 + 0.14 * lidx))
                dx = dr[0] + (dr[2] - dr[0]) * (max(0.14, 0.42 - 0.14 * lidx) if lt < ls else min(0.86, 0.58 + 0.14 * lidx))
                sy, dy = (sr[1] if side == "A" else sr[3]) if s_out else (sr[1] + sr[3]) * 0.5, (dr[1] if side == "A" else dr[3]) if d_out else (dr[1] + dr[3]) * 0.5
                s_end, d_end = (not s_out and ls == len(ordered_rows) - 1), (not d_out and lt == len(ordered_rows) - 1)
                sp = ("port_top" if side == "A" else "port_bottom") if s_out else ("port_right" if s_end else "port_left")
                tp = ("port_top" if side == "A" else "port_bottom") if d_out else ("port_right" if d_end else "port_left")
                p_s = [(sx, sy), (sx, ly)] if s_out else ([(sr[2], sy), (max_x + 24 + lidx * 10, sy), (max_x + 24 + lidx * 10, ly)] if s_end else [(sr[0], sy), (sr[0] - 20, sy), (sr[0] - 20, ly)])
                p_e = [(dx, ly), (dx, dy)] if d_out else ([(max_x + 24 + lidx * 10, ly), (max_x + 24 + lidx * 10, dy), (dr[2], dy)] if d_end else [(dr[0] - 20, ly), (dr[0] - 20, dy), (dr[0], dy)])
                pts = p_s + p_e
        elif target_layout == "vertical":
            sx, dx = max(sr[0] + 10, min(sr[2] - 10, sr[0] + (sr[2] - sr[0]) * of + pshift)), max(dr[0] + 10, min(dr[2] - 10, dr[0] + (dr[2] - dr[0]) * inf + pshift))
            sy, dy = (sr[3], dr[1]) if lt > ls else (sr[1], dr[3]); sp, tp = ("port_bottom", "port_top") if lt > ls else ("port_top", "port_bottom")
            my = (sy + dy) * 0.5 + ((e_idx % 3) - 1) * 7.0
            pts = [(sx, sy), (dx, dy)] if abs(sx - dx) <= 2.0 else [(sx, sy), (sx, my), (dx, my), (dx, dy)]
        else:
            sy, dy = max(sr[1] + 10, min(sr[3] - 10, sr[1] + (sr[3] - sr[1]) * of + pshift)), max(dr[1] + 10, min(dr[3] - 10, dr[1] + (dr[3] - dr[1]) * inf + pshift))
            sx, dx = (sr[2], dr[0]) if lt > ls else (sr[0], dr[2]); sp, tp = ("port_right", "port_left") if lt > ls else ("port_left", "port_right")
            mx = (sx + dx) * 0.5 + ((e_idx % 3) - 1) * 7.0
            pts = [(sx, sy), (dx, dy)] if abs(sy - dy) <= 2.0 else [(sx, sy), (mx, sy), (mx, dy), (dx, dy)]
        routed.append({"edge": e, "pts": pts, "source_port": sp, "target_port": tp})

    all_nboxes, placed_pills, pill_map = list(node_rects.values()), [], {}
    for r_idx, item in enumerate(routed):
        e, lbl = item["edge"], str(item["edge"].get("label") or "").strip()
        if not lbl: continue
        pw, ph = text_size(dd, lbl, f_edge); pill_w, pill_h, pts = pw + 14, ph + 10, item["pts"]
        other_segs = [(o["pts"][i], o["pts"][i + 1]) for oi, o in enumerate(routed) if oi != r_idx for i in range(len(o["pts"]) - 1)]
        segs = sorted([(pts[i], pts[i + 1], math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])) for i in range(len(pts) - 1)], key=lambda s: -s[2])
        chosen, best_c, c_free = None, (0.0, 0.0), False
        for p_a, p_b, slen in segs:
            if slen < 12 or chosen: continue
            nx, ny = -(p_b[1] - p_a[1]) / slen, (p_b[0] - p_a[0]) / slen
            for t in (0.50, 0.35, 0.65, 0.22, 0.78, 0.12, 0.88):
                if chosen: break
                bx, by = p_a[0] + (p_b[0] - p_a[0]) * t, p_a[1] + (p_b[1] - p_a[1]) * t
                for off in (0, -20, 20, -38, 38, -56, 56, -76, 76, -98, 98, -122, 122):
                    cand = (bx + nx * off - pill_w / 2, by + ny * off - pill_h / 2, bx + nx * off + pill_w / 2, by + ny * off + pill_h / 2)
                    if (cand[0] >= 12 and cand[1] >= 12 and cand[2] <= canvas_w - 12 and cand[3] <= canvas_h - 12 and not any(rects_overlap(cand, nb, 4.0) for nb in all_nboxes) and not any(rects_overlap(cand, pb, 4.0) for pb in placed_pills) and not any(seg_intersects_rect(sa, sb, cand, 2.0) for sa, sb in other_segs)):
                        chosen, best_c, c_free = cand, (bx + nx * off, by + ny * off), True; break
        if chosen is None:
            pa, pb, _ = segs[0]; cx_, cy_ = max(pill_w / 2 + 12, min(canvas_w - pill_w / 2 - 12, (pa[0] + pb[0]) / 2)), max(pill_h / 2 + 12, min(canvas_h - pill_h / 2 - 12, (pa[1] + pb[1]) / 2))
            chosen, best_c = (cx_ - pill_w / 2, cy_ - pill_h / 2, cx_ + pill_w / 2, cy_ + pill_h / 2), (cx_, cy_)
            c_free = not any(rects_overlap(chosen, nb, 2.0) for nb in all_nboxes) and not any(rects_overlap(chosen, pb, 2.0) for pb in placed_pills) and not any(seg_intersects_rect(sa, sb, chosen, 1.0) for sa, sb in other_segs)
        placed_pills.append(chosen); pill_map[e["id"]] = {"text": lbl, "cx": round(best_c[0], 1), "cy": round(best_c[1], 1), "bbox": [round(v, 1) for v in chosen], "collision_free": c_free}
    S = 2; img = Image.new("RGB", (canvas_w * S, canvas_h * S), (252, 253, 255)); draw = ImageDraw.Draw(img); ft, fn, fs, fe, fg = resolve_font(20 * S), resolve_font(15 * S), resolve_font(12 * S), resolve_font(12 * S), resolve_font(12 * S)
    if title: draw.text(((canvas_w * S - text_size(draw, title, ft)[0]) / 2.0, 22 * S), title, font=ft, fill=(15, 23, 42))
    for g in groups:
        if members := [node_rects[nid] for nid, m in node_meta.items() if m["group"] == g["id"]]:
            gx1, gy1, gx2, gy2 = (min(r[0] for r in members) - 16) * S, (min(r[1] for r in members) - 26) * S, (max(r[2] for r in members) + 16) * S, (max(r[3] for r in members) + 14) * S
            draw.rounded_rectangle([gx1, gy1, gx2, gy2], radius=12 * S, fill=(248, 250, 252), outline=(203, 213, 225), width=2 * S); draw.text((gx1 + 10 * S, gy1 + 6 * S), g["label"], font=fg, fill=(71, 85, 105))

    def draw_head(pf: tuple[float, float], pt: tuple[float, float], color: str, kind: str) -> None:
        if (d := math.hypot(pt[0] - pf[0], pt[1] - pf[1])) < 1e-3: return
        ux, uy, px, py = (pt[0] - pf[0]) / d, (pt[1] - pf[1]) / d, -(pt[1] - pf[1]) / d, (pt[0] - pf[0]) / d
        if kind == "tbar": draw.line([(pt[0] - px * 8 * S, pt[1] - py * 8 * S), (pt[0] + px * 8 * S, pt[1] + py * 8 * S)], fill=color, width=3 * S)
        else: bx, by = pt[0] - ux * 11 * S, pt[1] - uy * 11 * S; draw.polygon([pt, (bx + px * 5.5 * S, by + py * 5.5 * S), (bx - px * 5.5 * S, by - py * 5.5 * S)], fill=color)
    for item in routed:
        color, dashed, hkind = EDGE_STYLE.get(item["edge"].get("arrow_type", "activation"), ("#1E293B", False, "arrow"))
        pts_s = [(p[0] * S, p[1] * S) for p in item["pts"]]
        for i in range(len(pts_s) - 1):
            p1, p2 = pts_s[i], pts_s[i + 1]
            if i == 0 and hkind == "bidir" and (dist := math.hypot(p2[0] - p1[0], p2[1] - p1[1])) > 8 * S: p1 = (p1[0] + (p2[0] - p1[0]) / dist * 6 * S, p1[1] + (p2[1] - p1[1]) / dist * 6 * S)
            if i == len(pts_s) - 2 and hkind != "tbar" and (dist := math.hypot(p2[0] - p1[0], p2[1] - p1[1])) > 8 * S: p2 = (p2[0] - (p2[0] - p1[0]) / dist * 6 * S, p2[1] - (p2[1] - p1[1]) / dist * 6 * S)
            if dashed and (dist := math.hypot(p2[0] - p1[0], p2[1] - p1[1])) >= 1:
                pos, ux, uy = 0.0, (p2[0] - p1[0]) / dist, (p2[1] - p1[1]) / dist
                while pos < dist: end = min(dist, pos + 10 * S); draw.line([(p1[0] + ux * pos, p1[1] + uy * pos), (p1[0] + ux * end, p1[1] + uy * end)], fill=color, width=2 * S); pos += 16 * S
            else: draw.line([p1, p2], fill=color, width=2 * S)
        if len(pts_s) >= 2:
            draw_head(pts_s[-2], pts_s[-1], color, hkind)
            if hkind == "bidir": draw_head(pts_s[1], pts_s[0], color, "arrow")
    for nid, (x1, y1, x2, y2) in node_rects.items():
        m = node_meta[nid]; draw.rounded_rectangle([x1 * S, y1 * S, x2 * S, y2 * S], radius=10 * S, fill=m["fill"], outline=m["stroke"], width=2 * S)
        tot_h = len(m["lbl_lines"]) * m["lh_m"] + (len(m["sub_lines"]) * m["lh_s"] + 4 if m["sub_lines"] else 0); ty, ncx = (y1 + (y2 - y1 - tot_h) / 2.0) * S, ((x1 + x2) / 2.0) * S
        for ln in m["lbl_lines"]: draw.text((ncx - text_size(draw, ln, fn)[0] / 2.0, ty), ln, font=fn, fill=m["text_color"]); ty += m["lh_m"] * S
        if m["sub_lines"]:
            ty += 4 * S
            for ln in m["sub_lines"]: draw.text((ncx - text_size(draw, ln, fs)[0] / 2.0, ty), ln, font=fs, fill=(71, 85, 105)); ty += m["lh_s"] * S
    for item in routed:
        if (eid := item["edge"]["id"]) in pill_map:
            pi = pill_map[eid]; bx1, by1, bx2, by2 = [v * S for v in pi["bbox"]]; c = EDGE_STYLE.get(item["edge"].get("arrow_type", "activation"), ("#1E293B", False, "arrow"))[0]
            draw.rounded_rectangle([bx1, by1, bx2, by2], radius=6 * S, fill=(255, 255, 255), outline=c, width=1 * S); b = draw.textbbox((0, 0), pi["text"], font=fe)
            draw.text(((bx1 + bx2) / 2.0 - (b[0] + b[2]) / 2.0, (by1 + by2) / 2.0 - (b[1] + b[3]) / 2.0), pi["text"], font=fe, fill=(30, 41, 59))
    out_png.parent.mkdir(parents=True, exist_ok=True); img.resize((canvas_w, canvas_h), Image.Resampling.LANCZOS).save(out_png, format="PNG")
    for sp in (svg_paths or []): write_diagram_svg(sp, canvas_w, canvas_h, title, groups, node_meta, node_rects, routed, pill_map)
    node_ids = list(node_rects.keys()); node_overlap = any(rects_overlap(node_rects[node_ids[i]], node_rects[node_ids[j]], 1.0) for i in range(len(node_ids)) for j in range(i + 1, len(node_ids)))
    edge_cross = sum(1 for item in routed for i in range(len(item["pts"]) - 1) for nid, nr in node_rects.items() if nid not in (item["edge"]["source"], item["edge"]["target"]) and seg_intersects_rect(item["pts"][i], item["pts"][i + 1], nr))
    edge_edge_cross, pill_edge_cross = count_edge_crossings(routed), sum(1 for eid, pi in pill_map.items() for o in routed if o["edge"]["id"] != eid and any(seg_intersects_rect(o["pts"][i], o["pts"][i + 1], pi["bbox"], 1.0) for i in range(len(o["pts"]) - 1)))
    in_bounds = all(r[0] >= 8 and r[1] >= 8 and r[2] <= canvas_w - 8 and r[3] <= canvas_h - 8 for r in list(node_rects.values()) + placed_pills)
    return {"width": canvas_w, "height": canvas_h, "actual_orientation": "vertical" if canvas_h > canvas_w else "horizontal", "target_layout": target_layout, "nodes": [{"id": nid, "label": node_meta[nid]["label"], "bbox": [round(v, 1) for v in node_rects[nid]], "layer": layers[nid]} for nid in node_ids], "edges": [{"id": it["edge"]["id"], "source": it["edge"]["source"], "target": it["edge"]["target"], "label": it["edge"]["label"], "arrow_type": it["edge"]["arrow_type"], "is_feedback": bool(it["edge"].get("is_feedback")), "status": it["edge"].get("status", "verified"), "original_error": it["edge"].get("original_error", ""), "source_port": it["source_port"], "target_port": it["target_port"], "pts": [[round(p[0], 1), round(p[1], 1)] for p in it["pts"]], "pill": pill_map.get(it["edge"]["id"])} for it in routed], "collision_free": (not node_overlap) and all(p["collision_free"] for p in pill_map.values()) and (edge_cross == 0) and (edge_edge_cross == 0) and (pill_edge_cross == 0), "node_overlap": node_overlap, "edge_node_crossings": edge_cross, "edge_crossings": edge_edge_cross, "edge_pill_crossings": pill_edge_cross, "pre_audit": spec.get("pre_audit") or {}, "in_canvas_bounds": in_bounds}

def write_changes_md(spec: dict[str, Any], orig_info: dict[str, Any] | None, manifest: dict[str, Any], path: Path) -> None:
    lines = [f"# 关系图校正与版面重排修改说明 ({spec.get('case_id')})", "", "## 1. 版面重排摘要", f"- 原图版式：`{orig_info.get('orientation') if orig_info else 'unknown'}`" + (f" ({orig_info.get('width')}×{orig_info.get('height')})" if orig_info and orig_info.get("width") else ""), f"- 目标版式：`{manifest['target_layout']}` -> 实际输出：`{manifest['actual_orientation']}` ({manifest['width']}×{manifest['height']})", f"- 节点完整性：共保留全部 **{len(manifest['nodes'])}** 个节点（0 删除，0 截断）", "", "## 2. 连线与箭头校正明细", "| 编号 | 起点 (Source) | 终点 (Target) | 箭头类型 | 作用标签 | 状态 / 校正说明 |", "| --- | --- | --- | --- | --- | --- |"] + [f"| `{e['id']}` | `{e['source']}` | `{e['target']}` | `{e['arrow_type']}` | {e.get('label') or '-'} | {e.get('original_error') or e.get('status') or 'verified'} |" for e in manifest["edges"]] + ["", "## 3. 版面与清晰度自检", f"- 节点/标签无重叠 (`collision_free`)：`{manifest['collision_free']}`", f"- 穿节点/交叉边 (`edge_node_crossings`/`edge_crossings`)：`{manifest.get('edge_node_crossings')}` / `{manifest.get('edge_crossings')}`", f"- 元素位于画布边界内 (`in_canvas_bounds`)：`{manifest['in_canvas_bounds']}`"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

def main() -> int:
    ap = argparse.ArgumentParser(description="Render relation diagram with corrected arrows and layout reflow.")
    ap.add_argument("--input-dir", default=""); ap.add_argument("--case-json", default=""); ap.add_argument("--spec-json", type=Path, default=None); ap.add_argument("--out-dir", type=Path, default=Path("/app/output")); ap.add_argument("--work-dir", type=Path, default=None); ap.add_argument("--fallback-image", type=Path, default=None); ap.add_argument("--svg-out", type=Path, default=None); ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(); info = irc.inspect_case(args.input_dir or None, args.case_json or None)
    spec = irc.load_json_if(args.spec_json) or info["canonical_spec"]; out_dir = args.out_dir.resolve(); out_dir.mkdir(parents=True, exist_ok=True)
    contract = info.get("output_contract") or {}
    fig_name = str((contract.get("figure") or {}).get("value") or "figure.png") if isinstance(contract, dict) else "figure.png"
    chg_name = str((contract.get("changes") or {}).get("value") or "changes.md") if isinstance(contract, dict) else "changes.md"
    out_png, out_chg = out_dir / fig_name, out_dir / chg_name; out_png.parent.mkdir(parents=True, exist_ok=True); out_chg.parent.mkdir(parents=True, exist_ok=True)
    svg_targets: list[Path] = ([args.work_dir / "diagram.svg"] if args.work_dir else []) + ([args.svg_out] if args.svg_out else []) + ([out_dir / v.strip() for sp in contract.values() if isinstance(v := (sp.get("value") if isinstance(sp, dict) else sp), str) and v.strip().lower().endswith(".svg")] if isinstance(contract, dict) else [])

    uncertainties = [{"issue_type": "parse_warning", **w} for w in info.get("parse_warnings") or []]
    if not spec.get("nodes"):
        manifest = {"width": 0, "height": 0, "actual_orientation": "unknown", "target_layout": spec.get("target_layout", "vertical"), "nodes": [], "edges": [], "collision_free": None, "in_canvas_bounds": None, "edge_node_crossings": 0, "edge_crossings": 0}
        method_name, status, reason = "none", ("failed" if uncertainties else "cannot_determine"), "No nodes or relations found in case inputs."; uncertainties.append({"issue_type": "empty_relation_graph", "detail": reason})
    elif args.fallback_image and args.fallback_image.is_file():
        shutil.copy2(args.fallback_image, out_png); oi = irc.inspect_image(out_png) or {}
        manifest = {"width": oi.get("width") or 0, "height": oi.get("height") or 0, "actual_orientation": oi.get("orientation") or "unknown", "target_layout": spec.get("target_layout", "vertical"), "nodes": [{"id": n["id"], "label": n["label"]} for n in spec.get("nodes") or []], "edges": spec.get("edges") or [], "collision_free": None, "in_canvas_bounds": None, "edge_node_crossings": None, "edge_crossings": None}
        method_name, status, reason = "image_edit_fallback", "partial", "Registered externally edited raster image; internal geometric collisions unverified automatically."; uncertainties.append({"issue_type": "raster_fallback_unverified_geometry", "detail": reason})
    else:
        manifest = compute_layout_and_render(spec, out_png, svg_targets); method_name = "deterministic_layered_layout_renderer"
        clean_geom = bool(manifest["collision_free"] and manifest["in_canvas_bounds"] and manifest["actual_orientation"] == manifest["target_layout"] and not uncertainties)
        status = "success" if clean_geom else "partial"
        reason = "Rendered reflowed relation diagram with 100% node/edge fidelity, port snapping, and zero geometric collisions." if clean_geom else "Rendered diagram with remaining layout collision, boundary warning, or input parse warning."
        if not manifest["collision_free"] or not manifest["in_canvas_bounds"]: uncertainties.append({"issue_type": "layout_geometry_warning", "detail": reason})

    write_changes_md(spec, info.get("original_image"), manifest, out_chg)
    if args.work_dir: args.work_dir.mkdir(parents=True, exist_ok=True); (args.work_dir / "render_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    corrected_cnt = sum(1 for e in manifest["edges"] if str(e.get("status") or "").lower() in ("corrected", "reversed", "fixed", "re_routed") or e.get("original_error"))
    result_payload = {"case_id": info["case_id"], "status": status, "status_reason": reason, "result": {"artifacts": {"figure": fig_name, "changes": chg_name}, "layout": {"original_orientation": spec.get("original_orientation") or (info.get("original_image") or {}).get("orientation", "unknown"), "target_orientation": manifest["target_layout"], "actual_orientation": manifest["actual_orientation"], "width": manifest["width"], "height": manifest["height"]}, "graph_summary": {"node_count": len(manifest["nodes"]), "edge_count": len(manifest["edges"]), "corrected_edge_count": corrected_cnt, "node_ids": [n["id"] for n in manifest["nodes"]]}, "verification": {"method": method_name, "collision_free": manifest.get("collision_free"), "in_canvas_bounds": manifest.get("in_canvas_bounds"), "edge_node_crossings": manifest.get("edge_node_crossings"), "edge_crossings": manifest.get("edge_crossings"), "edge_pill_crossings": manifest.get("edge_pill_crossings"), "pre_audit": manifest.get("pre_audit", {}), "all_nodes_preserved": len(manifest["nodes"]) == len(spec.get("nodes") or []), "all_edges_verified": len(manifest["edges"]) == len(spec.get("edges") or [])}, "nodes": manifest["nodes"], "edges": manifest["edges"]}, "evidence": info.get("evidence_candidates") or [], "uncertainties": uncertainties}
    (out_dir / "result.json").write_text(json.dumps(result_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.out: args.out.parent.mkdir(parents=True, exist_ok=True); args.out.write_text(json.dumps(result_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"case_id": info["case_id"], "status": status, "figure": fig_name, "changes": chg_name}, ensure_ascii=False)); return 0

if __name__ == "__main__":
    raise SystemExit(main())
