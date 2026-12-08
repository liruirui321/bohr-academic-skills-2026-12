#!/usr/bin/env python3
"""Shared path-discovery, text-normalization, and regex helpers for challenge-20870c35."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

IMPLICIT_INPUT_DIRS = ("/input", "/app/input", "./input", "./materials", ".")

FIG_REF_RE = re.compile(r"\b(?:Fig(?:ure)?\.?\s*S?\d+[A-Za-z]?|Table\s*S?\d+[A-Za-z]?|Eq\.?\s*\(?\d+\)?)\b", re.I)
FIG_TABLE_RE = re.compile(r"\b(Fig(?:ure)?\.?\s*S?\d+[A-Za-z]?|Table\s*S?\d+[A-Za-z]?)\b", re.I)
METRIC_RE = re.compile(
    r"(?:95%\s*CI\s*[:：]?\s*\[?\s*-?\d+(?:\.\d+)?\s*(?:[-–~,]|to)\s*-?\d+(?:\.\d+)?%?\]?|"
    r"\b(?:HR|OR|RR|R²|R2|F1|AUC|n|N|r|P|p)\s*[=<>≤≥:]\s*-?\d+(?:\.\d+)?%?(?:\s*[×x]\s*10\^?-?\d+)?|"
    r"(?<![a-zA-Z0-9.])[+-]?\d+(?:,\d{3})*(?:\.\d+)?\s*(?:%|°C|\b(?:ms|μs|s|min|h|hours|days|K|nm|μm|mm|cm|mL|mg|kg|au|nodes|samples|cases|patients|x)\b|g/L\b|m/s\b))",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def _has_non_hidden_files(cand: Path) -> bool:
    try:
        return cand.is_dir() and any(not p.name.startswith(".") for p in cand.iterdir())
    except OSError:
        return False


def discover_input_dir(explicit: str | Path | None = None, case_json: str | Path | None = None) -> Path:
    """Resolve input directory safely across [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]."""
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


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
