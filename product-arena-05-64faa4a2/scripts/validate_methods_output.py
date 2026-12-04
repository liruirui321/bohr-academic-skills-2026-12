#!/usr/bin/env python3
"""
Non-deadlocking V2 validator for product-arena-05-64faa4a2
(Methods & Experiments Section Writing).

Critical errors (exit 1) ONLY on:
  - missing/invalid result.json
  - empty deliverable / draft
  - case_id mismatch when expected in live case.json
  - unreplaced template placeholders
  - missing required output_contract fields/files

All 6-element schema/split/conflict/numeric/verbatim checks emit `warnings[]` (exit 0).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed", "unable_to_determine"}
ALLOWED_PARAM_STATUS = {"verified_from_source", "conflict_detected", "missing_in_source", "needs_author_confirmation"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|EXAMPLE-NOT-A-TEST-CASE)\b|\[insert\b|<placeholder>", re.I)
GENERIC_LIMIT_RE = re.compile(
    r"^(?:future work will improve performance|there are some limitations|more experiments are needed|有待进一步研究|存在一定局限性)[.。!]?$",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def discover_case_json(explicit: str, input_dir: Path | None) -> Path | None:
    if explicit and Path(explicit).exists():
        return Path(explicit)
    search_dirs = [d for d in (input_dir, Path("/input"), Path("/app/input"), Path.cwd() / "input", Path.cwd()) if d and d.exists()]
    for d in search_dirs:
        for name in ("case.json", "input.json"):
            if (d / name).exists():
                return d / name
    return None


def discover_out_dir(explicit: str) -> Path:
    if explicit:
        return Path(explicit)
    if Path("/app/output").exists():
        return Path("/app/output")
    if (Path.cwd() / "output").exists():
        return Path.cwd() / "output"
    return Path("/app/output")


def collect_corpus(input_dir: Path | None, extracted_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if extracted_data:
        chunks.append(json.dumps(extracted_data, ensure_ascii=False))
    if input_dir and input_dir.exists() and input_dir.resolve() != Path.cwd().resolve():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (
                ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".py", ".sh", ".log", ".txt", ".md", ".tex", ".csv", ".tsv"
            ):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path | None,
    extracted_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            warnings.append(f"Could not parse case.json: {exc}")
    else:
        warnings.append("case.json not found; skipping strict case_id/contract checks.")

    expected_case_id = str(case_data.get("case_id", "") or "").strip()
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "critical_errors": [f"Missing required {result_path}"], "errors": [f"Missing required {result_path}"], "warnings": warnings}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "critical_errors": [f"Invalid JSON in result.json: {exc}"], "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": warnings}

    if not isinstance(res, dict):
        return {"valid": False, "critical_errors": ["result.json must be a JSON object"], "errors": ["result.json must be a JSON object"], "warnings": warnings}

    if expected_case_id and str(res.get("case_id", "")).strip() != expected_case_id:
        critical_errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    missing_fields: list[str] = []
    missing_files: list[str] = []
    if isinstance(contract, dict):
        for field_name, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    if spec.get("required", True):
                        missing_files.append(str(spec["value"]))
                    else:
                        warnings.append(f"Optional output_contract file missing: {spec['value']}")
            else:
                in_top = field_name in res and res[field_name] not in (None, "", [], {})
                in_nested = isinstance(res.get("result"), dict) and field_name in res["result"]
                if not in_top and not in_nested:
                    missing_fields.append(field_name)
                elif not in_top and in_nested:
                    warnings.append(f"output_contract field '{field_name}' nested inside result.{field_name}; consider mirroring top-level.")
    elif isinstance(contract, list):
        for field_name in contract:
            if isinstance(field_name, str) and field_name not in res and not (isinstance(res.get("result"), dict) and field_name in res["result"]):
                missing_fields.append(field_name)

    for mf in missing_fields:
        critical_errors.append(f"output_contract missing required field: {mf}")
    for mfile in missing_files:
        critical_errors.append(f"output_contract missing or empty file: {mfile}")

    has_payload = any(bool(res.get(k)) for k in ("result", "deliverable", "draft_section", "methods_section"))
    if not has_payload and res.get("status") not in ("failed", "cannot_determine", "unable_to_determine"):
        critical_errors.append("Empty deliverable: result.json contains no substantive Methods payload")

    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        critical_errors.append("Output contains forbidden placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")

    # Advisory diagnostics (warnings only)
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        warnings.append(f"Non-standard status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not str(res.get("status_reason", "")).strip():
        warnings.append("status_reason is missing or empty")

    body = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
    for rk in ("draft_section", "method_steps", "experimental_setup", "parameters", "datasets_and_splits", "baselines_and_controls", "reproducibility_and_limitations", "conflicts_and_gaps", "author_confirmation_items"):
        if rk not in body:
            warnings.append(f"result missing recommended section '{rk}'")

    draft = body.get("draft_section", {})
    if isinstance(draft, dict) and draft.get("output_file"):
        df = out_dir / str(draft["output_file"])
        if not df.exists() or df.stat().st_size == 0:
            warnings.append(f"Declared draft_section.output_file missing or empty: {draft['output_file']}")

    setup = body.get("experimental_setup", {})
    if isinstance(setup, dict):
        for split_k in ("train", "validation", "test", "environment", "seeds_and_repeats"):
            if split_k not in setup:
                warnings.append(f"experimental_setup missing '{split_k}'")

    params = body.get("parameters", [])
    if isinstance(params, list):
        for idx, p in enumerate(params):
            if isinstance(p, dict) and p.get("verification_status") not in ALLOWED_PARAM_STATUS:
                warnings.append(f"parameters[{idx}] non-standard verification_status {p.get('verification_status')!r}")

    extracted_data: dict[str, Any] | None = None
    if extracted_json_path and extracted_json_path.exists():
        try:
            extracted_data = json.loads(extracted_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    if extracted_data and extracted_data.get("conflicts"):
        out_conflicts = body.get("conflicts_and_gaps", [])
        if not out_conflicts:
            warnings.append("Input materials contain cross-source parameter conflicts, yet conflicts_and_gaps is empty")
        if status == "success":
            warnings.append("status='success' despite unresolved cross-source parameter conflicts (consider 'partial')")

    repro = body.get("reproducibility_and_limitations", {})
    if isinstance(repro, dict):
        lims = repro.get("limitations", [])
        if isinstance(lims, list):
            for idx, lm in enumerate(lims):
                desc = lm.get("failure_scenario", "") if isinstance(lm, dict) else str(lm)
                if GENERIC_LIMIT_RE.match(desc.strip()):
                    warnings.append(f"limitations[{idx}] looks generic without concrete failure scenario: {desc!r}")

    evidence = res.get("evidence", [])
    corpus_norm = collect_corpus(input_dir or (case_json_path.parent if case_json_path else None), extracted_data)
    if isinstance(evidence, list) and corpus_norm:
        for idx, ev in enumerate(evidence):
            if isinstance(ev, dict):
                ex = str(ev.get("verbatim_excerpt", ""))
                if ex.strip() and norm_cmp(ex) not in corpus_norm:
                    warnings.append(f"evidence[{idx}] verbatim_excerpt did not match raw input text verbatim")

    return {
        "valid": len(critical_errors) == 0,
        "critical_errors": critical_errors,
        "errors": critical_errors,
        "warnings": warnings,
        "contract_summary": {
            "case_id_expected": expected_case_id,
            "case_id_actual": res.get("case_id"),
            "missing_contract_fields": missing_fields,
            "missing_contract_files": missing_files,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Non-deadlocking V2 validator for methods & experiments result.json.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--extracted-json", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    in_dir = Path(args.input_dir) if args.input_dir else None
    case_path = discover_case_json(args.case_json, in_dir)
    if not in_dir and case_path:
        in_dir = case_path.parent
    out_dir = discover_out_dir(args.out_dir)
    ext_path = Path(args.extracted_json) if args.extracted_json else None
    if not ext_path:
        for cand in (Path("/app/work/extracted_facts.json"), Path.cwd() / "work" / "extracted_facts.json"):
            if cand.exists():
                ext_path = cand
                break

    rep = validate(case_path, ext_path, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
