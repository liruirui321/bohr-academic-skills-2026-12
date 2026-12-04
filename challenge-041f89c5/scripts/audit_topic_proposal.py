#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) research topic proposal & prior-work
comparability auditor for challenge-041f89c5 (V2).

Auto-discovers /input, /app/input, ./input (never runs rglob('*') over Path.cwd()),
tolerates missing case.json, extracts prior works, constraints, and comparability gaps.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}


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
                d = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(d, dict):
                    return d, p.relative_to(input_dir).as_posix()
            except json.JSONDecodeError:
                pass
    return {}, ""


def extract_pdf_preview(pdf_path: Path, max_chars: int = 1600) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        return {"tool": "none", "text_preview": "", "warning": "pdftotext_unavailable"}
    try:
        proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=15, check=False)
        txt = proc.stdout.strip()
        return {"tool": "pdftotext", "text_preview": txt[:max_chars], "needs_ocr": len(re.sub(r"\s+", "", txt)) < 40}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"tool": "pdftotext", "text_preview": "", "warning": str(exc)}


def normalize_prior_work(raw: dict[str, Any], idx: int, source_file: str) -> dict[str, Any]:
    wid = str(raw.get("work_id") or raw.get("ref_id") or raw.get("id") or f"PW-{idx:03d}")
    return {
        "work_id": wid,
        "title": str(raw.get("title") or raw.get("paper_title") or "").strip(),
        "year": raw.get("year") or raw.get("pub_year"),
        "task": str(raw.get("task") or raw.get("domain") or "").strip(),
        "method": str(raw.get("method") or raw.get("approach") or "").strip(),
        "dataset": str(raw.get("dataset") or raw.get("data") or "").strip(),
        "evaluation_metric": str(raw.get("evaluation_metric") or raw.get("metric") or "").strip(),
        "key_finding": str(raw.get("key_finding") or raw.get("finding") or raw.get("conclusion") or "").strip(),
        "source_file": source_file,
    }


def extract_prior_works(obj: Any, source_file: str) -> list[dict[str, Any]]:
    works: list[dict[str, Any]] = []
    if isinstance(obj, list):
        for i, item in enumerate(obj, 1):
            if isinstance(item, dict) and any(k in item for k in ("title", "work_id", "method", "key_finding", "id")):
                works.append(normalize_prior_work(item, i, source_file))
    elif isinstance(obj, dict):
        for k in ("prior_works", "related_works", "references", "records", "studies", "literature"):
            arr = obj.get(k)
            if isinstance(arr, list):
                for i, item in enumerate(arr, 1):
                    if isinstance(item, dict):
                        works.append(normalize_prior_work(item, len(works) + i, source_file))
    return works


def audit_proposal(input_dir: Path, allow_recursive: bool = False) -> dict[str, Any]:
    case_data, case_file = load_case_data(input_dir)
    task_path = input_dir / "task.md"
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    file_inventory: list[dict[str, Any]] = []
    prior_works: list[dict[str, Any]] = extract_prior_works(case_data, case_file or "case.json")
    pdf_previews: list[dict[str, Any]] = []
    proposal_texts: list[str] = []

    if input_dir.exists():
        it = sorted(input_dir.rglob("*")) if allow_recursive else sorted(input_dir.iterdir())
        for p in it:
            if not p.is_file() or any(part in SKIP_DIRS for part in p.parts):
                continue
            rel = p.relative_to(input_dir).as_posix()
            sha = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
            file_inventory.append({"path": rel, "size_bytes": p.stat().st_size, "sha256_prefix": sha})
            if rel in (case_file, "task.md"):
                continue
            suf = p.suffix.lower()
            if suf == ".json":
                try:
                    prior_works.extend(extract_prior_works(json.loads(p.read_text(encoding="utf-8", errors="replace")), rel))
                except json.JSONDecodeError:
                    pass
            elif suf in (".csv", ".tsv"):
                delim = "\t" if suf == ".tsv" else ","
                with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                    for i, row in enumerate(csv.DictReader(fh, delimiter=delim), 1):
                        prior_works.append(normalize_prior_work(dict(row), len(prior_works) + i, rel))
            elif suf in (".md", ".txt"):
                proposal_texts.append(p.read_text(encoding="utf-8", errors="replace")[:2000])
            elif suf == ".pdf":
                prev = extract_pdf_preview(p)
                prev["path"] = rel
                pdf_previews.append(prev)

    proposal = case_data.get("proposal") or case_data.get("topic") or ("\n".join(proposal_texts)[:1500] if proposal_texts else "")

    return {
        "input_dir": str(input_dir),
        "case_file": case_file or None,
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:600],
        "proposal_summary": proposal,
        "declared_constraints": case_data.get("constraints") or case_data.get("resources") or {},
        "corpus_boundary": "local_bounded_sources",
        "file_inventory": file_inventory,
        "pdf_previews": pdf_previews,
        "prior_work_count": len(prior_works),
        "prior_works": prior_works,
    }


def render_markdown(aud: dict[str, Any]) -> str:
    lines = [
        f"# Topic Proposal & Prior-Work Audit — `{aud.get('case_id') or 'NO_CASE_ID'}`",
        "",
        f"- Corpus Boundary: `{aud['corpus_boundary']}`",
        f"- Files Discovered: {len(aud['file_inventory'])} | Prior Works Extracted: {aud['prior_work_count']}",
        "",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit topic proposal and prior-work matrix (V2).")
    parser.add_argument("--input-dir", default="", help="Auto-discovers /input, /app/input, ./input if omitted.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--out", default="/app/work/topic_audit.json")
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    aud = audit_proposal(in_dir, allow_recursive=allow_rec)
    out_path = Path(args.out)
    if args.out == "/app/work/topic_audit.json" and not Path("/app").exists():
        out_path = Path.cwd() / "work" / "topic_audit.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(aud, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(aud), encoding="utf-8")
    print(json.dumps({"case_id": aud["case_id"], "prior_works": aud["prior_work_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
