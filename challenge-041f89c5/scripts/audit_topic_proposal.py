#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) research topic proposal & prior-work
comparability auditor for challenge-041f89c5 (V2.1).

Auto-discovers /input, /app/input, ./input (never runs rglob('*') over Path.cwd()),
tolerates missing case.json, parses structured/unstructured proposals, deduplicates
prior works across JSON/JSONL/CSV/TSV, and normalizes feasibility constraints.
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
DOI_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
WS_RE = re.compile(r"\s+")

PREREQ_ALIASES: dict[str, tuple[str, ...]] = {
    "data": ("data", "dataset", "datasets", "corpus", "data_access"),
    "compute": ("compute", "gpu", "gpus", "hardware", "compute_budget"),
    "experimental_setup": ("experimental_setup", "setup", "protocol", "evaluation_protocol", "bench_setup"),
    "time_window": ("time_window", "timeline", "schedule", "duration", "irb_timeline"),
    "team_capability": ("team_capability", "team", "personnel", "expertise", "staffing"),
}

PROPOSAL_FIELD_PATTERNS: dict[str, tuple[str, ...]] = {
    "target_subject": ("target", "target_subject", "subject", "topic"),
    "problem": ("problem", "research_question", "question"),
    "key_variables": ("variables", "key_variables"),
    "comparison_baseline": ("baseline", "comparison_baseline"),
    "method": ("method", "approach", "proposed_method"),
    "dataset": ("dataset", "data"),
    "scale": ("scale", "sample_size"),
    "expected_claim": ("hypothesis", "expected_claim", "claim"),
    "falsification_condition": ("falsification", "falsification_condition", "refutation"),
}


def norm_doi(val: Any) -> str:
    return DOI_RE.sub("", str(val or "").strip()).lower().strip()


