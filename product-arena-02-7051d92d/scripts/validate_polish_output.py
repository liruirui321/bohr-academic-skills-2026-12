#!/usr/bin/env python3
"""
Zero-dependency 10-point semantic, strength-conservation & consistency validator
for product-arena-02-7051d92d (Writing 02).

Checks:
1. case_id & output_contract compliance.
2. Complete polished manuscript (not diff/advice stub) & zero placeholders via iter_strings.
3. Locked/read-only span verbatim preservation.
4. Exact numbers/units preservation from protected_invariants.
5. Exact citations, figure/table refs, and LaTeX macros preservation.
6. Epistemic strength conservation: catches tentative -> definitive escalation in change_log.
7. Negation / scope cue preservation in change_log pairs.
8. Glossary term consistency across deliverable (forbids leftover replaced variants).
9. Residual promotional hype / AI-tell cliché scan.
10. Sentence-level change_log traceability & non-empty fields.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

VALID_STATUS = {"success", "partial", "unable_to_determine", "refused", "failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.IGNORECASE)
CONSTRUCTION_PREFIX_RE = re.compile(r"^(?:润色后如下[:：]|修改建议[:：]|```)", re.IGNORECASE)

TENTATIVE_RE = re.compile(r"\b(?:may|might|could|suggests?|appears?\s+to|preliminary|potentially)\b|可能|提示|初步", re.IGNORECASE)
DEFINITIVE_ESCALATION_RE = re.compile(r"\b(?:proves?|demonstrates?|confirms?|establishes?|undeniably\s+causes?)\b|证明|证实|确证|必然导致", re.IGNORECASE)
NEG_CUE_RE = re.compile(r"\b(?:not|no|never|neither|nor|only|unless|except)\b|仅|除非|并非|未|无", re.IGNORECASE)
RESIDUAL_HYPE_AI_RE = re.compile(
    r"(?:\b(?:groundbreaking|revolutionary|perfectly\s+solves?|in\s+a\s+word)\b|首次完美解决|颠覆性突破)",
    re.IGNORECASE,
)


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from iter_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from iter_strings(v)


def validate(case_data: dict[str, Any], audit_data: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    res_path = out_dir / "result.json"
    if not res_path.exists():
        return {"valid": False, "errors": [f"Missing {res_path}"], "warnings": []}

    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON: {exc}"], "warnings": []}

    expected_cid = str(case_data.get("case_id") or "")
    if not isinstance(res.get("case_id"), str) or not res["case_id"].strip():
        errors.append("case_id must be non-empty string")
    elif expected_cid and res["case_id"] != expected_cid:
        errors.append(f"case_id mismatch: expected {expected_cid!r}, got {res['case_id']!r}")

    for k in ("deliverable", "glossary", "preserved_facts", "evidence_map", "change_log", "status", "uncertainties"):
        if k not in res:
            errors.append(f"Missing required field '{k}'")

    status_obj = res.get("status")
    status_code = ""
    if not isinstance(status_obj, dict):
        errors.append("status must be {code, reason}")
    else:
        status_code = str(status_obj.get("code") or "")
        if status_code not in VALID_STATUS:
            errors.append(f"Invalid status.code {status_code!r}")
        if not str(status_obj.get("reason") or "").strip():
            errors.append("status.reason must be non-empty")

    deliv = res.get("deliverable")
    text = ""
    if not isinstance(deliv, dict) or not str(deliv.get("text") or "").strip():
        errors.append("deliverable.text must be non-empty complete manuscript")
    else:
        text = str(deliv.get("text") or "").strip()
        if CONSTRUCTION_PREFIX_RE.match(text):
            errors.append("deliverable.text starts with wrapper prefix instead of clean manuscript")

    if any(PLACEHOLDER_RE.search(s) for s in iter_strings(res)):
        errors.append("Output contains forbidden placeholder token (TODO/TBD/FIXME/lorem ipsum)")

    if status_code in ("success", "partial") and text and audit_data:
        orig_text = str(audit_data.get("original_text") or "")
        if len(orig_text) > 100 and len(text) < int(len(orig_text) * 0.45):
            errors.append(f"deliverable.text too short ({len(text)} vs original {len(orig_text)} chars); suspected partial summary instead of full polish")

        norm_out = norm_ws(text)

        # 3. Locked spans
        for idx, span in enumerate(audit_data.get("locked_spans") or [], start=1):
            if norm_ws(span) not in norm_out:
                errors.append(f"Locked span #{idx} modified or dropped")

        # 4 & 5. Protected invariants: numbers, citations, figs, LaTeX macros
        inv = audit_data.get("protected_invariants") or {}
        for tok in inv.get("numbers_and_units") or []:
            m = re.search(r"-?\d+(?:\.\d+)?", tok)
            if m and m.group(0) not in text:
                errors.append(f"Protected numeric/unit invariant dropped: {tok!r}")
        for cite in inv.get("citations") or []:
            if norm_ws(cite) not in norm_out:
                errors.append(f"Protected citation dropped or altered: {cite!r}")
        for fig in inv.get("figure_table_refs") or []:
            if norm_ws(fig.lower()) not in norm_out.lower():
                errors.append(f"Protected figure/table ref dropped: {fig!r}")
        for mac in inv.get("latex_macros") or []:
            if norm_ws(mac) not in norm_out:
                errors.append(f"Protected LaTeX macro/math dropped or altered: {mac!r}")

        # 6, 7 & 10. Sentence-level change_log epistemic strength & negation conservation
        ch_log = res.get("change_log")
        if not isinstance(ch_log, list):
            errors.append("change_log must be a list")
        else:
            if norm_out != norm_ws(orig_text) and len(ch_log) == 0:
                errors.append("Manuscript was modified but change_log is empty")
            for idx, ch in enumerate(ch_log):
                if not isinstance(ch, dict):
                    errors.append(f"change_log[{idx}] must be object")
                    continue
                for rk in ("sentence_id", "original", "revised", "edit_type", "reason"):
                    if not str(ch.get(rk) or "").strip():
                        errors.append(f"change_log[{idx}] missing '{rk}'")
                if ch.get("strength_preserved") is not True:
                    errors.append(f"change_log[{idx}] strength_preserved must be true")
                orig_s = str(ch.get("original") or "")
                rev_s = str(ch.get("revised") or "")
                if TENTATIVE_RE.search(orig_s) and not DEFINITIVE_ESCALATION_RE.search(orig_s) and DEFINITIVE_ESCALATION_RE.search(rev_s):
                    errors.append(f"change_log[{idx}] epistemic escalation from tentative to definitive: {orig_s[:50]} -> {rev_s[:50]}")
                if NEG_CUE_RE.search(orig_s) and not NEG_CUE_RE.search(rev_s):
                    errors.append(f"change_log[{idx}] dropped negation/scope cue from original sentence: {orig_s[:60]}")

        # 8. Glossary consistency check
        glossary = res.get("glossary")
        if isinstance(glossary, list):
            for idx, g in enumerate(glossary):
                if not isinstance(g, dict):
                    continue
                canon = str(g.get("canonical_term") or "")
                if canon and canon not in text:
                    warnings.append(f"glossary[{idx}] canonical_term {canon!r} does not appear in deliverable")
                for var in g.get("variants_replaced") or []:
                    vs = str(var).strip()
                    if vs and vs != canon and re.search(rf"(?<![A-Za-z0-9]){re.escape(vs)}(?![A-Za-z0-9])", text):
                        errors.append(f"Unnormalized term variant {vs!r} still present in deliverable (expected {canon!r})")

        # 9. Residual hype / AI-tell check
        if RESIDUAL_HYPE_AI_RE.search(text):
            errors.append("Deliverable still contains promotional hype or AI-tell cliché")

    return {
        "valid": len(errors) == 0,
        "case_id": res.get("case_id"),
        "status_code": status_code,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate polished manuscript output for product-arena-02-7051d92d")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--audit", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--report")
    args = parser.parse_args()

    case_data = json.loads(Path(args.case_json).read_text(encoding="utf-8"))
    audit_data = json.loads(Path(args.audit).read_text(encoding="utf-8"))
    rep = validate(case_data, audit_data, Path(args.out_dir))
    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
