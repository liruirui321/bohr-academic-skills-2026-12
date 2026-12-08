#!/usr/bin/env python3
"""Shared path-discovery and normalization helpers for challenge-e7598a44."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

IMPLICIT_INPUT_DIRS = ("/input", "/app/input", "./input", "./materials", ".")


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def _has_non_hidden_files(cand: Path) -> bool:
    try:
        return cand.is_dir() and any(not p.name.startswith(".") for p in cand.iterdir())
    except OSError:
        return False


def discover_input_dir(explicit: str | Path | None = None, case_json: str | Path | None = None) -> Path:
    """Resolve input directory across [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]."""
    if explicit is not None and str(explicit).strip():
        p = Path(str(explicit).strip())
        if p.is_dir():
            return p
    if case_json is not None and str(case_json).strip():
        cj = Path(str(case_json).strip())
        if cj.parent.is_dir() and (cj.exists() or _has_non_hidden_files(cj.parent)):
            return cj.parent
    for raw in IMPLICIT_INPUT_DIRS:
        cand = Path(raw)
        if _has_non_hidden_files(cand):
            return cand
    return Path(".")


def discover_case_json(explicit_case: str | Path | None = None, explicit_input: str | Path | None = None) -> Path:
    """Resolve case.json path, skipping empty implicit dirs cleanly."""
    if explicit_case is not None and str(explicit_case).strip():
        return Path(str(explicit_case).strip())
    in_dir = discover_input_dir(explicit=explicit_input)
    if (in_dir / "case.json").exists():
        return in_dir / "case.json"
    for raw in IMPLICIT_INPUT_DIRS:
        cand = Path(raw)
        if _has_non_hidden_files(cand) and (cand / "case.json").exists():
            return cand / "case.json"
    return in_dir / "case.json"


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