def norm_title(val: Any) -> str:
    return WS_RE.sub(" ", NON_ALNUM_RE.sub(" ", str(val or "").lower())).strip()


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
    wid = str(raw.get("work_id") or raw.get("ref_id") or raw.get("id") or f"PW-{idx:03d}").strip()
    title = str(raw.get("title") or raw.get("paper_title") or "").strip()
    return {
        "work_id": wid,
        "title": title,
        "norm_title": norm_title(title),
        "doi": norm_doi(raw.get("doi") or raw.get("DOI")),
        "year": raw.get("year") or raw.get("pub_year"),
        "task": str(raw.get("task") or raw.get("domain") or "").strip(),
        "method": str(raw.get("method") or raw.get("approach") or "").strip(),
        "dataset": str(raw.get("dataset") or raw.get("data") or "").strip(),
        "scale": str(raw.get("scale") or raw.get("sample_size") or "").strip(),
        "evaluation_metric": str(raw.get("evaluation_metric") or raw.get("metric") or "").strip(),
        "key_finding": str(raw.get("key_finding") or raw.get("finding") or raw.get("conclusion") or "").strip(),
        "limitation": str(raw.get("limitation") or "").strip(),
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


def deduplicate_prior_works(works: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    dup_count = 0
    for w in works:
        keys = []
        if w.get("doi"):
            keys.append(f"doi:{w['doi']}")
        if w.get("norm_title"):
            keys.append(f"ty:{w['norm_title']}|{w.get('year') or ''}")
        if any(k in seen for k in keys):
            dup_count += 1
            continue
        for k in keys:
            seen.add(k)
        unique.append(w)
    return unique, dup_count


def parse_proposal_fields(proposal_raw: Any, text_blocks: list[str]) -> dict[str, str]:
    fields: dict[str, str] = {}
    if isinstance(proposal_raw, dict):
        for canonical, aliases in PROPOSAL_FIELD_PATTERNS.items():
            for a in aliases:
                v = proposal_raw.get(a)
                if v and not fields.get(canonical):
                    fields[canonical] = str(v).strip()
        if not fields.get("target_subject") and proposal_raw.get("subject"):
            fields["target_subject"] = str(proposal_raw["subject"]).strip()

    combined_text = "\n".join(text_blocks)
    for line in combined_text.splitlines():
        clean_ln = re.sub(r"[*_`]+", "", line).strip()
        m = re.match(r"^(?:[-*]\s*|\d+[.)]\s*)?([A-Za-z_ /]{3,34})\s*[:：]\s*(.+)$", clean_ln)
        if not m:
            continue
        key_norm = re.sub(r"[\s/]+", "_", m.group(1).strip().lower())
        val = m.group(2).strip()
        if not val:
            continue
        for canonical, aliases in PROPOSAL_FIELD_PATTERNS.items():
            if key_norm in aliases and not fields.get(canonical):
                fields[canonical] = val
    prop_str = str(proposal_raw or "") if isinstance(proposal_raw, str) else ""
    if not fields.get("target_subject") and (prop_str.strip() or combined_text.strip()):
        src_txt = prop_str if prop_str.strip() else combined_text
        first_sent = next((ln.lstrip("#*- ").strip() for ln in src_txt.splitlines() if len(ln.strip()) > 20), "")
        if first_sent:
            fields["target_subject"] = first_sent[:220]
    return fields


def normalize_constraints(case_data: dict[str, Any], text_blocks: list[str] | None = None) -> dict[str, Any]:
    raw_containers = []
    for k in ("constraints", "resources", "prerequisites", "feasibility", "feasibility_inputs"):
        if isinstance(case_data.get(k), dict):
            raw_containers.append(case_data[k])
    merged: dict[str, Any] = {}
    for container in raw_containers:
        for k, v in container.items():
            kl = k.strip().lower()
            target_key = next((pk for pk, aliases in PREREQ_ALIASES.items() if kl in aliases), kl)
            if target_key not in merged:
                merged[target_key] = v
    prose = "\n".join(text_blocks or [])
    if prose:
        # Infer explicit prose constraint statuses into canonical 5 prerequisite keys when not in structured JSON
        prose_rules = [
            ("data", r"\b(?:data(?:set)?|cohort|ehr\s+transfer\s+snapshots?)\b[^\n.]{0,90}\b(available|verified|accessible|staged|signed|blocked|missing|restricted)\b"),
            ("compute", r"\b(?:compute|gpus?|rtx\s*\d+|cluster|equipment|instrument)\b[^\n.]{0,90}\b(available|verified|allocated|ready|blocked|missing)\b"),
            ("experimental_setup", r"\b(?:irb|ethics(?:\s+approval)?|protocol|experimental\s+setup)\b[^\n.]{0,90}\b(blocked|pending|unapproved|missing|verified|approved|available)\b"),
            ("time_window", r"\b(?:time(?:line|_window)?|window|schedule)\b[^\n.]{0,90}\b(\d+[-\s]*(?:months?|weeks?)|available|verified|allocated|tight|insufficient)\b"),
            ("team_capability", r"\b(?:team|personnel|engineering\s+support)\b[^\n.]{0,90}\b(assumes?|assumed|available|verified|missing|lacking)\b"),
        ]
        for pk, pat in prose_rules:
            if pk not in merged:
                mp = re.search(pat, prose, re.I)
                if mp:
                    merged[pk] = mp.group(0).strip()
    return merged


def audit_proposal(input_dir: Path, allow_recursive: bool = False) -> dict[str, Any]:
    case_data, case_file = load_case_data(input_dir)
    task_path = input_dir / "task.md"
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    file_inventory: list[dict[str, Any]] = []
    raw_prior_works: list[dict[str, Any]] = extract_prior_works(case_data, case_file or "case.json")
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
                    raw_prior_works.extend(extract_prior_works(json.loads(p.read_text(encoding="utf-8", errors="replace")), rel))
                except json.JSONDecodeError:
                    pass
            elif suf == ".jsonl":
                for i, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if ln.strip():
                        try:
                            raw_prior_works.append(normalize_prior_work(json.loads(ln), len(raw_prior_works) + i, rel))
                        except json.JSONDecodeError:
                            pass
            elif suf in (".csv", ".tsv"):
                delim = "\t" if suf == ".tsv" else ","
                with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                    for i, row in enumerate(csv.DictReader(fh, delimiter=delim), 1):
                        raw_prior_works.append(normalize_prior_work(dict(row), len(raw_prior_works) + i, rel))
            elif suf in (".md", ".txt"):
                proposal_texts.append(p.read_text(encoding="utf-8", errors="replace")[:4000])
            elif suf == ".pdf":
                prev = extract_pdf_preview(p)
                prev["path"] = rel
                pdf_previews.append(prev)
                if prev.get("text_preview"):
                    proposal_texts.append(prev["text_preview"])

    prior_works, dup_removed = deduplicate_prior_works(raw_prior_works)
    proposal = (
        case_data.get("proposal")
        or case_data.get("topic")
        or ("\n".join(proposal_texts)[:2500] if proposal_texts else "")
        or (task_text[:2500] if task_text else "")
    )
    all_text_blocks = proposal_texts + ([task_text] if task_text else [])
    proposal_fields = parse_proposal_fields(proposal, all_text_blocks)

    return {
        "input_dir": str(input_dir),
        "case_file": case_file or None,
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:600],
        "proposal_summary": proposal,
        "proposal_fields": proposal_fields,
        "declared_constraints": normalize_constraints(case_data, all_text_blocks),
        "corpus_boundary": "local_bounded_sources",
        "file_inventory": file_inventory,
        "pdf_previews": pdf_previews,
        "raw_prior_work_count": len(raw_prior_works),
        "duplicates_removed": dup_removed,
        "prior_work_count": len(prior_works),
        "prior_works": prior_works,
    }


def render_markdown(aud: dict[str, Any]) -> str:
    lines = [
        f"# Topic Proposal & Prior-Work Audit — `{aud.get('case_id') or 'NO_CASE_ID'}`",
        "",
        f"- Corpus Boundary: `{aud['corpus_boundary']}`",
        f"- Files: {len(aud['file_inventory'])} | Raw Prior Works: {aud.get('raw_prior_work_count', aud['prior_work_count'])} | Duplicates Removed: {aud.get('duplicates_removed', 0)} | Unique Prior Works: {aud['prior_work_count']}",
        "",
    ]
    for w in aud["prior_works"][:12]:
        lines.append(f"- `{w['work_id']}` ({w.get('year') or '?'}): {w.get('title') or w.get('method')} [{w.get('dataset') or 'unreported'} / {w.get('evaluation_metric') or 'unreported'}]")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit topic proposal and prior-work matrix (V2.1).")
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
    print(json.dumps({"case_id": aud["case_id"], "prior_works": aud["prior_work_count"], "duplicates_removed": aud["duplicates_removed"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
