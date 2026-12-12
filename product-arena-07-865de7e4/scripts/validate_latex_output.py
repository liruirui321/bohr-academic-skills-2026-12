#!/usr/bin/env python3
"""
Zero-deadlock validator for product-arena-07-865de7e4 (LaTeX Writing & Compilation).

Fatal errors (exit 1) ONLY on: missing/invalid result.json, wrong case_id,
empty deliverable, missing/empty required output_contract path, or placeholders.
All style, schema, brace/env balance, fake-compile-pass, recipe, and grounding
checks emit structured warnings (exit 0) to prevent retry deadlocks.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPTS = str(Path(__file__).resolve().parent)
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from audit_and_compile_latex import (  # noqa: E402
    BEGIN_ENV_RE,
    END_ENV_RE,
    _is_hidden,
    _load_json_dict,
    discover_case_json,
)

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_COMP_STATUS = {"passed", "failed", "not_run", "compiler_unavailable"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def discover_out_dir(explicit: str = "") -> Path:
    if explicit:
        return Path(explicit)
    for c in (Path("/app/output"), Path("output"), Path(".")):
        if (c / "result.json").is_file():
            return c
    return Path("/app/output") if Path("/app").exists() else Path("output")


def collect_corpus(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks = [json.dumps(audit_data, ensure_ascii=False)] if audit_data else []
    if input_dir and input_dir.is_dir():
        is_root = input_dir.resolve() in (Path(".").resolve(), Path("/app").resolve())
        for p in sorted(input_dir.iterdir() if is_root else input_dir.rglob("*")):
            if p.is_file() and not _is_hidden(p, input_dir) and p.suffix.lower() in (".json", ".tex", ".bib", ".cls", ".sty", ".log", ".blg", ".txt", ".md"):
                try: chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError: pass
    return norm_cmp(" ".join(chunks))


def tex_is_balanced(text: str) -> tuple[bool, str]:
    depth, stack = 0, []
    for raw in text.splitlines():
        clean, i = re.split(r"(?<!\\)%", raw, maxsplit=1)[0], 0
        while i < len(clean):
            if clean[i] == "\\" and i + 1 < len(clean):
                i += 2; continue
            if clean[i] == "{": depth += 1
            elif clean[i] == "}":
                depth -= 1
                if depth < 0: return False, "Unmatched '}'"
            i += 1
        stack.extend(m.group(1) for m in BEGIN_ENV_RE.finditer(clean))
        for m in END_ENV_RE.finditer(clean):
            if not stack or stack[-1] != m.group(1):
                return False, f"Mismatched \\end{{{m.group(1)}}}"
            stack.pop()
    if depth != 0:
        return False, f"Unclosed '{{' depth={depth}"
    return (False, f"Unclosed environment {stack[-1]}") if stack else (True, "ok")


def validate(case_json_path: Path | None, audit_json_path: Path | None, out_dir: Path, input_dir: Path | None = None) -> dict[str, Any]:
    errors, warnings = [], []
    case_data, case_err = _load_json_dict(case_json_path)
    if case_err:
        warnings.append(f"{case_err}; skipping case_id/contract check")
    elif not case_json_path or not case_json_path.is_file():
        warnings.append("case.json not found; running schema-flexible validation")

    expected_case_id = str(case_data.get("case_id") or "").strip()
    contract = case_data.get("output_contract", {})
    result_path = out_dir / "result.json"
    if not result_path.is_file():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": warnings}
    res, res_err = _load_json_dict(result_path)
    if res_err or not res:
        return {"valid": False, "errors": [res_err or "result.json must be a non-empty JSON object"], "warnings": warnings}

    if expected_case_id and res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains forbidden placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")
    body, deliv = res.get("result"), res.get("deliverable")
    has_other = any(bool(v) for k, v in res.items() if k not in ("case_id", "status", "status_reason", "uncertainties", "evidence", "result", "deliverable"))
    if not (isinstance(body, (dict, list, str)) and body) and not (isinstance(deliv, (dict, list, str)) and deliv) and not has_other:
        errors.append("Empty deliverable: result.json has no substantive 'result' or 'deliverable' payload")
    if isinstance(contract, dict):
        for fn, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required", False) and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.is_file() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif fn not in res and (not isinstance(body, dict) or fn not in body):
                warnings.append(f"output_contract field '{fn}' recommended")

    for rk in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if rk not in res:
            warnings.append(f"Missing recommended top-level field '{rk}'")
    status = res.get("status")
    if status is not None and status not in ALLOWED_STATUS:
        warnings.append(f"Non-standard status {status!r}; recommended: {sorted(ALLOWED_STATUS)}")
    body_dict = body if isinstance(body, dict) else {}
    for rk in ("project_inventory", "compile_status", "compile_diagnostics", "cross_ref_and_bib_audit", "editable_tex_files", "reproducible_build_recipe", "change_log"):
        if body_dict and rk not in body_dict:
            warnings.append(f"result missing recommended field '{rk}'")

    audit_data, _ = _load_json_dict(audit_json_path)
    audit_cs = audit_data.get("compile_status", {}) if isinstance(audit_data, dict) else {}
    audit_tex = (audit_data.get("project_inventory") or {}).get("tex_files", []) if isinstance(audit_data, dict) else []
    if body_dict and audit_tex and not body_dict.get("editable_tex_files"):
        errors.append("editable_tex_files cannot be empty when source .tex files exist")

    cs = body_dict.get("compile_status", {})
    if isinstance(cs, dict) and cs:
        c_stat, c_pass, err_cnt, pdf_gen = cs.get("compiler_status"), cs.get("compile_passed"), cs.get("error_count", 0), str(cs.get("pdf_generated") or "").strip()
        if c_stat not in ALLOWED_COMP_STATUS: warnings.append(f"Non-standard compile_status.compiler_status {c_stat!r}")
        if c_pass is True:
            if c_stat != "passed" or (isinstance(err_cnt, int) and err_cnt > 0) or not pdf_gen:
                errors.append("Fabricated compile_passed=True requires compiler_status='passed', error_count==0, and pdf_generated")
            elif audit_cs and audit_cs.get("compiler_status") != "passed":
                errors.append(f"Fabricated compile_passed=True contradicts audit compiler_status={audit_cs.get('compiler_status')!r}")
            elif not (out_dir / pdf_gen).is_file() and not (audit_cs.get("compile_passed") is True and audit_cs.get("pdf_generated") == pdf_gen):
                errors.append(f"Fabricated compile_passed=True: PDF '{pdf_gen}' missing from output dir")
        if status == "success" and c_stat in ("failed", "compiler_unavailable"):
            warnings.append(f"status='success' while compiler_status={c_stat!r}; prefer 'partial'")

    for tf_rel in (body_dict.get("editable_tex_files") if isinstance(body_dict.get("editable_tex_files"), list) else []):
        tf_path = out_dir / str(tf_rel)
        if not tf_path.is_file() or tf_path.stat().st_size == 0:
            warnings.append(f"Listed editable_tex_file missing or empty: {tf_rel}")
        elif tf_path.suffix.lower() == ".tex":
            ok, reason = tex_is_balanced(tf_path.read_text(encoding="utf-8", errors="replace"))
            if not ok: warnings.append(f"Editable .tex '{tf_rel}' syntax imbalance: {reason}")

    recipe = body_dict.get("reproducible_build_recipe", {})
    if isinstance(recipe, dict) and recipe:
        for req in ("engine", "passes", "commands", "required_packages"):
            if req not in recipe: warnings.append(f"reproducible_build_recipe missing '{req}'")
        if not str(recipe.get("engine", "")).strip(): warnings.append("reproducible_build_recipe.engine is empty")
        if not isinstance(recipe.get("passes"), list) or not recipe.get("passes"): warnings.append("reproducible_build_recipe.passes is empty")

    corpus_norm = collect_corpus(input_dir or (case_json_path.parent if case_json_path else None), audit_data or None)
    for idx, ev in enumerate(res.get("evidence") if isinstance(res.get("evidence"), list) else []):
        if isinstance(ev, dict) and str(ev.get("verbatim_excerpt", "")).strip() and corpus_norm and norm_cmp(str(ev["verbatim_excerpt"])) not in corpus_norm:
            warnings.append(f"evidence[{idx}] verbatim_excerpt not verbatim-matched in local corpus")

    return {"valid": not errors, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate LaTeX writing & compilation result.json.")
    for flg in ("--case-json", "--audit-json", "--out-dir", "--input-dir", "--out"):
        ap.add_argument(flg, default="")
    args = ap.parse_args()
    in_dir = Path(args.input_dir) if args.input_dir and Path(args.input_dir).is_dir() else None
    case_path = discover_case_json(args.case_json, in_dir)
    out_dir = discover_out_dir(args.out_dir)
    audit_path = Path(args.audit_json) if args.audit_json else next((c for c in (Path("/app/work/latex_compile_audit.json"), Path("work/latex_compile_audit.json")) if c.is_file()), None)
    rep = validate(case_path, audit_path, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__": raise SystemExit(main())
