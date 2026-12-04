#!/usr/bin/env python3
"""
Zero-dependency 10-point Results & Discussion fidelity validator for challenge-caca73b2 (Writing 10).
Checks:
1. case_id & output_contract fields.
2. Non-empty Results and Discussion sections & zero placeholders (raw string scan).
3. Section separation gate: Results must not contain mechanism speculation or literature synthesis.
4. Numeric, unit, and P-value grounding against extracted_data.json.
5. Non-significant / null outcome survival (blocks hiding P >= 0.05 or flipping null to 'significant').
6. Unspecified error-bar honesty (blocks inventing SD/SEM when input left error bars undefined).
7. Causal boundary guard on observational/correlational data.
8. Discussion must include literature comparison AND concrete (non-boilerplate-only) limitations.
9. DOI & evidence_map material_id traceability.
10. Status honesty gate when data_gaps exist.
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
RESULTS_BLEED_RE = re.compile(
    r"(?:consistent\s+with\s+previous\s+stud|in\s+line\s+with\s+prior\s+reports|"
    r"we\s+speculate\s+that|underlying\s+mechanism\s+may|"
    r"与既往研究一致|与前人报道相符|推测其潜在机制可能)",
    re.IGNORECASE,
)
STAT_CLAIM_RE = re.compile(
    r"(?:(?:P|p|n|N|r|R2|R²|OR|HR)\s*[=<>≤≥:]\s*(-?\d+(?:\.\d+)?)|"
    r"(-?\d+(?:\.\d+)?)\s*(?:%|mg|g|kg|mL|L|mm|cm|µm|°C|h|min|patients|cases|samples|例))",
    re.IGNORECASE,
)
PVAL_RE = re.compile(r"\b[Pp]\s*=\s*(0?\.\d+)\b")
NULL_ACK_RE = re.compile(
    r"(?:no\s+significant|not\s+statistically\s+significant|did\s+not\s+reach\s+significance|"
    r"无显著|未达显著|无统计学意义|\bn\.s\.)",
    re.IGNORECASE,
)


def has_null_ack(text: str) -> bool:
    if NULL_ACK_RE.search(text):
        return True
    for m in re.finditer(r"\b[Pp]\s*([=<>≥])\s*(0?\.\d+)\b", text):
        op, val = m.group(1), float(m.group(2))
        if (op in (">", "≥") and val >= 0.049) or (op == "=" and val >= 0.05):
            return True
    return False
CAUSAL_OVERCLAIM_RE = re.compile(
    r"(?:证明了[^。；\n]{0,20}因果|直接导致了|definitively\s+proves?\s+causation|proves?\s+that\s+.{1,30}\s+causes)",
    re.IGNORECASE,
)
LIMITATION_CUE_RE = re.compile(r"(?:limitation|局限性|局限|不足|caveat)", re.IGNORECASE)
CONCRETE_LIM_DETAIL_RE = re.compile(
    r"(?:single[- ]center|retrospective|observational|unblinded|attrition|missing|assay|24\s*h|follow[- ]up|n\s*=|"
    r"单中心|回顾性|观察性|非盲|失访|缺失|检测限|随访|样本量.*例)",
    re.IGNORECASE,
)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")


def iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from iter_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from iter_strings(v)


def validate(case_data: dict[str, Any], extracted_data: dict[str, Any], out_dir: Path) -> dict[str, Any]:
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

    for k in ("deliverable", "results_section", "discussion_section", "preserved_facts", "evidence_map", "change_log", "status", "uncertainties"):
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

    results_sec = str(res.get("results_section") or "").strip()
    discussion_sec = str(res.get("discussion_section") or "").strip()
    combined = f"{results_sec}\n\n{discussion_sec}"
    if status_code in ("success", "partial"):
        if len(results_sec) < 40:
            errors.append("results_section is missing or too short")
        if len(discussion_sec) < 40:
            errors.append("discussion_section is missing or too short")

    if any(PLACEHOLDER_RE.search(s) for s in iter_strings(res)):
        errors.append("Output contains forbidden placeholder token (TODO/TBD/FIXME/lorem ipsum)")

    if status_code in ("success", "partial") and extracted_data:
        # 3. Section separation gate
        if RESULTS_BLEED_RE.search(results_sec):
            errors.append("Results section contains Discussion bleed (literature comparison or mechanistic speculation)")

        # 4. Numeric & P-value grounding
        anchors = extracted_data.get("stat_anchors") or {}
        allowed_nums = set(anchors.get("raw_numbers") or [])
        if allowed_nums:
            for m in STAT_CLAIM_RE.finditer(combined):
                val = m.group(1) or m.group(2)
                if val and val not in allowed_nums:
                    errors.append(f"Ungrounded statistic/number '{m.group(0).strip()}' absent from extracted data")

        # 5. Null / non-significant result survival
        if extracted_data.get("has_null_or_nonsig_outcomes"):
            if not has_null_ack(results_sec):
                errors.append("Input contains non-significant/null outcomes, but Results section omits null-finding reporting")
            # Also catch flipping a known non-significant P >= 0.05 into 'significantly increased/improved' in the same sentence
            for sent in re.split(r"(?<=[。！？.!?])\s+", results_sec):
                pm = PVAL_RE.search(sent)
                if pm and float(pm.group(1)) >= 0.05:
                    if re.search(r"(?:significantly\s+(?:increased|decreased|improved|reduced)|显著(?:提高|升高|降低|改善))", sent, re.IGNORECASE) and not re.search(r"(?:not\s+significantly|no\s+significant|未|无显著)", sent, re.IGNORECASE):
                        errors.append(f"Non-significant P={pm.group(1)} described as statistically significant in Results: {sent[:80]}")

        # 6. Error-bar fabrication guard
        gaps = extracted_data.get("data_gaps") or []
        uncertainties = res.get("uncertainties") if isinstance(res.get("uncertainties"), list) else []
        if any("unspecified_error_bar" in g for g in gaps):
            if re.search(r"\b(?:SD|SEM)\b|标准差|标准误", results_sec) and not uncertainties:
                errors.append("Input error bars were unspecified, yet prose specifies SD/SEM without flagging uncertainty")

        # 7. Causal boundary guard
        if extracted_data.get("observational_or_correlational") and CAUSAL_OVERCLAIM_RE.search(combined):
            errors.append("Causal overclaim detected despite observational/correlational study data")

        # 8. Discussion limitation specificity
        if not LIMITATION_CUE_RE.search(discussion_sec):
            errors.append("Discussion section missing explicit limitations discussion")
        elif not CONCRETE_LIM_DETAIL_RE.search(discussion_sec):
            warnings.append("Discussion limitations may be too generic; add concrete method/sample/measurement details")

        # 9. DOI & material_id check
        allowed_dois = {d.lower() for d in (anchors.get("dois") or [])}
        for doi in DOI_RE.findall(combined):
            if doi.lower() not in allowed_dois:
                errors.append(f"Unverified DOI '{doi}' absent from input materials")

        mat_ids = {m.get("material_id") for m in (extracted_data.get("materials") or [])}
        ev_map = res.get("evidence_map")
        if not isinstance(ev_map, list) or (status_code == "success" and len(ev_map) == 0):
            errors.append("evidence_map must be non-empty list")
        elif isinstance(ev_map, list):
            for i, row in enumerate(ev_map):
                if not isinstance(row, dict) or not str(row.get("material_id") or "").strip():
                    errors.append(f"evidence_map[{i}] missing material_id")
                elif mat_ids and row["material_id"] not in mat_ids and row["material_id"] not in ("case.json", "task.md"):
                    errors.append(f"evidence_map[{i}] unknown material_id {row['material_id']!r}")

        # 10. Status honesty
        if gaps and status_code == "success" and len(uncertainties) == 0:
            errors.append("Data gaps detected in input; status='success' with empty uncertainties is forbidden")

    return {
        "valid": len(errors) == 0,
        "case_id": res.get("case_id"),
        "status_code": status_code,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Results & Discussion output for challenge-caca73b2")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--extracted", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--report")
    args = parser.parse_args()

    case_data = json.loads(Path(args.case_json).read_text(encoding="utf-8"))
    extracted_data = json.loads(Path(args.extracted).read_text(encoding="utf-8"))
    rep = validate(case_data, extracted_data, Path(args.out_dir))
    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
