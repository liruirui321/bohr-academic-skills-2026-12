#!/usr/bin/env python3
"""Inspect G02 relation diagram: JSON/SVG/Mermaid parsing, layout intent, and pre-reflow geometric audit."""

from __future__ import annotations
import argparse, json, math, re, struct, sys, xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansSC-Regular.otf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Helvetica.ttc",
]
VERT_WORDS = ("竖排", "竖版", "纵向", "自上而下", "从上到下", "vertical", "portrait", "top-to-bottom", "top to bottom")
HORIZ_WORDS = ("横排", "横版", "横向", "自左向右", "从左到右", "horizontal", "landscape", "left-to-right", "left to right")
TARGET_CLAUSE_RE = re.compile(r"(?:改为|改成|重排为|调整为|转换为|转为|变更为|target[^a-z0-9]{0,12}|reflow\s+(?:to|into)|convert\s+to|layout\s*[:=])\s*([^\n。.;,]{1,36})", re.I)

def has_visible_files(d: Path) -> bool:
    try: return d.is_dir() and any(not p.name.startswith(".") for p in d.iterdir())
    except OSError: return False

def discover_input_dir(explicit: Path | str | None = None, case_json: Path | str | None = None) -> Path:
    if explicit and str(explicit).strip() and Path(explicit).is_dir(): return Path(explicit).resolve()
    if case_json and str(case_json).strip() and Path(case_json).exists() and Path(case_json).parent.is_dir(): return Path(case_json).parent.resolve()
    return next((c.resolve() for c in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")) if has_visible_files(c)), Path(".").resolve())

def load_json_if(path: Path | None, warnings: list[dict[str, str]] | None = None, expect_dict: bool = False) -> Any:
    if not path or not path.is_file(): return None
    try: data = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        if warnings is not None: warnings.append({"file": path.name, "issue": "corrupt_json", "detail": str(exc)})
        return None
    if expect_dict and not isinstance(data, dict):
        if warnings is not None: warnings.append({"file": path.name, "issue": "not_json_object", "detail": f"Expected JSON object, got {type(data).__name__}"})
        return None
    return data

def resolve_case_inputs(input_dir: Path | str | None = None, case_json: Path | str | None = None) -> tuple[Path, Path | None, dict[str, Any]]:
    in_dir = discover_input_dir(input_dir, case_json)
    cj: Path | None = Path(case_json).resolve() if (case_json and str(case_json).strip() and Path(case_json).is_file()) else None
    cj = cj or next((p.resolve() for n in ("case.json", "input_manifest.json") if (p := in_dir / n).is_file()), None)
    cj = cj or next((c.resolve() for c in sorted(in_dir.rglob("case.json")) if not any(pt.startswith(".") for pt in c.relative_to(in_dir).parts)), None)
    loaded = load_json_if(cj)
    return in_dir, cj, loaded if isinstance(loaded, dict) else {}

def find_case_assets(case_root: Path) -> dict[str, Any]:
    files = [p for p in sorted(case_root.rglob("*")) if p.is_file() and not any(pt.startswith(".") for pt in p.relative_to(case_root).parts)]
    by_name = {p.name.lower(): p for p in files}
    return {
        "all_files": files, "png": by_name.get("original.png") or next((p for p in files if p.suffix.lower() in (".png", ".jpg", ".jpeg") and "output" not in p.parts), None),
        "svg": by_name.get("original.svg") or next((p for p in files if p.suffix.lower() == ".svg"), None),
        "mmd": next((p for p in files if p.suffix.lower() in (".mmd", ".mermaid")), None),
        "relations": by_name.get("relations.json") or by_name.get("graph.json") or next((p for p in files if "relation" in p.name.lower() and p.suffix.lower() == ".json"), None),
        "capability_scope": by_name.get("capability_scope.json"), "task_md": by_name.get("task.md"),
    }

def inspect_image(img_path: Path | None) -> dict[str, Any] | None:
    if not img_path or not img_path.is_file(): return None
    try:
        from PIL import Image  # type: ignore
        with Image.open(img_path) as im:
            w, h = im.size; return {"file": img_path.name, "width": w, "height": h, "mode": im.mode, "orientation": "vertical" if h > w else "horizontal"}
    except Exception:
        hdr = img_path.read_bytes()[:24]
        if len(hdr) >= 24 and hdr[:8] == b"\x89PNG\r\n\x1a\n" and hdr[12:16] == b"IHDR":
            w, h = struct.unpack(">II", hdr[16:24]); return {"file": img_path.name, "width": w, "height": h, "mode": "PNG", "orientation": "vertical" if h > w else "horizontal"}
        return {"file": img_path.name, "width": None, "height": None, "orientation": "unknown"}

def detect_target_layout(task_text: str, rel_data: Any, orig_info: dict[str, Any] | None) -> str:
    if isinstance(rel_data, dict):
        for key in ("target_layout", "layout", "orientation", "direction", "flow_direction"):
            val = rel_data.get(key)
            sub = str(val.get("orientation") or val.get("direction") or "").strip().lower() if isinstance(val, dict) else (val.strip().lower() if isinstance(val, str) else "")
            if any(k in sub for k in ("vert", "portrait", "tb", "td", "top_to_bottom", "top-to-bottom", "竖", "纵向")): return "vertical"
            if any(k in sub for k in ("horiz", "landscape", "lr", "left_to_right", "left-to-right", "横", "横向")): return "horizontal"
    low_t = task_text.lower()
    for m in TARGET_CLAUSE_RE.finditer(low_t):
        v_hit, h_hit = any(k in m.group(1) for k in VERT_WORDS), any(k in m.group(1) for k in HORIZ_WORDS)
        if v_hit != h_hit: return "vertical" if v_hit else "horizontal"
    cleaned = re.sub(r"(?:原图|original|initial|current)[^\n。.;,]{0,20}(?:" + "|".join(VERT_WORDS + HORIZ_WORDS) + ")", " ", low_t)
    vs, hs = sum(1 for k in VERT_WORDS if k in cleaned), sum(1 for k in HORIZ_WORDS if k in cleaned)
    if vs != hs: return "vertical" if vs > hs else "horizontal"
    return str(orig_info["orientation"]) if orig_info and orig_info.get("orientation") in ("vertical", "horizontal") else "vertical"

def _norm_arrow_type(raw_edge: dict[str, Any]) -> tuple[str, bool]:
    raw = " ".join(str(raw_edge.get(k) or "") for k in ("arrow_type", "edge_type", "type", "polarity", "style", "direction", "effect", "kind")).lower()
    is_fb = bool(raw_edge.get("is_feedback")) or any(k in raw for k in ("feedback", "loop", "back", "反馈"))
    if any(k in raw for k in ("inhibit", "repress", "suppress", "block", "t_bar", "t-bar", "negative", "抑制", "阻断")): return "inhibition", is_fb
    if any(k in raw for k in ("bidir", "mutual", "two-way", "both", "<->", "双向")): return "bidirectional", is_fb
    if is_fb: return "feedback", True
    if any(k in raw for k in ("dash", "indirect", "weak", "putative", "dotted", "虚线", "间接")): return "dashed", False
    return "activation", False

def parse_svg_diagram(svg_path: Path | None, warnings: list[dict[str, str]]) -> dict[str, Any] | None:
    if not svg_path or not svg_path.is_file(): return None
    try: root = ET.fromstring(svg_path.read_text(encoding="utf-8-sig", errors="replace"))
    except Exception as exc: warnings.append({"file": svg_path.name, "issue": "corrupt_svg", "detail": str(exc)}); return None
    num = lambda s: float(m.group(1)) if (m := re.match(r"^\s*([+-]?\d+(?:\.\d+)?)", str(s or ""))) else None
    vb = [num(p) for p in re.split(r"[\s,]+", (root.attrib.get("viewBox") or root.attrib.get("viewbox") or "").strip()) if p]
    sw = vb[2] if len(vb) == 4 and vb[2] else num(root.attrib.get("width"))
    sh = vb[3] if len(vb) == 4 and vb[3] else num(root.attrib.get("height"))
    orient = ("vertical" if sh > sw else "horizontal") if (sw and sh) else "unknown"
    rects, texts, raw_edges = [], [], []
    for el in root.iter():
        tag = el.tag.split("}", 1)[-1].lower()
        if tag == "rect":
            x, y, w, h = num(el.attrib.get("x")), num(el.attrib.get("y")), num(el.attrib.get("width")), num(el.attrib.get("height"))
            rid = el.attrib.get("id") or f"N{len(rects)+1}"
            if None not in (x, y, w, h) and w > 20 and h > 16 and not rid.lower().startswith(("bg", "canvas")):
                rects.append({"id": rid, "x": x, "y": y, "w": w, "h": h, "bbox": [x, y, x + w, y + h], "label": rid})
        elif tag == "text" and (txt := "".join(el.itertext()).strip()):
            texts.append({"x": num(el.attrib.get("x")) or 0.0, "y": num(el.attrib.get("y")) or 0.0, "text": txt})
        elif tag in ("line", "polyline", "path"):
            nums = [float(v) for v in re.findall(r"[+-]?\d+(?:\.\d+)?", el.attrib.get("points" if tag == "polyline" else "d", ""))] if tag != "line" else [num(el.attrib.get(k)) for k in ("x1", "y1", "x2", "y2")]
            pts = [[nums[i], nums[i + 1]] for i in range(0, len(nums) - 1, 2) if nums[i] is not None and nums[i + 1] is not None]
            if len(pts) >= 2:
                atype = "inhibition" if "tbar" in (el.attrib.get("marker-end", "") + el.attrib.get("class", "")).lower() else ("dashed" if el.attrib.get("stroke-dasharray") else ("bidirectional" if el.attrib.get("marker-start") else "activation"))
                raw_edges.append({"id": el.attrib.get("id") or f"E{len(raw_edges)+1}", "pts": pts, "arrow_type": atype, "source": el.attrib.get("data-source", ""), "target": el.attrib.get("data-target", "")})
    for r in rects:
        if inside := [t["text"] for t in texts if r["x"] - 8 <= t["x"] <= r["x"] + r["w"] + 8 and r["y"] - 8 <= t["y"] <= r["y"] + r["h"] + 8]: r["label"] = " ".join(inside)
    by_id = {r["id"]: r for r in rects}
    def dist_to(pt: list[float], r: dict[str, Any]) -> float:
        return math.hypot(max(r["x"] - pt[0], 0.0, pt[0] - (r["x"] + r["w"])), max(r["y"] - pt[1], 0.0, pt[1] - (r["y"] + r["h"])))
    def nearest(pt: list[float]) -> tuple[str, float]:
        best = min(((dist_to(pt, r), r["id"]) for r in rects), default=(1e9, ""))
        return best[1], best[0]
    edges = []
    for e in raw_edges:
        s_id = e["source"] if e["source"] in by_id else nearest(e["pts"][0])[0]
        t_id = e["target"] if e["target"] in by_id else nearest(e["pts"][-1])[0]
        if s_id and t_id:
            sd, td = dist_to(e["pts"][0], by_id[s_id]), dist_to(e["pts"][-1], by_id[t_id])
            edges.append({"id": e["id"], "source": s_id, "target": t_id, "arrow_type": e["arrow_type"], "pts": e["pts"], "detached": sd > 14.0 or td > 14.0, "label": ""})
    return {"nodes": rects, "edges": edges, "texts": texts, "width": sw, "height": sh, "orientation": orient}

def parse_mermaid_diagram(text: str) -> dict[str, Any] | None:
    m_blk = re.search(r"```mermaid\s*\n(.*?)```", text, re.S | re.I)
    body = m_blk.group(1) if m_blk else text
    hdr = re.search(r"(?:flowchart|graph)\s+(TD|TB|LR|RL|BT)", body, re.I)
    if not hdr and not any(op in body for op in ("-->", "-.->", "--x")): return None
    layout = "horizontal" if hdr and hdr.group(1).upper() in ("LR", "RL") else "vertical"
    nodes: dict[str, dict[str, str]] = {}; edges: list[dict[str, str]] = []; cur_grp = ""
    def reg(tok: str) -> str:
        m = re.match(r"^([A-Za-z0-9_.-]+)\s*(?:\[([^\]]+)\]|\(([^)]+)\)|\{([^}]+)\})?$", tok.strip())
        nid = m.group(1) if m else re.sub(r"[^A-Za-z0-9_.-]", "_", tok.strip())
        lbl = (m.group(2) or m.group(3) or m.group(4) or nid).strip() if m else tok.strip()
        nd = nodes.setdefault(nid, {"id": nid, "label": lbl, "group": cur_grp})
        if lbl != nid: nd["label"] = lbl
        if cur_grp and not nd["group"]: nd["group"] = cur_grp
        return nid
    for ln in [x.strip() for x in body.splitlines() if x.strip()]:
        if ln.lower().startswith("subgraph "): cur_grp = ln[9:].strip()
        elif ln.lower() == "end": cur_grp = ""
        elif em := re.match(r"^(.+?)\s*(<-->|-\.->|--x|-->)\s*(?:\|([^|]+)\|\s*)?(.+)$", ln):
            edges.append({"id": f"E{len(edges)+1}", "source": reg(em.group(1)), "target": reg(em.group(4)), "label": (em.group(3) or "").strip(), "arrow_type": {"-->": "activation", "-.->": "dashed", "--x": "inhibition", "<-->": "bidirectional"}[em.group(2)]})
    return {"target_layout": layout, "nodes": list(nodes.values()), "edges": edges} if nodes else None

def _pre_audit_geometry(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> dict[str, Any]:
    boxes = {n["id"]: n["bbox"] for n in nodes if isinstance(n.get("bbox"), list) and len(n["bbox"]) == 4}
    ov = lambda a, b: not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])
    def sr(p1: Any, p2: Any, r: list[float]) -> bool:
        dx, dy, t0, t1 = p2[0] - p1[0], p2[1] - p1[1], 0.0, 1.0
        for p, q in ((-dx, p1[0] - r[0]), (dx, r[2] - p1[0]), (-dy, p1[1] - r[1]), (dy, r[3] - p1[1])):
            if p == 0 and q < 0: return False
            if p != 0:
                t = q / p; t0, t1 = (max(t0, t), t1) if p < 0 else (t0, min(t1, t))
                if t0 > t1: return False
        return True
    ccw = lambda p, q, r: (r[1] - p[1]) * (q[0] - p[0]) > (q[1] - p[1]) * (r[0] - p[0])
    sc = lambda a1, a2, b1, b2: ccw(a1, b1, b2) != ccw(a2, b1, b2) and ccw(a1, a2, b1) != ccw(a1, a2, b2)
    ids = list(boxes)
    return {
        "node_overlap": sum(1 for i in range(len(ids)) for j in range(i + 1, len(ids)) if ov(boxes[ids[i]], boxes[ids[j]])),
        "arrow_through_node": sum(1 for e in edges if len(pts := e.get("pts") or []) >= 2 for i in range(len(pts) - 1) for nid, b in boxes.items() if nid not in (e.get("source"), e.get("target")) and sr(pts[i], pts[i + 1], b)),
        "edge_crossing": sum(1 for i in range(len(edges)) for j in range(i + 1, len(edges)) if len(p1 := edges[i].get("pts") or []) >= 2 and len(p2 := edges[j].get("pts") or []) >= 2 and any(sc(p1[a], p1[a + 1], p2[b], p2[b + 1]) and not (math.hypot(p1[a][0]-p2[b][0], p1[a][1]-p2[b][1]) < 1.5) for a in range(len(p1) - 1) for b in range(len(p2) - 1))),
        "reversed_or_detached_marker": sum(1 for e in edges if e.get("detached") or e.get("original_error") or str(e.get("status") or "").lower() == "corrected"),
    }

def normalize_relations(case_meta: dict[str, Any], rel_data: Any, task_text: str, orig_info: dict[str, Any] | None, svg_spec: dict[str, Any] | None = None, mmd_spec: dict[str, Any] | None = None) -> dict[str, Any]:
    raw_nodes, raw_edges, raw_groups, title = [], [], [], str(case_meta.get("title") or "")
    if isinstance(rel_data, list): raw_edges = rel_data
    elif isinstance(rel_data, dict):
        title = str(rel_data.get("title") or title)
        raw_nodes = rel_data.get("nodes") or rel_data.get("entities") or rel_data.get("components") or rel_data.get("boxes") or []
        raw_edges = rel_data.get("edges") or rel_data.get("relations") or rel_data.get("links") or rel_data.get("arrows") or rel_data.get("connections") or []
        raw_groups = rel_data.get("groups") or rel_data.get("modules") or rel_data.get("clusters") or []
    elif svg_spec: raw_nodes, raw_edges = svg_spec["nodes"], svg_spec["edges"]
    elif mmd_spec: raw_nodes, raw_edges = mmd_spec["nodes"], mmd_spec["edges"]

    nodes_by_id: dict[str, dict[str, Any]] = {}; ordered_ids: list[str] = []
    svg_boxes = {n["id"]: n["bbox"] for n in (svg_spec or {}).get("nodes", []) if "bbox" in n}
    def add_node(nid: str, extra: dict[str, Any] | None = None) -> None:
        nid = str(nid).strip()
        if not nid: return
        if nid not in nodes_by_id:
            ordered_ids.append(nid); nodes_by_id[nid] = {"id": nid, "label": nid, "subtitle": "", "group": "", "layer": None, "role": "", **({"bbox": svg_boxes[nid]} if nid in svg_boxes else {})}
        if extra:
            e = nodes_by_id[nid]
            for dk, keys in (("label", ("label", "name", "text", "title")), ("subtitle", ("subtitle", "sublabel", "description", "note")), ("group", ("group", "module", "cluster", "stage"))):
                if val := next((extra.get(k) for k in keys if extra.get(k)), None): e[dk] = str(val)
            if isinstance(lyr := extra.get("layer") if extra.get("layer") is not None else extra.get("rank"), int): e["layer"] = lyr
            if extra.get("role"): e["role"] = str(extra["role"])
            if isinstance(extra.get("bbox"), list) and len(extra["bbox"]) == 4: e["bbox"] = extra["bbox"]
            elif all(isinstance(extra.get(k), (int, float)) for k in ("x", "y", "w", "h")): e["bbox"] = [extra["x"], extra["y"], extra["x"] + extra["w"], extra["y"] + extra["h"]]

    if isinstance(raw_nodes, dict):
        for k, v in raw_nodes.items(): add_node(str(v.get("id") or k), v) if isinstance(v, dict) else add_node(str(k), {"label": str(v)})
    elif isinstance(raw_nodes, list):
        for idx, item in enumerate(raw_nodes): add_node(item, {"label": item}) if isinstance(item, str) else (add_node(str(item.get("id") or item.get("name") or item.get("label") or f"N{idx+1}"), item) if isinstance(item, dict) else None)

    edges: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_edges if isinstance(raw_edges, list) else []):
        if not isinstance(item, dict): continue
        src = str(next((item.get(k) for k in ("source", "from", "src", "head", "origin", "start") if item.get(k)), "")).strip()
        dst = str(next((item.get(k) for k in ("target", "to", "dst", "tail", "dest", "end") if item.get(k)), "")).strip()
        if not src or not dst: continue
        if str(item.get("direction") or "").strip().lower() in ("backward", "reverse", "to_source", "target_to_source"): src, dst = dst, src
        add_node(src); add_node(dst)
        lbl = str(next((item.get(k) for k in ("label", "relation", "meaning", "mechanism", "action", "caption") if item.get(k)), "")).strip()
        orig_err = str(next((item.get(k) for k in ("original_error", "error_in_original", "old_direction", "wrong_in_original") if item.get(k)), "")).strip()
        status = str(item.get("status") or item.get("correction") or "").strip() or ("corrected" if orig_err else "verified")
        atype, is_fb = _norm_arrow_type(item)
        edges.append({"id": str(item.get("id") or f"E{idx+1}"), "source": src, "target": dst, "label": lbl, "arrow_type": atype, "is_feedback": is_fb, "status": status, "original_error": orig_err, **({"pts": item["pts"]} if isinstance(item.get("pts"), list) else {}), **({"detached": True} if item.get("detached") else {})})

    groups = [{"id": str(g.get("id") or g.get("name") or f"G{i+1}"), "label": str(g.get("label") or g.get("name") or g.get("id") or f"Group {i+1}"), "color": str(g.get("color") or "")} for i, g in enumerate(raw_groups) if isinstance(g, dict)] if isinstance(raw_groups, list) else ([{"id": str(k), "label": str(v.get("label") or k) if isinstance(v, dict) else str(v), "color": str(v.get("color") or "") if isinstance(v, dict) else ""} for k, v in raw_groups.items()] if isinstance(raw_groups, dict) else [])
    known_g = {g["id"] for g in groups}
    for nid in ordered_ids:
        if (gn := nodes_by_id[nid]["group"]) and gn not in known_g: known_g.add(gn); groups.append({"id": gn, "label": gn, "color": ""})
    node_list = [nodes_by_id[nid] for nid in ordered_ids]
    pre = _pre_audit_geometry(node_list, edges)
    if svg_spec and svg_spec.get("edges"):
        sp = _pre_audit_geometry(svg_spec["nodes"], svg_spec["edges"])
        for k in pre: pre[k] = max(pre[k], sp.get(k, 0))
    return {"case_id": str(case_meta.get("case_id") or "unknown"), "title": title, "target_layout": detect_target_layout(task_text, rel_data or mmd_spec, orig_info), "original_orientation": orig_info.get("orientation") if orig_info else "unknown", "nodes": node_list, "edges": edges, "groups": groups, "pre_audit": pre}

