#!/usr/bin/env python3
"""
Zero-dependency paper reproduction workspace inspector, AST/config parameter & seed extractor,
completeness auditor, and bounded-runtime candidate runner for challenge-da62e8d4.
"""

from __future__ import annotations
import argparse, ast, hashlib, json, os, platform, re, shutil, subprocess, sys, time
from pathlib import Path
from typing import Any
from repro_common import discover_input_dir, iter_visible_files, load_json_safe, write_json

HELPER_FILENAMES = {"utils.py", "util.py", "helpers.py", "helper.py", "common.py", "config.py", "constants.py", "models.py", "__init__.py", "setup.py", "conftest.py"}
SPLIT_PARAM_RE = re.compile(r"^(?:split|train_split|val_split|test_split|train_ratio|val_ratio|test_ratio|split_ratio)$", re.I)
PARAM_HINT_RE = re.compile(r"(?:lr|learning_rate|alpha|beta|gamma|lambda|reg|seed|epochs?|batch|tol|eps|max_iter|n_estimators|depth|k|tau|threshold|split|dropout|momentum|dt|dx|n_steps|step_size)", re.I)
KV_LINE_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_.-]*)\s*[:=]\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?|nan|inf|-inf)\s*$", re.I)


def load_case_data(input_dir: Path) -> tuple[dict[str, Any], str, list[str]]:
    warnings, seen = [], set()
    for cand in [input_dir / "case.json", input_dir / "input.json", *sorted(input_dir.glob("*case*.json"))]:
        if cand.is_file() and (rc := cand.resolve()) not in seen:
            seen.add(rc)
            data, err = load_json_safe(cand)
            if err: warnings.append(err)
            elif isinstance(data, dict): return data, cand.relative_to(input_dir).as_posix(), warnings
            else: warnings.append(f"{cand.name}: root is not a JSON object")
    return {}, "", warnings


def extract_pdf_preview(pdf_path: Path, max_chars: int = 2400) -> dict[str, Any]:
    if not (pdftotext := shutil.which("pdftotext")):
        return {"tool": "none", "text_preview": "", "warning": "pdftotext_unavailable"}
    try:
        pr = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=15, check=False)
        txt = pr.stdout.strip()
        return {"tool": "pdftotext", "text_preview": txt[:max_chars], "needs_ocr": len(re.sub(r"\s+", "", txt)) < 40}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"tool": "pdftotext", "text_preview": "", "warning": str(exc)}


def _lit(node: ast.AST) -> Any:
    try:
        val = ast.literal_eval(node)
        if isinstance(val, (int, float, str, bool)) or val is None: return val
        if isinstance(val, (list, tuple)) and len(val) <= 16 and all(isinstance(x, (int, float, str, bool)) for x in val): return list(val)
    except (ValueError, TypeError):
        pass
    return None


def _is_runnable_candidate(script_path: Path) -> bool:
    if script_path.name.lower() in HELPER_FILENAMES or "test_" in script_path.name:
        return False
    try:
        tree = ast.parse(script_path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return True
    for stmt in tree.body:
        if isinstance(stmt, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Assign, ast.AnnAssign, ast.Pass)): continue
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str): continue
        return True
    return False


