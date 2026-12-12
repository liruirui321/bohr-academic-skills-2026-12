#!/usr/bin/env python3
"""Shared dotfile-safe discovery, JSON IO, and output-contract helpers for challenge-da62e8d4."""

from __future__ import annotations
import json, math, os, re
from pathlib import Path
from typing import Any

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}
IMPLICIT_DIRS = ("/input", "/app/input", "./input", "./materials", ".")


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def has_visible_entries(cand: Path) -> bool:
    try:
        return cand.is_dir() and any(not p.name.startswith(".") and p.name not in SKIP_DIRS for p in cand.iterdir())
    except OSError:
        return False


def iter_visible_files(root: Path, recursive: bool = True) -> list[Path]:
    if not root.is_dir():
        return []
    it = sorted(root.rglob("*")) if recursive else sorted(root.iterdir())
    return [p for p in it if p.is_file() and not p.is_symlink() and not any(part.startswith(".") or part in SKIP_DIRS for part in p.relative_to(root).parts)]


def discover_input_dir(explicit: str | Path = "", case_json: str | Path = "") -> tuple[Path, bool]:
    if explicit and (ep := Path(explicit)).is_dir():
        return ep, True
    if case_json and (cp := Path(case_json)).exists():
        return cp.resolve().parent, True
    for raw in ("/input", "/app/input", "./input", "./materials"):
        if has_visible_entries(cand := Path(raw)):
            return cand, True
    return Path.cwd(), False


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    if explicit and Path(explicit).is_file():
        return Path(explicit)
    for d in [x for x in (input_dir, *(Path(r) for r in IMPLICIT_DIRS)) if x and x.is_dir()]:
        for name in ("case.json", "input.json"):
            if (d / name).is_file():
                return d / name
    return None


def discover_work_file(explicit: str, rel_path: str) -> Path | None:
    if explicit and Path(explicit).is_file():
        return Path(explicit)
    return next((c for c in (Path("/app/work") / rel_path, Path.cwd() / "work" / rel_path, Path(rel_path)) if c.is_file()), None)


def discover_out_dir(explicit: str = "") -> Path:
    if explicit:
        return Path(explicit)
    return next((c for c in (Path("/app/output"), Path.cwd() / "output") if (c / "result.json").exists()), Path("/app/output") if Path("/app").is_dir() and os.access("/app", os.W_OK) else Path.cwd() / "output")


def load_json_safe(path: Path | None) -> tuple[Any, str | None]:
    if path is None or not path.is_file():
        return None, f"Missing file: {path}"
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace")), None
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"Invalid JSON in {path}: {exc}"


def sanitize_json(obj: Any) -> Any:
    if isinstance(obj, float):
        if math.isnan(obj): return "nan"
        if math.isinf(obj): return "inf" if obj > 0 else "-inf"
        return obj
    if isinstance(obj, dict): return {k: sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)): return [sanitize_json(v) for v in obj]
    return obj


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sanitize_json(data), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def apply_output_contract(payload: dict[str, Any], contract: Any, out_dir: Path) -> dict[str, Any]:
    res_obj = payload.get("result", {})
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if fname in ("case_id", "result.json", "result_json"):
                continue
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                if (rel := str(spec["value"])) != "result.json":
                    if rel.endswith(".json"):
                        write_json(out_dir / rel, payload)
                    else:
                        write_json(out_dir / rel, res_obj)
            elif fname not in payload:
                if isinstance(res_obj, dict) and fname in res_obj:
                    payload[fname] = res_obj[fname]
                elif fname == "deliverable":
                    payload[fname] = res_obj
                elif fname in ("sources", "evidence_map"):
                    payload[fname] = payload.get("evidence", [])
                else:
                    payload[fname] = payload.get("status_reason", "")
    elif isinstance(contract, list):
        for fname in contract:
            if isinstance(fname, str) and fname not in payload and fname not in ("result.json", "result_json"):
                payload[fname] = res_obj.get(fname, res_obj) if isinstance(res_obj, dict) else res_obj
    return payload
