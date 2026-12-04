#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) research topic proposal & prior-work
comparability auditor for challenge-041f89c5.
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


def extract_pdf_preview(pdf_path: Path, max_chars: int = 1200) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        return {"tool": "none", "text_preview": "", "warning": "pdftotext_unavailable"}
    try:
        proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=20, check=False)
        txt = proc.stdout.strip()
        return {"tool": "pdftotext", "text_preview": txt[:max_chars], "needs_ocr": len(re.sub(r"\s+", "", txt)) < 40}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"tool": "pdftotext", "text_preview": "", "warning": str(exc)}


def normalize_prior_work(raw: dict[str, Any], idx: int, source_file: str) -> dict[str, Any]:
    return {
        "work_id": str(raw.get("work_id") or raw.get("ref_id") or raw.get("id") or f"PW-{idx:03d}"),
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


def audit_proposal(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    file_inventory: list[dict[str, Any]] = []
    prior_works: list[dict[str, Any]] = extract_prior_works(case_data, "case.json")
    pdf_previews: list[dict[str, Any]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        sha = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        file_inventory.append({"path": rel, "size_bytes": p.stat().st_size, "sha256_prefix": sha})
        if rel in ("case.json", "task.md"):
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
        elif suf == ".pdf":
            prev = extract_pdf_preview(p)
            prev["path"] = rel
            pdf_previews.append(prev)

    return {
        "case_id": case_data.get("case_id", ""),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:600],
        "proposal_summary": case_data.get("proposal") or case_data.get("topic") or "",
        "declared_constraints": case_data.get("constraints") or case_data.get("resources") or {},
        "corpus_boundary": "local_bounded_sources",
        "file_inventory": file_inventory,
        "pdf_previews": pdf_previews,
        "prior_work_count": len(prior_works),
        "prior_works": prior_works,
    }


def render_markdown(aud: dict[str, Any]) -> str:
    lines = [
        f"# Topic Proposal & Prior-Work Audit — `{aud.get('case_id', 'UNKNOWN')}`",
        "",
        f"- Corpus Boundary: `{aud['corpus_boundary']}`",
        f"- Files Discovered: {len(aud['file_inventory'])} | Prior Works Extracted: {aud['prior_work_count']}",
        "",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit topic proposal and prior-work matrix.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    aud = audit_proposal(Path(args.input_dir))
    out_path = Path(args.out)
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