def extract_python_params(script_path: Path, rel_path: str, known_names: set[str] | None = None) -> list[dict[str, Any]]:
    params, known = [], {k.lower() for k in (known_names or set())}
    try: tree = ast.parse(script_path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError: return params
    def _want(name: str) -> bool: return bool(PARAM_HINT_RE.search(name) or SPLIT_PARAM_RE.match(name) or name.lower() in known)
    def _rec(name: str, val: Any, kind: str, node: ast.AST) -> None:
        params.append({"name": name, "code_value": val, "kind": kind, "script": script_path.name, "source_locator": f"{rel_path}#L{getattr(node, 'lineno', 1)}"})

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            if isinstance(node.value, ast.Dict):
                for kn, vn in zip(node.value.keys, node.value.values):
                    if isinstance(kv := (_lit(kn) if kn else None), str) and (vv := _lit(vn)) is not None and _want(kv): _rec(kv, vv, "dict_literal", node)
            if (val := _lit(node.value)) is not None:
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and _want(tgt.id): _rec(tgt.id, val, "assignment", node)
        elif isinstance(node, ast.FunctionDef) and node.args.defaults:
            for a, d in zip(node.args.args[-len(node.args.defaults) :], node.args.defaults):
                if (val := _lit(d)) is not None and _want(a.arg): _rec(a.arg, val, f"def_default:{node.name}", node)
        elif isinstance(node, ast.Call):
            fn = node.func.attr if isinstance(node.func, ast.Attribute) else (node.func.id if isinstance(node.func, ast.Name) else "")
            if fn == "add_argument" and node.args and isinstance(arg_s := _lit(node.args[0]), str) and _want(pname := arg_s.lstrip("-").replace("-", "_")):
                for kw in node.keywords:
                    if kw.arg == "default" and (dv := _lit(kw.value)) is not None: _rec(pname, dv, "argparse_default", node)
            elif fn in ("seed", "manual_seed") and node.args and isinstance(sv := _lit(node.args[0]), int):
                _rec("seed", sv, f"seed_call:{fn}", node)
    return params


def extract_config_params(path: Path, rel_path: str) -> tuple[list[dict[str, Any]], list[str]]:
    params, warnings, suf = [], [], path.suffix.lower()
    if suf == ".json":
        obj, err = load_json_safe(path)
        if err:
            return params, [err]
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, (int, float, str, bool)) and PARAM_HINT_RE.search(str(k)):
                    params.append({"name": str(k), "config_value": v, "source_locator": f"{rel_path}#{k}"})
                elif k in ("hyperparameters", "params", "config", "paper_params") and isinstance(v, dict):
                    params.extend({"name": str(pk), "config_value": pv, "source_locator": f"{rel_path}#{k}.{pk}"} for pk, pv in v.items() if isinstance(pv, (int, float, str, bool, list)))
    elif suf in (".yaml", ".yml", ".toml", ".ini", ".cfg"):
        for ln_no, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if (m := re.match(r"^\s*([A-Za-z_][A-Za-z0-9_.-]*)\s*[:=]\s*([^\s#]+)", line)) and PARAM_HINT_RE.search(m.group(1)):
                raw_v = m.group(2).strip("'\"")
                try: val: Any = float(raw_v) if "." in raw_v or "e" in raw_v.lower() else int(raw_v)
                except ValueError: val = raw_v
                params.append({"name": m.group(1), "config_value": val, "source_locator": f"{rel_path}#L{ln_no}"})
    return params, warnings


