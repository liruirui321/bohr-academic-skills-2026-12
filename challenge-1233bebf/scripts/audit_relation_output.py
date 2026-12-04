#!/usr/bin/env python3
"""
10-point deterministic QA auditor for G02 (challenge-1233bebf).
Validates result.json, output_contract artifacts, PNG header/readability, target layout
orientation (vertical vs horizontal), changes.md completeness, 100% node retention,
100% edge & arrow_type fidelity against relations.json, node-node non-overlap,
edge-label collision-freedom, and canvas boundary safety.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import inspect_relation_case as irc  # noqa: E402


def _rects_overlap(a: list[float], b: list[float], pad: float = 0.5) -> bool:
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])


def audit_output(case_json_path: Path, out_dir: Path, spec_json_path: Path | None = None) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    case_meta = json.loads(case_json_path.read_text(encoding="utf-8"))
    info = irc.inspect_case(case_json_path)
    expected_spec = (
        json.loads(spec_json_path.read_text(encoding="utf-8"))
        if spec_json_path and spec_json_path.is_file()
        else info["canonical_spec"]
    )

    # 1. result.json existence, JSON validity, case_id match
    res_path = out_dir / "result.json"
    if not res_path.is_file():
        return {"valid": False, "checks_run": 1, "errors": ["Missing /app/output/result.json"], "warnings": []}
    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"valid": False, "checks_run": 2, "errors": [f"Invalid result.json JSON: {exc}"], "warnings": []}

    cid = case_meta.get("case_id")
    if cid and res.get("case_id") != cid:
        errors.append(f"case_id mismatch in result.json: {res.get('case_id')!r} != {cid!r}")

    # 2. output_contract keys & non-empty files
    contract = case_meta.get("output_contract") or {}
    fig_rel = "figure.png"
    chg_rel = "changes.md"
    if isinstance(contract, dict):
        for k, spec in contract.items():
            req = spec.get("required", True) if isinstance(spec, dict) else True
            val = spec.get("value") if isinstance(spec, dict) else spec
            if req and k not in res:
                errors.append(f"Missing contract key '{k}' in result.json")
            rel = res.get(k) or val
            if isinstance(rel, str):
                fpath = out_dir / rel
                if not fpath.is_file() or fpath.stat().st_size == 0:
                    errors.append(f"Missing or empty contract file '{rel}' for key '{k}'")
        if isinstance(contract.get("figure"), dict) and contract["figure"].get("value"):
            fig_rel = str(res.get("figure") or contract["figure"]["value"])
        if isinstance(contract.get("changes"), dict) and contract["changes"].get("value"):
            chg_rel = str(res.get("changes") or contract["changes"]["value"])

    # 3 & 4. PNG header, PIL readability, target orientation
    fig_path = out_dir / fig_rel
    out_w, out_h = 0, 0
    if not fig_path.is_file() or fig_path.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
        errors.append(f"Invalid or missing PNG header in {fig_rel}")
    else:
        img_info = irc.inspect_image(fig_path)
        if not img_info or not img_info.get("width") or not img_info.get("height"):
            errors.append(f"Unreadable image dimensions in {fig_rel}")
        else:
            out_w = int(img_info["width"])
            out_h = int(img_info["height"])
            target_layout = str(expected_spec.get("target_layout") or "vertical")
            actual_orient = str(img_info["orientation"])
            if target_layout == "vertical" and actual_orient != "vertical":
                errors.append(f"Target layout is vertical (h > w), got {out_w}x{out_h} ({actual_orient})")
            elif target_layout == "horizontal" and actual_orient != "horizontal":
                errors.append(f"Target layout is horizontal (w > h), got {out_w}x{out_h} ({actual_orient})")

    # 5. changes.md completeness
    chg_path = out_dir / chg_rel
    if not chg_path.is_file() or not chg_path.read_text(encoding="utf-8", errors="replace").strip():
        errors.append(f"Missing or empty {chg_rel}")

    # 6-10. Graph fidelity, direction accuracy, non-overlap, bounds via render_manifest.json
    man_rel = str(res.get("render_manifest") or "render_manifest.json")
    man_path = out_dir / man_rel
    if not man_path.is_file():
        errors.append(f"Missing {man_rel} for graph and layout audit")
    else:
        man = json.loads(man_path.read_text(encoding="utf-8"))
        exp_nodes = expected_spec.get("nodes") or []
        act_nodes = man.get("nodes") or []
        act_node_map = {n.get("id"): n for n in act_nodes}
        for en in exp_nodes:
            nid = en["id"]
            if nid not in act_node_map:
                errors.append(f"Dropped node '{nid}' ({en.get('label')}) missing from output")
            elif en.get("label") and act_node_map[nid].get("label") != en.get("label"):
                errors.append(f"Node '{nid}' label altered: {act_node_map[nid].get('label')!r} != {en.get('label')!r}")

        exp_edges = expected_spec.get("edges") or []
        act_edges = man.get("edges") or []
        act_edge_sigs = {(e.get("source"), e.get("target"), e.get("arrow_type")) for e in act_edges}
        act_edge_pairs = {(e.get("source"), e.get("target")) for e in act_edges}
        for ee in exp_edges:
            sig = (ee["source"], ee["target"], ee["arrow_type"])
            pair = (ee["source"], ee["target"])
            rev_pair = (ee["target"], ee["source"])
            if pair not in act_edge_pairs:
                if rev_pair in act_edge_pairs:
                    errors.append(f"Reversed arrow direction on edge {ee['id']}: got {rev_pair}, expected {pair}")
                else:
                    errors.append(f"Missing edge {ee['id']}: {ee['source']} -> {ee['target']}")
            elif sig not in act_edge_sigs:
                errors.append(f"Arrow type mismatch on edge {ee['id']}: expected '{ee['arrow_type']}'")

        # Check node-node overlap and bounds if bbox metadata present
        node_boxes = [(n.get("id"), n.get("bbox")) for n in act_nodes if isinstance(n.get("bbox"), list) and len(n["bbox"]) == 4]
        for i in range(len(node_boxes)):
            for j in range(i + 1, len(node_boxes)):
                if _rects_overlap(node_boxes[i][1], node_boxes[j][1]):
                    errors.append(f"Node collision between '{node_boxes[i][0]}' and '{node_boxes[j][0]}'")

        if man.get("collision_free") is False:
            errors.append("Layout collision detected in render_manifest.json (collision_free=false)")
        if man.get("in_canvas_bounds") is False:
            errors.append("Canvas overflow detected in render_manifest.json (in_canvas_bounds=false)")

        if out_w > 0 and out_h > 0:
            for nid, box in node_boxes:
                if box[0] < 0 or box[1] < 0 or box[2] > out_w or box[3] > out_h:
                    errors.append(f"Node '{nid}' overflows canvas ({box} vs {out_w}x{out_h})")
            pills = [e.get("pill") for e in act_edges if isinstance(e.get("pill"), dict)]
            for p in pills:
                pb = p.get("bbox")
                if isinstance(pb, list) and len(pb) == 4:
                    if pb[0] < 0 or pb[1] < 0 or pb[2] > out_w or pb[3] > out_h:
                        errors.append(f"Edge label '{p.get('text')}' overflows canvas ({pb})")
                    for nid, nbox in node_boxes:
                        if _rects_overlap(pb, nbox):
                            errors.append(f"Edge label '{p.get('text')}' overlaps node '{nid}'")

    return {
        "valid": len(errors) == 0,
        "checks_run": 10,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="10-point deterministic QA auditor for G02")
    parser.add_argument("--case-json", required=True, type=Path)
    parser.add_argument("--spec-json", type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--out", type=Path, help="Optional JSON report path")
    args = parser.parse_args()

    report = audit_output(args.case_json, args.out_dir, args.spec_json)
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
