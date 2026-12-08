#!/usr/bin/env python3
"""
V2.2.0 Non-deadlocking semantic, strength-conservation & contract-purity validator
for product-arena-02-7051d92d (Writing 02).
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

from audit_manuscript_polish import (  # noqa: E402
    compute_polish_conservation_diff,
    discover_case_json,
    discover_input_dir,
    norm_ws,
    resolve_default_path,
    resolve_existing,
)

VALID_STATUS = {"success", "partial", "unable_to_determine", "cannot_determine", "refused", "failed"}
TOP_LEVEL_KEYS = {
    "case_id",
    "deliverable",
    "glossary",
    "preserved_facts",
    "evidence_map",
    "evidence",
    "change_log",
    "conservation_diff",
    "status",
    "status_reason",
    "uncertainties",
    "result",
}
FORBIDDEN_CONTRACT_KEYS = {"result.json", "result_json"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.IGNORECASE)
CONSTRUCTION_PREFIX_RE = re.compile(r"^(?:润色后如下[:：]|修改建议[:：]|```)", re.IGNORECASE)
RESIDUAL_HYPE_AI_RE = re.compile(
    r"(?:\b(?:groundbreaking|revolutionary|perfectly\s+solves?|in\s+a\s+word|unprecedented)\b|首次完美解决|颠覆性突破)",
    re.IGNORECASE,
)


def _iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _iter_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _iter_strings(v)


def validate(case_data: dict[str, Any], audit_data: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    res_path = out_dir / "result.json"
    if not res_path.exists():
        return {"valid": False, "strict_fidelity_passed": False, "critical_errors": [f"Missing {res_path}"], "errors": [f"Missing {res_path}"], "warnings": []}
    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        msg = f"Invalid JSON in result.json: {exc}"
        return {"valid": False, "strict_fidelity_passed": False, "critical_errors": [msg], "errors": [msg], "warnings": []}
    if not isinstance(res, dict):
        msg = "result.json top-level must be a JSON object"
        return {"valid": False, "strict_fidelity_passed": False, "critical_errors": [msg], "errors": [msg], "warnings": []}

    expected_cid = str(case_data.get("case_id") or "")
    actual_cid = res.get("case_id")
    if expected_cid and (not isinstance(actual_cid, str) or actual_cid != expected_cid):
        critical_errors.append(f"case_id mismatch: expected {expected_cid!r}, got {actual_cid!r}")

    contract = case_data.get("output_contract") or {}
    allowed_out_files = {"result.json"}
    path_spec_keys: set[str] = set()
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                path_spec_keys.add(fname)
                rel_val = str(spec["value"])
                allowed_out_files.add(rel_val)
                tf = out_dir / rel_val
                if not tf.exists() or tf.stat().st_size == 0:
                    critical_errors.append(f"output_contract missing or empty file: {rel_val}")
            elif fname not in res:
                warnings.append(f"output_contract field '{fname}' missing at top level of result.json")

    deliv = res.get("deliverable")
    if isinstance(deliv, dict) and deliv.get("file_path"):
        allowed_out_files.add(str(deliv["file_path"]))

    # Reject copied output_contract path spec keys and unexpected top-level keys
    for fk in sorted((FORBIDDEN_CONTRACT_KEYS | path_spec_keys) & set(res.keys())):
        critical_errors.append(f"Forbidden copied output_contract path spec key in result.json: {fk!r}")
    for ek in sorted(set(res.keys()) - TOP_LEVEL_KEYS - FORBIDDEN_CONTRACT_KEYS - path_spec_keys):
        critical_errors.append(f"Unexpected non-schema top-level key in result.json: {ek!r}")

    # Reject unrequested sidecars in out_dir
    if out_dir.is_dir():
        allowed_top_names = {Path(p).parts[0] for p in allowed_out_files if Path(p).parts}
        for item in sorted(out_dir.iterdir()):
            if item.name not in allowed_top_names:
                critical_errors.append(f"Unrequested sidecar in output dir: {item.name}")

    status_obj = res.get("status")
    status_code = ""
    if isinstance(status_obj, dict):
        status_code = str(status_obj.get("code") or "")
        if not str(status_obj.get("reason") or "").strip():
            warnings.append("status.reason is empty")
    elif isinstance(status_obj, str):
        status_code = status_obj
    else:
        warnings.append("status field missing or unexpected type")
    if status_code and status_code not in VALID_STATUS:
        warnings.append(f"Non-standard status code {status_code!r}")

    text = str(deliv.get("text") or "").strip() if isinstance(deliv, dict) else (deliv.strip() if isinstance(deliv, str) else "")
    if not text and isinstance(res.get("result"), dict):
        text = str(res["result"].get("text") or "").strip()
    if status_code in ("", "success", "partial") and not text:
        critical_errors.append("deliverable.text must be non-empty complete manuscript")
    elif text and CONSTRUCTION_PREFIX_RE.match(text):
        warnings.append("deliverable.text starts with wrapper prefix instead of clean manuscript")

    if any(PLACEHOLDER_RE.search(s) for s in _iter_strings(res)):
        critical_errors.append("Output contains forbidden placeholder token (TODO/TBD/FIXME/lorem ipsum/[insert)")

    for k in ("deliverable", "glossary", "preserved_facts", "evidence_map", "change_log", "status", "uncertainties"):
        if k not in res:
            warnings.append(f"Recommended field '{k}' missing from result.json")

    if status_code in ("", "success", "partial") and text and audit_data:
        orig_text = str(audit_data.get("original_text") or "")
        if len(orig_text) > 100 and len(text) < int(len(orig_text) * 0.45):
            warnings.append(f"deliverable.text shorter than expected ({len(text)} vs original {len(orig_text)} chars)")

        ch_log = res.get("change_log")
        if not isinstance(ch_log, list):
            warnings.append("change_log should be a list")
            ch_list: list[dict[str, Any]] = []
        else:
            ch_list = [c for c in ch_log if isinstance(c, dict)]
            if orig_text and norm_ws(text) != norm_ws(orig_text) and len(ch_log) == 0:
                warnings.append("Manuscript was modified but change_log is empty")
            for idx, ch in enumerate(ch_list):
                for rk in ("sentence_id", "original", "revised", "edit_type", "reason"):
                    if not str(ch.get(rk) or "").strip():
                        warnings.append(f"change_log[{idx}] missing '{rk}'")
                if ch.get("strength_preserved") is not True:
                    warnings.append(f"change_log[{idx}] strength_preserved is not true")

        diff = compute_polish_conservation_diff(audit_data, text, ch_list)
        for sp in diff["locked_spans_modified"]:
            warnings.append(f"Locked span modified or dropped: {sp[:60]!r}")
        for tok in diff["numbers_units_dropped"]:
            warnings.append(f"Protected numeric/unit/symbol invariant dropped or altered: {tok!r}")
        for cite in diff["citations_dropped"]:
            warnings.append(f"Protected citation dropped or altered: {cite!r}")
        for fig in diff["figure_refs_dropped"]:
            warnings.append(f"Protected figure/table ref dropped: {fig!r}")
        for mac in diff["latex_macros_dropped"]:
            warnings.append(f"Protected LaTeX macro/math dropped or altered: {mac!r}")
        for sc in diff["scope_qualifiers_dropped"]:
            warnings.append(f"Protected scope qualifier dropped: {sc!r}")
        for h in diff["hedge_escalations"]:
            warnings.append(f"Sentence {h['sentence_id']} epistemic/causal escalation from hedged claim to definitive")
        for n in diff["negation_scope_diffs"]:
            warnings.append(f"Sentence {n['sentence_id']} dropped negation/scope cue from original sentence")
        for c in diff["cosmetic_churn_on_clean_sentences"]:
            warnings.append(f"Sentence {c['sentence_id']} cosmetic rewrite on already-clean sentence {c['sentence_id']}")
        for b in diff["ungrounded_boosts"]:
            warnings.append(f"Sentence {b['sentence_id']} injected ungrounded superlative/booster")

        glossary = res.get("glossary")
        if isinstance(glossary, list):
            for idx, g in enumerate(glossary):
                if not isinstance(g, dict):
                    continue
                canon = str(g.get("canonical_term") or "")
                if canon and canon not in text:
                    warnings.append(f"glossary[{idx}] canonical_term {canon!r} absent from deliverable")
                for var in g.get("variants_replaced") or []:
                    vs = str(var).strip()
                    if vs and vs != canon and re.search(rf"(?<![A-Za-z0-9]){re.escape(vs)}(?![A-Za-z0-9])", text):
                        warnings.append(f"Unnormalized term variant {vs!r} still present in deliverable (expected {canon!r})")

        if RESIDUAL_HYPE_AI_RE.search(text):
            warnings.append("Deliverable still contains promotional hype or AI-tell cliché")

        if status_code == "partial" and not (audit_data.get("glossary_conflicts") or audit_data.get("ambiguous_items")) and not (res.get("uncertainties") or []):
            warnings.append("status='partial' without glossary_conflicts, ambiguous_items, or uncertainties")

    return {
        "valid": len(critical_errors) == 0,
        "strict_fidelity_passed": len(critical_errors) == 0 and len(warnings) == 0,
        "case_id": actual_cid,
        "status_code": status_code,
        "critical_errors": critical_errors,
        "errors": critical_errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate polished manuscript output for product-arena-02-7051d92d")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--audit", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--report", default="")
    args = parser.parse_args()

    in_dir = discover_input_dir("", args.case_json)
    case_p = discover_case_json(args.case_json, in_dir)
    audit_p = resolve_existing([Path(args.audit)] if args.audit else [Path("/app/work/polish_audit.json"), Path.cwd() / "work/polish_audit.json"])
    out_dir = Path(args.out_dir) if args.out_dir else resolve_default_path("output")

    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}
    audit_data = json.loads(audit_p.read_text(encoding="utf-8", errors="replace")) if audit_p else {}

    rep = validate(case_data, audit_data, out_dir)
    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
