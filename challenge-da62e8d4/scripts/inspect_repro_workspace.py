#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) paper reproduction workspace inspector,
AST/config parameter & seed extractor, completeness auditor, & safe candidate runner
for challenge-da62e8d4 (V3.1).

Auto-discovers /input, /app/input, ./input, or cwd; tolerates missing case.json;
skips helper utility modules; reconciles dataset_splits; audits per-script seeds;
captures environment snapshot, SHA-256 hashes, and candidate execution logs.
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
HELPER_FILENAMES = {
    "utils.py",
    "util.py",
    "helpers.py",
    "helper.py",
    "common.py",
    "config.py",
    "constants.py",
    "models.py",
    "__init__.py",
    "setup.py",
    "conftest.py",
}
SPLIT_PARAM_RE = re.compile(r"^(?:split|train_split|val_split|test_split|train_ratio|val_ratio|test_ratio|split_ratio)$", re.I)
PARAM_HINT_RE = re.compile(
    r"(?:lr|learning_rate|alpha|beta|gamma|lambda|reg|seed|epochs?|batch|tol|eps|max_iter|n_estimators|depth|k|tau|threshold|split|dropout|momentum)",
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
        if isinstance(val, (list, tuple)) and len(val) <= 16 and all(isinstance(x, (int, float, str, bool)) for x in val):
            return list(val)
    except (ValueError, TypeError):
        pass
    return None


def _is_runnable_candidate(script_path: Path) -> bool:
    """Skip helper modules (utils.py, etc.) and library files lacking top-level execution/output."""
    if script_path.name.lower() in HELPER_FILENAMES or "test_" in script_path.name:
        return False
    text = script_path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return True  # Let broken candidate scripts be reported cleanly via execution failure
    for stmt in tree.body:
        if isinstance(stmt, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Assign, ast.AnnAssign, ast.Pass)):
            continue
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
            continue
        # Has top-level call (print/main), if __name__, loop, with, etc.
        return True
    return False


def extract_python_params(script_path: Path, rel_path: str, known_names: set[str] | None = None) -> list[dict[str, Any]]:
    params: list[dict[str, Any]] = []
    known = {k.lower() for k in (known_names or set())}
    text = script_path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return params

    def _wanted(name: str) -> bool:
        return bool(PARAM_HINT_RE.search(name) or SPLIT_PARAM_RE.match(name) or name.lower() in known)

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            if isinstance(node.value, ast.Dict):
                for k_node, v_node in zip(node.value.keys, node.value.values):
                    k_val = _literal_value(k_node) if k_node is not None else None
                    v_val = _literal_value(v_node)
                    if isinstance(k_val, str) and v_val is not None and _wanted(k_val):
                        params.append({
                            "name": k_val,
                            "code_value": v_val,
                            "kind": "dict_literal",
                            "script": script_path.name,
                            "source_locator": f"{rel_path}#L{getattr(node, 'lineno', 1)}",
                        })
            val = _literal_value(node.value)
            if val is not None:
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and _wanted(tgt.id):
                        params.append({
                            "name": tgt.id,
                            "code_value": val,
                            "kind": "assignment",
                            "script": script_path.name,
                            "source_locator": f"{rel_path}#L{getattr(node, 'lineno', 1)}",
                        })
        elif isinstance(node, ast.FunctionDef):
            defaults = node.args.defaults
            args = node.args.args[-len(defaults) :] if defaults else []
            for a, d in zip(args, defaults):
                val = _literal_value(d)
                if val is not None and _wanted(a.arg):
                    params.append({
                        "name": a.arg,
                        "code_value": val,
                        "kind": f"def_default:{node.name}",
                        "script": script_path.name,
                        "source_locator": f"{rel_path}#L{getattr(node, 'lineno', 1)}",
                    })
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
                    if _wanted(pname):
                        for kw in node.keywords:
                            if kw.arg == "default":
                                dval = _literal_value(kw.value)
                                if dval is not None:
                                    params.append({
                                        "name": pname,
                                        "code_value": dval,
                                        "kind": "argparse_default",
                                        "script": script_path.name,
                                        "source_locator": f"{rel_path}#L{getattr(node, 'lineno', 1)}",
                                    })
            elif func_name in ("seed", "manual_seed") and node.args:
                sval = _literal_value(node.args[0])
                if isinstance(sval, int):
                    params.append({
                        "name": "seed",
                        "code_value": sval,
                        "kind": f"seed_call:{func_name}",
                        "script": script_path.name,
                        "source_locator": f"{rel_path}#L{getattr(node, 'lineno', 1)}",
                    })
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
                        if isinstance(pv, (int, float, str, bool, list)):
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


