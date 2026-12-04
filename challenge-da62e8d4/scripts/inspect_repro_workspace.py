#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) paper reproduction workspace inspector,
AST/config parameter extractor, & safe candidate runner for challenge-da62e8d4 (V2).

Auto-discovers /input, /app/input, ./input, or cwd; tolerates missing case.json;
captures environment snapshot, file SHA-256 hashes, PDF previews, code/config
hyperparameter candidates, parameter mismatch matrix, and candidate execution logs.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}
PARAM_HINT_RE = re.compile(
    r"(?:lr|learning_rate|alpha|beta|gamma|lambda|reg|seed|epochs?|batch|tol|eps|max_iter|n_estimators|depth|k|tau|threshold)",
    re.I,
)


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Return (input_dir, allow_recursive). Never rglob('*') over Path.cwd()."""
    if explicit and Path(explicit).exists() and Path(explicit).is_dir():
        return Path(explicit), True
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent, True
    for c in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if c.exists() and c.is_dir():
            return c, True
    return Path.cwd(), False


def load_case_data(input_dir: Path) -> tuple[dict[str, Any], str]:
    for name in ("case.json", "input.json"):
        p = input_dir / name
        if p.exists() and p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(data, dict):
                    return data, p.relative_to(input_dir).as_posix()
            except json.JSONDecodeError:
                pass
    for p in sorted(input_dir.glob("*case*.json")):
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(data, dict):
                    return data, p.relative_to(input_dir).as_posix()
            except json.JSONDecodeError:
                pass
    return {}, ""


def extract_pdf_preview(pdf_path: Path, max_chars: int = 2400) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        return {"tool": "none", "text_preview": "", "warning": "pdftotext_unavailable"}
    try:
        proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=15, check=False)
        txt = proc.stdout.strip()
        return {"tool": "pdftotext", "text_preview": txt[:max_chars], "needs_ocr": len(re.sub(r"\s+", "", txt)) < 40}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"tool": "pdftotext", "text_preview": "", "warning": str(exc)}


def capture_environment() -> dict[str, Any]:
    return {
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
    }


def _literal_value(node: ast.AST) -> Any:
    try:
        val = ast.literal_eval(node)
        if isinstance(val, (int, float, str, bool)) or val is None:
            return val
    except (ValueError, TypeError):
        pass
    return None


def extract_python_params(script_path: Path, rel_path: str) -> list[dict[str, Any]]:
    params: list[dict[str, Any]] = []
    text = script_path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return params

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            val = _literal_value(node.value)
            if val is None or isinstance(val, bool) and False:
                pass
            if val is not None:
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and (PARAM_HINT_RE.search(tgt.id) or isinstance(val, (int, float))):
                        params.append(
                            {
                                "name": tgt.id,
                                "code_value": val,
                                "kind": "assignment",
                                "source_locator": f"{rel_path}#L{getattr(node, 'lineno', 1)}",
                            }
                        )
        elif isinstance(node, ast.FunctionDef):
            defaults = node.args.defaults
            args = node.args.args[-len(defaults) :] if defaults else []
            for a, d in zip(args, defaults):
                val = _literal_value(d)
                if val is not None:
                    params.append(
                        {
                            "name": a.arg,
                            "code_value": val,
                            "kind": f"def_default:{node.name}",
                            "source_locator": f"{rel_path}#L{getattr(node, 'lineno', 1)}",
                        }
                    )
        elif isinstance(node, ast.Call):
            func_name = ""
            if isinstance(node.func, ast.Attribute):
                func_name = node.func.attr
            elif isinstance(node.func, ast.Name):
                func_name = node.func.id
            if func_name == "add_argument" and node.args:
                arg_str = _literal_value(node.args[0])
                if isinstance(arg_str, str):
                    pname = arg_str.lstrip("-").replace("-", "_")
                    for kw in node.keywords:
                        if kw.arg == "default":
                            dval = _literal_value(kw.value)
                            if dval is not None:
                                params.append(
                                    {
                                        "name": pname,
                                        "code_value": dval,
                                        "kind": "argparse_default",
                                        "source_locator": f"{rel_path}#L{getattr(node, 'lineno', 1)}",
                                    }
                                )
    return params


def extract_config_params(path: Path, rel_path: str) -> list[dict[str, Any]]:
    params: list[dict[str, Any]] = []
    suf = path.suffix.lower()
    raw = path.read_text(encoding="utf-8", errors="replace")
    if suf == ".json":
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            return params
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, (int, float, str, bool)) and PARAM_HINT_RE.search(str(k)):
                    params.append({"name": str(k), "config_value": v, "source_locator": f"{rel_path}#{k}"})
                elif k in ("hyperparameters", "params", "config", "paper_params") and isinstance(v, dict):
                    for pk, pv in v.items():
                        if isinstance(pv, (int, float, str, bool)):
                            params.append({"name": str(pk), "config_value": pv, "source_locator": f"{rel_path}#{k}.{pk}"})
    elif suf in (".yaml", ".yml", ".toml", ".ini", ".cfg"):
        for ln_no, line in enumerate(raw.splitlines(), 1):
            m = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_.-]*)\s*[:=]\s*([^\s#]+)", line)
            if m and PARAM_HINT_RE.search(m.group(1)):
                raw_v = m.group(2).strip("'\"")
                try:
                    val: Any = float(raw_v) if "." in raw_v or "e" in raw_v.lower() else int(raw_v)
                except ValueError:
                    val = raw_v
                params.append({"name": m.group(1), "config_value": val, "source_locator": f"{rel_path}#L{ln_no}"})
    return params


def build_parameter_mismatch_matrix(
    case_data: dict[str, Any],
    code_params: list[dict[str, Any]],
    config_params: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    paper_params: dict[str, Any] = {}
    for key in ("paper_parameters", "hyperparameters", "parameters", "params"):
        val = case_data.get(key)
        if isinstance(val, dict):
            paper_params.update(val)

    all_names = sorted(
        {str(k) for k in paper_params}
        | {p["name"] for p in code_params}
        | {p["name"] for p in config_params}
    )
    matrix: list[dict[str, Any]] = []
    for name in all_names:
        c_matches = [p for p in code_params if p["name"] == name]
        cfg_matches = [p for p in config_params if p["name"] == name]
        p_val = paper_params.get(name)
        cfg_val = cfg_matches[0]["config_value"] if cfg_matches else None
        c_vals = [m["code_value"] for m in c_matches]
        mismatch = False
        if p_val is not None and c_vals and any(str(cv) != str(p_val) for cv in c_vals):
            mismatch = True
        if cfg_val is not None and c_vals and any(str(cv) != str(cfg_val) for cv in c_vals):
            mismatch = True
        if len({str(cv) for cv in c_vals}) > 1:
            mismatch = True
        prov = (
            "conflict_unresolved"
            if mismatch
            else ("explicit_in_paper" if p_val is not None else ("inferred_from_code" if c_matches else "default_fallback"))
        )
        matrix.append(
            {
                "name": name,
                "paper_value": p_val,
                "config_value": cfg_val,
                "code_values": c_matches,
                "provenance": prov,
                "mismatch_detected": mismatch,
            }
        )
    return matrix


def run_candidate(script_path: Path, work_dir: Path, timeout_sec: int) -> dict[str, Any]:
    start = time.monotonic()
    try:
        proc = subprocess.run(
            [sys.executable, "-B", str(script_path)],
            cwd=str(work_dir),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        elapsed = round(time.monotonic() - start, 4)
        parsed_json = None
        for line in reversed(proc.stdout.strip().splitlines()):
            s = line.strip()
            if s.startswith("{") and s.endswith("}"):
                try:
                    parsed_json = json.loads(s)
                    break
                except json.JSONDecodeError:
                    pass
        return {
            "script": script_path.name,
            "command": f"python3 -B {script_path}",
            "exit_code": proc.returncode,
            "timed_out": False,
            "duration_sec": elapsed,
            "stdout_tail": proc.stdout[-1200:],
            "stderr_tail": proc.stderr[-800:],
            "parsed_json": parsed_json,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "script": script_path.name,
            "command": f"python3 -B {script_path}",
            "exit_code": -1,
            "timed_out": True,
            "duration_sec": timeout_sec,
            "stdout_tail": (exc.stdout or "")[-800:] if isinstance(exc.stdout, str) else "",
            "stderr_tail": (exc.stderr or "")[-800:] if isinstance(exc.stderr, str) else "",
            "parsed_json": None,
        }


def inspect_workspace(
    input_dir: Path,
    exec_candidates: bool,
    timeout_sec: int,
    work_dir: Path,
    allow_recursive: bool = True,
) -> dict[str, Any]:
    case_data, case_file = load_case_data(input_dir)
    task_path = input_dir / "task.md"
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    artifact_hashes: dict[str, str] = {}
    candidate_scripts: list[Path] = []
    pdf_previews: list[dict[str, Any]] = []
    code_params: list[dict[str, Any]] = []
    config_params: list[dict[str, Any]] = []

    if input_dir.exists():
        iterator = sorted(input_dir.rglob("*")) if allow_recursive else sorted(input_dir.iterdir())
        for p in iterator:
            if not p.is_file() or any(part in SKIP_DIRS for part in p.parts):
                continue
            rel = p.relative_to(input_dir).as_posix()
            artifact_hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
            suf = p.suffix.lower()
            if suf == ".py" and "test_" not in p.name:
                candidate_scripts.append(p)
                code_params.extend(extract_python_params(p, rel))
            elif suf in (".json", ".yaml", ".yml", ".toml", ".ini", ".cfg") and rel != case_file:
                config_params.extend(extract_config_params(p, rel))
            elif suf == ".pdf":
                prev = extract_pdf_preview(p)
                prev["path"] = rel
                pdf_previews.append(prev)

    execution_records: list[dict[str, Any]] = []
    if exec_candidates and candidate_scripts:
        work_dir.mkdir(parents=True, exist_ok=True)
        for sp in candidate_scripts:
            execution_records.append(run_candidate(sp, work_dir, timeout_sec))

    mismatch_matrix = build_parameter_mismatch_matrix(case_data, code_params, config_params)

    return {
        "input_dir": str(input_dir),
        "case_file": case_file or None,
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:800],
        "environment_snapshot": {**capture_environment(), "artifact_hashes": artifact_hashes},
        "candidate_scripts": [p.relative_to(input_dir).as_posix() for p in candidate_scripts],
        "pdf_previews": pdf_previews,
        "declared_missing_artifacts": case_data.get("missing_artifacts", []),
        "target_metrics": case_data.get("target_metrics", case_data.get("metrics", {})),
        "tolerances": case_data.get("tolerances", {}),
        "code_parameter_candidates": code_params,
        "config_parameter_candidates": config_params,
        "parameter_mismatch_matrix": mismatch_matrix,
        "execution_records": execution_records,
    }


def render_markdown(audit: dict[str, Any]) -> str:
    env = audit["environment_snapshot"]
    mismatches = [m for m in audit.get("parameter_mismatch_matrix", []) if m.get("mismatch_detected")]
    lines = [
        f"# Reproduction Workspace Inspection — `{audit.get('case_id') or 'NO_CASE_ID'}`",
        "",
        f"- Input Dir: `{audit.get('input_dir')}` | Case File: `{audit.get('case_file') or 'missing'}`",
        f"- Python: `{env['python_version']}` | Platform: `{env['platform']}`",
        f"- Artifacts Hashed: {len(env['artifact_hashes'])} | Candidate Scripts: {len(audit['candidate_scripts'])}",
        f"- Parameter Mismatches Flagged: {len(mismatches)} | Missing Artifacts Declared: {len(audit['declared_missing_artifacts'])}",
        f"- Candidate Executions Run: {len(audit['execution_records'])}",
        "",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect paper reproduction workspace, parameters, & candidates.")
    parser.add_argument("--input-dir", default="", help="Auto-discovers /input, /app/input, ./input if omitted.")
    parser.add_argument("--case-json", default="", help="Optional case.json path (derives input_dir if --input-dir omitted).")
    parser.add_argument("--out", default="/app/work/repro_audit.json")
    parser.add_argument("--md-out", default="")
    parser.add_argument("--exec-candidates", action="store_true", default=True)
    parser.add_argument("--no-exec", action="store_true", help="Skip executing candidate scripts.")
    parser.add_argument("--timeout", type=int, default=15)
    parser.add_argument("--work-dir", default="/app/work")
    args = parser.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    work_dir = Path(args.work_dir) if args.work_dir else (Path.cwd() / "work")
    if args.work_dir == "/app/work" and not Path("/app").exists():
        work_dir = Path.cwd() / "work"
    out_path = Path(args.out)
    if args.out == "/app/work/repro_audit.json" and not Path("/app").exists():
        out_path = work_dir / "repro_audit.json"

    audit = inspect_workspace(in_dir, not args.no_exec, args.timeout, work_dir, allow_recursive=allow_rec)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(audit), encoding="utf-8")
    print(
        json.dumps(
            {
                "case_id": audit["case_id"],
                "candidates": len(audit["candidate_scripts"]),
                "executed": len(audit["execution_records"]),
                "param_mismatches": sum(1 for m in audit["parameter_mismatch_matrix"] if m["mismatch_detected"]),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
