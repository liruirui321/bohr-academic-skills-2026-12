#!/usr/bin/env python3
"""Shared dotfile-safe discovery, JSON IO, and output-contract helpers for challenge-7c37626c."""

from __future__ import annotations
import json, os, re
from pathlib import Path
from typing import Any

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}
IMPLICIT_DIRS = ("/input", "/app/input", "./input", "./materials", ".")


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def norm_cmp(text: str) -> str:
    return norm_ws(text).lower()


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


def discover_input_dir(explicit: Path | None = None, case_json: Path | None = None) -> Path:
    if explicit is not None and explicit.is_dir():
        return explicit
    if case_json is not None and case_json.parent.is_dir() and (case_json.exists() or has_visible_entries(case_json.parent)):
        return case_json.parent
    return next((Path(r) for r in IMPLICIT_DIRS if has_visible_entries(Path(r))), Path("."))


def discover_case_json(explicit: Path | None = None, input_dir: Path | None = None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    return next((d / n for d in [x for x in (input_dir, *(Path(r) for r in IMPLICIT_DIRS)) if x] for n in ("case.json", "input.json") if (d / n).is_file()), None)


def discover_work_file(explicit: Path | None, rel_path: str) -> Path | None:
    return (explicit if explicit.exists() else None) if explicit is not None else next((c for c in (Path("/app/work") / rel_path, Path("work") / rel_path, Path(rel_path)) if c.is_file()), None)


def discover_out_dir(explicit: Path | None = None) -> Path:
    if explicit is not None:
        return explicit
    return next((c for c in (Path("/app/output"), Path("output")) if (c / "result.json").exists()), Path("/app/output") if (Path("/app/output").is_dir() or (Path("/app").is_dir() and os.access("/app", os.W_OK))) else Path("output"))


def default_work_dir() -> Path:
    return Path("/app/work") if (Path("/app/work").is_dir() or (Path("/app").is_dir() and os.access("/app", os.W_OK))) else Path("work")


def load_json_safe(path: Path | None) -> tuple[Any, str | None]:
    if path is None or not path.is_file():
        return None, f"Missing file: {path}"
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace")), None
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"Invalid JSON in {path}: {exc}"


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def apply_output_contract(payload: dict[str, Any], contract: Any, out_dir: Path) -> dict[str, Any]:
    res_obj = payload.get("result", {})
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if fname in ("case_id", "result.json", "result_json"):
                continue
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                if (rel := str(spec["value"])) != "result.json": write_json(out_dir / rel, payload)
            elif fname not in payload:
                payload[fname] = res_obj if fname == "deliverable" else (res_obj.get(fname, payload.get("status_reason", "")) if isinstance(res_obj, dict) else payload.get("status_reason", ""))
    elif isinstance(contract, list):
        for fname in contract:
            if isinstance(fname, str) and fname not in payload and fname not in ("result.json", "result_json"):
                payload[fname] = res_obj.get(fname, res_obj) if isinstance(res_obj, dict) else res_obj
    return payload