def _extract_paper_params(
    case_data: dict[str, Any],
    code_params: list[dict[str, Any]] | None = None,
    config_params: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    paper_params: dict[str, Any] = {}
    for key in ("paper_parameters", "hyperparameters", "parameters", "params"):
        val = case_data.get(key)
        if isinstance(val, dict):
            paper_params.update(val)

    # Reconcile dataset_splits into split/train_split/val_split/test_split expectations
    splits = case_data.get("dataset_splits") or case_data.get("data_split")
    if isinstance(splits, dict):
        used_split_names = {
            p["name"] for p in (code_params or []) + (config_params or [])
            if SPLIT_PARAM_RE.match(p.get("name", ""))
        }
        train_v = splits.get("train")
        if isinstance(train_v, (int, float)):
            matched_train_keys = [n for n in used_split_names if n.lower() in ("split", "train_split", "train_ratio", "split_ratio")]
            if matched_train_keys:
                for mk in matched_train_keys:
                    paper_params.setdefault(mk, train_v)
            elif "split" not in paper_params and "train_split" not in paper_params:
                paper_params["train_split"] = train_v
        if isinstance(splits.get("val"), (int, float)) and "val_split" in used_split_names:
            paper_params.setdefault("val_split", splits["val"])
        if isinstance(splits.get("test"), (int, float)) and "test_split" in used_split_names:
            paper_params.setdefault("test_split", splits["test"])
    return paper_params


def _extract_target_metrics(case_data: dict[str, Any]) -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    raw_targets = None
    for k in ("target_metrics", "claimed_metrics", "paper_metrics", "reported_metrics", "metrics"):
        if isinstance(case_data.get(k), dict):
            raw_targets = case_data[k]
            break
    targets: dict[str, float] = {}
    tols: dict[str, dict[str, float]] = {}

    raw_tols = case_data.get("tolerances", {})
    if isinstance(raw_tols, dict):
        global_abs = raw_tols.get("abs_tol") if isinstance(raw_tols.get("abs_tol"), (int, float)) else None
        global_rel = raw_tols.get("rel_tol") if isinstance(raw_tols.get("rel_tol"), (int, float)) else None
        for mk, tv in raw_tols.items():
            if mk in ("abs_tol", "rel_tol"):
                continue
            if isinstance(tv, dict):
                tols[mk] = {k: float(v) for k, v in tv.items() if k in ("abs_tol", "rel_tol") and isinstance(v, (int, float))}
            elif isinstance(tv, (int, float)):
                tols[mk] = {"abs_tol": float(tv)}
    else:
        global_abs, global_rel = None, None

    if isinstance(raw_targets, dict):
        for mk, mv in raw_targets.items():
            if isinstance(mv, (int, float)):
                targets[mk] = float(mv)
            elif isinstance(mv, dict):
                val = mv.get("value", mv.get("claimed", mv.get("target")))
                if isinstance(val, (int, float)):
                    targets[mk] = float(val)
                t_entry = tols.setdefault(mk, {})
                if isinstance(mv.get("abs_tol"), (int, float)):
                    t_entry["abs_tol"] = float(mv["abs_tol"])
                if isinstance(mv.get("rel_tol"), (int, float)):
                    t_entry["rel_tol"] = float(mv["rel_tol"])
            if mk not in tols and (global_abs is not None or global_rel is not None):
                tols[mk] = {}
                if global_abs is not None:
                    tols[mk]["abs_tol"] = float(global_abs)
                if global_rel is not None:
                    tols[mk]["rel_tol"] = float(global_rel)
    return targets, tols


def build_parameter_mismatch_matrix(
    case_data: dict[str, Any],
    code_params: list[dict[str, Any]],
    config_params: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    paper_params = _extract_paper_params(case_data, code_params, config_params)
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

        mismatched_scripts: list[str] = []
        mismatch = False
        for m in c_matches:
            cv = m["code_value"]
            sc = m.get("script") or Path(m.get("source_locator", "").split("#")[0]).name
            if p_val is not None and str(cv) != str(p_val):
                mismatch = True
                if sc and sc not in mismatched_scripts:
                    mismatched_scripts.append(sc)
            elif cfg_val is not None and str(cv) != str(cfg_val):
                mismatch = True
                if sc and sc not in mismatched_scripts:
                    mismatched_scripts.append(sc)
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
                "mismatched_scripts": mismatched_scripts,
                "is_split_param": bool(SPLIT_PARAM_RE.match(name)),
                "provenance": prov,
                "mismatch_detected": mismatch,
            }
        )
    return matrix


