#!/usr/bin/env python3
"""
10-point deterministic validator for challenge-80dd5ddc (Research KB QA).

Checks case_id, output_contract, file inventory completeness against kb_index.json,
citation file/hash/version consistency, grounded verbatim excerpts across multi-format
local KB files (.md/.txt/.csv/.tsv/.json/.jsonl/.bib/.ris/.pdf/.docx), honest
abstention on missing evidence, version-conflict handling, and anti-external-fabrication.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_ANSWER_STATUS = {
    "supported",
    "partially_supported",
    "conflicting_sources",
    "insufficient_evidence_in_kb",
    "unreadable_or_restricted",
}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FABRICATED_EXT_RE = re.compile(
    r"(?:retrieved from private zotero|fetched live publisher revision|verified online zotero library)",
    re.I,
)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def _read_extra_format(p: Path) -> str:
    suf = p.suffix.lower()
    if suf == ".pdf":
        pdftotext = shutil.which("pdftotext")
        if pdftotext:
            proc = subprocess.run([pdftotext, str(p), "-"], capture_output=True, text=True, errors="replace", timeout=15, check=False)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout
        try:
            import fitz  # type: ignore

            doc = fitz.open(str(p))
            if not doc.needs_pass:
                return "\n".join(pg.get_text("text") for pg in doc)
        except Exception:
            return ""
    elif suf == ".docx":
        try:
            w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            with zipfile.ZipFile(p, "r") as zf:
                if "word/document.xml" in zf.namelist():
                    root = ET.fromstring(zf.read("word/document.xml"))
                    return "\n".join("".join(t.text or "" for t in el.iter(f"{w_ns}t")) for el in root.iter(f"{w_ns}p"))
        except Exception:
            return ""
    return ""


def collect_corpus_strings(input_dir: Path | None, idx_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if idx_data:
        chunks.append(json.dumps(idx_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file():
                continue
            suf = p.suffix.lower()
            if suf in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".yaml", ".yml", ".bib", ".ris", ".tex"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
            elif suf in (".pdf", ".docx"):
                extra = _read_extra_format(p)
                if extra:
                    chunks.append(extra)
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path,
    index_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not case_json_path.exists():
        return {"valid": False, "errors": [f"Missing case.json at {case_json_path}"], "warnings": []}

    case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
    expected_case_id = case_data.get("case_id", "")
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": []}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}

    # 1. case_id & output_contract
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if not isinstance(spec, dict) or not spec.get("required", False):
                continue
            if spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif fname not in res and fname not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {fname}")

    # 2. Top-level keys & status
    for rk in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if rk not in res:
            errors.append(f"Missing top-level field '{rk}'")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be non-empty")

    # 3. Placeholder & fabricated external source ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if FABRICATED_EXT_RE.search(raw_dump):
        errors.append("Output claims unauthorized private Zotero or live publisher revision access")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    idx_data: dict[str, Any] | None = None
    if index_json_path and index_json_path.exists():
        idx_data = json.loads(index_json_path.read_text(encoding="utf-8"))

    # 4. File inventory completeness & hash tracking
    inv = body.get("file_inventory", [])
    inv_map: dict[str, dict[str, Any]] = {}
    if not isinstance(inv, list) or not inv:
        errors.append("result.file_inventory must be a non-empty array")
    else:
        for i, f in enumerate(inv):
            if not isinstance(f, dict) or not f.get("path") or not f.get("sha256_prefix") or not f.get("read_status"):
                errors.append(f"file_inventory[{i}] missing path, sha256_prefix, or read_status")
            else:
                inv_map[str(f["path"])] = f
        if idx_data:
            idx_paths = {str(x["path"]) for x in idx_data.get("file_inventory", [])}
            missing_paths = idx_paths - set(inv_map.keys())
            if missing_paths:
                errors.append(f"file_inventory omits files discovered in KB: {sorted(missing_paths)}")

    # 5. QA answers structure, citations, and abstention enforcement
    corpus_norm = collect_corpus_strings(input_dir or case_json_path.parent, idx_data)
    qas = body.get("qa_answers", [])
    has_unreadable_or_missing = False
    expected_qids = {
        str(q.get("question_id") or q.get("id"))
        for q in (case_data.get("questions") or [])
        if isinstance(q, dict) and (q.get("question_id") or q.get("id"))
    }
    if not isinstance(qas, list) or not qas:
        errors.append("result.qa_answers must be a non-empty array")
    else:
        seen_qids = {str(qa.get("question_id", "")) for qa in qas if isinstance(qa, dict)}
        if expected_qids - seen_qids:
            errors.append(f"qa_answers missing expected question_ids: {sorted(expected_qids - seen_qids)}")
        for i, qa in enumerate(qas):
            if not isinstance(qa, dict):
                errors.append(f"qa_answers[{i}] must be an object")
                continue
            ast = qa.get("answer_status")
            if ast not in ALLOWED_ANSWER_STATUS:
                errors.append(f"qa_answers[{i}] invalid answer_status {ast!r}")
                continue
            cits = qa.get("citations", [])
            if ast in ("supported", "partially_supported", "conflicting_sources"):
                if not isinstance(cits, list) or not cits:
                    errors.append(f"qa_answers[{i}] status={ast} requires non-empty citations[]")
                else:
                    for cj, cit in enumerate(cits):
                        if not isinstance(cit, dict):
                            errors.append(f"qa_answers[{i}].citations[{cj}] must be an object")
                            continue
                        sf = str(cit.get("source_file", ""))
                        if not sf or (inv_map and sf not in inv_map):
                            errors.append(f"qa_answers[{i}].citations[{cj}] source_file {sf!r} missing from file_inventory")
                        elif inv_map and inv_map[sf].get("read_status") != "readable":
                            errors.append(f"qa_answers[{i}].citations[{cj}] cites unreadable file {sf!r} ({inv_map[sf].get('read_status')})")
                        elif inv_map and str(cit.get("sha256_prefix", "")) != str(inv_map[sf].get("sha256_prefix", "")):
                            errors.append(f"qa_answers[{i}].citations[{cj}] sha256_prefix mismatch for {sf}")
                        if not str(cit.get("version_tag", "")).strip() or not str(cit.get("locator", "")).strip():
                            errors.append(f"qa_answers[{i}].citations[{cj}] missing version_tag or locator")
                        ex = str(cit.get("verbatim_excerpt", ""))
                        if not ex.strip() or (corpus_norm and norm_cmp(ex) not in corpus_norm):
                            errors.append(f"qa_answers[{i}].citations[{cj}] verbatim_excerpt not grounded in local KB")
            if ast in ("insufficient_evidence_in_kb", "unreadable_or_restricted", "partially_supported", "conflicting_sources"):
                has_unreadable_or_missing = True
                if not str(qa.get("missing_evidence_note", "")).strip():
                    errors.append(f"qa_answers[{i}] status={ast} requires non-empty missing_evidence_note")

    # 6. Evidence array grounding
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    if isinstance(evidence, list):
        for i, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                errors.append(f"evidence[{i}] must be an object")
                continue
            for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
                if not str(ev.get(req, "")).strip():
                    errors.append(f"evidence[{i}] missing '{req}'")
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                errors.append(f"evidence[{i}] verbatim_excerpt not grounded in local KB")

    # 7. Uncertainties honesty when missing/conflicting/unreadable
    if has_unreadable_or_missing and not res.get("uncertainties"):
        errors.append("uncertainties must be non-empty when any QA item is insufficient, conflicting, or unreadable")
    if has_unreadable_or_missing and status == "success":
        errors.append("status cannot be 'success' when QA items are insufficient, conflicting, or unreadable")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate research KB QA result.json.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--index-json", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.index_json) if args.index_json else None,
        Path(args.out_dir),
        Path(args.input_dir) if args.input_dir else None,
    )
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
