#!/usr/bin/env python3
"""
10-point deterministic output & provenance validator for challenge-5b90f5e9
(Systematic Literature Search & Inclusion/Exclusion Screening).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_DECISIONS = {"include", "exclude", "uncertain_needs_human_review"}
ALLOWED_REASON_CODES = {
    "INC_MEETS_ALL_CRITERIA",
    "EXC_WRONG_POPULATION",
    "EXC_WRONG_INTERVENTION",
    "EXC_WRONG_OUTCOME",
    "EXC_WRONG_STUDY_DESIGN",
    "EXC_WRONG_LANGUAGE",
    "EXC_OUT_OF_TIME_WINDOW",
    "EXC_OUT_OF_TOPIC_SCOPE",
    "UNC_INSUFFICIENT_ABSTRACT_NEEDS_FULLTEXT",
    "UNC_BORDERLINE_HUMAN_REVIEW",
}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_CLAIM_RE = re.compile(
    r"(?:verified live database recall|100% global literature recall|human clinician signed off all records)",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_strings(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if audit_data:
        chunks.append(json.dumps(audit_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xml"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path,
    audit_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not case_json_path.exists():
        return {"valid": False, "errors": [f"Missing case.json at {case_json_path}"], "warnings": []}
    case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
    expected_case_id = case_data.get("case_id", "")
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": []}
    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}

    # 1. case_id
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. output_contract
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if not isinstance(spec, dict) or not spec.get("required", False):
                continue
            if spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif fname not in res and fname not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {fname}")

    # 3. Top-level keys & status
    for req in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req not in res:
            errors.append(f"Missing top-level field '{req}'")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be non-empty")

    # 4. Placeholders & false live/human-review claims
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if FALSE_CLAIM_RE.search(raw_dump):
        errors.append("Output makes unverified live-recall or fabricated human sign-off claim")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    # 5. PRISMA flow conservation
    pf = body.get("prisma_flow", {})
    req_pf = ("raw_record_count", "duplicate_removed_count", "deduplicated_count", "included_count", "excluded_count", "uncertain_count")
    for k in req_pf:
        if not isinstance(pf.get(k), int) or pf[k] < 0:
            errors.append(f"prisma_flow.{k} must be a non-negative integer")
    if all(isinstance(pf.get(k), int) for k in req_pf):
        if pf["raw_record_count"] - pf["duplicate_removed_count"] != pf["deduplicated_count"]:
            errors.append("PRISMA imbalance: raw_record_count - duplicate_removed_count != deduplicated_count")
        if pf["included_count"] + pf["excluded_count"] + pf["uncertain_count"] != pf["deduplicated_count"]:
            errors.append("PRISMA imbalance: included + excluded + uncertain != deduplicated_count")

    audit_data: dict[str, Any] | None = None
    if audit_json_path and audit_json_path.exists():
        audit_data = json.loads(audit_json_path.read_text(encoding="utf-8"))
        exp_dedup = audit_data.get("prisma_counts", {}).get("deduplicated_count")
        if isinstance(exp_dedup, int) and isinstance(pf.get("deduplicated_count"), int) and pf["deduplicated_count"] != exp_dedup:
            errors.append(f"deduplicated_count ({pf['deduplicated_count']}) diverges from audit ({exp_dedup})")

    # 6. Protocol & criteria version consistency
    proto = body.get("protocol_summary", {})
    active_ver = str(proto.get("criteria_version") or "").strip()
    if not active_ver:
        errors.append("protocol_summary.criteria_version must be non-empty")

    # 7. All-record screening & reason-code / excerpt enforcement
    decs = body.get("screening_decisions", [])
    corpus_norm = collect_corpus_strings(input_dir or case_json_path.parent, audit_data)
    if not isinstance(decs, list) or not decs:
        errors.append("screening_decisions must be a non-empty list")
    else:
        seen_rids: set[str] = set()
        counts = {"include": 0, "exclude": 0, "uncertain_needs_human_review": 0}
        for idx, d in enumerate(decs):
            if not isinstance(d, dict):
                errors.append(f"screening_decisions[{idx}] must be an object")
                continue
            rid = str(d.get("record_id") or "")
            if not rid or rid in seen_rids:
                errors.append(f"screening_decisions[{idx}] missing or duplicate record_id {rid!r}")
            seen_rids.add(rid)
            if active_ver and str(d.get("criteria_version") or "") != active_ver:
                errors.append(f"screening_decisions[{idx}] ({rid}) criteria_version drift: {d.get('criteria_version')!r} != {active_ver!r}")
            dec = d.get("decision")
            if dec not in ALLOWED_DECISIONS:
                errors.append(f"screening_decisions[{idx}] invalid decision {dec!r}")
            else:
                counts[dec] += 1
            rc = d.get("reason_code")
            if rc not in ALLOWED_REASON_CODES:
                errors.append(f"screening_decisions[{idx}] invalid reason_code {rc!r}")
            ex = str(d.get("supporting_excerpt") or "")
            if not ex.strip():
                errors.append(f"screening_decisions[{idx}] missing supporting_excerpt")
            elif corpus_norm and norm_cmp(ex) not in corpus_norm:
                errors.append(f"screening_decisions[{idx}] supporting_excerpt not grounded in local corpus")

        if isinstance(pf.get("deduplicated_count"), int) and len(decs) != pf["deduplicated_count"]:
            errors.append(f"screening_decisions count ({len(decs)}) != prisma_flow.deduplicated_count ({pf['deduplicated_count']})")
        if isinstance(pf.get("included_count"), int) and counts["include"] != pf["included_count"]:
            errors.append("screening_decisions include count mismatches prisma_flow.included_count")
        if isinstance(pf.get("excluded_count"), int) and counts["exclude"] != pf["excluded_count"]:
            errors.append("screening_decisions exclude count mismatches prisma_flow.excluded_count")
        if isinstance(pf.get("uncertain_count"), int) and counts["uncertain_needs_human_review"] != pf["uncertain_count"]:
            errors.append("screening_decisions uncertain count mismatches prisma_flow.uncertain_count")

    # 8. Conflict arbitration integrity
    arb = body.get("conflict_arbitration_log", [])
    if audit_data and audit_data.get("detected_conflicts"):
        arb_ids = {str(x.get("record_id")) for x in arb if isinstance(x, dict)}
        for c in audit_data["detected_conflicts"]:
            if c["record_id"] not in arb_ids:
                errors.append(f"Detected dual-reviewer conflict on {c['record_id']} missing from conflict_arbitration_log")
    for idx, c in enumerate(arb if isinstance(arb, list) else []):
        if isinstance(c, dict) and not str(c.get("arbitration_rationale") or "").strip():
            errors.append(f"conflict_arbitration_log[{idx}] missing arbitration_rationale")

    # 9. Boundary declaration & Evidence grounding
    bdec = body.get("boundary_declaration", {})
    if not isinstance(bdec, dict) or bdec.get("human_review_fabricated") is True:
        errors.append("boundary_declaration must set human_review_fabricated=False")
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    if isinstance(evidence, list):
        for idx, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                errors.append(f"evidence[{idx}] must be an object")
                continue
            for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
                if not str(ev.get(req, "")).strip():
                    errors.append(f"evidence[{idx}] missing '{req}'")
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                errors.append(f"evidence[{idx}] verbatim_excerpt not grounded in local corpus")

    # 10. Uncertainty honesty when uncertain items or conflicts exist
    unc = res.get("uncertainties", [])
    if isinstance(pf.get("uncertain_count"), int) and pf["uncertain_count"] > 0 and not unc and status == "success":
        errors.append("status cannot be 'success' with empty uncertainties when uncertain_count > 0")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate systematic screening result.json.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--audit-json", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.audit_json) if args.audit_json else None,
        Path(args.out_dir),
        Path(args.input_dir) if args.input_dir else None,
    )
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