def build_completeness_audit(
    case_data: dict[str, Any],
    env_snap: dict[str, Any],
    candidate_scripts: list[Path],
    execution_records: list[dict[str, Any]],
    code_params: list[dict[str, Any]],
    config_params: list[dict[str, Any]],
    mismatch_matrix: list[dict[str, Any]],
    all_files: list[str],
) -> dict[str, Any]:
    missing_declared = [str(x) for x in (case_data.get("missing_artifacts") or [])]
    paper_params = _extract_paper_params(case_data, code_params, config_params)
    gaps: list[dict[str, Any]] = []

    # 1. Per-script seed completeness audit (avoid global OR hiding unseeded scripts)
    seed_in_paper = any(k in paper_params for k in ("seed", "random_seed", "seeds"))
    exec_by_script = {r.get("script"): r for r in execution_records if isinstance(r, dict)}
    per_script_seed_status: dict[str, bool] = {}
    scripts_missing_seed: list[str] = []
    for sp in candidate_scripts:
        sname = sp.name
        has_ast_seed = any(
            p.get("script") == sname and p["name"] in ("seed", "random_seed", "seeds")
            for p in code_params
        )
        pj = exec_by_script.get(sname, {}).get("parsed_json")
        has_exec_seed = isinstance(pj, dict) and any(k in pj for k in ("seed", "seeds", "runs", "per_seed"))
        seeded = has_ast_seed or has_exec_seed
        per_script_seed_status[sname] = seeded
        if not seeded:
            scripts_missing_seed.append(sname)

    if not candidate_scripts:
        seeds_ok = seed_in_paper
        if not seeds_ok:
            gaps.append({"gap_type": "missing_seed", "detail": "No random seed specified in paper parameters or candidate scripts."})
    else:
        seeds_ok = (len(scripts_missing_seed) == 0) and (seed_in_paper or bool(per_script_seed_status))
        if scripts_missing_seed:
            gaps.append({
                "gap_type": "missing_seed",
                "scripts": scripts_missing_seed,
                "detail": f"Candidate script(s) omitted random seed specification: {scripts_missing_seed}",
            })
        elif not seed_in_paper:
            gaps.append({"gap_type": "missing_seed", "detail": "Paper specification omitted random seed."})

    # 2. Hyperparameters audit
    req_hparams = case_data.get("required_hyperparameters") or list(paper_params.keys())
    missing_hparams = [h for h in req_hparams if paper_params.get(h) is None]
    unresolved_hparams = [m["name"] for m in mismatch_matrix if m.get("mismatch_detected")]
    if missing_hparams:
        gaps.append({"gap_type": "missing_hyperparameter", "detail": f"Required hyperparameters absent from paper specification: {missing_hparams}"})

    # 3. Hardware & environment specs
    exp_env = case_data.get("expected_environment") or case_data.get("hardware_specs") or {}
    env_drift: list[str] = []
    if isinstance(exp_env, dict):
        if exp_env.get("python_major_minor") and not env_snap["python_version"].startswith(str(exp_env["python_major_minor"])):
            env_drift.append(f"python expected {exp_env['python_major_minor']}, got {env_snap['python_version']}")
        if exp_env.get("gpu_required") is True:
            env_drift.append("paper requires GPU/CUDA; running CPU-only stdlib audit")
    if env_drift:
        gaps.append({"gap_type": "environment_or_dependency_drift", "detail": "; ".join(env_drift)})

    # 4. Dataset splits audit
    split_spec = case_data.get("dataset_splits") or case_data.get("data_split")
    has_data_file = any(f.endswith((".csv", ".tsv", ".jsonl", ".parquet", ".npz")) for f in all_files)
    missing_dataset = any("data" in m.lower() or "pmlb" in m.lower() for m in missing_declared)
    split_mismatches = [m["name"] for m in mismatch_matrix if m.get("mismatch_detected") and m.get("is_split_param")]
    if missing_dataset or (not split_spec and not has_data_file and any("split" in m.lower() for m in missing_declared)):
        gaps.append({"gap_type": "missing_dataset", "detail": "Original dataset or split specification absent from local workspace."})
    if split_mismatches:
        gaps.append({"gap_type": "data_split_or_preprocessing_diff", "detail": f"Split ratio mismatch detected for: {split_mismatches}"})

    # 5. Evaluation / candidate scripts audit
    missing_code = (not candidate_scripts) or any("code" in m.lower() or "repo" in m.lower() or "eval" in m.lower() for m in missing_declared)
    if not candidate_scripts:
        gaps.append({"gap_type": "missing_code", "detail": "No runnable candidate/evaluation Python scripts discovered in workspace."})

    return {
        "seeds_specified": seeds_ok,
        "per_script_seed_status": per_script_seed_status,
        "scripts_missing_seed": scripts_missing_seed,
        "hyperparameters_complete": not missing_hparams,
        "unresolved_hyperparameter_conflicts": unresolved_hparams,
        "hardware_env_checked": True,
        "environment_drift": env_drift,
        "dataset_splits_documented": bool(split_spec or has_data_file),
        "split_mismatches": split_mismatches,
        "evaluation_scripts_present": bool(candidate_scripts),
        "missing_code_flagged": missing_code,
        "gaps": gaps,
    }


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
        if parsed_json is None and proc.stdout.strip().startswith("{"):
            try:
                parsed_json = json.loads(proc.stdout.strip())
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

    paper_params = _extract_paper_params(case_data)
    known_names = set(paper_params.keys())

    artifact_hashes: dict[str, str] = {}
    all_files: list[str] = []
    candidate_scripts: list[Path] = []
    skipped_helper_modules: list[str] = []
    pdf_previews: list[dict[str, Any]] = []
    code_params: list[dict[str, Any]] = []
    config_params: list[dict[str, Any]] = []

    if input_dir.exists():
        iterator = sorted(input_dir.rglob("*")) if allow_recursive else sorted(input_dir.iterdir())
        for p in iterator:
            if not p.is_file() or any(part in SKIP_DIRS for part in p.parts):
                continue
            rel = p.relative_to(input_dir).as_posix()
            all_files.append(rel)
            artifact_hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
            suf = p.suffix.lower()
            if suf == ".py" and "test_" not in p.name:
                if _is_runnable_candidate(p):
                    candidate_scripts.append(p)
                    code_params.extend(extract_python_params(p, rel, known_names))
                else:
                    skipped_helper_modules.append(rel)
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

    env_snap = {**capture_environment(), "artifact_hashes": artifact_hashes}
    mismatch_matrix = build_parameter_mismatch_matrix(case_data, code_params, config_params)
    completeness_audit = build_completeness_audit(
        case_data, env_snap, candidate_scripts, execution_records, code_params, config_params, mismatch_matrix, all_files
    )
    targets, tolerances = _extract_target_metrics(case_data)
    declared_missing = list(case_data.get("missing_artifacts", []))
    has_mismatches = any(m.get("mismatch_detected") for m in mismatch_matrix)

    if not candidate_scripts or not targets:
        status = "cannot_determine"
    elif declared_missing or completeness_audit["gaps"] or has_mismatches or any(r.get("exit_code") != 0 for r in execution_records):
        status = "partial"
    else:
        status = "success"

    return {
        "input_dir": str(input_dir),
        "case_file": case_file or None,
        "case_id": str(case_data.get("case_id", "")),
        "status": status,
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:800],
        "environment_snapshot": env_snap,
        "candidate_scripts": [p.relative_to(input_dir).as_posix() for p in candidate_scripts],
        "skipped_helper_modules": skipped_helper_modules,
        "pdf_previews": pdf_previews,
        "declared_missing_artifacts": declared_missing,
        "dataset_splits": case_data.get("dataset_splits", {}),
        "target_metrics": targets,
        "tolerances": tolerances,
        "code_parameter_candidates": code_params,
        "config_parameter_candidates": config_params,
        "parameter_mismatch_matrix": mismatch_matrix,
        "completeness_audit": completeness_audit,
        "execution_records": execution_records,
    }


def render_markdown(audit: dict[str, Any]) -> str:
    env = audit["environment_snapshot"]
    mismatches = [m for m in audit.get("parameter_mismatch_matrix", []) if m.get("mismatch_detected")]
    gaps = audit.get("completeness_audit", {}).get("gaps", [])
    lines = [
        f"# Reproduction Workspace Inspection — `{audit.get('case_id') or 'NO_CASE_ID'}`",
        "",
        f"- Status: `{audit.get('status')}` | Input Dir: `{audit.get('input_dir')}` | Case File: `{audit.get('case_file') or 'missing'}`",
        f"- Python: `{env['python_version']}` | Platform: `{env['platform']}`",
        f"- Artifacts Hashed: {len(env['artifact_hashes'])} | Candidate Scripts: {len(audit['candidate_scripts'])}",
        f"- Parameter Mismatches: {len(mismatches)} | Completeness Gaps: {len(gaps)} | Missing Artifacts: {len(audit['declared_missing_artifacts'])}",
        "",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect paper reproduction workspace, completeness, parameters, & candidates.")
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
                "status": audit["status"],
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
