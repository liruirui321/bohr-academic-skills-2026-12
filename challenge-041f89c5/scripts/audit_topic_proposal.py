#!/usr/bin/env python3
"""Zero-dependency research topic proposal & prior-work auditor (challenge-041f89c5)."""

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
WS_RE = re.compile(r"\s+")
ACRONYM_DEF_RE = re.compile(r"([A-Za-z][A-Za-z0-9\-/\s]{2,80}?)\s*\(([A-Z][A-Z0-9\-]{1,10})\)")
ACRONYM_BARE_RE = re.compile(r"\b([A-Z][A-Z0-9\-]{1,10}[A-Z0-9])\b")
LEAD_NOISE_RE = re.compile(r"(?:^|.*\b(?:uses|using|with|via|by|from|for|of|in|on|to|and|or|as|the|a|an|that|which|mentions|includes|integrating|evaluating|proposal|study|task|note)\s+)", re.I)
STOP_ACR = {"THE", "AND", "FOR", "WITH", "FROM", "THAT", "THIS", "NOTE", "DATA", "NONE", "TODO", "TBD", "JSON", "CSV", "TSV", "PDF", "IRB"}


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    for cand in (
        Path(explicit) if explicit else None,
        Path(case_json).resolve().parent if case_json and Path(case_json).exists() else None,
    ):
        if cand and cand.exists() and cand.is_dir():
            return cand, True
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input", Path.cwd() / "materials"):
        if cand.exists() and cand.is_dir() and any(not p.name.startswith(".") for p in cand.iterdir()):
            return cand, True
    return Path.cwd(), False


def load_case_data(input_dir: Path, explicit_case: str = "") -> tuple[dict[str, Any], str]:
    for p in ([Path(explicit_case)] if explicit_case else []) + [input_dir / "case.json", input_dir / "input.json"]:
        if p.exists() and p.is_file():
            try:
                d = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(d, dict):
                    try:
                        rel = p.resolve().relative_to(input_dir.resolve()).as_posix()
                    except ValueError:
                        rel = p.name
                    return d, rel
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
    return {
        "work_id": wid, "title": str(raw.get("title") or raw.get("paper_title") or "").strip(),
        "year": raw.get("year") or raw.get("pub_year"), "task": str(raw.get("task") or raw.get("domain") or "").strip(),
        "method": str(raw.get("method") or raw.get("approach") or "").strip(),
        "dataset": str(raw.get("dataset") or raw.get("data") or "").strip(),
        "evaluation_metric": str(raw.get("evaluation_metric") or raw.get("metric") or "").strip(),
        "key_finding": str(raw.get("key_finding") or raw.get("finding") or raw.get("conclusion") or "").strip(),
        "evidence_role": str(raw.get("evidence_role") or raw.get("stance") or "").strip(), "source_file": source_file,
    }


def extract_prior_works(obj: Any, source_file: str, start_idx: int = 1) -> list[dict[str, Any]]:
    works: list[dict[str, Any]] = []
    if isinstance(obj, list):
        for item in obj:
            if isinstance(item, dict) and any(k in item for k in ("title", "work_id", "method", "key_finding", "id")):
                works.append(normalize_prior_work(item, start_idx + len(works), source_file))
    elif isinstance(obj, dict):
        keys = ("prior_works", "related_works", "references", "records", "studies", "literature")
        if any(k in obj for k in ("work_id", "title", "paper_title")) and not any(k in obj for k in keys):
            works.append(normalize_prior_work(obj, start_idx, source_file))
        for k in keys:
            for item in (obj.get(k) if isinstance(obj.get(k), list) else []):
                if isinstance(item, dict):
                    works.append(normalize_prior_work(item, start_idx + len(works), source_file))
    return works


