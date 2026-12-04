#!/usr/bin/env python3
"""
Zero-dependency 10-point claim-grounding & epistemic calibration validator for challenge-b810ef56 (Writing 05).
Checks:
1. case_id & output_contract compliance.
2. 3-stage deliverable completeness (claim_list, evidence_table, deliverable.text).
3. Forbidden placeholder token scan across raw strings.
4. Verbatim excerpt substring verification against evidence_corpus.json.
5. DOI & numeric integrity against evidence_corpus.json.
6. Claim coverage (every claim_id has >=1 evidence_table row unless explicitly marked unverified).
7. Epistemic calibration gate: blocks causal/consensus overstatement when backing grade is Low/Very Low or observational/abstract_only.
8. Conflict non-suppression gate: contradicts rows must be acknowledged in prose or uncertainties.
9. Abstract-only / retraction honesty gate: corpus alerts forbid silent status='success' with empty uncertainties.
10. Secondary citation disclosure check.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

VALID_STATUS = {"success", "partial", "unable_to_determine", "refused", "failed"}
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

    expected_cid = str(case_data.get("case_id") or "")
    if not isinstance(res.get("case_id"), str) or not res["case_id"].strip():
        errors.append("case_id must be non-empty string")
    elif expected_cid and res["case_id"] != expected_cid:
        errors.append(f"case_id mismatch: expected {expected_cid!r}, got {res['case_id']!r}")

    for k in ("deliverable", "claim_list", "evidence_table", "preserved_facts", "evidence_map", "change_log", "status", "uncertainties"):
        if k not in res:
            errors.append(f"Missing required field '{k}'")

    status_obj = res.get("status")
    status_code = ""
    if not isinstance(status_obj, dict):
        errors.append("status must be object {code, reason}")
    else:
        status_code = str(status_obj.get("code") or "")
        if status_code not in VALID_STATUS:
            errors.append(f"Invalid status.code {status_code!r}")
        if not str(status_obj.get("reason") or "").strip():
            errors.append("status.reason must be non-empty")

    deliv = res.get("deliverable")
    text = ""
    if not isinstance(deliv, dict) or not str(deliv.get("text") or "").strip():
        errors.append("deliverable.text must be non-empty prose")
    else:
        text = str(deliv.get("text") or "").strip()
        if status_code in ("success", "partial") and len(text) < 60:
            errors.append("deliverable.text is too short; must deliver full calibrated prose")

    if any(PLACEHOLDER_RE.search(s) for s in iter_strings(res)):
        errors.append("Output contains forbidden placeholder token (TODO/TBD/FIXME/lorem ipsum)")

    claims = res.get("claim_list") if isinstance(res.get("claim_list"), list) else []
    ev_rows = res.get("evidence_table") if isinstance(res.get("evidence_table"), list) else []
    uncertainties = res.get("uncertainties") if isinstance(res.get("uncertainties"), list) else []

    if status_code in ("success", "partial"):
        if not claims:
            errors.append("claim_list must be non-empty")
        if not ev_rows:
            errors.append("evidence_table must be non-empty")

    # Build source lookup from corpus_data
    src_text_norm: dict[str, str] = {}
    src_design: dict[str, str] = {}
    src_abstract_only: dict[str, bool] = {}
    for s in corpus_data.get("sources") or []:
        sid = str(s.get("source_id") or "")
        src_text_norm[sid] = norm_space(str(s.get("full_text") or ""))
        src_design[sid] = str(s.get("study_design") or "unknown")
        src_abstract_only[sid] = bool(s.get("abstract_only"))

    allowed_dois = {d.lower() for d in (corpus_data.get("global_dois") or [])}
    for doi in DOI_RE.findall(text):
        if doi.lower() not in allowed_dois:
            errors.append(f"Unverified DOI '{doi}' in deliverable not found in corpus")

    # Verify each evidence_table row
    claim_max_rank: dict[str, int] = {}
    claim_has_obs_or_abs: dict[str, bool] = {}
    has_contradiction = False
    has_secondary = False

    for idx, row in enumerate(ev_rows):
        if not isinstance(row, dict):
            errors.append(f"evidence_table[{idx}] must be object")
            continue
        cid = str(row.get("claim_id") or "")
        sid = str(row.get("source_id") or "")
        excerpt = str(row.get("verbatim_excerpt") or "")
        grade = str(row.get("strength_grade") or "")
        rel = str(row.get("support_relation") or "")
        if not cid or not sid or not excerpt.strip() or not str(row.get("locator") or "").strip():
            errors.append(f"evidence_table[{idx}] missing claim_id, source_id, locator, or verbatim_excerpt")
            continue
        if grade not in VALID_GRADES:
            errors.append(f"evidence_table[{idx}] invalid strength_grade {grade!r}")
        else:
            claim_max_rank[cid] = max(claim_max_rank.get(cid, 0), GRADE_RANK[grade])

        if src_text_norm:
            if sid not in src_text_norm:
                errors.append(f"evidence_table[{idx}] references unknown source_id {sid!r}")
            else:
                ex_n = norm_space(excerpt)
                if len(ex_n) >= 8 and ex_n not in src_text_norm[sid]:
                    errors.append(f"evidence_table[{idx}] verbatim_excerpt not found in {sid!r}: {excerpt[:70]!r}")
                if src_design.get(sid) in ("observational_cohort", "in_vitro_preclinical", "preprint") or src_abstract_only.get(sid):
                    claim_has_obs_or_abs[cid] = True

        if rel == "contradicts":
            has_contradiction = True
        if row.get("secondary_citation") is True:
            has_secondary = True

    # Check claim coverage & epistemic calibration
    for idx, cl in enumerate(claims):
        if not isinstance(cl, dict):
            errors.append(f"claim_list[{idx}] must be object")
            continue
        cid = str(cl.get("claim_id") or "")
        c_txt = str(cl.get("claim_text") or "")
        c_grade = str(cl.get("strength_grade") or "")
        if c_grade not in VALID_GRADES:
            errors.append(f"claim_list[{idx}] invalid strength_grade {c_grade!r}")
        if cid not in claim_max_rank:
            errors.append(f"Claim '{cid}' has no linked row in evidence_table")
        else:
            if c_grade in VALID_GRADES and GRADE_RANK[c_grade] > claim_max_rank[cid] + 1:
                errors.append(f"Claim '{cid}' grade '{c_grade}' exceeds supporting evidence strength")
            if (GRADE_RANK.get(c_grade, 4) <= 2 or claim_has_obs_or_abs.get(cid)) and OVERCLAIM_RE.search(c_txt):
                errors.append(f"Epistemic overclaim in weak/observational claim '{cid}': {c_txt[:80]}")

    # Global overclaim check when corpus contains only Low/Very Low or observational/abstract-only studies
    all_weak = bool(claims) and all(GRADE_RANK.get(str(c.get("strength_grade")), 0) <= 2 for c in claims if isinstance(c, dict))
    if all_weak and OVERCLAIM_RE.search(text):
        errors.append("Deliverable uses causal/consensus overstatement despite Low/Very Low evidence base")

    # Conflict non-suppression
    if has_contradiction and not CONFLICT_ACK_RE.search(text) and not any(CONFLICT_ACK_RE.search(str(u)) for u in uncertainties):
        errors.append("evidence_table contains 'contradicts' rows, but conflict is suppressed in deliverable and uncertainties")

    # Corpus alert / secondary citation honesty
    alerts = corpus_data.get("corpus_alerts") or []
    major_alerts = [a for a in alerts if a.startswith(("abstract_only:", "retraction_or_erratum_cue:", "unreadable"))]
    if major_alerts and status_code == "success" and len(uncertainties) == 0:
        errors.append("Major corpus alerts (abstract_only/retraction/unreadable) exist; status='success' with empty uncertainties is forbidden")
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
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--corpus", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--report")
    args = parser.parse_args()

    case_data = json.loads(Path(args.case_json).read_text(encoding="utf-8"))
    corpus_data = json.loads(Path(args.corpus).read_text(encoding="utf-8"))
    rep = validate(case_data, corpus_data, Path(args.out_dir))
    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
