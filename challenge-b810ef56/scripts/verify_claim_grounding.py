#!/usr/bin/env python3
"""
Zero-deadlock claim-grounding & epistemic calibration validator for challenge-b810ef56 (Writing 05).

Fatal errors (exit 1) ONLY on:
  1. Missing or invalid JSON in result.json
  2. Wrong case_id when case.json provides a non-empty case_id
  3. Empty deliverable / empty prose
  4. Missing or empty file explicitly required by output_contract
  5. Forbidden placeholder stubs (TODO/TBD/FIXME/lorem ipsum/placeholder)

All epistemic overclaim, DOI, verbatim_excerpt, conflict-disclosure, and abstract-only
honesty checks are emitted as structured warnings (exit 0) to prevent retry deadlocks.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

VALID_STATUS = {"success", "partial", "unable_to_determine", "refused", "failed", "cannot_determine"}
VALID_GRADES = {"High", "Moderate", "Low", "Very Low"}
GRADE_RANK = {"Very Low": 1, "Low": 2, "Moderate": 3, "High": 4}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.IGNORECASE)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
OVERCLAIM_RE = re.compile(
    r"(?:已被充分证实|学界公认|普遍共识|必然导致|直接证明了因果|"
    r"definitively\s+proves?\s+(?:causation|that)|universally\s+established|undeniably\s+causes)",
    re.IGNORECASE,
)
CONFLICT_ACK_RE = re.compile(r"(?:conflict|contradict|inconsistent|discrepancy|mixed|however|whereas|相反|不一致|冲突|矛盾|然而)", re.IGNORECASE)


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


def discover_case_json(explicit: str = "") -> Path | None:
    cands: list[Path] = []
    if explicit:
        cands.append(Path(explicit))
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")])
    for c in cands:
        if c.exists() and c.is_file():
            return c
    return None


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

    # 1. Fatal: case_id check when expected_cid is non-empty
    expected_cid = str(case_data.get("case_id") or "").strip()
    if expected_cid and res.get("case_id") != expected_cid:
        errors.append(f"case_id mismatch: expected {expected_cid!r}, got {res.get('case_id')!r}")

    # 2. Fatal: placeholder scan
    if any(PLACEHOLDER_RE.search(s) for s in iter_strings(res)):
        errors.append("Output contains forbidden placeholder token (TODO/TBD/FIXME/lorem ipsum)")

    # 3. Fatal: empty deliverable
    deliv = res.get("deliverable")
    body = res.get("result")
    text = ""
    if isinstance(deliv, dict):
        text = str(deliv.get("text") or "").strip()
    elif isinstance(deliv, str):
        text = deliv.strip()
    if not text and isinstance(body, dict):
        text = str(body.get("text") or "").strip()
    if not text and not body:
        errors.append("Empty deliverable: deliverable.text and result are both empty")

    # 4. output_contract required files (fatal) and fields (warning)
    contract = case_data.get("output_contract", {})
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required", False):
                if spec.get("type") == "path" and spec.get("value"):
                    tf = out_dir / str(spec["value"])
                    if not tf.exists() or tf.stat().st_size == 0:
                        errors.append(f"output_contract missing or empty file: {spec['value']}")
                elif fname not in res and (not isinstance(body, dict) or fname not in body):
                    warnings.append(f"output_contract field '{fname}' missing")
            elif fname not in res and (not isinstance(body, dict) or fname not in body):
                warnings.append(f"output_contract field '{fname}' recommended")

    # --- Non-fatal warnings below ---
    for k in ("deliverable", "claim_list", "evidence_table", "preserved_facts", "evidence_map", "change_log", "status", "uncertainties"):
        if k not in res:
            warnings.append(f"Missing recommended field '{k}'")

    status_obj = res.get("status")
    status_code = ""
    if isinstance(status_obj, dict):
        status_code = str(status_obj.get("code") or "")
    elif isinstance(status_obj, str):
        status_code = status_obj
    if status_code and status_code not in VALID_STATUS:
        warnings.append(f"Non-standard status '{status_code}'")

    claims = res.get("claim_list") if isinstance(res.get("claim_list"), list) else []
    ev_rows = res.get("evidence_table") if isinstance(res.get("evidence_table"), list) else []
    uncertainties = res.get("uncertainties") if isinstance(res.get("uncertainties"), list) else []

    if status_code in ("success", "partial"):
        if not claims:
            warnings.append("claim_list is empty")
        if not ev_rows:
            warnings.append("evidence_table is empty")

    src_text_norm: dict[str, str] = {}
    src_design: dict[str, str] = {}
    src_abstract_only: dict[str, bool] = {}
    for s in corpus_data.get("sources") or []:
        sid = str(s.get("source_id") or "")
        src_text_norm[sid] = norm_space(str(s.get("full_text") or ""))
        src_design[sid] = str(s.get("study_design") or "unknown")
        src_abstract_only[sid] = bool(s.get("abstract_only"))

    allowed_dois = {d.lower() for d in (corpus_data.get("global_dois") or [])}
    if allowed_dois:
        for doi in DOI_RE.findall(text):
            if doi.lower() not in allowed_dois:
                warnings.append(f"DOI '{doi}' in deliverable not found in extracted corpus")

    claim_max_rank: dict[str, int] = {}
    claim_has_obs_or_abs: dict[str, bool] = {}
    has_contradiction = False
    has_secondary = False

    for idx, row in enumerate(ev_rows):
        if not isinstance(row, dict):
            continue
        cid = str(row.get("claim_id") or "")
        sid = str(row.get("source_id") or "")
        excerpt = str(row.get("verbatim_excerpt") or "")
        grade = str(row.get("strength_grade") or "")
        rel = str(row.get("support_relation") or "")
        if grade in VALID_GRADES:
            claim_max_rank[cid] = max(claim_max_rank.get(cid, 0), GRADE_RANK[grade])
        if src_text_norm and sid in src_text_norm:
            ex_n = norm_space(excerpt)
            if len(ex_n) >= 8 and ex_n not in src_text_norm[sid]:
                warnings.append(f"evidence_table[{idx}] verbatim_excerpt not verbatim-matched in {sid!r}")
            if src_design.get(sid) in ("observational_cohort", "in_vitro_preclinical", "preprint") or src_abstract_only.get(sid):
                claim_has_obs_or_abs[cid] = True
        if rel == "contradicts":
            has_contradiction = True
        if row.get("secondary_citation") is True:
            has_secondary = True

    for cl in claims:
        if not isinstance(cl, dict):
            continue
        cid = str(cl.get("claim_id") or "")
        c_txt = str(cl.get("claim_text") or "")
        c_grade = str(cl.get("strength_grade") or "")
        if cid not in claim_max_rank:
            warnings.append(f"Claim '{cid}' has no linked row in evidence_table")
        elif c_grade in VALID_GRADES and GRADE_RANK[c_grade] > claim_max_rank[cid] + 1:
            warnings.append(f"Claim '{cid}' grade '{c_grade}' exceeds supporting evidence strength")
        if (GRADE_RANK.get(c_grade, 4) <= 2 or claim_has_obs_or_abs.get(cid)) and OVERCLAIM_RE.search(c_txt):
            warnings.append(f"Epistemic overclaim in weak/observational claim '{cid}'")

    all_weak = bool(claims) and all(GRADE_RANK.get(str(c.get("strength_grade")), 0) <= 2 for c in claims if isinstance(c, dict))
    if all_weak and OVERCLAIM_RE.search(text):
        warnings.append("Deliverable uses causal/consensus overstatement despite Low/Very Low evidence base")

    if has_contradiction and not CONFLICT_ACK_RE.search(text) and not any(CONFLICT_ACK_RE.search(str(u)) for u in uncertainties):
        warnings.append("evidence_table contains 'contradicts' rows; acknowledge conflict in deliverable or uncertainties")

    alerts = corpus_data.get("corpus_alerts") or []
    major_alerts = [a for a in alerts if a.startswith(("abstract_only:", "retraction_or_erratum_cue:", "unreadable"))]
    if major_alerts and status_code == "success" and len(uncertainties) == 0:
        warnings.append("Major corpus alerts exist; consider status='partial' and documenting alerts in uncertainties")
    if has_secondary and not uncertainties:
        warnings.append("Secondary citation present; consider noting primary-source non-verification in uncertainties")

    return {
        "valid": len(errors) == 0,
        "case_id": res.get("case_id"),
        "status_code": status_code,
        "claim_count": len(claims),
        "evidence_row_count": len(ev_rows),
        "errors": errors,
        "warnings": warnings,
    }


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
    out_dir = discover_out_dir(args.out_dir)

    rep = validate(case_data, corpus_data, out_dir)
    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
