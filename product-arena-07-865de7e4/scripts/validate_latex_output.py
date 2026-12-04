#!/usr/bin/env python3
"""
10-point deterministic validator for product-arena-07-865de7e4
(LaTeX Writing & Compilation).

Checks:
1. case_id exact match
2. output_contract required files & fields
3. Top-level keys & allowed status
4. Placeholder ban (TODO/TBD/FIXME/lorem ipsum/placeholder)
5. Anti-fake-compile-success guardrail (compile_passed cannot be True if compiler_status != 'passed' or error_count > 0)
6. Editable .tex deliverable check (files listed in editable_tex_files exist, non-empty, balanced braces/envs)
7. Diagnostic root-cause completeness (severity, category, file, line, message, root_cause)
8. Cross-reference & BibTeX resolution consistency
9. Reproducible build recipe completeness (engine, passes, commands, required_packages)
10. Evidence verbatim_excerpt grounding & uncertainty honesty when compile failed/unavailable
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_COMP_STATUS = {"passed", "failed", "not_run", "compiler_unavailable"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
BEGIN_ENV_RE = re.compile(r"\\begin\{([A-Za-z0-9_*]+)\}")
END_ENV_RE = re.compile(r"\\end\{([A-Za-z0-9_*]+)\}")


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if audit_data:
        chunks.append(json.dumps(audit_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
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
        # strip unescaped comments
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

    # 4. Placeholder ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")

    # 5. Anti-fake-compile-success check
    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    for rk in (
        "project_inventory",
        "compile_status",
        "compile_diagnostics",
        "cross_ref_and_bib_audit",
        "editable_tex_files",
        "reproducible_build_recipe",
        "change_log",
    ):
        if rk not in body:
            errors.append(f"result missing required field '{rk}'")

    cs = body.get("compile_status", {})
    if isinstance(cs, dict):
        c_stat = cs.get("compiler_status")
        if c_stat not in ALLOWED_COMP_STATUS:
            errors.append(f"Invalid compile_status.compiler_status {c_stat!r}")
        c_pass = cs.get("compile_passed")
        err_cnt = cs.get("error_count", 0)
        if c_pass is True and (c_stat != "passed" or (isinstance(err_cnt, int) and err_cnt > 0)):
            errors.append("Fabricated compile success: compile_passed=True requires compiler_status='passed' and error_count==0")
        if status == "success" and c_stat in ("failed", "compiler_unavailable"):
            errors.append(f"status cannot be 'success' when compiler_status is {c_stat!r}")

    # 6. Editable .tex deliverables check
    tex_list = body.get("editable_tex_files", [])
    if status in ("success", "partial") and (not isinstance(tex_list, list) or len(tex_list) == 0):
        errors.append("editable_tex_files must be non-empty when status is 'success' or 'partial'")
    if isinstance(tex_list, list):
        for tf_rel in tex_list:
            tf_path = out_dir / str(tf_rel)
            if not tf_path.exists() or tf_path.stat().st_size == 0:
                errors.append(f"Editable .tex deliverable missing or empty: {tf_rel}")
            elif tf_path.suffix.lower() == ".tex":
                ok, reason = tex_is_balanced(tf_path.read_text(encoding="utf-8", errors="replace"))
                if not ok:
                    errors.append(f"Editable .tex deliverable '{tf_rel}' has syntax imbalance: {reason}")

    # 7. Diagnostics structure
    diags = body.get("compile_diagnostics", [])
    if isinstance(diags, list):
        for idx, d in enumerate(diags):
            if not isinstance(d, dict):
                errors.append(f"compile_diagnostics[{idx}] must be an object")
                continue
            for req in ("severity", "category", "file", "message", "root_cause"):
                if not str(d.get(req, "")).strip():
                    errors.append(f"compile_diagnostics[{idx}] missing '{req}'")
            if "line" not in d or not isinstance(d.get("line"), int):
                errors.append(f"compile_diagnostics[{idx}] missing integer 'line'")

    # 8. Cross-ref & bib audit consistency
    xref = body.get("cross_ref_and_bib_audit", {})
    if isinstance(xref, dict) and isinstance(cs, dict):
        undef_refs = xref.get("undefined_refs", [])
        undef_cites = xref.get("undefined_cites", [])
        if (undef_refs or undef_cites) and cs.get("compile_passed") is True and status == "success":
            errors.append("status cannot be 'success' with unresolved undefined_refs or undefined_cites")

    # 9. Reproducible build recipe
    recipe = body.get("reproducible_build_recipe", {})
    if isinstance(recipe, dict):
        for req in ("engine", "passes", "commands", "required_packages"):
            if req not in recipe:
                errors.append(f"reproducible_build_recipe missing '{req}'")
        if not str(recipe.get("engine", "")).strip():
            errors.append("reproducible_build_recipe.engine must be non-empty")
        if not isinstance(recipe.get("passes"), list) or len(recipe["passes"]) == 0:
            errors.append("reproducible_build_recipe.passes must be a non-empty list")

    # 10. Evidence grounding & uncertainty honesty
    audit_data: dict[str, Any] | None = None
    if audit_json_path and audit_json_path.exists():
        audit_data = json.loads(audit_json_path.read_text(encoding="utf-8"))

    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus(input_dir or case_json_path.parent, audit_data)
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
                errors.append(f"evidence[{idx}] verbatim_excerpt is not grounded in local input/audit corpus")

    unc = res.get("uncertainties", [])
    if isinstance(cs, dict) and cs.get("compiler_status") in ("compiler_unavailable", "not_run", "failed"):
        if not isinstance(unc, list) or len(unc) == 0:
            errors.append("uncertainties must document compiler_unavailable/not_run/failed limits")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate LaTeX writing & compilation result.json.")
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
