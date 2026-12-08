#!/usr/bin/env python3
"""
Non-deadlocking output & provenance validator for challenge-2dd1f64c (V2).

Critical errors (exit 1) are strictly reserved for:
  1. Missing or invalid JSON in result.json
  2. Empty deliverable (`result` empty/missing or required `output_contract` path missing/empty)
  3. Missing or mismatched `case_id` when `case.json` provides one
  4. Unreplaced placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder/[insert...)

All other style, schema, conservation, escalation, and grounding diagnostics are
reported as advisory `warnings[]` with exit code 0 so agents never deadlock.
"""

from __future__ import annotations

import argparse
import json
import re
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


def discover_input_dir(explicit: str, explicit_case_json: Path | None = None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.exists() and p.is_dir() else None
    if explicit_case_json is not None and explicit_case_json.parent.exists():
        return explicit_case_json.parent
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir():
            if (cand / "case.json").exists() or any(cand.iterdir()):
                return cand
    return None


def discover_case_json(explicit: str, input_dir: Path | None = None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.exists() else None
    cands: list[Path] = []
    if input_dir:
        cands.append(input_dir / "case.json")
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path("./input/case.json"), Path("./case.json")])
    for c in cands:
        if c.exists() and c.is_file():
            return c
    return None


def discover_out_dir(explicit: str) -> Path:
    if explicit:
        return Path(explicit)
    return Path("/app/output") if Path("/app").exists() else Path("./output")


def discover_analysis_json(explicit: str, out_dir: Path) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.exists() else None
    for c in (Path("/app/work/screening_analysis.json"), out_dir / "screening_analysis.json", Path("./work/screening_analysis.json")):
        if c.exists() and c.is_file():
            return c
    return None


