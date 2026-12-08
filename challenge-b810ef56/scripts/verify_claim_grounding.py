#!/usr/bin/env python3
"""
Zero-deadlock claim-grounding, key-purity, sidecar-hygiene, [LOCKED]/numeric,
and epistemic-modality validator for challenge-b810ef56 (Writing 05).
Exits 1 ONLY on fatal schema/contract/key-purity/sidecar/case_id/empty/placeholder
errors; emits structured warnings (exit 0) for epistemic/grounding advisories.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from extract_evidence_corpus import discover_case_json

VALID_STATUS = {"success", "partial", "unable_to_determine", "refused", "failed", "cannot_determine"}
VALID_GRADES = {"High", "Moderate", "Low", "Very Low"}
VALID_MODALITIES = {"strong_causal_consensus", "moderate_trial", "correlational_tentative", "exploratory_preclinical"}
GRADE_RANK = {"Very Low": 1, "Low": 2, "Moderate": 3, "High": 4}
TOP_LEVEL_KEYS = {
    "case_id", "deliverable", "claim_list", "claim_evidence_matrix", "evidence_table",
    "conflict_audit", "preserved_facts", "evidence_map", "epistemic_calibration_log",
    "change_log", "status", "status_reason", "result", "evidence", "uncertainties",
}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
META_PREFIX_RE = re.compile(
    r"(?:^|\n)\s*(?:here\s+is\s+(?:the|a)\s+(?:draft|synthesis|report)|abstract-only\s+report\s*\([^)]*\)\s*indicates\s*:|"
    r"preliminary\s+observational/limited\s+evidence\s+suggests\s*:|以下是(?:草稿|正文)[：:])",
    re.I,
)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
OVERCLAIM_RE = re.compile(
    r"(?:已被充分证实|学界公认|普遍共识|必然导致|直接证明了因果|证明了因果关系|确证了因果|"
    r"definitively\s+proves?\s+(?:causation|causality|that)|establishes?\s+(?:causality|causation|that)|"
    r"conclusively\s+(?:demonstrates?|proves?)|universally\s+established|undeniably\s+causes|proves?\s+(?:causation|causality))",
    re.I,
)
SUPERLATIVE_RE = re.compile(r"\b(?:groundbreaking|unprecedented|miraculous|revolutionary|100%\s+effective|irrefutable)\b", re.I)
CONFLICT_ACK_RE = re.compile(r"(?:conflict|contradict|inconsistent|discrepancy|mixed|however|whereas|in contrast|dissenting|相反|不一致|冲突|矛盾|然而)", re.I)


def norm_space(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from iter_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from iter_strings(v)


def discover_out_dir(explicit: str = "") -> Path:
    if explicit:
        return Path(explicit)
    for c in (Path("/app/output"), Path("output"), Path(".")):
        if (c / "result.json").exists():
            return c
    return Path("/app/output") if Path("/app").exists() else Path("output")


def validate(case_data: dict[str, Any], corpus_data: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    res_path = out_dir / "result.json"
    if not res_path.exists():
        return {"valid": False, "errors": [f"Missing {res_path}"], "warnings": []}
    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON: {exc}"], "warnings": []}
    if not isinstance(res, dict) or not res:
        return {"valid": False, "errors": ["result.json must be a non-empty JSON object"], "warnings": []}

    contract = case_data.get("output_contract", {})
    allowed_files, forbidden_keys = {"result.json"}, {"result.json", "result_json"}
    if isinstance(contract, dict):
        for fn, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path":
                forbidden_keys.add(fn)
                if spec.get("value"):
                    allowed_files.add(str(spec["value"]))

    extra_keys = set(res.keys()) - TOP_LEVEL_KEYS
    if extra_keys:
        leaked = sorted(k for k in extra_keys if k in forbidden_keys or (isinstance(res.get(k), dict) and res[k].get("type") == "path"))
        errors.append(f"Copied output_contract path spec keys forbidden in result.json: {leaked}" if leaked else f"Unexpected top-level keys in result.json: {sorted(extra_keys)}")

    for entry in sorted(out_dir.iterdir()):
        if not entry.name.startswith(".") and entry.name not in allowed_files:
            errors.append(f"Unrequested sidecar in out_dir: {entry.name}")

    expected_cid = str(case_data.get("case_id") or "").strip()
    if expected_cid and res.get("case_id") != expected_cid:
        errors.append(f"case_id mismatch: expected {expected_cid!r}, got {res.get('case_id')!r}")
    if any(PLACEHOLDER_RE.search(s) for s in iter_strings(res)):
        errors.append("Output contains forbidden placeholder token (TODO/TBD/FIXME/lorem ipsum)")

    deliv, body = res.get("deliverable"), res.get("result")
    text = (str(deliv.get("text") or "") if isinstance(deliv, dict) else (deliv if isinstance(deliv, str) else "")).strip()
    if not text and isinstance(body, dict):
        text = str(body.get("text") or "").strip()
    if not text and not body:
        errors.append("Empty deliverable: deliverable.text and result are both empty")

    if isinstance(contract, dict):
        for fn, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required", False) and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif fn not in res and (not isinstance(body, dict) or fn not in body):
                warnings.append(f"output_contract field '{fn}' missing")

    status_obj = res.get("status")
    status_code = ""
    if "status" not in res or status_obj is None:
        errors.append("Missing required top-level 'status'")
    elif isinstance(status_obj, dict):
        status_code = str(status_obj.get("code") or "").strip()
        if not status_code or status_code not in VALID_STATUS:
            errors.append(f"Invalid or empty status.code {status_code!r}")
        if not str(status_obj.get("reason") or "").strip():
            errors.append("Missing or empty 'status.reason'")
    elif isinstance(status_obj, str):
        status_code = status_obj.strip()
        if not status_code or status_code not in VALID_STATUS:
            errors.append(f"Invalid status {status_code!r}")
    else:
        errors.append("Top-level 'status' must be an object or status string")

    if "status_reason" not in res or not isinstance(res.get("status_reason"), str) or not res["status_reason"].strip():
        errors.append("Missing or empty required top-level 'status_reason'")

    # --- Advisory warnings (non-deadlocking) ---
    for k in ("deliverable", "claim_list", "claim_evidence_matrix", "evidence_table", "conflict_audit", "preserved_facts", "evidence_map", "epistemic_calibration_log", "change_log", "status", "status_reason", "uncertainties"):
        if k not in res:
            warnings.append(f"Missing recommended field '{k}'")
    if META_PREFIX_RE.search(text):
        warnings.append("Deliverable prose contains raw meta-prefix dump")

    claims = res.get("claim_list") if isinstance(res.get("claim_list"), list) else []
    ev_rows = res.get("evidence_table") if isinstance(res.get("evidence_table"), list) else []
    matrix_rows = res.get("claim_evidence_matrix") if isinstance(res.get("claim_evidence_matrix"), list) else []
    uncertainties = res.get("uncertainties") if isinstance(res.get("uncertainties"), list) else []

    if status_code in ("success", "partial"):
        for nm, arr in (("claim_list", claims), ("evidence_table", ev_rows), ("claim_evidence_matrix", matrix_rows)):
            if not arr:
                warnings.append(f"{nm} is empty")

    for idx, mr in enumerate(matrix_rows):
        if isinstance(mr, dict):
            if not mr.get("supporting_record_ids") or not mr.get("verbatim_excerpt") or not mr.get("locator"):
                warnings.append(f"claim_evidence_matrix[{idx}] missing supporting_record_ids/verbatim_excerpt/locator")
            if mr.get("epistemic_modality") and mr["epistemic_modality"] not in VALID_MODALITIES:
                warnings.append(f"claim_evidence_matrix[{idx}] non-standard epistemic_modality")

    src_norm = {str(s.get("source_id") or ""): norm_space(str(s.get("full_text") or "")) for s in (corpus_data.get("sources") or [])}
    src_design = {str(s.get("source_id") or ""): str(s.get("study_design") or "unknown") for s in (corpus_data.get("sources") or [])}
    src_abs = {str(s.get("source_id") or ""): bool(s.get("abstract_only")) for s in (corpus_data.get("sources") or [])}
    all_src_blob = " ".join(src_norm.values())

    allowed_dois = {d.lower() for d in (corpus_data.get("global_dois") or [])}
    if allowed_dois:
        for doi in DOI_RE.findall(text):
            if doi.lower() not in allowed_dois:
                warnings.append(f"DOI '{doi}' in deliverable not found in extracted corpus")
    allowed_nums = {str(n).lstrip("+") for n in (corpus_data.get("global_numbers") or [])}
    if allowed_nums and src_norm:
        for nm in re.finditer(r"(?<![A-Za-z0-9_.])(-?\d+(?:\.\d+)?)\s*(?:%|mg/|mmol/|kPa|MPa)|(?:P|p|HR|OR|RR|n|N)\s*[=<>≤≥]\s*(-?\d+(?:\.\d+)?)", text):
            val = (nm.group(1) or nm.group(2) or "").lstrip("+")
            if val and val not in allowed_nums:
                warnings.append(f"Deliverable numeric claim '{nm.group(0).strip()}' not found in extracted corpus numbers")
    for tok in (corpus_data.get("locked_tokens") or []):
        if tok not in text:
            warnings.append(f"Locked token {tok!r} not preserved verbatim in deliverable")
    for sup_m in SUPERLATIVE_RE.finditer(text):
        if sup_m.group(0).lower() not in all_src_blob:
            warnings.append(f"Ungrounded superlative '{sup_m.group(0)}' not present in source corpus")

    claim_max_rank: dict[str, int] = {}
    claim_weak: dict[str, bool] = {}
    cited_sids: set[str] = set()
    has_contradiction = has_secondary = False

    for idx, row in enumerate(ev_rows):
        if not isinstance(row, dict):
            continue
        cid, sid = str(row.get("claim_id") or ""), str(row.get("source_id") or "")
        if sid:
            cited_sids.add(sid)
        grade, mod = str(row.get("strength_grade") or ""), str(row.get("epistemic_modality") or "")
        if grade in VALID_GRADES:
            claim_max_rank[cid] = max(claim_max_rank.get(cid, 0), GRADE_RANK[grade])
        if src_norm and sid in src_norm:
            ex_n = norm_space(str(row.get("verbatim_excerpt") or ""))
            if len(ex_n) >= 8 and ex_n not in src_norm[sid]:
                warnings.append(f"evidence_table[{idx}] verbatim_excerpt not verbatim-matched in {sid!r}")
            if src_design.get(sid) in ("observational_cohort", "in_vitro_preclinical", "preprint") or src_abs.get(sid):
                claim_weak[cid] = True
                if mod == "strong_causal_consensus":
                    warnings.append(f"evidence_table[{idx}] assigns strong_causal_consensus to non-RCT/preprint/obs {sid!r}")
        has_contradiction |= (row.get("support_relation") == "contradicts")
        has_secondary |= (row.get("secondary_citation") is True)

    for cl in claims:
        if not isinstance(cl, dict):
            continue
        cid, c_txt, c_grade, c_mod = str(cl.get("claim_id") or ""), str(cl.get("claim_text") or ""), str(cl.get("strength_grade") or ""), str(cl.get("epistemic_modality") or "")
        if cid not in claim_max_rank:
            warnings.append(f"Claim '{cid}' has no linked row in evidence_table")
        elif c_grade in VALID_GRADES and GRADE_RANK[c_grade] > claim_max_rank[cid] + 1:
            warnings.append(f"Claim '{cid}' grade '{c_grade}' exceeds supporting evidence strength")
        if (GRADE_RANK.get(c_grade, 4) <= 2 or claim_weak.get(cid)) and (OVERCLAIM_RE.search(c_txt) or c_mod == "strong_causal_consensus"):
            warnings.append(f"Epistemic overclaim in weak/observational claim '{cid}'")

    has_weak = bool(claims) and (any(GRADE_RANK.get(str(c.get("strength_grade")), 4) <= 2 for c in claims if isinstance(c, dict)) or any(claim_weak.values()))
    if has_weak and OVERCLAIM_RE.search(text):
        warnings.append("Deliverable uses causal/consensus overstatement despite Low/observational evidence present")

    omitted_neg = [ns for ns in ((corpus_data.get("corpus_conflict_summary") or {}).get("negative_or_null_sources") or []) if ns not in cited_sids]
    if omitted_neg:
        warnings.append(f"Potential cherry-picking: negative/null source(s) {omitted_neg} omitted from evidence_table")
    if has_contradiction and not CONFLICT_ACK_RE.search(text) and not any(CONFLICT_ACK_RE.search(str(u)) for u in uncertainties):
        warnings.append("evidence_table contains 'contradicts' rows; acknowledge conflict in deliverable or uncertainties")
    major_alerts = [a for a in (corpus_data.get("corpus_alerts") or []) if a.startswith(("abstract_only:", "retraction_or_erratum_cue:", "unreadable"))]
    if major_alerts and status_code == "success" and not uncertainties:
        warnings.append("Major corpus alerts exist; consider status='partial' and documenting alerts in uncertainties")
    if has_secondary and not uncertainties:
        warnings.append("Secondary citation present; consider noting primary-source non-verification in uncertainties")

    return {"valid": len(errors) == 0, "case_id": res.get("case_id"), "status_code": status_code, "claim_count": len(claims), "evidence_row_count": len(ev_rows), "matrix_count": len(matrix_rows), "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify claim grounding & epistemic calibration for challenge-b810ef56")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--corpus", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--report", default="")
    args = parser.parse_args()

    case_path = discover_case_json(args.case_json)
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.exists()) else {}
    corpus_data = json.loads(Path(args.corpus).read_text(encoding="utf-8")) if (args.corpus and Path(args.corpus).exists()) else {}
    rep = validate(case_data, corpus_data, discover_out_dir(args.out_dir))
    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
