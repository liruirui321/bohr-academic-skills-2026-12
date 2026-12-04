#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) paper reproduction workspace inspector &
safe candidate numerical runner for challenge-da62e8d4.

Captures runtime environment snapshot, file SHA-256 inventory, paper targets &
pre-registered tolerances, missing artifact declarations, and (when --exec-candidates
is supplied) runs candidate Python implementations safely under timeout.
"""

from __future__ import annotations

import argparse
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


def capture_environment() -> dict[str, Any]:
    return {
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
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


def inspect_workspace(input_dir: Path, exec_candidates: bool, timeout_sec: int, work_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    artifact_hashes: dict[str, str] = {}
    candidate_scripts: list[Path] = []
    pdf_previews: list[dict[str, Any]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        artifact_hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        if p.suffix.lower() == ".py" and "test_" not in p.name:
            candidate_scripts.append(p)
        elif p.suffix.lower() == ".pdf":
            prev = extract_pdf_preview(p)
            prev["path"] = rel
            pdf_previews.append(prev)

    execution_records: list[dict[str, Any]] = []
    if exec_candidates and candidate_scripts:
        work_dir.mkdir(parents=True, exist_ok=True)
        for sp in candidate_scripts:
            execution_records.append(run_candidate(sp, work_dir, timeout_sec))

    return {
        "case_id": case_data.get("case_id", ""),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:600],
        "environment_snapshot": {**capture_environment(), "artifact_hashes": artifact_hashes},
        "candidate_scripts": [p.relative_to(input_dir).as_posix() for p in candidate_scripts],
        "pdf_previews": pdf_previews,
        "declared_missing_artifacts": case_data.get("missing_artifacts", []),
        "target_metrics": case_data.get("target_metrics", case_data.get("metrics", {})),
        "tolerances": case_data.get("tolerances", {}),
        "execution_records": execution_records,
    }


def render_markdown(audit: dict[str, Any]) -> str:
    env = audit["environment_snapshot"]
    lines = [
        f"# Reproduction Workspace Inspection — `{audit.get('case_id', 'UNKNOWN')}`",
        "",
        f"- Python: `{env['python_version']}` | Platform: `{env['platform']}`",
        f"- Artifacts Hashed: {len(env['artifact_hashes'])} | Candidate Scripts: {len(audit['candidate_scripts'])}",
        f"- Missing Artifacts Declared: {len(audit['declared_missing_artifacts'])}",
        f"- Candidate Executions Run: {len(audit['execution_records'])}",
        "",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect paper reproduction workspace & optionally run candidates.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    parser.add_argument("--exec-candidates", action="store_true")
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--work-dir", default="/app/work")
    args = parser.parse_args()

    audit = inspect_workspace(Path(args.input_dir), args.exec_candidates, args.timeout, Path(args.work_dir))
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(audit), encoding="utf-8")
    print(json.dumps({"case_id": audit["case_id"], "candidates": len(audit["candidate_scripts"]), "executed": len(audit["execution_records"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
