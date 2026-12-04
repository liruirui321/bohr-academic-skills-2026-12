#!/usr/bin/env python3
"""
Non-deadlocking deterministic validator for challenge-80dd5ddc (Research KB QA, v2.0.0).

Critical errors (exit 1) are strictly limited to:
  1. Missing or invalid result.json
  2. Empty deliverable (missing/empty result, or missing/empty required output_contract path/field)
  3. Missing or mismatched case_id when case.json provides one
  4. Unreplaced placeholder tokens (TODO / TBD / FIXME / lorem ipsum / placeholder / [insert...)

All citation, schema-detail, inventory-completeness, verbatim-grounding, abstention,
and anti-fabrication diagnostics are reported as advisory warnings[] (exit 0).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_ANSWER_STATUS = {
    "supported",
    "partially_supported",
    "conflicting_sources",
    "insufficient_evidence_in_kb",
    "unreadable_or_restricted",
}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FABRICATED_EXT_RE = re.compile(
    r"(?:retrieved from private zotero|fetched live publisher revision|verified online zotero library)",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def discover_input_dir(explicit: str | None, explicit_case_json: str | None = None) -> Path | None:
    if explicit:
        return Path(explicit)
    if explicit_case_json:
        cp = Path(explicit_case_json)
        if cp.exists():
            return cp.parent
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir():
            return cand
    return None


def discover_out_dir(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    return Path("/app/output") if Path("/app").exists() else Path("./output")


def discover_case_json(explicit: str | None, input_dir: Path | None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.exists() and p.is_file() else None
    candidates: list[Path] = []
    if input_dir is not None:
        candidates.append(input_dir / "case.json")
    candidates.extend([
        Path("/input/case.json"),
        Path("/app/input/case.json"),
        Path.cwd() / "input" / "case.json",
        Path.cwd() / "case.json",
    ])
    for cand in candidates:
        if cand.exists() and cand.is_file():
            return cand
    if input_dir is not None and input_dir.exists():
        for cand in sorted(input_dir.glob("case*.json")):
            if cand.is_file():
                return cand
    return None


def discover_index_json(explicit: str | None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.exists() and p.is_file() else None
    for cand in (Path("/app/work/kb_index.json"), Path("./work/kb_index.json"), Path("./kb_index.json")):
        if cand.exists() and cand.is_file():
            return cand
    return None


def _is_nonempty(val: Any) -> bool:
    if val is None:
        return False
    if isinstance(val, (str, list, dict)):
        return len(val) > 0
    return True


def _resolve_contract_path(raw_path: str, out_dir: Path) -> Path:
    p = Path(raw_path)
    if p.is_absolute():
        if p.exists():
            return p
        # Map /app/output/<rel> into out_dir when testing locally
        parts = p.parts
        if "output" in parts:
            idx = parts.index("output")
            rel = Path(*parts[idx + 1 :]) if idx + 1 < len(parts) else Path(p.name)
            return out_dir / rel
        return out_dir / p.name
    return out_dir / p


def _check_output_contract(contract: Any, res: dict[str, Any], out_dir: Path, critical_errors: list[str]) -> None:
    result_obj = res.get("result")
    result_dict = result_obj if isinstance(result_obj, dict) else {}

    def has_field(name: str) -> bool:
        return name in res or name in result_dict

    def get_field(name: str) -> Any:
        return res[name] if name in res else result_dict.get(name)

    if isinstance(contract, list):
        for item in contract:
            if not isinstance(item, str) or not item.strip():
                continue
            if "/" in item or "." in item:
                tf = _resolve_contract_path(item, out_dir)
                if not tf.exists() or tf.stat().st_size == 0:
                    critical_errors.append(f"output_contract missing or empty file: {item}")
            elif not has_field(item):
                critical_errors.append(f"output_contract missing required field: {item}")
        return

    if not isinstance(contract, dict):
        return

    for fname, spec in contract.items():
        if fname in ("required_files", "files", "paths") and isinstance(spec, list):
            for fp in spec:
                if isinstance(fp, str) and fp.strip():
                    tf = _resolve_contract_path(fp, out_dir)
                    if not tf.exists() or tf.stat().st_size == 0:
                        critical_errors.append(f"output_contract missing or empty file: {fp}")
            continue
        if fname in ("required_fields", "fields") and isinstance(spec, list):
            for rf in spec:
                if isinstance(rf, str) and rf.strip() and not has_field(rf):
                    critical_errors.append(f"output_contract missing required field: {rf}")
            continue

        if isinstance(spec, dict):
            if spec.get("required") is False:
                continue
            val = spec.get("value") or spec.get("path")
            is_path = spec.get("type") == "path" or "path" in spec or (
                isinstance(val, str) and ("/" in val or Path(val).suffix != "")
            )
            if is_path and isinstance(val, str) and val.strip():
                tf = _resolve_contract_path(val, out_dir)
                if not tf.exists() or tf.stat().st_size == 0:
                    critical_errors.append(f"output_contract missing or empty file: {val}")
            elif not has_field(fname):
                critical_errors.append(f"output_contract missing required field: {fname}")
            elif spec.get("minLength") and isinstance(get_field(fname), str) and len(get_field(fname).strip()) < int(spec["minLength"]):
                critical_errors.append(f"output_contract required field '{fname}' is empty")
        elif isinstance(spec, str) and spec.strip():
            if "/" in spec or Path(spec).suffix in (".json", ".md", ".txt", ".csv", ".tsv", ".pdf", ".docx", ".png", ".xlsx"):
                tf = _resolve_contract_path(spec, out_dir)
                if not tf.exists() or tf.stat().st_size == 0:
                    critical_errors.append(f"output_contract missing or empty file: {spec}")
            elif not has_field(fname):
                critical_errors.append(f"output_contract missing required field: {fname}")


def collect_corpus_strings(input_dir: Path | None, idx_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if idx_data:
        chunks.append(json.dumps(idx_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".yaml", ".yml"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path | None,
    index_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            loaded = json.loads(case_json_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                case_data = loaded
            else:
                warnings.append(f"case.json at {case_json_path} is not a JSON object; skipping contract enforcement.")
        except (json.JSONDecodeError, OSError) as exc:
            warnings.append(f"Could not parse case.json at {case_json_path}: {exc}")
    else:
        warnings.append("case.json not found; running in flexible schema-only mode.")

    expected_case_id = str(case_data.get("case_id", "") or "").strip()
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        critical_errors.append(f"Missing required {result_path}")
        return {"valid": False, "critical_errors": critical_errors, "warnings": warnings}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        critical_errors.append(f"Invalid JSON in result.json: {exc}")
        return {"valid": False, "critical_errors": critical_errors, "warnings": warnings}

    if not isinstance(res, dict):
        critical_errors.append("result.json root must be a JSON object")
        return {"valid": False, "critical_errors": critical_errors, "warnings": warnings}

    # Critical 1: case_id when case.json provides one
    actual_case_id = str(res.get("case_id", "") or "").strip()
    if expected_case_id:
        if not actual_case_id or actual_case_id != expected_case_id:
            critical_errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")
    elif not actual_case_id:
        warnings.append("result.json is missing case_id (no case.json case_id provided).")

    # Critical 2: non-empty deliverable (result + dynamic output_contract)
    if "result" not in res or not _is_nonempty(res.get("result")):
        critical_errors.append("Empty deliverable: top-level 'result' is missing or empty")

    if contract:
        _check_output_contract(contract, res, out_dir, critical_errors)

    # Critical 3: unreplaced placeholder ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        critical_errors.append("Output contains unreplaced placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder/[insert)")

    # Advisory diagnostics (warnings only; never deadlock exit 1)
    for rk in ("evidence", "status", "status_reason", "uncertainties"):
        if rk not in res:
            warnings.append(f"Recommended top-level field '{rk}' is missing")

    status = res.get("status")
    if status not in ALLOWED_STATUS:
        warnings.append(f"Unexpected status {status!r}; expected one of {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        warnings.append("Recommended non-empty 'status_reason' string")

    if FABRICATED_EXT_RE.search(raw_dump):
        warnings.append("Output mentions unauthorized private Zotero or live publisher revision access; restrict claims to local KB.")

    body = res.get("result") if isinstance(res.get("result"), dict) else {}

    idx_data: dict[str, Any] | None = None
    if index_json_path and index_json_path.exists():
        try:
            idx_data = json.loads(index_json_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            idx_data = None

    inv = body.get("file_inventory", [])
    inv_map: dict[str, dict[str, Any]] = {}
    if not isinstance(inv, list) or not inv:
        warnings.append("result.file_inventory is missing or empty")
    else:
        for i, f in enumerate(inv):
            if not isinstance(f, dict) or not f.get("path") or not f.get("sha256_prefix") or not f.get("read_status"):
                warnings.append(f"file_inventory[{i}] missing path, sha256_prefix, or read_status")
            else:
                inv_map[str(f["path"])] = f
        if idx_data:
            idx_paths = {str(x["path"]) for x in idx_data.get("file_inventory", [])}
            missing_paths = idx_paths - set(inv_map.keys())
            if missing_paths:
                warnings.append(f"file_inventory omits files discovered in KB: {sorted(missing_paths)}")

    corpus_base = input_dir or (case_json_path.parent if case_json_path else None)
    corpus_norm = collect_corpus_strings(corpus_base, idx_data)
    qas = body.get("qa_answers", [])
    has_unreadable_or_missing = False
    if not isinstance(qas, list) or not qas:
        warnings.append("result.qa_answers is missing or empty")
    else:
        for i, qa in enumerate(qas):
            if not isinstance(qa, dict):
                warnings.append(f"qa_answers[{i}] should be an object")
                continue
            ast = qa.get("answer_status")
            if ast not in ALLOWED_ANSWER_STATUS:
                warnings.append(f"qa_answers[{i}] unexpected answer_status {ast!r}")
                continue
            cits = qa.get("citations", [])
            if ast in ("supported", "partially_supported", "conflicting_sources"):
                if not isinstance(cits, list) or not cits:
                    warnings.append(f"qa_answers[{i}] status={ast} should include non-empty citations[]")
                else:
                    for cj, cit in enumerate(cits):
                        if not isinstance(cit, dict):
                            warnings.append(f"qa_answers[{i}].citations[{cj}] should be an object")
                            continue
                        sf = str(cit.get("source_file", ""))
                        if not sf or (inv_map and sf not in inv_map):
                            warnings.append(f"qa_answers[{i}].citations[{cj}] source_file {sf!r} not in file_inventory")
                        elif inv_map and str(cit.get("sha256_prefix", "")) != str(inv_map[sf].get("sha256_prefix", "")):
                            warnings.append(f"qa_answers[{i}].citations[{cj}] sha256_prefix mismatch for {sf}")
                        if not str(cit.get("version_tag", "")).strip() or not str(cit.get("locator", "")).strip():
                            warnings.append(f"qa_answers[{i}].citations[{cj}] missing version_tag or locator")
                        ex = str(cit.get("verbatim_excerpt", ""))
                        if not ex.strip() or (corpus_norm and norm_cmp(ex) not in corpus_norm):
                            warnings.append(f"qa_answers[{i}].citations[{cj}] verbatim_excerpt could not be matched verbatim in indexed corpus")
            if ast in ("insufficient_evidence_in_kb", "unreadable_or_restricted", "partially_supported", "conflicting_sources"):
                has_unreadable_or_missing = True
                if not str(qa.get("missing_evidence_note", "")).strip():
                    warnings.append(f"qa_answers[{i}] status={ast} should provide non-empty missing_evidence_note")

    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        warnings.append("evidence[] is recommended when status is 'success' or 'partial'")
    if isinstance(evidence, list):
        for i, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                warnings.append(f"evidence[{i}] should be an object")
                continue
            for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
                if not str(ev.get(req, "")).strip():
                    warnings.append(f"evidence[{i}] missing '{req}'")
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                warnings.append(f"evidence[{i}] verbatim_excerpt could not be matched verbatim in indexed corpus")

    if has_unreadable_or_missing and not res.get("uncertainties"):
        warnings.append("uncertainties[] should be non-empty when any QA item is insufficient, conflicting, or unreadable")

    return {
        "valid": len(critical_errors) == 0,
        "critical_errors": critical_errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate research KB QA output (non-deadlocking v2.0.0).")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--index-json", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    input_dir = discover_input_dir(args.input_dir or None, args.case_json or None)
    out_dir = discover_out_dir(args.out_dir or None)
    case_json = discover_case_json(args.case_json or None, input_dir)
    if input_dir is None and case_json is not None:
        input_dir = case_json.parent
    index_json = discover_index_json(args.index_json or None)

    rep = validate(case_json, index_json, out_dir, input_dir)
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