def build_evidence(case_root: Path, case_meta: dict[str, Any], assets: dict[str, Any]) -> list[dict[str, str]]:
    cands = [p for key in ("case.json", "relations.json", "task.md", "capability_scope.json", "original.svg") if (p := next((x for x in assets["all_files"] if x.name.lower() == key), None))]
    ev = [{"element_id": f"E-{i}", "source_document_id": c.name, "locator": c.relative_to(case_root).as_posix(), "verbatim_excerpt": txt}
          for i, c in enumerate(cands, 1) if (txt := " ".join(c.read_text(encoding="utf-8-sig", errors="replace").split())[:140])]
    if not ev and case_meta.get("case_id"): ev.append({"element_id": "E-1", "source_document_id": "case.json", "locator": "case_id", "verbatim_excerpt": str(case_meta["case_id"])})
    return ev

def inspect_case(input_dir: Path | str | None = None, case_json: Path | str | None = None) -> dict[str, Any]:
    case_root, cj_path, case_meta = resolve_case_inputs(input_dir, case_json); assets = find_case_assets(case_root)
    warnings: list[dict[str, str]] = [{"file": cj_path.name, "issue": "corrupt_json", "detail": "Corrupt case manifest"}] if (cj_path and not case_meta) else []
    rel_data, cap_scope = load_json_if(assets["relations"], warnings), load_json_if(assets["capability_scope"], warnings, expect_dict=True)
    if rel_data is not None and not (isinstance(rel_data, dict) or (isinstance(rel_data, list) and rel_data and all(isinstance(x, dict) for x in rel_data))):
        warnings.append({"file": assets["relations"].name, "issue": "invalid_relations_root", "detail": "relations.json must be a JSON object or list of edge objects"}); rel_data = None
    task_text = assets["task_md"].read_text(encoding="utf-8-sig", errors="replace") if assets["task_md"] else ""
    mmd_text = assets["mmd"].read_text(encoding="utf-8-sig", errors="replace") if assets["mmd"] else task_text
    svg_spec, mmd_spec, orig_info = parse_svg_diagram(assets["svg"], warnings), (parse_mermaid_diagram(mmd_text) if mmd_text else None), inspect_image(assets["png"])
    orient_src = orig_info or ({"orientation": svg_spec["orientation"], "width": svg_spec["width"], "height": svg_spec["height"]} if svg_spec and svg_spec.get("orientation") != "unknown" else None)
    spec = normalize_relations(case_meta, rel_data, task_text, orient_src, svg_spec, mmd_spec)
    return {"case_id": str(case_meta.get("case_id") or case_root.name), "input_dir": str(case_root), "case_json_path": str(cj_path) if cj_path else None, "topic_id": case_meta.get("topic_id"), "title": case_meta.get("title"), "output_contract": case_meta.get("output_contract") or {}, "assets_found": {k: (str(v) if isinstance(v, Path) else None) for k, v in assets.items() if k != "all_files"}, "original_image": orig_info, "capability_scope": cap_scope, "target_layout": spec["target_layout"], "node_count": len(spec["nodes"]), "edge_count": len(spec["edges"]), "parse_warnings": warnings, "pre_audit": spec["pre_audit"], "canonical_spec": spec, "evidence_candidates": build_evidence(case_root, case_meta, assets), "task_excerpt": task_text[:400]}

def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect G02 relation diagram case.")
    ap.add_argument("--input-dir", default=""); ap.add_argument("--case-json", default=""); ap.add_argument("--out", type=Path); ap.add_argument("--write-spec", type=Path)
    args = ap.parse_args(); info = inspect_case(args.input_dir or None, args.case_json or None); payload = json.dumps(info, ensure_ascii=False, indent=2)
    if args.out: args.out.parent.mkdir(parents=True, exist_ok=True); args.out.write_text(payload + "\n", encoding="utf-8")
    else: print(payload)
    if args.write_spec: args.write_spec.parent.mkdir(parents=True, exist_ok=True); args.write_spec.write_text(json.dumps(info["canonical_spec"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
