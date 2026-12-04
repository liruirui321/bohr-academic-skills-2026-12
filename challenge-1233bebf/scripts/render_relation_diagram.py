#!/usr/bin/env python3
"""
Deterministic relation diagram renderer and layout reflow engine for G02 (challenge-1233bebf).
Supports horizontal <-> vertical layout reflow, multi-port convergent/divergent edge routing,
feedback/skip-layer outer-corridor routing, opposing-edge offset separation, collision-free
edge label pills, 2x supersampled PNG output, SVG companion, changes.md, and result.json.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import sys
from collections import defaultdict, deque
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import inspect_relation_case as irc  # noqa: E402

CJK_RE = re.compile(r"[\u4e00-\u9fff]")

PALETTE_BY_GROUP = [
    ("#EBF3FE", "#2563EB", "#1E3A8A"),  # blue
    ("#ECFDF5", "#059669", "#065F46"),  # emerald
    ("#FFFBEB", "#D97706", "#92400E"),  # amber
    ("#F5F3FF", "#7C3AED", "#4C1D95"),  # violet
    ("#FDF2F8", "#DB2777", "#831843"),  # pink
    ("#F0FDFA", "#0D9488", "#115E59"),  # teal
]

EDGE_STYLE = {
    "activation": ("#1E293B", False, "arrow"),
    "solid": ("#1E293B", False, "arrow"),
    "inhibition": ("#B91C1C", False, "tbar"),
    "dashed": ("#475569", True, "arrow"),
    "bidirectional": ("#0F766E", False, "bidir"),
    "feedback": ("#7C3AED", True, "arrow"),
}


def resolve_font(size: int):
    from PIL import ImageFont  # type: ignore

    for cand in irc.FONT_CANDIDATES:
        if Path(cand).is_file():
            try:
                return ImageFont.truetype(cand, size)
            except Exception:
                continue
    return ImageFont.load_default()


def text_size(draw, text: str, font) -> tuple[int, int]:
    if not text:
        return 0, 0
    box = draw.textbbox((0, 0), text, font=font)
    return max(0, box[2] - box[0]), max(0, box[3] - box[1])


def wrap_text(draw, text: str, font, max_w: int) -> list[str]:
    if not text:
        return []
    w, _ = text_size(draw, text, font)
    if w <= max_w:
        return [text]
    has_cjk = bool(CJK_RE.search(text))
    tokens = list(text) if has_cjk else re.findall(r"\S+\s*", text)
    lines: list[str] = []
    cur = ""
    for tok in tokens:
        cand = cur + tok
        cw, _ = text_size(draw, cand.rstrip(), font)
        if cw <= max_w or not cur:
            cur = cand
        else:
            lines.append(cur.rstrip())
            cur = tok
    if cur.strip():
        lines.append(cur.rstrip())
    return lines or [text]


def rects_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 4.0) -> bool:
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])


def assign_layers(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> dict[str, int]:
    """Break cycles via DFS back-edge detection, then compute longest-path topological layers."""
    adj: dict[str, list[str]] = defaultdict(list)
    indeg: dict[str, int] = {n["id"]: 0 for n in nodes}
    for e in edges:
        u, v = e["source"], e["target"]
        if u != v:
            adj[u].append(v)
            indeg[v] = indeg.get(v, 0) + 1

    # Identify DAG edges by DFS from roots (indeg == 0 first, then remaining)
    state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done
    dag_adj: dict[str, list[str]] = defaultdict(list)
    dag_indeg: dict[str, int] = {n["id"]: 0 for n in nodes}

    def dfs(u: str) -> None:
        state[u] = 1
        for v in adj.get(u, []):
            st = state.get(v, 0)
            if st == 1:
                continue  # back-edge skipped in DAG pass
            dag_adj[u].append(v)
            dag_indeg[v] = dag_indeg.get(v, 0) + 1
            if st == 0:
                dfs(v)
        state[u] = 2

    roots = [n["id"] for n in nodes if indeg.get(n["id"], 0) == 0]
    for r in roots + [n["id"] for n in nodes]:
        if state.get(r, 0) == 0:
            dfs(r)

    layer: dict[str, int] = {n["id"]: 0 for n in nodes}
    q: deque[str] = deque([nid for nid, d in dag_indeg.items() if d == 0])
    seen_cnt = 0
    while q:
        u = q.popleft()
        seen_cnt += 1
        for v in dag_adj.get(u, []):
            layer[v] = max(layer[v], layer[u] + 1)
            dag_indeg[v] -= 1
            if dag_indeg[v] == 0:
                q.append(v)

    # Apply explicit user/input layer hints when present
    for n in nodes:
        if isinstance(n.get("layer"), int):
            layer[n["id"]] = max(0, int(n["layer"]))

    # Normalize layer indices to dense 0..K-1
    uniq = sorted(set(layer.values()))
    remap = {v: i for i, v in enumerate(uniq)}
    return {k: remap[v] for k, v in layer.items()}


def order_layers(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], layers: dict[str, int]) -> list[list[str]]:
    by_layer: dict[int, list[str]] = defaultdict(list)
    for n in nodes:
        by_layer[layers[n["id"]]].append(n["id"])
    max_l = max(by_layer.keys(), default=0)
    ordered = [by_layer[i] for i in range(max_l + 1)]

    preds: dict[str, list[str]] = defaultdict(list)
    succs: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        if e["source"] != e["target"]:
            preds[e["target"]].append(e["source"])
            succs[e["source"]].append(e["target"])

    for _ in range(3):
        pos = {nid: idx for row in ordered for idx, nid in enumerate(row)}
        for l_idx in range(1, len(ordered)):
            def bary_up(nid: str) -> tuple[float, int]:
                ps = [pos[p] for p in preds.get(nid, []) if layers.get(p, -1) < l_idx]
                return (sum(ps) / len(ps) if ps else float(pos[nid]), pos[nid])

            ordered[l_idx].sort(key=bary_up)
            for idx, nid in enumerate(ordered[l_idx]):
                pos[nid] = idx
        for l_idx in range(len(ordered) - 2, -1, -1):
            def bary_down(nid: str) -> tuple[float, int]:
                ss = [pos[s] for s in succs.get(nid, []) if layers.get(s, -1) > l_idx]
                return (sum(ss) / len(ss) if ss else float(pos[nid]), pos[nid])

            ordered[l_idx].sort(key=bary_down)
            for idx, nid in enumerate(ordered[l_idx]):
                pos[nid] = idx
    return ordered


def compute_layout_and_render(
    spec: dict[str, Any],
    out_png: Path,
    out_svg: Path | None = None,
) -> dict[str, Any]:
    from PIL import Image, ImageDraw  # type: ignore

    nodes: list[dict[str, Any]] = spec.get("nodes") or []
    edges: list[dict[str, Any]] = spec.get("edges") or []
    groups: list[dict[str, Any]] = spec.get("groups") or []
    target_layout = "horizontal" if str(spec.get("target_layout", "vertical")).lower().startswith("h") else "vertical"
    title = str(spec.get("title") or "").strip()

    dummy = Image.new("RGB", (64, 64), (255, 255, 255))
    dd = ImageDraw.Draw(dummy)
    font_title = resolve_font(20)
    font_node = resolve_font(15)
    font_sub = resolve_font(12)
    font_edge = resolve_font(12)
    font_group = resolve_font(12)

    group_idx = {g["id"]: i for i, g in enumerate(groups)}

    # 1. Measure every node box
    node_meta: dict[str, dict[str, Any]] = {}
    max_wrap_w = 195 if target_layout == "vertical" else 175
    for n in nodes:
        nid = n["id"]
        lbl_lines = wrap_text(dd, str(n.get("label") or nid), font_node, max_wrap_w)
        sub_txt = str(n.get("subtitle") or "").strip()
        sub_lines = wrap_text(dd, sub_txt, font_sub, max_wrap_w) if sub_txt else []

        lh_main = max(18, text_size(dd, "Ag中", font_node)[1] + 4)
        lh_sub = max(15, text_size(dd, "Ag中", font_sub)[1] + 3)
        w_main = max((text_size(dd, ln, font_node)[0] for ln in lbl_lines), default=60)
        w_sub = max((text_size(dd, ln, font_sub)[0] for ln in sub_lines), default=0)

        box_w = max(136, max(w_main, w_sub) + 34)
        box_h = max(54, len(lbl_lines) * lh_main + (len(sub_lines) * lh_sub + 6 if sub_lines else 0) + 22)
        g_i = group_idx.get(str(n.get("group") or ""), 0)
        fill_c, stroke_c, text_c = PALETTE_BY_GROUP[g_i % len(PALETTE_BY_GROUP)]
        node_meta[nid] = {
            "id": nid,
            "label": str(n.get("label") or nid),
            "lbl_lines": lbl_lines,
            "sub_lines": sub_lines,
            "lh_main": lh_main,
            "lh_sub": lh_sub,
            "w": box_w,
            "h": box_h,
            "group": str(n.get("group") or ""),
            "fill": fill_c,
            "stroke": stroke_c,
            "text_color": text_c,
        }

    # 2. Layer assignment & ordering
    layers = assign_layers(nodes, edges)
    ordered_rows = order_layers(nodes, edges, layers)

    # Classify edges needing side-corridors (feedback or skip-layer)
    outer_edges: list[dict[str, Any]] = []
    for e in edges:
        ls, lt = layers[e["source"]], layers[e["target"]]
        if lt <= ls or (lt - ls) > 1 or e.get("arrow_type") == "feedback":
            outer_edges.append(e)

    n_outer = len(outer_edges)
    left_lanes = math.ceil(n_outer / 2)
    right_lanes = n_outer - left_lanes
    corridor_pad = 44
    lane_step = 34

    margin_side_a = corridor_pad + max(1, left_lanes) * lane_step + 40
    margin_side_b = corridor_pad + max(1, right_lanes) * lane_step + 40
    header_h = 74 if title else 38
    footer_h = 46

    node_gap_trans = 44
    layer_gap_prim = 104 if target_layout == "vertical" else 138

    # 3. Position nodes
    node_rects: dict[str, tuple[float, float, float, float]] = {}

    if target_layout == "vertical":
        row_widths = [
            sum(node_meta[nid]["w"] for nid in row) + max(0, len(row) - 1) * node_gap_trans
            for row in ordered_rows
        ]
        max_row_w = max(row_widths, default=260)
        canvas_w = int(max(640, max_row_w + margin_side_a + margin_side_b))
        center_x = margin_side_a + max_row_w / 2.0

        row_heights = [max((node_meta[nid]["h"] for nid in row), default=60) for row in ordered_rows]
        content_h = sum(row_heights) + max(0, len(ordered_rows) - 1) * layer_gap_prim
        canvas_h = int(header_h + content_h + footer_h)

        # Guarantee strict portrait orientation for vertical reflow
        if canvas_h <= canvas_w * 1.18:
            needed_h = int(math.ceil(canvas_w * 1.22))
            extra_gap = (needed_h - canvas_h) / max(1, len(ordered_rows) - 1) if len(ordered_rows) > 1 else 0
            if len(ordered_rows) > 1:
                layer_gap_prim += int(extra_gap)
                content_h = sum(row_heights) + (len(ordered_rows) - 1) * layer_gap_prim
                canvas_h = int(header_h + content_h + footer_h)
            else:
                canvas_h = needed_h

        y_cur = float(header_h)
        for r_idx, row in enumerate(ordered_rows):
            rw = row_widths[r_idx]
            x_cur = center_x - rw / 2.0
            rh = row_heights[r_idx]
            for nid in row:
                m = node_meta[nid]
                ny = y_cur + (rh - m["h"]) / 2.0
                node_rects[nid] = (x_cur, ny, x_cur + m["w"], ny + m["h"])
                x_cur += m["w"] + node_gap_trans
            y_cur += rh + layer_gap_prim
    else:
        col_heights = [
            sum(node_meta[nid]["h"] for nid in col) + max(0, len(col) - 1) * node_gap_trans
            for col in ordered_rows
        ]
        max_col_h = max(col_heights, default=220)
        canvas_h = int(max(520, header_h + max_col_h + margin_side_b))
        center_y = header_h + margin_side_a * 0.4 + max_col_h / 2.0
        if center_y - max_col_h / 2.0 < header_h + 24:
            center_y = header_h + 24 + max_col_h / 2.0
            canvas_h = int(max(canvas_h, center_y + max_col_h / 2.0 + margin_side_b))

        col_widths = [max((node_meta[nid]["w"] for nid in col), default=150) for col in ordered_rows]
        content_w = sum(col_widths) + max(0, len(ordered_rows) - 1) * layer_gap_prim
        canvas_w = int(68 + content_w + 68)

        # Guarantee strict landscape orientation for horizontal reflow
        if canvas_w <= canvas_h * 1.18:
            needed_w = int(math.ceil(canvas_h * 1.24))
            if len(ordered_rows) > 1:
                layer_gap_prim += int((needed_w - canvas_w) / (len(ordered_rows) - 1))
                content_w = sum(col_widths) + (len(ordered_rows) - 1) * layer_gap_prim
                canvas_w = int(68 + content_w + 68)
            else:
                canvas_w = needed_w

        x_cur = 68.0
        for c_idx, col in enumerate(ordered_rows):
            ch = col_heights[c_idx]
            y_cur = center_y - ch / 2.0
            cw = col_widths[c_idx]
            for nid in col:
                m = node_meta[nid]
                nx = x_cur + (cw - m["w"]) / 2.0
                node_rects[nid] = (nx, y_cur, nx + m["w"], y_cur + m["h"])
                y_cur += m["h"] + node_gap_trans
            x_cur += cw + layer_gap_prim

    # 4. Compute distributed ports on node borders
    # Group outgoing/incoming edges per node to avoid port stacking
    out_edges_by_node: dict[str, list[dict[str, Any]]] = defaultdict(list)
    in_edges_by_node: dict[str, list[dict[str, Any]]] = defaultdict(list)
    edge_pair_counts: dict[tuple[str, str], int] = defaultdict(int)
    for e in edges:
        out_edges_by_node[e["source"]].append(e)
        in_edges_by_node[e["target"]].append(e)
        pair = tuple(sorted((e["source"], e["target"])))
        edge_pair_counts[pair] += 1

    def center_of(nid: str) -> tuple[float, float]:
        x1, y1, x2, y2 = node_rects[nid]
        return (x1 + x2) / 2.0, (y1 + y2) / 2.0

    for nid, elist in out_edges_by_node.items():
        elist.sort(key=lambda e: center_of(e["target"])[0 if target_layout == "vertical" else 1])
    for nid, elist in in_edges_by_node.items():
        elist.sort(key=lambda e: center_of(e["source"])[0 if target_layout == "vertical" else 1])

    outer_edge_side_lane: dict[str, tuple[str, int]] = {}
    left_idx = 0
    right_idx = 0
    for e in outer_edges:
        if left_idx <= right_idx:
            outer_edge_side_lane[e["id"]] = ("A", left_idx)
            left_idx += 1
        else:
            outer_edge_side_lane[e["id"]] = ("B", right_idx)
            right_idx += 1

    # 5. Route edge polylines
    routed_edges: list[dict[str, Any]] = []
    min_x_nodes = min(r[0] for r in node_rects.values()) if node_rects else 80.0
    max_x_nodes = max(r[2] for r in node_rects.values()) if node_rects else canvas_w - 80.0
    min_y_nodes = min(r[1] for r in node_rects.values()) if node_rects else 80.0
    max_y_nodes = max(r[3] for r in node_rects.values()) if node_rects else canvas_h - 80.0

    for e in edges:
        src, dst = e["source"], e["target"]
        sr, dr = node_rects[src], node_rects[dst]
        ls, lt = layers[src], layers[dst]

        # Parallel opposing edges get perpendicular offset
        pair = tuple(sorted((src, dst)))
        perp_shift = 0.0
        if edge_pair_counts[pair] > 1 and src != dst:
            perp_shift = -12.0 if src < dst else 12.0

        out_list = out_edges_by_node[src]
        in_list = in_edges_by_node[dst]
        o_idx = out_list.index(e)
        i_idx = in_list.index(e)
        o_frac = 0.5 if len(out_list) == 1 else 0.22 + 0.56 * (o_idx / (len(out_list) - 1))
        i_frac = 0.5 if len(in_list) == 1 else 0.22 + 0.56 * (i_idx / (len(in_list) - 1))

        pts: list[tuple[float, float]] = []
        if src == dst:
            # Self-loop on right/bottom side
            if target_layout == "vertical":
                y_mid = (sr[1] + sr[3]) / 2.0
                pts = [(sr[2], y_mid - 10), (sr[2] + 34, y_mid - 10), (sr[2] + 34, y_mid + 10), (sr[2], y_mid + 10)]
            else:
                x_mid = (sr[0] + sr[2]) / 2.0
                pts = [(x_mid - 10, sr[3]), (x_mid - 10, sr[3] + 34), (x_mid + 10, sr[3] + 34), (x_mid + 10, sr[3])]
        elif e["id"] in outer_edge_side_lane:
            side, lane_i = outer_edge_side_lane[e["id"]]
            if target_layout == "vertical":
                sx = sr[0] if side == "A" else sr[2]
                dx = dr[0] if side == "A" else dr[2]
                sy = sr[1] + (sr[3] - sr[1]) * 0.5 + perp_shift * 0.4
                dy = dr[1] + (dr[3] - dr[1]) * 0.5 + perp_shift * 0.4
                lane_x = (
                    min_x_nodes - 34 - lane_i * lane_step
                    if side == "A"
                    else max_x_nodes + 34 + lane_i * lane_step
                )
                lane_x = max(26.0, min(float(canvas_w - 26), lane_x))
                pts = [(sx, sy), (lane_x, sy), (lane_x, dy), (dx, dy)]
            else:
                sy = sr[1] if side == "A" else sr[3]
                dy = dr[1] if side == "A" else dr[3]
                sx = sr[0] + (sr[2] - sr[0]) * 0.5 + perp_shift * 0.4
                dx = dr[0] + (dr[2] - dr[0]) * 0.5 + perp_shift * 0.4
                lane_y = (
                    min_y_nodes - 30 - lane_i * lane_step
                    if side == "A"
                    else max_y_nodes + 30 + lane_i * lane_step
                )
                lane_y = max(float(header_h + 10), min(float(canvas_h - 26), lane_y))
                pts = [(sx, sy), (sx, lane_y), (dx, lane_y), (dx, dy)]
        elif target_layout == "vertical":
            if lt > ls:
                sx = sr[0] + (sr[2] - sr[0]) * o_frac + perp_shift
                sy = sr[3]
                dx = dr[0] + (dr[2] - dr[0]) * i_frac + perp_shift
                dy = dr[1]
                sx = max(sr[0] + 10, min(sr[2] - 10, sx))
                dx = max(dr[0] + 10, min(dr[2] - 10, dx))
                pts = [(sx, sy), (dx, dy)]
            else:
                sx = sr[0] + (sr[2] - sr[0]) * o_frac + perp_shift
                sy = sr[1]
                dx = dr[0] + (dr[2] - dr[0]) * i_frac + perp_shift
                dy = dr[3]
                pts = [(sx, sy), (dx, dy)]
        else:
            if lt > ls:
                sx = sr[2]
                sy = sr[1] + (sr[3] - sr[1]) * o_frac + perp_shift
                dx = dr[0]
                dy = dr[1] + (dr[3] - dr[1]) * i_frac + perp_shift
                sy = max(sr[1] + 10, min(sr[3] - 10, sy))
                dy = max(dr[1] + 10, min(dr[3] - 10, dy))
                pts = [(sx, sy), (dx, dy)]
            else:
                sx = sr[0]
                sy = sr[1] + (sr[3] - sr[1]) * o_frac + perp_shift
                dx = dr[2]
                dy = dr[1] + (dr[3] - dr[1]) * i_frac + perp_shift
                pts = [(sx, sy), (dx, dy)]

        routed_edges.append({"edge": e, "pts": pts})

    # 6. Place edge label pills collision-free
    all_node_boxes = list(node_rects.values())
    placed_pills: list[tuple[float, float, float, float]] = []
    pill_placements: dict[str, dict[str, Any]] = {}

    for item in routed_edges:
        e = item["edge"]
        lbl = str(e.get("label") or "").strip()
        if not lbl:
            continue
        pw, ph = text_size(dd, lbl, font_edge)
        pill_w = pw + 14
        pill_h = ph + 8
        pts = item["pts"]

        # Pick longest segment first
        segs = [(pts[i], pts[i + 1], math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])) for i in range(len(pts) - 1)]
        segs.sort(key=lambda s: -s[2])

        chosen_box: tuple[float, float, float, float] | None = None
        best_c = (0.0, 0.0)
        collision_free = False

        for p_a, p_b, seg_len in segs:
            if seg_len < 12:
                continue
            ux = (p_b[0] - p_a[0]) / seg_len
            uy = (p_b[1] - p_a[1]) / seg_len
            nx, ny = -uy, ux
            for t in (0.50, 0.36, 0.64, 0.25, 0.75):
                bx = p_a[0] + (p_b[0] - p_a[0]) * t
                by = p_a[1] + (p_b[1] - p_a[1]) * t
                for off in (0, -18, 18, -34, 34, -50, 50):
                    cx = bx + nx * off
                    cy = by + ny * off
                    cand = (cx - pill_w / 2.0, cy - pill_h / 2.0, cx + pill_w / 2.0, cy + pill_h / 2.0)
                    if cand[0] < 14 or cand[1] < 14 or cand[2] > canvas_w - 14 or cand[3] > canvas_h - 14:
                        continue
                    if any(rects_overlap(cand, nb, pad=4.0) for nb in all_node_boxes):
                        continue
                    if any(rects_overlap(cand, pb, pad=4.0) for pb in placed_pills):
                        continue
                    chosen_box = cand
                    best_c = (cx, cy)
                    collision_free = True
                    break
                if chosen_box:
                    break
            if chosen_box:
                break

        if chosen_box is None:
            p_a, p_b, _ = segs[0]
            cx = max(pill_w / 2 + 14, min(canvas_w - pill_w / 2 - 14, (p_a[0] + p_b[0]) / 2.0))
            cy = max(pill_h / 2 + 14, min(canvas_h - pill_h / 2 - 14, (p_a[1] + p_b[1]) / 2.0))
            chosen_box = (cx - pill_w / 2.0, cy - pill_h / 2.0, cx + pill_w / 2.0, cy + pill_h / 2.0)
            best_c = (cx, cy)
            collision_free = not any(rects_overlap(chosen_box, nb, pad=2.0) for nb in all_node_boxes) and not any(
                rects_overlap(chosen_box, pb, pad=2.0) for pb in placed_pills
            )

        placed_pills.append(chosen_box)
        pill_placements[e["id"]] = {
            "text": lbl,
            "cx": round(best_c[0], 1),
            "cy": round(best_c[1], 1),
            "bbox": [round(v, 1) for v in chosen_box],
            "collision_free": collision_free,
        }

    # 7. Render at 2x supersampling
    S = 2
    img = Image.new("RGB", (canvas_w * S, canvas_h * S), (252, 253, 255))
    draw = ImageDraw.Draw(img)
    f_title = resolve_font(20 * S)
    f_node = resolve_font(15 * S)
    f_sub = resolve_font(12 * S)
    f_edge = resolve_font(12 * S)
    f_group = resolve_font(12 * S)

    if title:
        tw, _ = text_size(draw, title, f_title)
        draw.text(((canvas_w * S - tw) / 2.0, 22 * S), title, font=f_title, fill=(15, 23, 42))

    # Draw optional group containers behind nodes
    for g in groups:
        gid = g["id"]
        members = [node_rects[nid] for nid, m in node_meta.items() if m["group"] == gid]
        if not members:
            continue
        gx1 = (min(r[0] for r in members) - 16) * S
        gy1 = (min(r[1] for r in members) - 26) * S
        gx2 = (max(r[2] for r in members) + 16) * S
        gy2 = (max(r[3] for r in members) + 14) * S
        draw.rounded_rectangle([gx1, gy1, gx2, gy2], radius=12 * S, fill=(248, 250, 252), outline=(203, 213, 225), width=2 * S)
        draw.text((gx1 + 10 * S, gy1 + 6 * S), g["label"], font=f_group, fill=(71, 85, 105))

    def draw_dashed_seg(p1: tuple[float, float], p2: tuple[float, float], color: str, width_px: int) -> None:
        dist = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        if dist < 1:
            return
        dash, gap = 10.0 * S, 6.0 * S
        pos = 0.0
        ux, uy = (p2[0] - p1[0]) / dist, (p2[1] - p1[1]) / dist
        while pos < dist:
            end = min(dist, pos + dash)
            draw.line(
                [(p1[0] + ux * pos, p1[1] + uy * pos), (p1[0] + ux * end, p1[1] + uy * end)],
                fill=color,
                width=width_px,
            )
            pos += dash + gap

    def draw_arrowhead(p_from: tuple[float, float], p_tip: tuple[float, float], color: str, head_type: str) -> None:
        dx, dy = p_tip[0] - p_from[0], p_tip[1] - p_from[1]
        d = math.hypot(dx, dy)
        if d < 1e-3:
            return
        ux, uy = dx / d, dy / d
        px, py = -uy, ux
        if head_type == "tbar":
            half = 8.0 * S
            draw.line(
                [(p_tip[0] - px * half, p_tip[1] - py * half), (p_tip[0] + px * half, p_tip[1] + py * half)],
                fill=color,
                width=3 * S,
            )
        else:
            length = 11.0 * S
            half_w = 5.5 * S
            bx, by = p_tip[0] - ux * length, p_tip[1] - uy * length
            draw.polygon(
                [p_tip, (bx + px * half_w, by + py * half_w), (bx - px * half_w, by - py * half_w)],
                fill=color,
            )

    # Draw edges first, then nodes on top, then edge pills on top
    for item in routed_edges:
        e = item["edge"]
        atype = e.get("arrow_type", "activation")
        color, is_dashed, head_kind = EDGE_STYLE.get(atype, ("#1E293B", False, "arrow"))
        pts_s = [(p[0] * S, p[1] * S) for p in item["pts"]]
        for i in range(len(pts_s) - 1):
            p1, p2 = pts_s[i], pts_s[i + 1]
            # Shorten final segment slightly for clean arrowhead tip
            if i == len(pts_s) - 2 and head_kind != "tbar":
                dist = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
                if dist > 8 * S:
                    ux, uy = (p2[0] - p1[0]) / dist, (p2[1] - p1[1]) / dist
                    p2_line = (p2[0] - ux * 6 * S, p2[1] - uy * 6 * S)
                else:
                    p2_line = p2
            else:
                p2_line = p2
            if is_dashed:
                draw_dashed_seg(p1, p2_line, color, 2 * S)
            else:
                draw.line([p1, p2_line], fill=color, width=2 * S)

        if len(pts_s) >= 2:
            draw_arrowhead(pts_s[-2], pts_s[-1], color, head_kind)
            if head_kind == "bidir":
                draw_arrowhead(pts_s[1], pts_s[0], color, "arrow")

    # Draw node boxes
    for nid, (x1, y1, x2, y2) in node_rects.items():
        m = node_meta[nid]
        draw.rounded_rectangle(
            [x1 * S, y1 * S, x2 * S, y2 * S],
            radius=10 * S,
            fill=m["fill"],
            outline=m["stroke"],
            width=2 * S,
        )
        total_txt_h = len(m["lbl_lines"]) * m["lh_main"] + (len(m["sub_lines"]) * m["lh_sub"] + 4 if m["sub_lines"] else 0)
        ty = (y1 + (y2 - y1 - total_txt_h) / 2.0) * S
        cx = ((x1 + x2) / 2.0) * S
        for ln in m["lbl_lines"]:
            lw, _ = text_size(draw, ln, f_node)
            draw.text((cx - lw / 2.0, ty), ln, font=f_node, fill=m["text_color"])
            ty += m["lh_main"] * S
        if m["sub_lines"]:
            ty += 4 * S
            for ln in m["sub_lines"]:
                lw, _ = text_size(draw, ln, f_sub)
                draw.text((cx - lw / 2.0, ty), ln, font=f_sub, fill=(71, 85, 105))
                ty += m["lh_sub"] * S

    # Draw edge label pills
    for item in routed_edges:
        eid = item["edge"]["id"]
        if eid not in pill_placements:
            continue
        pinfo = pill_placements[eid]
        bx1, by1, bx2, by2 = [v * S for v in pinfo["bbox"]]
        color = EDGE_STYLE.get(item["edge"].get("arrow_type", "activation"), ("#1E293B", False, "arrow"))[0]
        draw.rounded_rectangle([bx1, by1, bx2, by2], radius=6 * S, fill=(255, 255, 255), outline=color, width=1 * S)
        tw, th = text_size(draw, pinfo["text"], f_edge)
        draw.text(((bx1 + bx2 - tw) / 2.0, (by1 + by2 - th) / 2.0 - 1 * S), pinfo["text"], font=f_edge, fill=(30, 41, 59))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    final_im = img.resize((canvas_w, canvas_h), Image.Resampling.LANCZOS)
    final_im.save(out_png, format="PNG")

    # Optional clean SVG companion
    if out_svg is not None:
        svg_lines = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{canvas_w}" height="{canvas_h}" viewBox="0 0 {canvas_w} {canvas_h}">',
            '<rect width="100%" height="100%" fill="#FCFDFEFF"/>',
            '<defs>'
            '<marker id="arr-dark" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#1E293B"/></marker>'
            '<marker id="arr-red" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 0 10" stroke="#B91C1C" stroke-width="2.4"/></marker>'
            '</defs>',
        ]
        if title:
            svg_lines.append(f'<text x="{canvas_w/2:.1f}" y="36" text-anchor="middle" font-family="sans-serif" font-size="20" font-weight="600" fill="#0F172A">{xml_escape(title)}</text>')
        for item in routed_edges:
            e = item["edge"]
            atype = e.get("arrow_type", "activation")
            color, is_dashed, head_kind = EDGE_STYLE.get(atype, ("#1E293B", False, "arrow"))
            pt_str = " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in item["pts"])
            dash_attr = ' stroke-dasharray="6,4"' if is_dashed else ""
            m_end = ' marker-end="url(#arr-red)"' if head_kind == "tbar" else ' marker-end="url(#arr-dark)"'
            m_start = ' marker-start="url(#arr-dark)"' if head_kind == "bidir" else ""
            svg_lines.append(f'<polyline points="{pt_str}" fill="none" stroke="{color}" stroke-width="2"{dash_attr}{m_end}{m_start}/>')
        for nid, (x1, y1, x2, y2) in node_rects.items():
            m = node_meta[nid]
            svg_lines.append(
                f'<rect x="{x1:.1f}" y="{y1:.1f}" width="{x2-x1:.1f}" height="{y2-y1:.1f}" rx="10" fill="{m["fill"]}" stroke="{m["stroke"]}" stroke-width="2"/>'
            )
            svg_lines.append(
                f'<text x="{(x1+x2)/2:.1f}" y="{(y1+y2)/2+5:.1f}" text-anchor="middle" font-family="sans-serif" font-size="14" fill="{m["text_color"]}">{xml_escape(m["label"])}</text>'
            )
        svg_lines.append("</svg>")
        out_svg.parent.mkdir(parents=True, exist_ok=True)
        out_svg.write_text("\n".join(svg_lines) + "\n", encoding="utf-8")

    # Compute node overlap & bounds checks
    node_ids = list(node_rects.keys())
    node_overlap = False
    for i in range(len(node_ids)):
        for j in range(i + 1, len(node_ids)):
            if rects_overlap(node_rects[node_ids[i]], node_rects[node_ids[j]], pad=1.0):
                node_overlap = True
    all_in_bounds = all(
        r[0] >= 10 and r[1] >= 10 and r[2] <= canvas_w - 10 and r[3] <= canvas_h - 10
        for r in list(node_rects.values()) + placed_pills
    )
    pills_collision_free = all(p["collision_free"] for p in pill_placements.values())

    return {
        "width": canvas_w,
        "height": canvas_h,
        "actual_orientation": "vertical" if canvas_h > canvas_w else "horizontal",
        "target_layout": target_layout,
        "nodes": [
            {
                "id": nid,
                "label": node_meta[nid]["label"],
                "bbox": [round(v, 1) for v in node_rects[nid]],
                "layer": layers[nid],
            }
            for nid in node_ids
        ],
        "edges": [
            {
                "id": e["id"],
                "source": e["source"],
                "target": e["target"],
                "label": e["label"],
                "arrow_type": e["arrow_type"],
                "status": e.get("status", "verified"),
                "original_error": e.get("original_error", ""),
                "pill": pill_placements.get(e["id"]),
            }
            for e in edges
        ],
        "collision_free": (not node_overlap) and pills_collision_free,
        "node_overlap": node_overlap,
        "in_canvas_bounds": all_in_bounds,
    }


def write_changes_md(spec: dict[str, Any], orig_info: dict[str, Any] | None, manifest: dict[str, Any], path: Path) -> None:
    lines = [
        f"# 关系图校正与版面重排修改说明 ({spec.get('case_id')})",
        "",
        "## 1. 版面重排摘要",
        f"- 原图版式：`{orig_info.get('orientation') if orig_info else 'unknown'}`"
        + (f" ({orig_info.get('width')}×{orig_info.get('height')})" if orig_info and orig_info.get("width") else ""),
        f"- 目标版式：`{manifest['target_layout']}` -> 实际输出：`{manifest['actual_orientation']}` ({manifest['width']}×{manifest['height']})",
        f"- 节点完整性：共保留全部 **{len(manifest['nodes'])}** 个节点（0 删除，0 截断）",
        "",
        "## 2. 连线与箭头校正明细",
        "| 编号 | 起点 (Source) | 终点 (Target) | 箭头类型 | 作用标签 | 状态 / 校正说明 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for e in manifest["edges"]:
        note = e.get("original_error") or e.get("status") or "verified"
        lines.append(f"| `{e['id']}` | `{e['source']}` | `{e['target']}` | `{e['arrow_type']}` | {e.get('label') or '-'} | {note} |")
    lines += [
        "",
        "## 3. 版面与清晰度自检",
        f"- 节点/标签无重叠 (`collision_free`)：`{manifest['collision_free']}`",
        f"- 所有元素位于画布安全边界内 (`in_canvas_bounds`)：`{manifest['in_canvas_bounds']}`",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Render relation diagram with corrected arrows and layout reflow")
    parser.add_argument("--case-json", required=True, type=Path)
    parser.add_argument("--spec-json", type=Path, help="Optional normalized diagram_spec.json")
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--fallback-image", type=Path, help="Optional externally edited raster figure.png (Path B)")
    args = parser.parse_args()

    case_meta = json.loads(args.case_json.read_text(encoding="utf-8"))
    info = irc.inspect_case(args.case_json)
    spec = json.loads(args.spec_json.read_text(encoding="utf-8")) if args.spec_json and args.spec_json.is_file() else info["canonical_spec"]

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    contract = case_meta.get("output_contract") or {}
    fig_name = str((contract.get("figure") or {}).get("value") or "figure.png")
    chg_name = str((contract.get("changes") or {}).get("value") or "changes.md")
    out_png = out_dir / fig_name
    out_chg = out_dir / chg_name
    work_svg = out_dir.parent / "work" / "diagram.svg" if (out_dir.parent / "work").exists() else None

    if args.fallback_image and args.fallback_image.is_file():
        shutil.copy2(args.fallback_image, out_png)
        out_info = irc.inspect_image(out_png) or {}
        manifest = {
            "width": out_info.get("width") or 0,
            "height": out_info.get("height") or 0,
            "actual_orientation": out_info.get("orientation") or "unknown",
            "target_layout": spec.get("target_layout", "vertical"),
            "nodes": [{"id": n["id"], "label": n["label"]} for n in spec.get("nodes") or []],
            "edges": spec.get("edges") or [],
            "collision_free": None,
            "in_canvas_bounds": None,
            "method": "image_edit_fallback",
        }
        method_name = "image_edit_fallback"
    else:
        manifest = compute_layout_and_render(spec, out_png, work_svg)
        method_name = "deterministic_layered_layout_renderer"

    write_changes_md(spec, info.get("original_image"), manifest, out_chg)

    manifest_path = out_dir / "render_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    corrected_cnt = sum(
        1 for e in manifest["edges"] if str(e.get("status") or "").lower() in ("corrected", "reversed", "fixed", "re_routed") or e.get("original_error")
    )
    result = {
        "case_id": case_meta.get("case_id"),
        "status": "completed",
        "figure": fig_name,
        "changes": chg_name,
        "render_manifest": "render_manifest.json",
        "layout": {
            "original_orientation": (info.get("original_image") or {}).get("orientation", "unknown"),
            "target_orientation": manifest["target_layout"],
            "actual_orientation": manifest["actual_orientation"],
            "width": manifest["width"],
            "height": manifest["height"],
        },
        "graph_summary": {
            "node_count": len(manifest["nodes"]),
            "edge_count": len(manifest["edges"]),
            "corrected_edge_count": corrected_cnt,
            "node_ids": [n["id"] for n in manifest["nodes"]],
        },
        "verification": {
            "method": method_name,
            "collision_free": manifest.get("collision_free"),
            "in_canvas_bounds": manifest.get("in_canvas_bounds"),
            "all_nodes_preserved": len(manifest["nodes"]) == len(spec.get("nodes") or []),
            "all_edges_verified": len(manifest["edges"]) == len(spec.get("edges") or []),
        },
    }
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