def _norm_title_key(title: str) -> str:
    return WS_RE.sub(" ", re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", (title or "").lower())).strip()


def deduplicate_prior_works(works: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    deduped, by_title, dup_count = [], {}, 0
    for w in works:
        tkey = _norm_title_key(w.get("title", ""))
        wid_base = re.sub(r"[-_]?dup\d*$", "", w.get("work_id", ""), flags=re.I)
        existing = by_title.get(tkey) if tkey else None
        if existing is None and wid_base:
            existing = next((x for x in deduped if re.sub(r"[-_]?dup\d*$", "", x.get("work_id", ""), flags=re.I) == wid_base), None)
        if existing is not None:
            dup_count += 1
            existing.setdefault("merged_from_ids", [existing["work_id"]])
            if w["work_id"] not in existing["merged_from_ids"]:
                existing["merged_from_ids"].append(w["work_id"])
            if w["work_id"] == wid_base and existing["work_id"] != wid_base:
                existing["work_id"] = wid_base
            for fld in ("title", "task", "method", "dataset", "evaluation_metric", "key_finding", "evidence_role"):
                if not existing.get(fld) and w.get(fld):
                    existing[fld] = w[fld]
        else:
            item = {**w, "merged_from_ids": [w["work_id"]]}
            deduped.append(item)
            if tkey:
                by_title[tkey] = item
    return deduped, dup_count


def _clean_s(txt: str) -> str:
    return WS_RE.sub(" ", (txt or "").strip()).strip(" .;")


def parse_proposal_and_constraints(case_prop: Any, case_constraints: Any, prose_chunks: list[str]) -> tuple[dict[str, Any], dict[str, Any]]:
    keys = ("subject", "problem", "method", "dataset", "scale", "key_variables", "comparison_baseline", "expected_claim", "falsification_condition")
    fields: dict[str, Any] = {k: "" for k in keys}
    baseline_missing = False
    if isinstance(case_prop, dict):
        for k in keys:
            if case_prop.get(k):
                fields[k] = str(case_prop[k]).strip()
        if "comparison_baseline" in case_prop and not str(case_prop.get("comparison_baseline") or "").strip():
            baseline_missing = True
    elif isinstance(case_prop, str) and case_prop.strip():
        fields["subject"] = case_prop.strip()

    full_prose = "\n".join(c for c in prose_chunks if c.strip())
    if full_prose:
        kv_map = {
            "target": "subject", "subject": "subject", "problem": "problem", "method": "method",
            "dataset": "dataset", "scale": "scale", "variables": "key_variables", "key variables": "key_variables",
            "baseline": "comparison_baseline", "hypothesis": "expected_claim", "claim": "expected_claim",
            "falsification": "falsification_condition", "falsification condition": "falsification_condition",
        }
        for line in full_prose.splitlines():
            m = re.match(r"^\s*(?:[-*]\s*)?([A-Za-z ]{3,28})\s*:\s*(.*)$", line)
            if m and m.group(1).strip().lower() in kv_map:
                tgt, val = kv_map[m.group(1).strip().lower()], m.group(2).strip()
                if tgt == "comparison_baseline" and not val:
                    baseline_missing = True
                elif not fields[tgt] and val:
                    fields[tgt] = val
        if not fields["subject"]:
            hm = re.search(r"^#\s*(?:Research Topic Proposal:\s*)?(.+)$", full_prose, re.M)
            if hm and not any(x in hm.group(1).lower() for x in ("no structured case.json", "trap task")):
                fields["subject"] = hm.group(1).strip()
            else:
                sm = re.search(r"(?:propose evaluating|we propose|study examines)\s+([^.\n]+)", full_prose, re.I)
                if sm:
                    fields["subject"] = _clean_s(sm.group(1))
        if not fields["key_variables"]:
            vm = re.search(r"independent intervention(?:[^.\n]|\.(?=\d))+(?:while measuring|dependent)(?:[^.\n]|\.(?=\d))+", full_prose, re.I)
            if vm:
                fields["key_variables"] = _clean_s(vm.group(0))
        if not fields["expected_claim"]:
            cm = re.search(r"(?:proposal claims|expected claim|hypothesize[sd]? that)\s+((?:[^.\n]|\.(?=\d))+)", full_prose, re.I)
            if cm:
                fields["expected_claim"] = _clean_s(cm.group(1))
        if not fields["falsification_condition"]:
            fm = re.search(r"(?:hypothesis will be falsified|falsified if|refuted if)(?:[^.\n]|\.(?=\d))+", full_prose, re.I)
            if fm:
                fields["falsification_condition"] = _clean_s(fm.group(0))
        if re.search(r"does not specify[^.\n]*baseline|no matched[^.\n]*baseline", full_prose, re.I):
            baseline_missing = True
    fields["baseline_missing_explicitly"] = baseline_missing

    constraints: dict[str, Any] = dict(case_constraints) if isinstance(case_constraints, dict) else {}
    if full_prose and not constraints:
        for s in [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", full_prose) if x.strip()]:
            sl = s.lower()
            if "data" not in constraints and any(k in sl for k in ("staged", "data use agreement", "dataset access", "snapshot")):
                constraints["data"] = {"status": "verified_in_input", "detail": s[:180]}
            if "compute" not in constraints and any(k in sl for k in ("gpu", "a100", "rtx", "cluster", "tpu")):
                constraints["compute"] = {"status": "verified_in_input", "detail": s[:180]}
            if "time_window" not in constraints and any(k in sl for k in ("week", "month", "quarter", "sprint", "pilot window")):
                constraints["time_window"] = {"status": "missing_or_blocked" if any(b in sl for b in ("blocked", "pending", "unavailable")) else "verified_in_input", "detail": s[:180]}
            if "experimental_setup" not in constraints and any(k in sl for k in ("irb", "ethics", "deployment", "clinical approval")) and any(b in sl for b in ("pending", "blocked", "missing", "denied")):
                constraints["experimental_setup"] = {"status": "missing_or_blocked", "detail": s[:180]}
            if "team_capability" not in constraints and "assumes" in sl:
                constraints["team_capability"] = {"status": "explicit_assumption", "detail": s[:180]}
    return fields, constraints


def extract_acronym_isolation(text_chunks: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    joined = "\n".join(text_chunks)
    defs_map: dict[str, list[str]] = {}
    for full, acr in ACRONYM_DEF_RE.findall(joined):
        acr_u = acr.strip()
        if acr_u in STOP_ACR:
            continue
        np = _clean_s(LEAD_NOISE_RE.sub("", full))
        if not np:
            np = _clean_s(full)
        exps = defs_map.setdefault(acr_u, [])
        if np and not any(np.lower() == x.lower() for x in exps):
            exps.append(np)

    out, conflicts = [], []
    for acr, exps in defs_map.items():
        amb = len(exps) > 1
        out.append({"acronym": acr, "local_definition": exps[0], "local_definitions": exps, "ambiguous_in_corpus": amb, "status": "ambiguous_multiple_expansions" if amb else "defined_in_local_corpus"})
        if amb:
            conflicts.append({"acronym": acr, "expansions": exps, "note": f"Acronym {acr} has {len(exps)} distinct expansions in local corpus; isolated without conflation."})
    seen = set(defs_map)
    for acr in ACRONYM_BARE_RE.findall(joined):
        if acr not in STOP_ACR and not acr.startswith("PW") and not acr.isdigit() and acr not in seen and len(acr) >= 3:
            seen.add(acr)
            out.append({"acronym": acr, "local_definition": "unexpanded_in_local_corpus", "local_definitions": [], "ambiguous_in_corpus": False, "status": "isolated_without_external_guess"})
            if len(out) >= 14:
                break
    return out, conflicts


def audit_proposal(input_dir: Path, allow_recursive: bool = False, explicit_case: str = "") -> dict[str, Any]:
    case_data, case_file = load_case_data(input_dir, explicit_case)
    task_p = input_dir / "task.md"
    task_text = task_p.read_text(encoding="utf-8", errors="replace") if task_p.exists() else ""
    file_inventory, raw_works, pdf_previews = [], extract_prior_works(case_data, case_file or "case.json"), []
    proposal_texts = [task_text] if task_text else []

    if input_dir.exists():
        for p in (sorted(input_dir.rglob("*")) if allow_recursive else sorted(input_dir.iterdir())):
            if not p.is_file() or any(part in SKIP_DIRS for part in p.parts):
                continue
            rel = p.relative_to(input_dir).as_posix()
            file_inventory.append({"path": rel, "size_bytes": p.stat().st_size, "sha256_prefix": hashlib.sha256(p.read_bytes()).hexdigest()[:16]})
            if rel in (case_file, "task.md"):
                continue
            suf = p.suffix.lower()
            if suf == ".json":
                try:
                    raw_works.extend(extract_prior_works(json.loads(p.read_text(encoding="utf-8", errors="replace")), rel, len(raw_works) + 1))
                except json.JSONDecodeError:
                    pass
            elif suf in (".jsonl", ".ndjson"):
                for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
                    if ln.strip():
                        try:
                            raw_works.extend(extract_prior_works(json.loads(ln), rel, len(raw_works) + 1))
                        except json.JSONDecodeError:
                            pass
            elif suf in (".csv", ".tsv"):
                with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                    for row in csv.DictReader(fh, delimiter="\t" if suf == ".tsv" else ","):
                        raw_works.append(normalize_prior_work(dict(row), len(raw_works) + 1, rel))
            elif suf in (".md", ".txt"):
                proposal_texts.append(p.read_text(encoding="utf-8", errors="replace")[:3000])
            elif suf == ".pdf":
                prev = extract_pdf_preview(p)
                prev["path"] = rel
                pdf_previews.append(prev)
                if prev.get("text_preview"):
                    proposal_texts.append(prev["text_preview"])

    prior_works, dups = deduplicate_prior_works(raw_works)
    pf, constraints = parse_proposal_and_constraints(case_data.get("proposal") or case_data.get("topic"), case_data.get("constraints") or case_data.get("resources"), proposal_texts)
    prop_sum = case_data.get("proposal") or case_data.get("topic") or pf.get("subject") or ("\n".join(proposal_texts)[:1500] if proposal_texts else "")
    acronyms, acr_conflicts = extract_acronym_isolation(proposal_texts + [json.dumps(pf, ensure_ascii=False), json.dumps(prior_works, ensure_ascii=False)])
    return {
        "input_dir": str(input_dir), "case_file": case_file or None, "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}), "task_excerpt": task_text[:1000],
        "proposal_summary": prop_sum, "proposal_fields": pf, "declared_constraints": constraints,
        "acronym_isolation": acronyms, "acronym_conflicts": acr_conflicts, "corpus_boundary": "local_bounded_sources",
        "file_inventory": file_inventory, "pdf_previews": pdf_previews, "raw_prior_work_count": len(raw_works),
        "duplicate_prior_works_removed": dups, "prior_work_count": len(prior_works), "prior_works": prior_works,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit topic proposal and prior-work matrix.")
    ap.add_argument("--input-dir", default="")
    ap.add_argument("--case-json", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--md-out", default="")
    args = ap.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    aud = audit_proposal(in_dir, allow_recursive=allow_rec, explicit_case=args.case_json)
    out_p = Path(args.out) if args.out else ((Path("/app/work") if Path("/app").exists() else Path.cwd() / "work") / "topic_audit.json")
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(aud, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        mp = Path(args.md_out)
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(f"# Topic Audit `{aud.get('case_id') or 'NO_CASE_ID'}`\n\n- Unique Prior Works: {aud['prior_work_count']}\n", encoding="utf-8")
    print(json.dumps({"case_id": aud["case_id"], "prior_works": aud["prior_work_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
