#!/usr/bin/env python3
"""
V2.1.0 Non-deadlocking semantic, strength-conservation & consistency diagnostic validator
for product-arena-02-7051d92d (Writing 02).
- Auto-discovers --case-json, --audit, and --out-dir (/app/output or ./output)
- Tolerates missing case.json or polish_audit.json cleanly
- Separates critical_errors (missing/invalid result.json, empty deliverable, case_id mismatch,
  unreplaced placeholders, missing required contract path files) from advisory warnings
  (dropped invariants, epistemic/causal escalation, negation-phrase loss, scope-qualifier drop,
  cosmetic churn on clean sentences, glossary drift, AI/hype tells).
- Exits 0 whenever critical_errors is empty so agents never deadlock on heuristic checks.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

VALID_STATUS = {"success", "partial", "unable_to_determine", "cannot_determine", "refused", "failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.IGNORECASE)
CONSTRUCTION_PREFIX_RE = re.compile(r"^(?:润色后如下[:：]|修改建议[:：]|```)", re.IGNORECASE)

TENTATIVE_RE = re.compile(r"\b(?:may|might|could|suggests?|appears?\s+to|preliminary|exploratory|pilot|potentially|possibly)\b|可能|提示|初步|探索性|预实验", re.IGNORECASE)
MODERATE_RE = re.compile(r"\b(?:indicates?|associated\s+with|supports?|correlat(?:es?|ed|ion|ional)?(?:\s+with)?|observational|points?\s+to)\b|表明|相关|支持", re.IGNORECASE)
DEFINITIVE_ESCALATION_RE = re.compile(r"\b(?:proves?|demonstrates?|confirms?|establishes?|causes?|causally|undeniably|definitively)\b|证明|证实|确证|必然导致", re.IGNORECASE)
UNIT_CHECK_RE = re.compile(
    r"(?:‰|mg/dL|mg/kg|mg/mL|mmol/L|µg/mL|μg/mL|mg|g|kg|µg|μg|mL|L|mm|cm|nm|µm|μm|"
    r"kDa|kPa|MPa|GPa|eV|kHz|MHz|GHz|Hz|mV|mA|°C|days?|weeks?|months?|years?|"
    r"patients|subjects|participants|cases|samples|例|\b(?:h|min|ms|s|K)\b)",
    re.IGNORECASE,
)
NEG_CUE_RE = re.compile(
    r"\b(?:not\s+statistically\s+significant|not\s+significant(?:ly)?|no\s+significant\s+difference|"
    r"no\s+(?:clear\s+|clinical\s+|overall\s+|survival\s+)?benefit|not\s+all|did\s+not|does\s+not|failed\s+to|"
    r"not|no|never|neither|nor|only|unless|except|without)\b|无显著差异|未见明显|并非|仅|除非|未|无",
    re.IGNORECASE,
)
CRITICAL_NEG_PHRASES = (
    "not statistically significant",
    "not significant",
    "no significant difference",
    "no benefit",
    "not all",
    "无显著差异",
    "未见明显",
)
RESIDUAL_HYPE_AI_RE = re.compile(
    r"(?:\b(?:groundbreaking|revolutionary|perfectly\s+solves?|in\s+a\s+word|unprecedented)\b|首次完美解决|颠覆性突破)",
    re.IGNORECASE,
)


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def resolve_existing(candidates: list[Path]) -> Path | None:
    for c in candidates:
        if c and c.exists():
            return c
    return None


def resolve_default_dir(subpath: str) -> Path:
    if Path("/app").exists():
        return Path("/app") / subpath
    return Path.cwd() / subpath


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

    # Critical 1: case_id check when expected_cid exists
    expected_cid = str(case_data.get("case_id") or "")
    actual_cid = res.get("case_id")
    if expected_cid:
        if not isinstance(actual_cid, str) or actual_cid != expected_cid:
            critical_errors.append(f"case_id mismatch: expected {expected_cid!r}, got {actual_cid!r}")

    # Critical 2: output_contract paths
    contract = case_data.get("output_contract") or {}
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    critical_errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif fname not in res:
                warnings.append(f"output_contract field '{fname}' missing at top level of result.json")

    # Critical 3: Deliverable text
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

    deliv = res.get("deliverable")
    text = ""
    if isinstance(deliv, dict):
        text = str(deliv.get("text") or "").strip()
    elif isinstance(deliv, str):
        text = deliv.strip()
    if not text and isinstance(res.get("result"), dict):
        text = str(res["result"].get("text") or "").strip()

    if status_code in ("", "success", "partial") and not text:
        critical_errors.append("deliverable.text must be non-empty complete manuscript")
    elif text and CONSTRUCTION_PREFIX_RE.match(text):
        warnings.append("deliverable.text starts with wrapper prefix instead of clean manuscript")

    # Critical 4: Unreplaced placeholders
    if any(PLACEHOLDER_RE.search(s) for s in iter_strings(res)):
        critical_errors.append("Output contains forbidden placeholder token (TODO/TBD/FIXME/lorem ipsum/[insert)")

    for k in ("deliverable", "glossary", "preserved_facts", "evidence_map", "change_log", "status", "uncertainties"):
        if k not in res:
            warnings.append(f"Recommended field '{k}' missing from result.json")

    if status_code in ("", "success", "partial") and text and audit_data:
        orig_text = str(audit_data.get("original_text") or "")
        if len(orig_text) > 100 and len(text) < int(len(orig_text) * 0.45):
            warnings.append(f"deliverable.text shorter than expected ({len(text)} vs original {len(orig_text)} chars)")

        norm_out = norm_ws(text)
        sent_by_id = {s.get("sentence_id"): s for s in (audit_data.get("sentences") or []) if isinstance(s, dict)}

        for idx, span in enumerate(audit_data.get("locked_spans") or [], start=1):
            if norm_ws(span) not in norm_out:
                warnings.append(f"Locked span #{idx} modified or dropped")

        inv = audit_data.get("protected_invariants") or {}
        norm_text_micro = text.replace("µ", "μ")
        for tok in inv.get("numbers_and_units") or []:
            nums_in_tok = re.findall(r"-?\d+(?:\.\d+)?", tok)
            dropped = any(num not in text for num in nums_in_tok)
            if not dropped and "±" in tok and len(nums_in_tok) >= 2:
                if not re.search(rf"{re.escape(nums_in_tok[0])}\s*%?\s*±\s*{re.escape(nums_in_tok[1])}", text):
                    dropped = True
            if not dropped and "%" in tok and nums_in_tok:
                if not re.search(rf"{re.escape(nums_in_tok[0])}\s*%", text):
                    dropped = True
            if not dropped:
                for unit in UNIT_CHECK_RE.findall(tok):
                    if unit.replace("µ", "μ").lower() not in norm_text_micro.lower():
                        dropped = True
                        break
            if dropped:
                warnings.append(f"Protected numeric/unit/symbol invariant dropped or altered: {tok!r}")
        for cite in inv.get("citations") or []:
            if norm_ws(cite) not in norm_out:
                warnings.append(f"Protected citation dropped or altered: {cite!r}")
        for fig in inv.get("figure_table_refs") or []:
            if norm_ws(fig.lower()) not in norm_out.lower():
                warnings.append(f"Protected figure/table ref dropped: {fig!r}")
        for mac in inv.get("latex_macros") or []:
            if norm_ws(mac) not in norm_out:
                warnings.append(f"Protected LaTeX macro/math dropped or altered: {mac!r}")
        for sc in inv.get("scope_qualifiers") or []:
            if sc.lower() not in text.lower():
                warnings.append(f"Protected scope qualifier dropped: {sc!r}")

        ch_log = res.get("change_log")
        if not isinstance(ch_log, list):
            warnings.append("change_log should be a list")
        else:
            if orig_text and norm_out != norm_ws(orig_text) and len(ch_log) == 0:
                warnings.append("Manuscript was modified but change_log is empty")
            for idx, ch in enumerate(ch_log):
                if not isinstance(ch, dict):
                    continue
                for rk in ("sentence_id", "original", "revised", "edit_type", "reason"):
                    if not str(ch.get(rk) or "").strip():
                        warnings.append(f"change_log[{idx}] missing '{rk}'")
                if ch.get("strength_preserved") is not True:
                    warnings.append(f"change_log[{idx}] strength_preserved is not true")
                orig_s = str(ch.get("original") or "")
                rev_s = str(ch.get("revised") or "")
                sid = str(ch.get("sentence_id") or "")
                orig_is_tent = bool(TENTATIVE_RE.search(orig_s))
                orig_is_mod = bool(MODERATE_RE.search(orig_s))
                orig_is_def = bool(DEFINITIVE_ESCALATION_RE.search(orig_s))
                if (orig_is_tent or orig_is_mod) and not orig_is_def and DEFINITIVE_ESCALATION_RE.search(rev_s):
                    warnings.append(f"change_log[{idx}] epistemic/causal escalation from hedged claim to definitive")
                phrase_lost = any(ph in orig_s.lower() and ph not in rev_s.lower() for ph in CRITICAL_NEG_PHRASES)
                if (NEG_CUE_RE.search(orig_s) and not NEG_CUE_RE.search(rev_s)) or phrase_lost:
                    warnings.append(f"change_log[{idx}] dropped negation/scope cue from original sentence")
                s_meta = sent_by_id.get(sid)
                if s_meta and s_meta.get("clean_no_op") and norm_ws(orig_s) != norm_ws(rev_s) and ch.get("edit_type") != "terminology":
                    warnings.append(f"change_log[{idx}] cosmetic rewrite on already-clean sentence {sid}")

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

    case_p = resolve_existing([Path(args.case_json)] if args.case_json else [Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input/case.json", Path.cwd() / "case.json"])
    audit_p = resolve_existing([Path(args.audit)] if args.audit else [Path("/app/work/polish_audit.json"), Path.cwd() / "work/polish_audit.json"])
    out_dir = Path(args.out_dir) if args.out_dir else resolve_default_dir("output")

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
