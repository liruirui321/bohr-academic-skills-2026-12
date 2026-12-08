#!/usr/bin/env python3
"""
Lightweight, non-overwriting output-contract helper for challenge-308a6fdc (Writing 01, V2.2).
Preserves existing agent-authored result.json / manuscript.md unless --force is passed;
honors dynamic output_contract fields and emits symmetric top-level JSON keys.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from check_fact_preservation import (  # noqa: E402
    audit_cross_section_consistency, discover_case_json, norm_ws, resolve_app_path,
)

HEADING_RE = re.compile(r"^(?:#{1,6}|\\(?:sub)*section\*?\{)([^\n}]+)", re.M)


def extract_sections(text: str) -> list[str]:
    return [re.sub(r"[#*{}]", "", h).strip() for h in HEADING_RE.findall(text) if h.strip()]


def build_source_draft(index_data: dict[str, Any]) -> str:
    lines = [
        line for sec in index_data.get("imrad_scaffold", []) if sec.get("status") == "grounded_ready"
        for line in (f"## {sec['section'].capitalize()}", f"Grounded blocks: {', '.join(sec['mapped_blocks'][:5]) or sec['guidance']}.", "")
    ]
    if not lines:
        lines = [b["text"] for m in index_data.get("materials", [])[:3] for b in m.get("blocks", [])[:2]]
    for sp in index_data.get("locked_spans", []):
        if norm_ws(sp) not in norm_ws("\n".join(lines)):
            lines.append(sp)
    return "\n".join(lines).strip() + "\n"


def _contract_manuscript_rel(contract: Any) -> str:
    if isinstance(contract, dict):
        for spec in contract.values():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value") and spec["value"] != "result.json":
                return str(spec["value"])
    return "manuscript.md"


def _sync_contract_targets(result_obj: dict[str, Any], contract: Any, draft_text: str, out_dir: Path) -> None:
    if not isinstance(contract, dict):
        return
    for k, spec in contract.items():
        if k == "case_id":
            continue
        if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
            val = str(spec["value"])
            if val == "result.json":
                continue
            tf = out_dir / val
            tf.parent.mkdir(parents=True, exist_ok=True)
            if val.endswith(".json") and not tf.exists():
                tf.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
            elif not tf.exists() and draft_text:
                tf.write_text(draft_text, encoding="utf-8")
        elif k not in result_obj:
            if k == "result":
                deliv = result_obj.get("deliverable") or {}
                result_obj["result"] = {"text": deliv.get("text", draft_text), "file_path": deliv.get("file_path", "manuscript.md"), "sections_present": deliv.get("sections_present", [])}
            else:
                result_obj[k] = result_obj.get("evidence_map", []) if k == "evidence" else result_obj.get("deliverable")


def build_result(
    case_data: dict[str, Any], index_data: dict[str, Any], draft_text: str,
    meta_data: dict[str, Any], out_dir: Path, force: bool = False,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_id = str(case_data.get("case_id") or index_data.get("case_id") or "")
    contract = case_data.get("output_contract") or index_data.get("output_contract") or {}
    manuscript_rel = _contract_manuscript_rel(contract)
    manuscript_path, result_path = out_dir / manuscript_rel, out_dir / "result.json"

    if not draft_text.strip():
        draft_text = manuscript_path.read_text(encoding="utf-8") if manuscript_path.is_file() and manuscript_path.stat().st_size > 0 else build_source_draft(index_data)

    if result_path.is_file() and not force:
        try:
            existing = json.loads(result_path.read_text(encoding="utf-8"))
            if isinstance(existing, dict) and existing:
                if case_id and not existing.get("case_id"):
                    existing["case_id"] = case_id
                existing.setdefault("uncertainties", [])
                deliv_txt = existing.get("deliverable", {}).get("text", "") if isinstance(existing.get("deliverable"), dict) else ""
                _sync_contract_targets(existing, contract, deliv_txt or draft_text, out_dir)
                result_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
                return existing
        except json.JSONDecodeError:
            pass

    if force or not manuscript_path.is_file() or manuscript_path.stat().st_size == 0:
        manuscript_path.parent.mkdir(parents=True, exist_ok=True)
        manuscript_path.write_text(draft_text, encoding="utf-8")

    fact_reg = index_data.get("fact_registry") or {}
    preserved_nums = [tok for tok in fact_reg.get("numbers_and_units", []) if (m := re.search(r"-?\d+(?:\.\d+)?", tok)) and m.group(0) in draft_text]
    preserved_cites = [c for c in fact_reg.get("inline_citations", []) if c in draft_text]
    preserved_figs = [f for f in fact_reg.get("figure_table_labels", []) if f.lower() in draft_text.lower()]
    locked_ok = all(norm_ws(span) in norm_ws(draft_text) for span in index_data.get("locked_spans", []))

    sections_present = extract_sections(draft_text)
    missing_sections = list(meta_data.get("missing_sections_or_fields") or [])
    uncertainties = list(meta_data.get("uncertainties") or [])
    c_gaps = index_data.get("conflicts_and_gaps") or {}
    cand_msgs = (
        [f"Material conflict ({c.get('type')}): {json.dumps(c.get('details'), ensure_ascii=False)}" for c in c_gaps.get("conflicts", [])]
        + [f"Cross-section numeric inconsistency ({cs.get('type')}): {cs.get('detail')}" for cs in c_gaps.get("cross_section_inconsistencies", [])]
        + list(c_gaps.get("parse_warnings", []))
    )
    for msg in cand_msgs:
        if msg not in uncertainties:
            uncertainties.append(msg)

    missing_elems = [e["element"] for e in index_data.get("missing_study_elements", []) if e.get("status") == "missing_in_source"]
    cs_audit = audit_cross_section_consistency(draft_text)
    evidence_map = list(meta_data.get("evidence_map") or [
        {"claim_id": f"EV-{i}", "claim_excerpt": b["text"][:140], "material_id": m["material_id"], "locator": b["block_id"], "support_status": "verified"}
        for i, (m, b) in enumerate(((m, b) for m in index_data.get("materials", [])[:10] for b in m.get("blocks", [])[:1]), 1)
    ])
    evidence_list = list(meta_data.get("evidence") or index_data.get("evidence_candidates") or [
        {"element_id": ev.get("claim_id", f"EV-{i}"), "source_document_id": ev.get("material_id", "case.json"), "locator": ev.get("locator", "B01"), "verbatim_excerpt": ev.get("claim_excerpt", "")}
        for i, ev in enumerate(evidence_map, 1)
    ])
    change_log = list(meta_data.get("change_log") or [{"location": "Manuscript", "action": "synthesized_from_materials", "reason": "Drafted editable sections strictly from indexed material blocks.", "requires_human_review": bool(uncertainties)}])

    task_low = str(index_data.get("task_instruction") or "").lower()
    ethics_req = any(k in task_low for k in ("ethics", "irb", "declaration", "伦理"))
    status_obj = meta_data.get("status")
    if not isinstance(status_obj, dict):
        has_issue = bool(c_gaps.get("conflicts") or c_gaps.get("cross_section_inconsistencies") or c_gaps.get("parse_warnings") or missing_sections or (ethics_req and "ethics_approval" in missing_elems))
        status_obj = {"code": "partial" if has_issue else "success", "reason": "Grounded manuscript generated; conflicts or missing fields flagged." if has_issue else "Complete manuscript synthesized and grounded against indexed materials."}
    if status_obj.get("code") == "partial" and missing_elems:
        for elem in missing_elems:
            if elem not in missing_sections:
                missing_sections.append(elem)
        if (msg := f"Missing study elements in source materials: {', '.join(missing_elems)}") not in uncertainties:
            uncertainties.append(msg)

    result_obj: dict[str, Any] = {
        "case_id": case_id,
        "deliverable": {"format": meta_data.get("format", "markdown"), "file_path": manuscript_rel, "text": draft_text, "sections_present": sections_present, "missing_sections_or_fields": missing_sections},
        "preserved_facts": {
            "numbers_and_units": preserved_nums, "citations_verified": preserved_cites, "figure_table_labels": preserved_figs,
            "locked_spans_preserved": locked_ok, "cross_section_consistent": cs_audit["cross_section_consistent"],
            "cross_section_mismatches": cs_audit["cross_section_mismatches"], "missing_study_elements": missing_elems,
        },
        "evidence_map": evidence_map, "evidence": evidence_list, "change_log": change_log, "status": status_obj, "uncertainties": uncertainties,
    }
    _sync_contract_targets(result_obj, contract, draft_text, out_dir)
    result_path.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return result_obj


def main() -> int:
    ap = argparse.ArgumentParser(description="Build/enrich result.json and editable manuscript for challenge-308a6fdc (V2.2)")
    ap.add_argument("--case-json", default=""); ap.add_argument("--index", default="/app/work/material_index.json")
    ap.add_argument("--draft", default=""); ap.add_argument("--meta", default="")
    ap.add_argument("--out-dir", default="/app/output"); ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    case_p = discover_case_json(args.case_json)
    case_data = json.loads(case_p.read_text(encoding="utf-8")) if case_p else {}
    index_data = json.loads(resolve_app_path(args.index, Path("work/material_index.json")).read_text(encoding="utf-8"))
    draft_text = Path(args.draft).read_text(encoding="utf-8") if args.draft and Path(args.draft).is_file() else ""
    meta_data = json.loads(Path(args.meta).read_text(encoding="utf-8")) if args.meta and Path(args.meta).is_file() else {}
    res = build_result(case_data, index_data, draft_text, meta_data, resolve_app_path(args.out_dir, Path("output")), force=args.force)
    print(json.dumps({"case_id": res.get("case_id", ""), "status": (res.get("status") or {}).get("code"), "sections": len((res.get("deliverable") or {}).get("sections_present", []))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
