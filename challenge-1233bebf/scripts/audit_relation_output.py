#!/usr/bin/env python3
"""10-point deterministic QA, geometric & pixel validator for G02 (challenge-1233bebf)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import inspect_relation_case as irc  # noqa: E402
from render_relation_diagram import rects_overlap, seg_intersects_rect  # noqa: E402

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)


def _check_pixels(fig_p: Path, node_boxes: list[tuple[str, list[float]]]) -> list[str]:
    errs: list[str] = []
    try:
        from PIL import Image, ImageStat  # type: ignore
        with Image.open(fig_p) as im:
            rgb = im.convert("RGB")
            if all(lo == hi for lo, hi in ImageStat.Stat(rgb).extrema):
                errs.append(f"Rendered {fig_p.name} is blank (uniform pixels)")
            for nid, box in node_boxes:
                x1, y1, x2, y2 = max(0, int(box[0])), max(0, int(box[1])), min(rgb.width, int(box[2])), min(rgb.height, int(box[3]))
                if x2 > x1 + 4 and y2 > y1 + 4 and all(lo == hi for lo, hi in ImageStat.Stat(rgb.crop((x1, y1, x2, y2))).extrema):
                    errs.append(f"Node '{nid}' region {box} has zero visible ink/fill contrast in {fig_p.name}")
    except ImportError:
        pass
    except Exception as exc:
        errs.append(f"Failed pixel inspection of {fig_p.name}: {exc}")
    return errs


def audit_output(out_dir: Path, input_dir: Path | str | None = None, case_json: Path | str | None = None, spec_json: Path | None = None, work_dir: Path | None = None) -> dict[str, Any]:
    errors: list[str] = []
    case_root, _, case_meta = irc.resolve_case_inputs(input_dir, case_json)
    info = irc.inspect_case(input_dir, case_json)
    expected_spec = json.loads(spec_json.read_text(encoding="utf-8-sig")) if spec_json and spec_json.is_file() else info["canonical_spec"]

    res_path = out_dir / "result.json"
    if not res_path.is_file():
        return {"valid": False, "checks_run": 1, "errors": [f"Missing {res_path}"], "warnings": []}
    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"valid": False, "checks_run": 2, "errors": [f"Invalid result.json JSON: {exc}"], "warnings": []}

    cid = case_meta.get("case_id") or info.get("case_id")
    if cid and res.get("case_id") != cid:
        errors.append(f"case_id mismatch in result.json: {res.get('case_id')!r} != {cid!r}")
    for req in ("case_id", "status", "status_reason", "result", "evidence", "uncertainties"):
        if req not in res:
            errors.append(f"Missing required top-level field '{req}' in result.json")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains forbidden placeholder text")

    contract = case_meta.get("output_contract") or {}
    allowed_top = {"case_id", "status", "status_reason", "result", "evidence", "uncertainties"}
    allowed_files = {"result.json", "figure.png", "changes.md"}
    fig_rel, chg_rel = "figure.png", "changes.md"
    if isinstance(contract, dict):
        for k, spec in contract.items():
            is_path = isinstance(spec, dict) and spec.get("type") == "path"
            req = spec.get("required", True) if isinstance(spec, dict) else True
            val = spec.get("value") if isinstance(spec, dict) else spec
            if is_path:
                if k in res:
                    errors.append(f"output_contract path spec '{k}' copied as top-level key in result.json")
                if isinstance(val, str) and val.strip():
                    allowed_files.add(val.strip())
                    fp = out_dir / val.strip()
                    if req and (not fp.is_file() or fp.stat().st_size == 0):
                        errors.append(f"Missing or empty contract file '{val.strip()}' for key '{k}'")
            else:
                allowed_top.add(k)
                if req and k not in res and k not in (res.get("result") or {}):
                    errors.append(f"Missing required contract field '{k}'")
        if isinstance(contract.get("figure"), dict) and contract["figure"].get("value"):
            fig_rel = str(contract["figure"]["value"])
        if isinstance(contract.get("changes"), dict) and contract["changes"].get("value"):
            chg_rel = str(contract["changes"]["value"])
    if extra := sorted(k for k in res if k not in allowed_top):
        errors.append(f"Unexpected asymmetric top-level key(s) in result.json: {extra}")
    if sidecars := sorted(p.relative_to(out_dir).as_posix() for p in out_dir.rglob("*") if p.is_file() and not p.name.startswith(".") and p.relative_to(out_dir).as_posix() not in allowed_files):
        errors.append(f"Unrequested sidecar file(s) in output dir: {sidecars}")

    body = res.get("result") if isinstance(res.get("result"), dict) else {}
    if not isinstance(res.get("result"), dict):
        errors.append("result.json 'result' must be an object")

    fig_path, chg_path = out_dir / fig_rel, out_dir / chg_rel
    out_w = out_h = 0
    if not fig_path.is_file() or fig_path.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
        errors.append(f"Invalid or missing PNG header in {fig_rel}")
    else:
        im_info = irc.inspect_image(fig_path)
        if not im_info or not im_info.get("width") or not im_info.get("height"):
            errors.append(f"Unreadable image dimensions in {fig_rel}")
        else:
            out_w, out_h = int(im_info["width"]), int(im_info["height"])
            if (tl := str(expected_spec.get("target_layout") or "vertical")) != im_info["orientation"]:
                errors.append(f"Target layout is {tl}, got {out_w}x{out_h} ({im_info['orientation']})")
    if not chg_path.is_file() or not chg_path.read_text(encoding="utf-8", errors="replace").strip():
        errors.append(f"Missing or empty {chg_rel}")

    man = body if ("nodes" in body and "edges" in body) else (json.loads((work_dir / "render_manifest.json").read_text(encoding="utf-8")) if work_dir and (work_dir / "render_manifest.json").is_file() else {})
    if not man:
        errors.append("Missing graph nodes/edges manifest in result.json['result'] or work_dir/render_manifest.json")
    else:
        act_nodes = man.get("nodes") or []
        act_nmap = {n.get("id"): n for n in act_nodes if isinstance(n, dict)}
        for en in expected_spec.get("nodes") or []:
            if (nid := en["id"]) not in act_nmap:
                errors.append(f"Dropped node '{nid}' ({en.get('label')}) missing from output")
            elif en.get("label") and act_nmap[nid].get("label") != en.get("label"):
                errors.append(f"Node '{nid}' label altered: {act_nmap[nid].get('label')!r} != {en.get('label')!r}")

        act_edges = man.get("edges") or []
        act_sigs = {(e.get("source"), e.get("target"), e.get("arrow_type")) for e in act_edges if isinstance(e, dict)}
        act_pairs = {(e.get("source"), e.get("target")) for e in act_edges if isinstance(e, dict)}
        for ee in expected_spec.get("edges") or []:
            sig, pair, rev = (ee["source"], ee["target"], ee["arrow_type"]), (ee["source"], ee["target"]), (ee["target"], ee["source"])
            if pair not in act_pairs:
                errors.append(f"Reversed arrow direction on edge {ee['id']}: got {rev}, expected {pair}" if rev in act_pairs else f"Missing edge {ee['id']}: {ee['source']} -> {ee['target']}")
            elif sig not in act_sigs:
                errors.append(f"Arrow type mismatch on edge {ee['id']}: expected '{ee['arrow_type']}'")

        ver = body.get("verification") if isinstance(body.get("verification"), dict) else man
        if ver.get("collision_free") is False:
            errors.append("Layout collision detected (collision_free=false)")
        if ver.get("in_canvas_bounds") is False:
            errors.append("Canvas overflow detected (in_canvas_bounds=false)")

        node_boxes = [(str(n.get("id")), n["bbox"]) for n in act_nodes if isinstance(n, dict) and isinstance(n.get("bbox"), list) and len(n["bbox"]) == 4]
        for i in range(len(node_boxes)):
            for j in range(i + 1, len(node_boxes)):
                if rects_overlap(node_boxes[i][1], node_boxes[j][1], 0.5):
                    errors.append(f"Node collision between '{node_boxes[i][0]}' and '{node_boxes[j][0]}'")
        nbox_map = dict(node_boxes)
        for e in act_edges:
            if isinstance(pts := (e.get("pts") if isinstance(e, dict) else None), list) and len(pts) >= 2:
                for idx in range(len(pts) - 1):
                    for nid, nb in node_boxes:
                        if nid not in (e.get("source"), e.get("target")) and seg_intersects_rect(pts[idx], pts[idx + 1], nb, 1.0):
                            errors.append(f"Edge {e.get('id')} segment crosses intermediate node '{nid}'")
        if out_w > 0 and out_h > 0:
            for nid, box in node_boxes:
                if box[0] < 0 or box[1] < 0 or box[2] > out_w or box[3] > out_h:
                    errors.append(f"Node '{nid}' overflows canvas ({box} vs {out_w}x{out_h})")
            for e in act_edges:
                if isinstance(p := (e.get("pill") if isinstance(e, dict) else None), dict) and isinstance(pb := p.get("bbox"), list) and len(pb) == 4:
                    if pb[0] < 0 or pb[1] < 0 or pb[2] > out_w or pb[3] > out_h:
                        errors.append(f"Edge label '{p.get('text')}' overflows canvas ({pb})")
                    for nid, nbox in nbox_map.items():
                        if rects_overlap(pb, nbox, 0.5):
                            errors.append(f"Edge label '{p.get('text')}' overlaps node '{nid}'")
                    for oe in act_edges:
                        if isinstance(oe, dict) and oe.get("id") != e.get("id") and isinstance(opts := oe.get("pts"), list) and len(opts) >= 2:
                            if any(seg_intersects_rect(opts[k], opts[k + 1], pb, 1.0) for k in range(len(opts) - 1)):
                                errors.append(f"Edge label '{p.get('text')}' crosses non-parent edge '{oe.get('id')}'")
            if fig_path.is_file() and fig_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n":
                errors.extend(_check_pixels(fig_path, node_boxes))

    ev_list = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(ev_list, list) or not ev_list):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = re.sub(r"\s+", " ", " ".join(p.read_text(encoding="utf-8-sig", errors="replace") for p in sorted(case_root.rglob("*")) if p.is_file() and not any(pt.startswith(".") for pt in p.relative_to(case_root).parts) and p.suffix.lower() in (".json", ".txt", ".md"))).strip().lower()
    for idx, ev in enumerate(ev_list if isinstance(ev_list, list) else []):
        if not isinstance(ev, dict):
            errors.append(f"evidence[{idx}] must be an object"); continue
        for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
            if not str(ev.get(req, "")).strip():
                errors.append(f"evidence[{idx}] missing '{req}'")
        ex = re.sub(r"\s+", " ", str(ev.get("verbatim_excerpt", ""))).strip().lower()
        if ex and corpus_norm and ex not in corpus_norm:
            errors.append(f"evidence[{idx}] verbatim_excerpt not grounded in local inputs")
    if status == "success" and res.get("uncertainties"):
        errors.append("status='success' cannot coexist with non-empty uncertainties")

    return {"valid": len(errors) == 0, "checks_run": 10, "errors": errors, "warnings": []}


def main() -> int:
    ap = argparse.ArgumentParser(description="10-point deterministic QA auditor for G02.")
    ap.add_argument("--input-dir", default=""); ap.add_argument("--case-json", default="")
    ap.add_argument("--spec-json", type=Path, default=None); ap.add_argument("--out-dir", type=Path, default=Path("/app/output"))
    ap.add_argument("--work-dir", type=Path, default=None); ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    rep = audit_output(args.out_dir.resolve(), args.input_dir or None, args.case_json or None, args.spec_json, args.work_dir)
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True); args.out.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