def _extract_paper_params(case_data: dict[str, Any], code_params: list[dict[str, Any]] | None = None, config_params: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    pp: dict[str, Any] = {}
    for key in ("paper_parameters", "hyperparameters", "parameters", "params"):
        if isinstance(case_data.get(key), dict): pp.update(case_data[key])
    if isinstance(splits := case_data.get("dataset_splits") or case_data.get("data_split"), dict):
        used = {p["name"] for p in (code_params or []) + (config_params or []) if SPLIT_PARAM_RE.match(p.get("name", ""))}
        if isinstance(tv := splits.get("train"), (int, float)):
            if matched := [n for n in used if n.lower() in ("split", "train_split", "train_ratio", "split_ratio")]:
                for mk in matched: pp.setdefault(mk, tv)
            elif "split" not in pp and "train_split" not in pp:
                pp["train_split"] = tv
        for sk in ("val", "test"):
            if isinstance(splits.get(sk), (int, float)) and f"{sk}_split" in used:
                pp.setdefault(f"{sk}_split", splits[sk])
    return pp


def _extract_target_metrics(case_data: dict[str, Any]) -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    raw_targets = next((case_data[k] for k in ("target_metrics", "claimed_metrics", "paper_metrics", "reported_metrics", "metrics") if isinstance(case_data.get(k), dict)), None)
    targets, tols = {}, {}
    raw_tols = case_data.get("tolerances", {})
    g_abs = float(raw_tols["abs_tol"]) if isinstance(raw_tols, dict) and isinstance(raw_tols.get("abs_tol"), (int, float)) else None
    g_rel = float(raw_tols["rel_tol"]) if isinstance(raw_tols, dict) and isinstance(raw_tols.get("rel_tol"), (int, float)) else None
    if isinstance(raw_tols, dict):
        for mk, tv in raw_tols.items():
            if mk not in ("abs_tol", "rel_tol"):
                if isinstance(tv, dict): tols[mk] = {k: float(v) for k, v in tv.items() if k in ("abs_tol", "rel_tol") and isinstance(v, (int, float))}
                elif isinstance(tv, (int, float)): tols[mk] = {"abs_tol": float(tv)}
    if isinstance(raw_targets, dict):
        for mk, mv in raw_targets.items():
            if isinstance(mv, (int, float)): targets[mk] = float(mv)
            elif isinstance(mv, dict):
                if isinstance(val := mv.get("value", mv.get("claimed", mv.get("target"))), (int, float)): targets[mk] = float(val)
                te = tols.setdefault(mk, {})
                for tk in ("abs_tol", "rel_tol"):
                    if isinstance(mv.get(tk), (int, float)): te[tk] = float(mv[tk])
            if mk not in tols and (g_abs is not None or g_rel is not None):
                tols[mk] = {**({"abs_tol": g_abs} if g_abs is not None else {}), **({"rel_tol": g_rel} if g_rel is not None else {})}
    return targets, tols


def build_parameter_mismatch_matrix(case_data: dict[str, Any], code_params: list[dict[str, Any]], config_params: list[dict[str, Any]]) -> list[dict[str, Any]]:
    paper_params = _extract_paper_params(case_data, code_params, config_params)
    matrix = []
    for name in sorted({str(k) for k in paper_params} | {p["name"] for p in code_params} | {p["name"] for p in config_params}):
        c_matches, cfg_matches = [p for p in code_params if p["name"] == name], [p for p in config_params if p["name"] == name]
        p_val, cfg_val = paper_params.get(name), (cfg_matches[0]["config_value"] if cfg_matches else None)
        mismatched_scripts, mismatch = [], False
        for m in c_matches:
            cv, sc = m["code_value"], m.get("script") or Path(m.get("source_locator", "").split("#")[0]).name
            if (p_val is not None and str(cv) != str(p_val)) or (p_val is None and cfg_val is not None and str(cv) != str(cfg_val)):
                mismatch = True
                if sc and sc not in mismatched_scripts: mismatched_scripts.append(sc)
        if len({str(m["code_value"]) for m in c_matches}) > 1: mismatch = True
        prov = "conflict_unresolved" if mismatch else ("explicit_in_paper" if p_val is not None else ("inferred_from_code" if c_matches else "default_fallback"))
        matrix.append({"name": name, "paper_value": p_val, "config_value": cfg_val, "code_values": c_matches, "mismatched_scripts": mismatched_scripts, "is_split_param": bool(SPLIT_PARAM_RE.match(name)), "provenance": prov, "mismatch_detected": mismatch})
    return matrix


def build_completeness_audit(case_data: dict[str, Any], env_snap: dict[str, Any], candidate_scripts: list[Path], execution_records: list[dict[str, Any]], code_params: list[dict[str, Any]], config_params: list[dict[str, Any]], mismatch_matrix: list[dict[str, Any]], all_files: list[str]) -> dict[str, Any]:
    missing_declared = [str(x) for x in (case_data.get("missing_artifacts") or [])]
    paper_params = _extract_paper_params(case_data, code_params, config_params)
    gaps, exec_by_script = [], {r.get("script"): r for r in execution_records if isinstance(r, dict)}
    seed_in_paper = any(k in paper_params for k in ("seed", "random_seed", "seeds"))
    per_script_seed, scripts_missing_seed = {}, []
    for sp in candidate_scripts:
        sname = sp.name
        pj = exec_by_script.get(sname, {}).get("parsed_json")
        seeded = any(p.get("script") == sname and p["name"] in ("seed", "random_seed", "seeds") for p in code_params) or (isinstance(pj, dict) and any(k in pj for k in ("seed", "seeds", "runs", "per_seed")))
        per_script_seed[sname] = seeded
        if not seeded: scripts_missing_seed.append(sname)

    if not candidate_scripts:
        seeds_ok = seed_in_paper
        if not seeds_ok: gaps.append({"gap_type": "missing_seed", "detail": "No random seed specified in paper parameters or candidate scripts."})
    else:
        seeds_ok = (len(scripts_missing_seed) == 0) and (seed_in_paper or bool(per_script_seed))
        if scripts_missing_seed: gaps.append({"gap_type": "missing_seed", "scripts": scripts_missing_seed, "detail": f"Candidate script(s) omitted random seed specification: {scripts_missing_seed}"})
        elif not seed_in_paper: gaps.append({"gap_type": "missing_seed", "detail": "Paper specification omitted random seed."})

    req_hparams = case_data.get("required_hyperparameters") or list(paper_params.keys())
    missing_hparams = [h for h in req_hparams if paper_params.get(h) is None]
    unresolved_hparams = [m["name"] for m in mismatch_matrix if m.get("mismatch_detected")]
    if missing_hparams: gaps.append({"gap_type": "missing_hyperparameter", "detail": f"Required hyperparameters absent from paper specification: {missing_hparams}"})

    exp_env, env_drift = case_data.get("expected_environment") or case_data.get("hardware_specs") or {}, []
    if isinstance(exp_env, dict):
        if exp_env.get("python_major_minor") and not env_snap["python_version"].startswith(str(exp_env["python_major_minor"])):
            env_drift.append(f"python expected {exp_env['python_major_minor']}, got {env_snap['python_version']}")
        if exp_env.get("gpu_required") is True: env_drift.append("paper requires GPU/CUDA; running CPU-only stdlib audit")
    if env_drift: gaps.append({"gap_type": "environment_or_dependency_drift", "detail": "; ".join(env_drift)})

    split_spec = case_data.get("dataset_splits") or case_data.get("data_split")
    has_data = any(f.endswith((".csv", ".tsv", ".jsonl", ".parquet", ".npz")) for f in all_files)
    missing_ds = any("data" in m.lower() or "pmlb" in m.lower() for m in missing_declared)
    split_mm = [m["name"] for m in mismatch_matrix if m.get("mismatch_detected") and m.get("is_split_param")]
    if missing_ds or (not split_spec and not has_data and any("split" in m.lower() for m in missing_declared)):
        gaps.append({"gap_type": "missing_dataset", "detail": "Original dataset or split specification absent from local workspace."})
    if split_mm: gaps.append({"gap_type": "data_split_or_preprocessing_diff", "detail": f"Split ratio mismatch detected for: {split_mm}"})

    missing_code = (not candidate_scripts) or any("code" in m.lower() or "repo" in m.lower() or "eval" in m.lower() for m in missing_declared)
    if not candidate_scripts: gaps.append({"gap_type": "missing_code", "detail": "No runnable candidate/evaluation Python scripts discovered in workspace."})
    return {
        "seeds_specified": seeds_ok, "per_script_seed_status": per_script_seed, "scripts_missing_seed": scripts_missing_seed,
        "hyperparameters_complete": not missing_hparams, "unresolved_hyperparameter_conflicts": unresolved_hparams,
        "hardware_env_checked": True, "environment_drift": env_drift, "dataset_splits_documented": bool(split_spec or has_data),
        "split_mismatches": split_mm, "evaluation_scripts_present": bool(candidate_scripts), "missing_code_flagged": missing_code, "gaps": gaps,
    }


def _parse_stdout_metrics(stdout: str) -> dict[str, Any] | None:
    for line in reversed(stdout.strip().splitlines()):
        s = line.strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                if isinstance(obj := json.loads(s), dict): return obj
            except json.JSONDecodeError: pass
    if stdout.strip().startswith("{"):
        try:
            if isinstance(obj := json.loads(stdout.strip()), dict): return obj
        except json.JSONDecodeError: pass
    kv: dict[str, Any] = {}
    for line in stdout.splitlines():
        if m := KV_LINE_RE.match(line):
            raw_v = m.group(2).lower()
            kv[m.group(1)] = raw_v if (raw_v == "nan" or "inf" in raw_v) else float(m.group(2))
    return kv or None


def run_candidate(script_path: Path, work_dir: Path, timeout_sec: int) -> dict[str, Any]:
    bounded, resolved_sp = min(max(1, int(timeout_sec)), 30), script_path.resolve()
    start = time.monotonic()
    try:
        proc = subprocess.run([sys.executable, "-B", str(resolved_sp)], cwd=str(work_dir), capture_output=True, text=True, timeout=bounded, check=False)
        return {
            "script": script_path.name, "command": f"python3 -B {resolved_sp}", "exit_code": proc.returncode,
            "timed_out": False, "duration_sec": round(time.monotonic() - start, 4),
            "stdout_tail": proc.stdout[-1200:], "stderr_tail": proc.stderr[-800:], "parsed_json": _parse_stdout_metrics(proc.stdout),
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "script": script_path.name, "command": f"python3 -B {resolved_sp}", "exit_code": -1, "timed_out": True, "duration_sec": bounded,
            "stdout_tail": (exc.stdout or "")[-800:] if isinstance(exc.stdout, str) else "", "stderr_tail": (exc.stderr or "")[-800:] if isinstance(exc.stderr, str) else "", "parsed_json": None,
        }


def inspect_workspace(input_dir: Path, exec_candidates: bool, timeout_sec: int, work_dir: Path, allow_recursive: bool = True) -> dict[str, Any]:
    case_data, case_file, parse_warnings = load_case_data(input_dir)
    task_text = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").is_file() else ""
    known_names = set(_extract_paper_params(case_data).keys())
    artifact_hashes, all_files, candidate_scripts, skipped_helpers, pdf_previews, code_params, config_params = {}, [], [], [], [], [], []

    for p in iter_visible_files(input_dir, recursive=allow_recursive):
        rel, suf = p.relative_to(input_dir).as_posix(), p.suffix.lower()
        all_files.append(rel); artifact_hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        if suf == ".py" and "test_" not in p.name:
            if _is_runnable_candidate(p):
                candidate_scripts.append(p); code_params.extend(extract_python_params(p, rel, known_names))
            else: skipped_helpers.append(rel)
        elif suf in (".json", ".yaml", ".yml", ".toml", ".ini", ".cfg") and rel not in (case_file, "case.json", "input.json"):
            cp, cw = extract_config_params(p, rel)
            config_params.extend(cp); parse_warnings.extend(cw)
        elif suf == ".pdf":
            prev = extract_pdf_preview(p); prev["path"] = rel; pdf_previews.append(prev)

    execution_records = []
    if exec_candidates and candidate_scripts:
        work_dir.mkdir(parents=True, exist_ok=True)
        execution_records = [run_candidate(sp, work_dir, timeout_sec) for sp in candidate_scripts]

    env_snap = {"python_version": sys.version.split()[0], "platform": platform.platform(), "machine": platform.machine(), "cpu_count": os.cpu_count(), "artifact_hashes": artifact_hashes}
    mismatch_matrix = build_parameter_mismatch_matrix(case_data, code_params, config_params)
    completeness = build_completeness_audit(case_data, env_snap, candidate_scripts, execution_records, code_params, config_params, mismatch_matrix, all_files)
    targets, tolerances = _extract_target_metrics(case_data)
    declared_missing = list(case_data.get("missing_artifacts", []))
    has_mismatches = any(m.get("mismatch_detected") for m in mismatch_matrix)
    status = "cannot_determine" if (not candidate_scripts or not targets) else ("partial" if (declared_missing or completeness["gaps"] or has_mismatches or any(r.get("exit_code") != 0 for r in execution_records)) else "success")

    return {
        "input_dir": str(input_dir), "case_file": case_file or None, "case_id": str(case_data.get("case_id", "")), "status": status,
        "output_contract": case_data.get("output_contract", {}), "task_excerpt": task_text[:800], "parse_warnings": parse_warnings,
        "environment_snapshot": env_snap, "candidate_scripts": [p.relative_to(input_dir).as_posix() for p in candidate_scripts],
        "skipped_helper_modules": skipped_helpers, "pdf_previews": pdf_previews, "declared_missing_artifacts": declared_missing,
        "dataset_splits": case_data.get("dataset_splits", {}), "target_metrics": targets, "tolerances": tolerances,
        "code_parameter_candidates": code_params, "config_parameter_candidates": config_params,
        "parameter_mismatch_matrix": mismatch_matrix, "completeness_audit": completeness, "execution_records": execution_records,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect paper reproduction workspace, completeness, parameters, & candidates.")
    ap.add_argument("--input-dir", default=""); ap.add_argument("--case-json", default=""); ap.add_argument("--out", default="/app/work/repro_audit.json")
    ap.add_argument("--md-out", default=""); ap.add_argument("--exec-candidates", action="store_true", default=True)
    ap.add_argument("--no-exec", action="store_true"); ap.add_argument("--timeout", type=int, default=15); ap.add_argument("--work-dir", default="/app/work")
    args = ap.parse_args()
    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    work_dir = Path.cwd() / "work" if (args.work_dir == "/app/work" and not Path("/app").exists()) else Path(args.work_dir)
    out_path = work_dir / "repro_audit.json" if (args.out == "/app/work/repro_audit.json" and not Path("/app").exists()) else Path(args.out)
    audit = inspect_workspace(in_dir, not args.no_exec, args.timeout, work_dir, allow_recursive=allow_rec)
    write_json(out_path, audit)
    if args.md_out:
        env = audit["environment_snapshot"]
        md = [f"# Reproduction Workspace Inspection — `{audit.get('case_id') or 'NO_CASE_ID'}`", f"- Status: `{audit['status']}` | Python: `{env['python_version']}` | Candidates: {len(audit['candidate_scripts'])} | Gaps: {len(audit['completeness_audit']['gaps'])}"]
        Path(args.md_out).parent.mkdir(parents=True, exist_ok=True); Path(args.md_out).write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps({"case_id": audit["case_id"], "status": audit["status"], "candidates": len(audit["candidate_scripts"]), "executed": len(audit["execution_records"]), "param_mismatches": sum(1 for m in audit["parameter_mismatch_matrix"] if m["mismatch_detected"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