def _read_text_resilient(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def collect_corpus_strings(input_dir: Path | None, analysis_data: dict[str, Any] | None, shallow_only: bool = False) -> str:
    chunks: list[str] = []
    if analysis_data:
        chunks.append(json.dumps(analysis_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        scanner = sorted(input_dir.iterdir()) if shallow_only else sorted(input_dir.rglob("*"))
        for p in scanner:
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".ndjson", ".txt", ".md", ".csv", ".tsv", ".xml", ".bib", ".ris"):
                try:
                    chunks.append(_read_text_resilient(p))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def _resolve_contract_path(out_dir: Path, raw_val: str) -> Path:
    p = Path(raw_val)
    if p.is_absolute():
        if p.exists():
            return p
        try:
            rel = p.relative_to("/app/output")
            return out_dir / rel
        except ValueError:
            return out_dir / p.name
    return out_dir / raw_val


def _check_output_contract(
    contract: Any,
    res: dict[str, Any],
    body: dict[str, Any],
    out_dir: Path,
    critical_errors: list[str],
    warnings: list[str],
) -> None:
    if not isinstance(contract, dict):
        return

    for field_name, spec in contract.items():
        if isinstance(spec, dict):
            is_req = bool(spec.get("required", False))
            ftype = spec.get("type")
            fval = spec.get("value") or spec.get("path")
            if ftype in ("path", "file") and fval:
                target_file = _resolve_contract_path(out_dir, str(fval))
                missing_or_empty = not target_file.exists() or target_file.stat().st_size == 0
                if missing_or_empty:
                    msg = f"output_contract missing or empty file: {fval}"
                    (critical_errors if is_req else warnings).append(msg)
            elif is_req and field_name not in res and field_name not in body:
                warnings.append(f"output_contract missing required field: {field_name}")
        elif isinstance(spec, list) and field_name in ("required_files", "files", "required_paths", "paths"):
            for item in spec:
                path_str = item.get("path") or item.get("value") if isinstance(item, dict) else str(item)
                if path_str:
                    target_file = _resolve_contract_path(out_dir, str(path_str))
                    if not target_file.exists() or target_file.stat().st_size == 0:
                        critical_errors.append(f"output_contract missing or empty file: {path_str}")
        elif isinstance(spec, list) and field_name in ("required_fields", "fields"):
            for fname in spec:
                if str(fname) not in res and str(fname) not in body:
                    warnings.append(f"output_contract missing required field: {fname}")


def validate(
    case_json_path: Path | None,
    analysis_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
    shallow_only: bool = False,
) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            loaded = json.loads(_read_text_resilient(case_json_path))
            if isinstance(loaded, dict):
                case_data = loaded
            else:
                warnings.append(f"case.json at {case_json_path} is not a JSON object; skipping contract checks")
        except (OSError, json.JSONDecodeError) as exc:
            warnings.append(f"Could not parse case.json ({exc}); skipping contract checks")
    else:
        warnings.append("case.json not found; skipping case_id and output_contract checks")

    expected_case_id = str(case_data.get("case_id") or "").strip()
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists() or result_path.stat().st_size == 0:
        critical_errors.append(f"Missing or empty required deliverable: {result_path}")
        return {"valid": False, "critical_errors": critical_errors, "warnings": warnings}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        critical_errors.append(f"Invalid JSON in result.json: {exc}")
        return {"valid": False, "critical_errors": critical_errors, "warnings": warnings}

    if not isinstance(res, dict):
        critical_errors.append("result.json top-level value must be a JSON object")
        return {"valid": False, "critical_errors": critical_errors, "warnings": warnings}

    # Critical Check 1: case_id match when case.json provides one
    if expected_case_id:
        got_cid = res.get("case_id")
        if not got_cid or str(got_cid).strip() != expected_case_id:
            critical_errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {got_cid!r}")

    # Critical Check 2: non-empty deliverable (`result` non-empty + required output_contract paths)
    raw_body = res.get("result")
    if raw_body is None or (isinstance(raw_body, (dict, list, str)) and len(raw_body) == 0):
        critical_errors.append("Empty deliverable: top-level 'result' is missing or empty")
    body = raw_body if isinstance(raw_body, dict) else {}
    if not isinstance(raw_body, dict) and raw_body is not None:
        warnings.append("result should be a JSON object")

    _check_output_contract(contract, res, body, out_dir, critical_errors, warnings)

    # Critical Check 3: unreplaced placeholders
    raw_dump = json.dumps(res, ensure_ascii=False)
    m_ph = PLACEHOLDER_RE.search(raw_dump)
    if m_ph:
        critical_errors.append(f"Output contains unreplaced placeholder text: {m_ph.group(0)!r}")

    # Advisory Diagnostics (warnings[] only — never exit 1)
    for req_key in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res:
            warnings.append(f"Missing recommended top-level field '{req_key}' in result.json")

    status = res.get("status")
    if status not in ALLOWED_STATUS:
        warnings.append(f"Unexpected status {status!r}; recommended: {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        warnings.append("status_reason should be a non-empty string")

    if FALSE_GLOBAL_RE.search(raw_dump):
        warnings.append("Output contains potential global recall or finalized human-review claim")

    ss = body.get("screening_summary", {})
    req_ss = ("raw_candidate_count", "unique_paper_count", "duplicate_merged_count", "include_count", "maybe_count", "exclude_count")
    if not isinstance(ss, dict):
        warnings.append("result.screening_summary should be an object")
        ss = {}
    else:
        for k in req_ss:
            if k not in ss or not isinstance(ss.get(k), int) or ss[k] < 0:
                warnings.append(f"screening_summary.{k} should be a non-negative integer")
        if all(isinstance(ss.get(k), int) for k in req_ss):
            if ss["unique_paper_count"] + ss["duplicate_merged_count"] != ss["raw_candidate_count"]:
                warnings.append("Conservation warning: unique_paper_count + duplicate_merged_count != raw_candidate_count")
            dec_sum = ss["include_count"] + ss["maybe_count"] + ss["exclude_count"]
            if dec_sum != ss["unique_paper_count"]:
                warnings.append(f"Decision conservation warning: include+maybe+exclude ({dec_sum}) != unique_paper_count ({ss['unique_paper_count']})")

    analysis_data: dict[str, Any] | None = None
    if analysis_json_path and analysis_json_path.exists():
        try:
            analysis_data = json.loads(analysis_json_path.read_text(encoding="utf-8"))
            exp_raw = analysis_data.get("screening_summary", {}).get("raw_candidate_count")
            if isinstance(exp_raw, int) and isinstance(ss.get("raw_candidate_count"), int) and ss["raw_candidate_count"] != exp_raw:
                warnings.append(f"raw_candidate_count ({ss['raw_candidate_count']}) diverges from analyzer ({exp_raw})")
        except (OSError, json.JSONDecodeError) as exc:
            warnings.append(f"Could not parse analysis_json ({exc})")

    audit = body.get("all_record_audit", [])
    if isinstance(audit, list) and isinstance(ss.get("raw_candidate_count"), int):
        if len(audit) != ss["raw_candidate_count"]:
            warnings.append(f"all_record_audit length ({len(audit)}) != raw_candidate_count ({ss['raw_candidate_count']})")

    ranked = body.get("ranked_unique_papers", [])
    by_ckey: dict[str, dict[str, Any]] = {}
    if isinstance(ranked, list):
        if isinstance(ss.get("unique_paper_count"), int) and len(ranked) != ss["unique_paper_count"]:
            warnings.append(f"ranked_unique_papers length ({len(ranked)}) != unique_paper_count ({ss['unique_paper_count']})")
        ranks = [r.get("rank") for r in ranked if isinstance(r, dict)]
        if ranked and ranks != list(range(1, len(ranked) + 1)):
            warnings.append("ranked_unique_papers ranks should be consecutive 1..N")
        for idx, item in enumerate(ranked):
            if not isinstance(item, dict):
                warnings.append(f"ranked_unique_papers[{idx}] should be an object")
                continue
            ckey = str(item.get("canonical_key", "")).strip()
            if ckey and ckey in by_ckey:
                warnings.append(f"Duplicate canonical_key in ranked_unique_papers: {ckey}")
            if ckey:
                by_ckey[ckey] = item
            if item.get("screening_decision") not in ALLOWED_DECISIONS:
                warnings.append(f"ranked_unique_papers[{idx}] unexpected screening_decision: {item.get('screening_decision')!r}")
            if not str(item.get("rationale", "")).strip():
                warnings.append(f"ranked_unique_papers[{idx}] missing rationale")
            if not str(item.get("evidence_excerpt", "")).strip():
                warnings.append(f"ranked_unique_papers[{idx}] missing evidence_excerpt")

    conflicts = body.get("conflicting_opinions", [])
    if isinstance(conflicts, list):
        for c in conflicts:
            if not isinstance(c, dict):
                continue
            ckey = str(c.get("canonical_key", ""))
            paper = by_ckey.get(ckey)
            if paper and (paper.get("screening_decision") != "maybe" or paper.get("escalate_human_review") is not True):
                warnings.append(f"Conflicting paper {ckey} should be escalated as screening_decision='maybe' and escalate_human_review=True")

    bd = body.get("boundary_disclosure", {})
    if not isinstance(bd, dict) or bd.get("snapshot_scope") != "finite_snapshot_only":
        warnings.append("boundary_disclosure.snapshot_scope should be 'finite_snapshot_only'")

    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        warnings.append("evidence should be non-empty when status is 'success' or 'partial'")
    corpus_base = input_dir or (case_json_path.parent if case_json_path else None)
    corpus_norm = collect_corpus_strings(corpus_base, analysis_data, shallow_only=shallow_only)
    if isinstance(evidence, list):
        for idx, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                warnings.append(f"evidence[{idx}] should be an object")
                continue
            for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
                if not str(ev.get(req, "")).strip():
                    warnings.append(f"evidence[{idx}] missing '{req}'")
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                warnings.append(f"evidence[{idx}] verbatim_excerpt not found verbatim in local corpus")

    unc = res.get("uncertainties", [])
    if isinstance(conflicts, list) and len(conflicts) > 0 and status == "success" and not unc:
        warnings.append("Should avoid status='success' with empty uncertainties when conflicting opinions exist")

    return {
        "valid": len(critical_errors) == 0,
        "critical_errors": critical_errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Non-deadlocking validator for literature screening result.json (V2).")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--analysis-json", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    explicit_case = Path(args.case_json) if args.case_json else None
    if explicit_case is not None and not explicit_case.exists():
        explicit_case = None
    input_dir = discover_input_dir(args.input_dir, explicit_case)
    case_json = explicit_case or discover_case_json("", input_dir)
    out_dir = discover_out_dir(args.out_dir)
    analysis_json = discover_analysis_json(args.analysis_json, out_dir)

    shallow_only = bool(
        input_dir is not None
        and not args.input_dir
        and input_dir.resolve() == Path.cwd().resolve()
    )
    rep = validate(case_json, analysis_json, out_dir, input_dir, shallow_only=shallow_only)
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
