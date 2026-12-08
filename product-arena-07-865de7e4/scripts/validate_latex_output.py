#!/usr/bin/env python3
"""
Zero-deadlock validator for product-arena-07-865de7e4 (LaTeX Writing & Compilation).

Fatal errors (exit 1) ONLY on:
  1. Missing or invalid JSON in result.json
  2. Wrong case_id when case.json provides a non-empty case_id
  3. Empty deliverable / empty result payload
  4. Missing or empty file explicitly required by output_contract
  5. Forbidden placeholder stubs (TODO/TBD/FIXME/lorem ipsum/placeholder)

All style, schema, brace/env balance, fake-compile-pass, recipe, and excerpt-grounding
checks are reported as structured JSON warnings (exit 0) to prevent retry deadlocks.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_COMP_STATUS = {"passed", "failed", "not_run", "compiler_unavailable"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
BEGIN_ENV_RE = re.compile(r"\\begin\{([A-Za-z0-9_*]+)\}")
END_ENV_RE = re.compile(r"\\end\{([A-Za-z0-9_*]+)\}")


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands: list[Path] = []
    if explicit:
        cands.append(Path(explicit))
    if input_dir:
        cands.append(input_dir / "case.json")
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


def collect_corpus(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if audit_data:
        chunks.append(json.dumps(audit_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        is_root = input_dir.resolve() in (Path(".").resolve(), Path("/app").resolve())
        walker = input_dir.iterdir() if is_root else input_dir.rglob("*")
        for p in sorted(walker):
            if p.is_file() and p.suffix.lower() in (".json", ".tex", ".bib", ".cls", ".sty", ".log", ".blg", ".txt", ".md"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def tex_is_balanced(text: str) -> tuple[bool, str]:
    depth = 0
    stack: list[str] = []
    for raw in text.splitlines():
        clean = re.split(r"(?<!\\)%", raw, maxsplit=1)[0]
        i = 0
        while i < len(clean):
            if clean[i] == "\\" and i + 1 < len(clean):
                i += 2
                continue
            if clean[i] == "{":
                depth += 1
            elif clean[i] == "}":
                depth -= 1
                if depth < 0:
                    return False, "Unmatched '}'"
            i += 1
        for m in BEGIN_ENV_RE.finditer(clean):
            stack.append(m.group(1))
        for m in END_ENV_RE.finditer(clean):
            en = m.group(1)
            if not stack or stack[-1] != en:
                return False, f"Mismatched \\end{{{en}}}"
            stack.pop()
    if depth != 0:
        return False, f"Unclosed '{{' depth={depth}"
    if stack:
        return False, f"Unclosed environment {stack[-1]}"
    return True, "ok"


def validate(
    case_json_path: Path | None,
    audit_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            warnings.append(f"Could not parse case.json ({exc}); skipping case_id/contract check")
    else:
        warnings.append("case.json not found; running schema-flexible validation")

    expected_case_id = str(case_data.get("case_id") or "").strip()
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": warnings}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": warnings}

    if not isinstance(res, dict) or not res:
        return {"valid": False, "errors": ["result.json must be a non-empty JSON object"], "warnings": warnings}

    # 1. Fatal: case_id mismatch when expected_case_id is non-empty
    if expected_case_id and res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. Fatal: placeholder stubs
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")

    # 3. Fatal: empty deliverable check
    body = res.get("result")
    deliv = res.get("deliverable")
    body_nonempty = bool(body) if isinstance(body, (dict, list, str)) else False
    deliv_nonempty = bool(deliv) if isinstance(deliv, (dict, list, str)) else False
    other_payload = any(
        bool(v) for k, v in res.items()
        if k not in ("case_id", "status", "status_reason", "uncertainties", "evidence", "result", "deliverable")
    )
    if not body_nonempty and not deliv_nonempty and not other_payload:
        errors.append("Empty deliverable: result.json has no substantive 'result' or 'deliverable' payload")

    # 4. output_contract required files (fatal) and fields (warning)
    if isinstance(contract, dict):
        for field_name, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required", False):
                ftype = spec.get("type")
                fval = spec.get("value")
                if ftype == "path" and fval:
                    target_file = out_dir / str(fval)
                    if not target_file.exists() or target_file.stat().st_size == 0:
                        errors.append(f"output_contract missing or empty file: {fval}")
                elif field_name not in res and (not isinstance(body, dict) or field_name not in body):
                    warnings.append(f"output_contract field '{field_name}' not found at top-level or result")
            elif field_name not in res and (not isinstance(body, dict) or field_name not in body):
                warnings.append(f"output_contract field '{field_name}' recommended")

    # --- Non-fatal warnings below ---
    for req_key in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res:
            warnings.append(f"Missing recommended top-level field '{req_key}'")

    status = res.get("status")
    if status is not None and status not in ALLOWED_STATUS:
        warnings.append(f"Non-standard status {status!r}; recommended: {sorted(ALLOWED_STATUS)}")

    body_dict = body if isinstance(body, dict) else {}
    for rk in ("project_inventory", "compile_status", "compile_diagnostics", "cross_ref_and_bib_audit", "editable_tex_files", "reproducible_build_recipe", "change_log"):
        if body_dict and rk not in body_dict:
            warnings.append(f"result missing recommended field '{rk}'")

    cs = body_dict.get("compile_status", {})
    if isinstance(cs, dict) and cs:
        c_stat = cs.get("compiler_status")
        if c_stat not in ALLOWED_COMP_STATUS:
            warnings.append(f"Non-standard compile_status.compiler_status {c_stat!r}")
        c_pass = cs.get("compile_passed")
        err_cnt = cs.get("error_count", 0)
        if c_pass is True and (c_stat != "passed" or (isinstance(err_cnt, int) and err_cnt > 0)):
            errors.append("Fabricated compilation success: compile_passed=True requires compiler_status='passed' and error_count==0")
        if status == "success" and c_stat == "failed":
            warnings.append(f"status='success' while compiler_status={c_stat!r}; prefer 'partial'")

    tex_list = body_dict.get("editable_tex_files", [])
    if isinstance(tex_list, list):
        for tf_rel in tex_list:
            tf_path = out_dir / str(tf_rel)
            if not tf_path.exists() or tf_path.stat().st_size == 0:
                warnings.append(f"Listed editable_tex_file missing or empty: {tf_rel}")
            elif tf_path.suffix.lower() == ".tex":
                ok, reason = tex_is_balanced(tf_path.read_text(encoding="utf-8", errors="replace"))
                if not ok:
                    warnings.append(f"Editable .tex '{tf_rel}' syntax imbalance: {reason}")

    recipe = body_dict.get("reproducible_build_recipe", {})
    if isinstance(recipe, dict) and recipe:
        for req in ("engine", "passes", "commands", "required_packages"):
            if req not in recipe:
                warnings.append(f"reproducible_build_recipe missing '{req}'")
        if not str(recipe.get("engine", "")).strip():
            warnings.append("reproducible_build_recipe.engine is empty")
        if not isinstance(recipe.get("passes"), list) or not recipe.get("passes"):
            warnings.append("reproducible_build_recipe.passes is empty")

    audit_data: dict[str, Any] | None = None
    if audit_json_path and audit_json_path.exists():
        try:
            audit_data = json.loads(audit_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            audit_data = None

    corpus_norm = collect_corpus(input_dir or (case_json_path.parent if case_json_path else None), audit_data)
    evidence = res.get("evidence", [])
    if isinstance(evidence, list):
        for idx, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                continue
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                warnings.append(f"evidence[{idx}] verbatim_excerpt not verbatim-matched in local corpus")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate LaTeX writing & compilation result.json.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--audit-json", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    in_dir = Path(args.input_dir) if args.input_dir else None
    case_path = discover_case_json(args.case_json, in_dir)
    out_dir = discover_out_dir(args.out_dir)
    audit_path = Path(args.audit_json) if args.audit_json else None

    rep = validate(case_path, audit_path, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
