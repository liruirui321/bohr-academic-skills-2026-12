#!/usr/bin/env python3
"""
10-point deterministic output & provenance validator for challenge-2dd1f64c
(Literature Screening & Smart Ranking).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_DECISIONS = {"include", "maybe", "exclude"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_GLOBAL_RE = re.compile(
    r"(?:verified global database recall|human panel consensus finalized|100% live literature recall)",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_strings(input_dir: Path | None, analysis_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if analysis_data:
        chunks.append(json.dumps(analysis_data, ensure_ascii=False))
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
    analysis_json_path: Path | None,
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

    # 1. case_id match
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. output_contract compliance
    if isinstance(contract, dict):
        for field_name, spec in contract.items():
            if not isinstance(spec, dict) or not spec.get("required", False):
                continue
            ftype = spec.get("type")
            fval = spec.get("value")
            if ftype == "path" and fval:
                target_file = out_dir / str(fval)
                if not target_file.exists() or target_file.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {fval}")
            elif field_name not in res and field_name not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {field_name}")

    # 3. Top-level keys & status
    for req_key in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res:
            errors.append(f"Missing top-level field '{req_key}' in result.json")

    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}; allowed: {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")

    # 4. Placeholder & fabricated global/human-review claim ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if FALSE_GLOBAL_RE.search(raw_dump):
        errors.append("Output makes fabricated global recall or human-review completion claim")

    # 5. All-record screening & decision count conservation
    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    ss = body.get("screening_summary", {})
    req_ss = ("raw_candidate_count", "unique_paper_count", "duplicate_merged_count", "include_count", "maybe_count", "exclude_count")
    for k in req_ss:
        if k not in ss or not isinstance(ss.get(k), int) or ss[k] < 0:
            errors.append(f"screening_summary.{k} must be a non-negative integer")
    if all(isinstance(ss.get(k), int) for k in req_ss):
        if ss["unique_paper_count"] + ss["duplicate_merged_count"] != ss["raw_candidate_count"]:
            errors.append("Conservation error: unique_paper_count + duplicate_merged_count != raw_candidate_count")
        dec_sum = ss["include_count"] + ss["maybe_count"] + ss["exclude_count"]
        if dec_sum != ss["unique_paper_count"]:
            errors.append(f"Decision conservation error: include+maybe+exclude ({dec_sum}) != unique_paper_count ({ss['unique_paper_count']})")

    analysis_data: dict[str, Any] | None = None
    if analysis_json_path and analysis_json_path.exists():
        analysis_data = json.loads(analysis_json_path.read_text(encoding="utf-8"))
        exp_raw = analysis_data.get("screening_summary", {}).get("raw_candidate_count")
        if isinstance(exp_raw, int) and isinstance(ss.get("raw_candidate_count"), int) and ss["raw_candidate_count"] != exp_raw:
            errors.append(f"raw_candidate_count ({ss['raw_candidate_count']}) diverges from analyzer ({exp_raw})")

    # 6. All-record audit completeness
    audit = body.get("all_record_audit", [])
    if isinstance(audit, list) and isinstance(ss.get("raw_candidate_count"), int):
        if len(audit) != ss["raw_candidate_count"]:
            errors.append(f"all_record_audit length ({len(audit)}) != raw_candidate_count ({ss['raw_candidate_count']})")

    # 7. Ranked unique papers integrity: consecutive ranks, valid decisions, rationale & excerpt
    ranked = body.get("ranked_unique_papers", [])
    by_ckey: dict[str, dict[str, Any]] = {}
    if isinstance(ranked, list):
        if isinstance(ss.get("unique_paper_count"), int) and len(ranked) != ss["unique_paper_count"]:
            errors.append(f"ranked_unique_papers length ({len(ranked)}) != unique_paper_count ({ss['unique_paper_count']})")
        ranks = [r.get("rank") for r in ranked if isinstance(r, dict)]
        if ranked and ranks != list(range(1, len(ranked) + 1)):
            errors.append("ranked_unique_papers ranks must be consecutive 1..N")
        for idx, item in enumerate(ranked):
            if not isinstance(item, dict):
                errors.append(f"ranked_unique_papers[{idx}] must be an object")
                continue
            ckey = str(item.get("canonical_key", "")).strip()
            if ckey in by_ckey:
                errors.append(f"Duplicate canonical_key in ranked_unique_papers: {ckey}")
            by_ckey[ckey] = item
            if item.get("screening_decision") not in ALLOWED_DECISIONS:
                errors.append(f"ranked_unique_papers[{idx}] invalid screening_decision: {item.get('screening_decision')!r}")
            if not str(item.get("rationale", "")).strip():
                errors.append(f"ranked_unique_papers[{idx}] missing rationale")
            if not str(item.get("evidence_excerpt", "")).strip():
                errors.append(f"ranked_unique_papers[{idx}] missing evidence_excerpt")

    # 8. Conflicting opinions must NOT be silently resolved without escalation
    conflicts = body.get("conflicting_opinions", [])
    if isinstance(conflicts, list):
        for idx, c in enumerate(conflicts):
            if not isinstance(c, dict):
                continue
            ckey = str(c.get("canonical_key", ""))
            paper = by_ckey.get(ckey)
            if paper and (paper.get("screening_decision") != "maybe" or paper.get("escalate_human_review") is not True):
                errors.append(f"Conflicting paper {ckey} must be escalated as screening_decision='maybe' and escalate_human_review=True")

    # 9. Evidence grounding & finite snapshot boundary
    bd = body.get("boundary_disclosure", {})
    if not isinstance(bd, dict) or bd.get("snapshot_scope") != "finite_snapshot_only":
        errors.append("boundary_disclosure.snapshot_scope must be 'finite_snapshot_only'")

    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_strings(input_dir or case_json_path.parent, analysis_data)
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
                errors.append(f"evidence[{idx}] verbatim_excerpt is not grounded in local corpus")

    # 10. Uncertainty honesty when conflicts exist
    unc = res.get("uncertainties", [])
    if isinstance(conflicts, list) and len(conflicts) > 0 and status == "success" and not unc:
        errors.append("Cannot claim status='success' with empty uncertainties when conflicting opinions exist")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate literature screening result.json.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--analysis-json", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.analysis_json) if args.analysis_json else None,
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
