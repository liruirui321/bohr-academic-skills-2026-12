#!/usr/bin/env python3
"""
Inspect a G02 scientific relation diagram correction & layout-reflow case.
Reads case.json, task.md, relations.json, capability_scope.json, and original.png
to emit a structured inspection report and an optional canonical diagram_spec.json draft.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansSC-Regular.otf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]


def load_json_if(path: Path | None) -> Any:
    if not path or not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def find_case_assets(case_root: Path) -> dict[str, Path | None]:
    all_files = sorted(p for p in case_root.rglob("*") if p.is_file())
    by_name = {p.name.lower(): p for p in all_files}

    png = by_name.get("original.png") or next(
        (p for p in all_files if p.suffix.lower() in (".png", ".jpg", ".jpeg") and "output" not in str(p)),
        None,
    )
    svg = by_name.get("original.svg") or next(
        (p for p in all_files if p.suffix.lower() == ".svg"),
        None,
    )
    relations = (
        by_name.get("relations.json")
        or by_name.get("graph.json")
        or next((p for p in all_files if "relation" in p.name.lower() and p.suffix.lower() == ".json"), None)
    )
    cap_scope = by_name.get("capability_scope.json")
    task_md = by_name.get("task.md")
    return {
        "png": png,
        "svg": svg,
        "relations": relations,
        "capability_scope": cap_scope,
        "task_md": task_md,
    }


def inspect_image(img_path: Path | None) -> dict[str, Any] | None:
    if not img_path or not img_path.is_file():
        return None
    try:
        from PIL import Image  # type: ignore

        with Image.open(img_path) as im:
            w, h = im.size
            return {
                "file": img_path.name,
                "width": w,
                "height": h,
                "mode": im.mode,
                "orientation": "vertical" if h > w else "horizontal",
            }
    except Exception:
        return {"file": img_path.name, "width": None, "height": None, "orientation": "unknown"}


def detect_target_layout(task_text: str, rel_data: Any, orig_info: dict[str, Any] | None) -> str:
    if isinstance(rel_data, dict):
        for key in ("target_layout", "layout", "orientation", "direction", "flow_direction"):
            val = rel_data.get(key)
            if isinstance(val, str):
                low = val.strip().lower()
                if low in ("vertical", "portrait", "tb", "top_to_bottom", "top-to-bottom", "竖排", "竖版"):
                    return "vertical"
                if low in ("horizontal", "landscape", "lr", "left_to_right", "left-to-right", "横排", "横版"):
                    return "horizontal"
            elif isinstance(val, dict):
                sub = str(val.get("orientation") or val.get("direction") or "").strip().lower()
                if any(k in sub for k in ("vert", "portrait", "tb", "top", "竖")):
                    return "vertical"
                if any(k in sub for k in ("horiz", "landscape", "lr", "left", "横")):
                    return "horizontal"

    low_t = task_text.lower()
    vert_hits = (
        "竖排",
        "竖版",
        "纵向",
        "自上而下",
        "从上到下",
        "改为竖",
        "改成竖",
        "vertical",
        "portrait",
        "top-to-bottom",
        "top to bottom",
    )
    horiz_hits = (
        "横排",
        "横版",
        "横向",
        "自左向右",
        "从左到右",
        "改为横",
        "改成横",
        "horizontal",
        "landscape",
        "left-to-right",
        "left to right",
    )
    v_score = sum(1 for k in vert_hits if k in low_t)
    h_score = sum(1 for k in horiz_hits if k in low_t)
    if v_score > h_score:
        return "vertical"
    if h_score > v_score:
        return "horizontal"

    if orig_info and orig_info.get("orientation") in ("vertical", "horizontal"):
        return str(orig_info["orientation"])
    return "vertical"


def _norm_arrow_type(raw_edge: dict[str, Any]) -> str:
    raw = " ".join(
        str(raw_edge.get(k) or "")
        for k in ("arrow_type", "type", "polarity", "style", "direction", "effect", "kind")
    ).lower()
    if any(k in raw for k in ("inhibit", "repress", "suppress", "block", "t_bar", "t-bar", "negative", "抑制", "阻断")):
        return "inhibition"
    if any(k in raw for k in ("bidir", "mutual", "two-way", "both", "<->", "双向")):
        return "bidirectional"
    if any(k in raw for k in ("feedback", "loop", "back", "反馈")):
        return "feedback"
    if any(k in raw for k in ("dash", "indirect", "weak", "putative", "dotted", "虚线", "间接")):
        return "dashed"
    return "activation"


def normalize_relations(
    case_meta: dict[str, Any],
    rel_data: Any,
    task_text: str,
    orig_info: dict[str, Any] | None,
) -> dict[str, Any]:
    raw_nodes: Any = []
    raw_edges: Any = []
    raw_groups: Any = []
    title = str(case_meta.get("title") or "")

    if isinstance(rel_data, list):
        raw_edges = rel_data
    elif isinstance(rel_data, dict):
        title = str(rel_data.get("title") or title)
        raw_nodes = (
            rel_data.get("nodes")
            or rel_data.get("entities")
            or rel_data.get("components")
            or rel_data.get("boxes")
            or []
        )
        raw_edges = (
            rel_data.get("edges")
            or rel_data.get("relations")
            or rel_data.get("links")
            or rel_data.get("arrows")
            or rel_data.get("connections")
            or []
        )
        raw_groups = rel_data.get("groups") or rel_data.get("modules") or rel_data.get("clusters") or []

    nodes_by_id: dict[str, dict[str, Any]] = {}
    ordered_node_ids: list[str] = []

    def add_node(nid: str, extra: dict[str, Any] | None = None) -> None:
        nid = str(nid).strip()
        if not nid:
            return
        if nid not in nodes_by_id:
            ordered_node_ids.append(nid)
            nodes_by_id[nid] = {
                "id": nid,
                "label": nid,
                "subtitle": "",
                "group": "",
                "layer": None,
                "role": "",
            }
        if extra:
            entry = nodes_by_id[nid]
            lbl = extra.get("label") or extra.get("name") or extra.get("text") or extra.get("title")
            if lbl:
                entry["label"] = str(lbl)
            sub = extra.get("subtitle") or extra.get("sublabel") or extra.get("description") or extra.get("note")
            if sub:
                entry["subtitle"] = str(sub)
            grp = extra.get("group") or extra.get("module") or extra.get("cluster") or extra.get("stage")
            if grp:
                entry["group"] = str(grp)
            lyr = extra.get("layer") if extra.get("layer") is not None else extra.get("rank")
            if isinstance(lyr, int):
                entry["layer"] = lyr
            if extra.get("role"):
                entry["role"] = str(extra["role"])

    if isinstance(raw_nodes, dict):
        for k, v in raw_nodes.items():
            if isinstance(v, dict):
                add_node(str(v.get("id") or k), v)
            else:
                add_node(str(k), {"label": str(v)})
    elif isinstance(raw_nodes, list):
        for idx, item in enumerate(raw_nodes):
            if isinstance(item, str):
                add_node(item, {"label": item})
            elif isinstance(item, dict):
                nid = str(item.get("id") or item.get("name") or item.get("label") or f"N{idx+1}")
                add_node(nid, item)

    edges: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_edges if isinstance(raw_edges, list) else []):
        if not isinstance(item, dict):
            continue
        src = str(
            item.get("source")
            or item.get("from")
            or item.get("src")
            or item.get("head")
            or item.get("origin")
            or item.get("start")
            or ""
        ).strip()
        dst = str(
            item.get("target")
            or item.get("to")
            or item.get("dst")
            or item.get("tail")
            or item.get("dest")
            or item.get("end")
            or ""
        ).strip()
        if not src or not dst:
            continue

        # Handle explicit backward direction indicator if source/target wasn't already flipped
        dir_val = str(item.get("direction") or "").strip().lower()
        if dir_val in ("backward", "reverse", "to_source", "target_to_source"):
            src, dst = dst, src

        add_node(src)
        add_node(dst)
        lbl = str(
            item.get("label")
            or item.get("relation")
            or item.get("meaning")
            or item.get("mechanism")
            or item.get("action")
            or item.get("caption")
            or ""
        ).strip()
        status = str(item.get("status") or item.get("correction") or "").strip()
        orig_err = str(
            item.get("original_error")
            or item.get("error_in_original")
            or item.get("old_direction")
            or item.get("wrong_in_original")
            or ""
        ).strip()
        if not status and orig_err:
            status = "corrected"

        edges.append(
            {
                "id": str(item.get("id") or f"E{idx+1}"),
                "source": src,
                "target": dst,
                "label": lbl,
                "arrow_type": _norm_arrow_type(item),
                "status": status or "verified",
                "original_error": orig_err,
            }
        )

    groups: list[dict[str, Any]] = []
    if isinstance(raw_groups, list):
        for idx, g in enumerate(raw_groups):
            if isinstance(g, dict):
                groups.append(
                    {
                        "id": str(g.get("id") or g.get("name") or f"G{idx+1}"),
                        "label": str(g.get("label") or g.get("name") or g.get("id") or f"Group {idx+1}"),
                        "color": str(g.get("color") or ""),
                    }
                )
    elif isinstance(raw_groups, dict):
        for k, v in raw_groups.items():
            lbl = str(v.get("label") or k) if isinstance(v, dict) else str(v)
            groups.append({"id": str(k), "label": lbl, "color": str(v.get("color") or "") if isinstance(v, dict) else ""})

    # Also synthesize group entries from node.group values if not explicitly listed
    known_gids = {g["id"] for g in groups}
    for nid in ordered_node_ids:
        gname = nodes_by_id[nid]["group"]
        if gname and gname not in known_gids:
            known_gids.add(gname)
            groups.append({"id": gname, "label": gname, "color": ""})

    target_layout = detect_target_layout(task_text, rel_data, orig_info)
    return {
        "case_id": str(case_meta.get("case_id") or "unknown"),
        "title": title,
        "target_layout": target_layout,
        "original_orientation": orig_info.get("orientation") if orig_info else "unknown",
        "nodes": [nodes_by_id[nid] for nid in ordered_node_ids],
        "edges": edges,
        "groups": groups,
    }


def inspect_case(case_json_path: Path) -> dict[str, Any]:
    case_meta = json.loads(case_json_path.read_text(encoding="utf-8"))
    case_root = case_json_path.parent
    assets = find_case_assets(case_root)
    rel_data = load_json_if(assets["relations"])
    cap_scope = load_json_if(assets["capability_scope"])
    task_text = assets["task_md"].read_text(encoding="utf-8", errors="replace") if assets["task_md"] else ""
    orig_info = inspect_image(assets["png"])
    canonical_spec = normalize_relations(case_meta, rel_data, task_text, orig_info)

    return {
        "case_id": case_meta.get("case_id"),
        "topic_id": case_meta.get("topic_id"),
        "title": case_meta.get("title"),
        "output_contract": case_meta.get("output_contract"),
        "assets_found": {k: (str(v) if v else None) for k, v in assets.items()},
        "original_image": orig_info,
        "capability_scope": cap_scope,
        "target_layout": canonical_spec["target_layout"],
        "node_count": len(canonical_spec["nodes"]),
        "edge_count": len(canonical_spec["edges"]),
        "canonical_spec": canonical_spec,
        "task_excerpt": task_text[:600],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect G02 relation diagram case")
    parser.add_argument("--case-json", required=True, type=Path)
    parser.add_argument("--out", type=Path, help="Optional output inspection JSON path")
    parser.add_argument("--write-spec", type=Path, help="Optional output path for normalized diagram_spec.json")
    args = parser.parse_args()

    info = inspect_case(args.case_json)
    payload = json.dumps(info, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload + "\n", encoding="utf-8")
    if args.write_spec:
        args.write_spec.parent.mkdir(parents=True, exist_ok=True)
        args.write_spec.write_text(
            json.dumps(info["canonical_spec"], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
