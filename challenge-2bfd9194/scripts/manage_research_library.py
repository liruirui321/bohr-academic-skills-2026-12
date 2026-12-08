#!/usr/bin/env python3
"""
Zero-dependency research library & file manager for challenge-2bfd9194.

Auto-discovers inputs ([explicit, case_json.parent, /input, /app/input, ./input,
./materials, .]) skipping empty/dotfile-only implicit dirs; inventories files,
permissions, aliases, version notes, companion catalogs, and queries; computes
SHA-256 hashes; flags empty/unreadable/corrupt/scanned files; deduplicates by
SHA-256 and matches near-duplicates (DOI/title); plans Author_Year_ShortTitle
names without fabricating metadata; audits broken links, missing targets, and
orphans; builds version chains with diffs; and materializes with rollback logs.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import difflib
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Any

VERSION_TOKEN_RE = re.compile(r"(?:^|[_\-\s\.])(v\d+|draft|rev\d*|revised|final|preprint|published|si|supp)(?:$|[_\-\s\.])", re.I)
YEAR_RE = re.compile(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)")
YEAR_LINE_RE = re.compile(r"^(?:year|date)\s*[:：]\s*(19\d{2}|20\d{2})\b", re.I | re.M)
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
UNSAFE_PATH_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
AUTHOR_LINE_RE = re.compile(r"^(?:authors?|by)\s*[:：]\s*(.+)$", re.I | re.M)
TITLE_LINE_RE = re.compile(r"^(?:title)\s*[:：]\s*(.+)$", re.I | re.M)
SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache", ".venv", "venv"}
BUCKETS = {
    "paper": "01_papers", "dataset_or_table": "02_datasets", "notes_and_docs": "03_notes_and_docs",
    "structured_metadata": "04_metadata_records", "code_or_script": "05_scripts",
}


def _has_non_hidden(cand: Path) -> bool:
    return cand.exists() and cand.is_dir() and any(not p.name.startswith(".") for p in cand.iterdir())


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands: list[Path] = [Path(explicit)] if explicit else []
    if input_dir:
        cands.append(input_dir / "case.json")
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("materials/case.json"), Path("case.json")])
    for c in cands:
        if c.exists() and c.is_file():
            return c
    if input_dir and input_dir.exists():
        found = sorted(p for p in input_dir.rglob("case.json") if not any(sd in p.parts for sd in SKIP_DIRS))
        if found:
            return found[0]
    return None


def discover_input_dir(explicit: str = "", case_json: str = "") -> Path:
    if explicit:
        return Path(explicit)
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent
    for cand in (Path("/input"), Path("/app/input"), Path("input"), Path("materials"), Path(".")):
        if _has_non_hidden(cand):
            return cand
    return Path(".")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_pdf_text(pdf_path: Path, max_chars: int = 3000) -> tuple[str, str]:
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        return "", "no_pdftotext"
    try:
        proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
        return (proc.stdout[:max_chars], "pdftotext") if proc.returncode == 0 else ("", "pdftotext_error")
    except (OSError, subprocess.TimeoutExpired):
        return "", "pdftotext_timeout"


def classify_doc_type(suf: str) -> str:
    suf = suf.lower()
    if suf == ".pdf":
        return "paper"
    if suf in (".csv", ".tsv", ".xlsx", ".parquet"):
        return "dataset_or_table"
    if suf in (".md", ".txt", ".docx", ".rst"):
        return "notes_and_docs"
    if suf in (".json", ".xml", ".bib", ".ris", ".yaml", ".yml"):
        return "structured_metadata"
    if suf in (".py", ".r", ".sh", ".ipynb"):
        return "code_or_script"
    return "other"


def sanitize_filename(name: str, max_chars: int = 96) -> str:
    cleaned = re.sub(r"\s+", "_", UNSAFE_PATH_RE.sub("_", name).strip())
    if len(cleaned) <= max_chars:
        return cleaned
    stem, dot, ext = cleaned.rpartition(".")
    return f"{stem[:max(8, max_chars - len(ext) - 1)]}.{ext}" if (dot and len(ext) <= 12) else cleaned[:max_chars]


def _extract_surname(authors: str) -> str:
    first = re.split(r"[;&\n]| and ", authors.strip(), maxsplit=1)[0].strip()
    if not first:
        return ""
    surname = first.split(",", 1)[0].strip() if "," in first else (first.split()[-1] if first.split() else "")
    return re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "", surname)[:24]


def build_canonical_filename(meta: dict[str, Any], orig_name: str, max_chars: int = 96) -> tuple[str, str]:
    ext = Path(orig_name).suffix
    surname = _extract_surname(str(meta.get("authors") or ""))
    year = meta.get("year")
    year_str = str(year) if year and re.match(r"^(?:19|20)\d{2}$", str(year)) else ""
    short_title = "_".join(re.findall(r"[A-Za-z0-9\u4e00-\u9fff]+", str(meta.get("title") or ""))[:4])[:40].strip("_")
    if surname and year_str and short_title:
        return sanitize_filename(f"{surname}_{year_str}_{short_title}{ext}", max_chars), "Author_Year_ShortTitle"
    if year_str and short_title:
        return sanitize_filename(f"{year_str}_{short_title}{ext}", max_chars), "Year_ShortTitle"
    return sanitize_filename(orig_name, max_chars), "sanitized_original_no_fabrication"


def version_rank(rel_path: str, version_notes: list[Any] | str = "") -> tuple[int, str]:
    low_path, fname = rel_path.lower(), Path(rel_path).name.lower()
    boost = 0
    if isinstance(version_notes, list):
        for note in version_notes:
            ns = str(note).lower()
            if "supersedes" in ns and (low_path in ns or fname in ns):
                lhs, _, rhs = ns.partition("supersedes")
                boost += 2 if (low_path in lhs or fname in lhs) else (-2 if (low_path in rhs or fname in rhs) else 0)
    if "published" in low_path or "final" in low_path:
        return 10 + boost, "published_or_final"
    m = re.search(r"(?:^|[_\-\s\.])v(\d+)(?:$|[_\-\s\.])", low_path)
    if m:
        return 2 + min(int(m.group(1)), 7) + boost, f"v{m.group(1)}"
    if "revised" in low_path or "rev" in low_path:
        return 4 + boost, "revised"
    if "preprint" in low_path or "draft" in low_path:
        return 1 + boost, "draft_or_preprint"
    return boost, "unmarked"


def logical_stem(rel_path: str) -> str:
    stem = re.sub(r"[_\-\s]+", "_", VERSION_TOKEN_RE.sub("_", Path(rel_path).stem.lower())).strip("_")
    return stem or Path(rel_path).name.lower()


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", (title or "").lower()).strip()


def _is_catalog_table(name: str, doc_type: str = "") -> bool:
    return (not doc_type or doc_type == "dataset_or_table") and any(k in name.lower() for k in ("meta", "manifest", "index", "catalog"))


def load_companion_metadata(input_dir: Path, case_data: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    meta_by_file: dict[str, dict[str, Any]] = {}
    catalog_sources: list[str] = []
    for item in case_data.get("metadata_records", []) or case_data.get("files_metadata", []) or []:
        if isinstance(item, dict):
            key = str(item.get("rel_path") or item.get("filename") or item.get("file") or "")
            if key:
                meta_by_file[key] = {**item, "_provenance": item.get("_provenance", "case.json:metadata_records")}
    if meta_by_file:
        catalog_sources.append("case.json")

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.startswith(".") or p.name in ("case.json", "task.md"):
            continue
        if p.suffix.lower() in (".csv", ".tsv") and _is_catalog_table(p.name):
            rel_cat = p.relative_to(input_dir).as_posix()
            catalog_sources.append(rel_cat)
            delim = "\t" if p.suffix.lower() == ".tsv" else ","
            try:
                with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                    for idx, row in enumerate(csv.DictReader(fh, delimiter=delim), 2):
                        key = str(row.get("rel_path") or row.get("filename") or row.get("file") or "")
                        if key:
                            meta_by_file[key] = {**row, "_provenance": f"{rel_cat}:row{idx}"}
            except OSError:
                pass
    return meta_by_file, catalog_sources


def _fields_conflict(fld: str, f_cue: Any, cval: Any) -> bool:
    if fld in ("year", "doi"):
        return str(f_cue).strip().lower() != str(cval).strip().lower()
    if fld == "authors":
        ta = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", str(f_cue).lower()))
        tc = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", str(cval).lower()))
        return bool(ta and tc and not (ta <= tc or tc <= ta))
    na, nc = _norm_title(str(f_cue)), _norm_title(str(cval))
    return bool(na and nc and nc not in na and na not in nc and difflib.SequenceMatcher(None, na, nc).ratio() < 0.70)


def _materialize_record(
    rec: dict[str, Any], candidate: str, op_name: str, rb_action: str,
    materialize_dir: Path | None, operations_log: list[dict[str, Any]],
    rollback_plan: list[dict[str, Any]], file_manifest: list[dict[str, Any]],
) -> None:
    rec["target_rel_path"] = candidate
    verified = True
    if materialize_dir is not None:
        dst = materialize_dir / candidate
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(rec["abs_path"], dst)
        verified = sha256_file(dst) == rec["sha256"]
    operations_log.append({"op": op_name, "src": rec["source_rel_path"], "dst": candidate, "sha256": rec["sha256"], "hash_verified": verified})
    rollback_plan.append({"action": rb_action, "target": candidate, "original_src": rec["source_rel_path"], "sha256": rec["sha256"]})
    entry = {
        "file_id": rec["file_id"], "source_rel_path": rec["source_rel_path"], "target_rel_path": candidate,
        "canonical_filename": rec["canonical_filename"], "naming_basis": rec["naming_basis"], "sha256": rec["sha256"],
        "hash_verified": verified, "disposition": rec["disposition"], "health_status": rec["health_status"],
        "metadata": rec["metadata"], "metadata_provenance": rec["metadata_provenance"], "missing_metadata_fields": rec["missing_metadata_fields"],
    }
    if rec.get("duplicate_of"):
        entry["duplicate_of"] = rec["duplicate_of"]
    file_manifest.append(entry)


def analyze_and_organize(input_dir: Path, materialize_dir: Path | None = None, case_json_path: Path | None = None) -> dict[str, Any]:
    case_path = case_json_path or discover_case_json("", input_dir)
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.exists()) else {}
    case_id = str(case_data.get("case_id") or "UNKNOWN_CASE")

    companion_meta, catalog_sources = load_companion_metadata(input_dir, case_data)
    version_notes = case_data.get("version_notes") or []
    aliases_map = case_data.get("aliases") or {}

    all_files = [
        p for p in sorted(input_dir.rglob("*"))
        if p.is_file() and not p.name.startswith(".") and not any(sd in p.parts for sd in SKIP_DIRS) and p.name not in ("case.json", "task.md")
    ]
    all_rel_set = {p.relative_to(input_dir).as_posix() for p in all_files}
    all_name_set = {p.name for p in all_files}
    records, skipped, uncertainties, broken_links, metadata_reconciliation = [], [], [], [], []

    for idx, p in enumerate(all_files, 1):
        rel = p.relative_to(input_dir).as_posix()
        st = p.stat()
        mode_str = stat.filemode(st.st_mode)
        mtime_iso = dt.datetime.fromtimestamp(st.st_mtime, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        def _flag(hs: str, it: str, rsn: str, desc: str) -> None:
            skipped.append({"source_rel_path": rel, "health_status": hs, "reason": rsn})
            uncertainties.append({"issue_type": it, "description": desc, "manual_review_target": f"file:{rel}"})

        if not os.access(p, os.R_OK):
            _flag("unreadable_permission", "unreadable_permission", f"No read permission ({mode_str}).", f"{rel} cannot be read ({mode_str}).")
            continue
        if st.st_size == 0:
            _flag("empty_zero_byte", "empty_zero_byte", "File size is 0 bytes.", f"{rel} has 0 bytes.")
            continue
        try:
            fhash = sha256_file(p)
        except OSError as exc:
            _flag("corrupt_file", "read_error", str(exc), f"Failed hashing {rel}: {exc}")
            continue

        text_snippet, health = "", "ok"
        if p.suffix.lower() == ".pdf":
            text_snippet, method = extract_pdf_text(p)
            if method == "pdftotext" and not text_snippet.strip():
                health = "scanned_no_text_layer"
                uncertainties.append({"issue_type": "scanned_no_text_layer", "description": f"PDF {rel} yielded empty text layer.", "manual_review_target": f"file:{rel}"})
        elif p.suffix.lower() in (".txt", ".md", ".json", ".csv", ".tsv", ".bib", ".ris", ".yaml", ".yml", ".py"):
            try:
                text_snippet = p.read_text(encoding="utf-8", errors="replace")[:4000]
                if p.suffix.lower() == ".json":
                    json.loads(p.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                _flag("corrupt_file", "corrupt_json", f"Invalid JSON: {exc}", f"{rel} invalid JSON: {exc}")
                continue

        doc_type = classify_doc_type(p.suffix)
        is_catalog = (rel in catalog_sources) or _is_catalog_table(p.name, doc_type)
        if not is_catalog and p.suffix.lower() in (".md", ".txt") and text_snippet:
            for m_lnk in MD_LINK_RE.finditer(text_snippet):
                target = m_lnk.group(1).strip()
                if not target or target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                t_clean = target.split("#", 1)[0]
                try:
                    exists = (p.parent / t_clean).resolve().relative_to(input_dir.resolve()).as_posix() in all_rel_set
                except ValueError:
                    exists = (input_dir / t_clean).exists()
                if not exists:
                    broken_links.append({"source_rel_path": rel, "referenced_path": target, "issue": "broken_relative_link"})

        meta: dict[str, Any] = {"title": None, "authors": None, "year": None, "doi": None, "doc_type": doc_type, "taxonomy_bucket": BUCKETS.get(doc_type, "99_other")}
        prov: dict[str, str] = {"doc_type": "file_extension", "taxonomy_bucket": "extension_taxonomy_rule"}
        cue_doi = cue_auth = cue_title = cue_year = None
        cue_year_src = ""
        if not is_catalog:
            m_doi = DOI_RE.search(text_snippet) if text_snippet else None
            cue_doi = m_doi.group(1).lower() if m_doi else None
            m_auth = AUTHOR_LINE_RE.search(text_snippet) if text_snippet else None
            cue_auth = m_auth.group(1).strip()[:120] if m_auth else None
            m_tit = TITLE_LINE_RE.search(text_snippet) if text_snippet else None
            if m_tit:
                cue_title = m_tit.group(1).strip()[:160]
            elif text_snippet and p.suffix.lower() in (".txt", ".md", ".pdf"):
                first_ln = next((ln.strip("# ").strip() for ln in text_snippet.splitlines() if ln.strip()), "")
                cue_title = first_ln[:160] if first_ln else None
            m_yr, m_yr_ln = YEAR_RE.search(p.name), (YEAR_LINE_RE.search(text_snippet) if text_snippet else None)
            if m_yr:
                cue_year, cue_year_src = int(m_yr.group(1)), "filename_year_token"
            elif m_yr_ln:
                cue_year, cue_year_src = int(m_yr_ln.group(1)), "file_content"

        comp = companion_meta.get(rel) or companion_meta.get(p.name)
        cue_map = {"title": cue_title, "authors": cue_auth, "year": cue_year, "doi": cue_doi}
        if comp:
            comp_src = str(comp.get("_provenance") or "case.json:metadata_records")
            for fld in ("title", "authors", "year", "doi"):
                if comp.get(fld):
                    cval = int(comp[fld]) if (fld == "year" and str(comp[fld]).isdigit()) else comp[fld]
                    meta[fld], prov[fld] = cval, comp_src
                    if cue_map.get(fld) is not None:
                        conflict = _fields_conflict(fld, cue_map[fld], cval)
                        metadata_reconciliation.append({"file_id": f"F-{idx:03d}", "source_rel_path": rel, "field": fld, "companion_value": cval, "file_cue_value": cue_map[fld], "conflict": conflict})
                        if conflict:
                            uncertainties.append({"issue_type": "metadata_conflict", "description": f"{rel} field '{fld}' companion={cval!r} disagrees with file_cue={cue_map[fld]!r}.", "manual_review_target": f"file:{rel}"})

        for fld, cval, src in (("doi", cue_doi, "file_content"), ("authors", cue_auth, "file_content"), ("title", cue_title, "file_content"), ("year", cue_year, cue_year_src or "filename_year_token")):
            if not meta[fld] and cval is not None:
                meta[fld], prov[fld] = cval, src

        canon_name, naming_basis = build_canonical_filename(meta, p.name)
        records.append({
            "file_id": f"F-{idx:03d}", "source_rel_path": rel, "filename": p.name, "canonical_filename": canon_name,
            "naming_basis": naming_basis, "size_bytes": st.st_size, "mtime_iso": mtime_iso, "mtime_epoch": st.st_mtime,
            "mode": mode_str, "sha256": fhash, "health_status": health, "metadata": meta, "metadata_provenance": prov,
            "missing_metadata_fields": [k for k in ("title", "authors", "year", "doi") if not meta[k]],
            "text_snippet": text_snippet[:800], "abs_path": p,
        })

    missing_catalog_targets, orphan_files = [], []
    for ck, cval in sorted(companion_meta.items()):
        if ck not in all_rel_set and ck not in all_name_set:
            missing_catalog_targets.append({"catalog_source": str(cval.get("_provenance") or "companion_catalog"), "expected_rel_path": ck, "issue": "missing_catalog_target"})
            uncertainties.append({"issue_type": "missing_catalog_target", "description": f"Catalog entry '{ck}' is missing on disk.", "manual_review_target": f"catalog:{ck}"})
    for exp in case_data.get("expected_sidecars") or []:
        exp_str = str(exp)
        if exp_str not in all_rel_set and exp_str not in all_name_set:
            missing_catalog_targets.append({"catalog_source": "case.json:expected_sidecars", "expected_rel_path": exp_str, "issue": "missing_sidecar"})
            uncertainties.append({"issue_type": "missing_sidecar", "description": f"Expected sidecar '{exp_str}' is missing.", "manual_review_target": f"sidecar:{exp_str}"})

    by_hash: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        by_hash.setdefault(rec["sha256"], []).append(rec)

    exact_hash_duplicates, active_records, duplicate_records = [], [], []
    for fhash, group in by_hash.items():
        group_sorted = sorted(group, key=lambda r: (
            1 if any(tok in r["source_rel_path"].lower() for tok in ("copy", "dup", "alias", "backup", "tmp")) else 0,
            0 if (r["source_rel_path"] in companion_meta or r["filename"] in companion_meta) else 1,
            -version_rank(r["source_rel_path"], version_notes)[0], len(r["source_rel_path"]), r["source_rel_path"],
        ))
        primary = group_sorted[0]
        primary["disposition"] = "active_indexed"
        active_records.append(primary)
        if len(group_sorted) > 1:
            dups = group_sorted[1:]
            for d in dups:
                d["disposition"], d["duplicate_of"] = "duplicate_archived", primary["source_rel_path"]
                duplicate_records.append(d)
            exact_hash_duplicates.append({"sha256": fhash, "primary_rel_path": primary["source_rel_path"], "duplicate_rel_paths": [d["source_rel_path"] for d in dups]})

    active_rel_set = {r["source_rel_path"] for r in active_records}
    broken_links = [b for b in broken_links if b["source_rel_path"] in active_rel_set]
    for b in broken_links:
        uncertainties.append({"issue_type": "broken_link", "description": f"{b['source_rel_path']} references missing path '{b['referenced_path']}'.", "manual_review_target": f"file:{b['source_rel_path']}"})

    if companion_meta:
        for rec in active_records:
            rel = rec["source_rel_path"]
            if rel not in catalog_sources and rel not in companion_meta and rec["filename"] not in companion_meta:
                orphan_files.append({"source_rel_path": rel, "reason": "unlisted_in_companion_catalog"})

    used_targets: set[str] = set()
    operations_log, rollback_plan, file_manifest = [], [], []
    if materialize_dir is not None:
        materialize_dir.mkdir(parents=True, exist_ok=True)

    for rec in active_records:
        yr_dir, dtype_dir, clean_name = str(rec["metadata"]["year"] or "undated"), rec["metadata"]["doc_type"], sanitize_filename(rec["filename"])
        candidate = f"{dtype_dir}/{yr_dir}/{clean_name}"
        if candidate in used_targets:
            stem, dot, ext = clean_name.rpartition(".")
            suf = f"_{rec['sha256'][:8]}"
            candidate = f"{dtype_dir}/{yr_dir}/{stem}{suf}.{ext}" if dot else f"{dtype_dir}/{yr_dir}/{clean_name}{suf}"
        used_targets.add(candidate)
        _materialize_record(rec, candidate, "copy_active", "remove_materialized_copy", materialize_dir, operations_log, rollback_plan, file_manifest)

    for rec in duplicate_records:
        clean_name = sanitize_filename(rec["filename"])
        candidate = f"_duplicates_archive/{rec['sha256'][:8]}_{clean_name}"
        while candidate in used_targets:
            candidate = f"_duplicates_archive/{rec['sha256'][:8]}_{len(used_targets)}_{clean_name}"
        used_targets.add(candidate)
        _materialize_record(rec, candidate, "archive_duplicate", "remove_archived_duplicate", materialize_dir, operations_log, rollback_plan, file_manifest)

    for sk in skipped:
        operations_log.append({"op": "flag_anomalous", "src": sk["source_rel_path"], "dst": None, "hash_verified": False, "reason": sk["reason"]})

    non_catalog_active = [r for r in active_records if not (r["source_rel_path"] in catalog_sources or _is_catalog_table(r["filename"], r["metadata"]["doc_type"]))]
    by_logical: dict[str, list[dict[str, Any]]] = {}
    for rec in non_catalog_active:
        by_logical.setdefault(str(rec["metadata"]["doi"] or aliases_map.get(rec["source_rel_path"]) or logical_stem(rec["source_rel_path"])), []).append(rec)

    version_chains: list[dict[str, Any]] = []
    for idx_vc, (lkey, group) in enumerate(sorted(by_logical.items()), 1):
        if len(group) > 1:
            ordered = sorted(group, key=lambda r: (version_rank(r["source_rel_path"], version_notes)[0], r["mtime_epoch"], r["source_rel_path"]))
            transitions = []
            for rp, rc in zip(ordered, ordered[1:]):
                if rp["text_snippet"] or rc["text_snippet"]:
                    dl = list(difflib.unified_diff(rp["text_snippet"].splitlines(), rc["text_snippet"].splitlines(), lineterm="", n=0))
                    tdiff = f"+{sum(1 for x in dl if x.startswith('+') and not x.startswith('+++'))}/-{sum(1 for x in dl if x.startswith('-') and not x.startswith('---'))} lines"
                else:
                    tdiff = "binary_or_no_text"
                transitions.append({
                    "from_rel_path": rp["source_rel_path"], "to_rel_path": rc["source_rel_path"],
                    "bytes_delta": int(rc["size_bytes"]) - int(rp["size_bytes"]),
                    "mtime_gap_days": round((float(rc["mtime_epoch"]) - float(rp["mtime_epoch"])) / 86400.0, 2),
                    "text_diff_summary": tdiff,
                })
            version_chains.append({
                "chain_id": f"VC-{idx_vc:03d}", "logical_key": lkey, "active_file": ordered[-1]["source_rel_path"],
                "ordered_versions": [{"source_rel_path": r["source_rel_path"], "sha256": r["sha256"], "version_label": version_rank(r["source_rel_path"], version_notes)[1]} for r in ordered],
                "transitions": transitions,
            })

    near_duplicates: list[dict[str, Any]] = []
    for i in range(len(non_catalog_active)):
        for j in range(i + 1, len(non_catalog_active)):
            ra, rb = non_catalog_active[i], non_catalog_active[j]
            if ra["sha256"] == rb["sha256"]:
                continue
            doi_a, doi_b = ra["metadata"].get("doi"), rb["metadata"].get("doi")
            ta, tb = _norm_title(str(ra["metadata"].get("title") or "")), _norm_title(str(rb["metadata"].get("title") or ""))
            reason, sim = "", 0.0
            if doi_a and doi_b and str(doi_a).lower() == str(doi_b).lower():
                reason, sim = "same_doi", 1.0
            elif not (doi_a and doi_b and str(doi_a).lower() != str(doi_b).lower()) and len(ta) >= 12 and len(tb) >= 12:
                ratio = difflib.SequenceMatcher(None, ta, tb).ratio()
                if ratio >= 0.85:
                    reason, sim = "title_similarity", round(ratio, 4)
            if reason:
                va, vb = version_rank(ra["source_rel_path"], version_notes)[1], version_rank(rb["source_rel_path"], version_notes)[1]
                near_duplicates.append({
                    "file_a": ra["source_rel_path"], "file_b": rb["source_rel_path"], "sha256_a": ra["sha256"], "sha256_b": rb["sha256"],
                    "match_reason": reason, "similarity": sim,
                    "relation": "version_revision" if (va != "unmarked" or vb != "unmarked") else "near_duplicate_content",
                })

    query_answers = []
    for q in case_data.get("searches") or case_data.get("questions") or []:
        q_text = str(q.get("query") or q.get("question") or q) if isinstance(q, dict) else str(q)
        tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9\u4e00-\u9fff]{2,}", q_text)]
        hits = [{"file_id": r["file_id"], "source_rel_path": r["source_rel_path"], "target_rel_path": r["target_rel_path"]}
                for r in active_records if any(tok in f"{r['source_rel_path']} {r['metadata'].get('title') or ''} {r['text_snippet']}".lower() for tok in tokens)]
        query_answers.append({"query": q_text, "matched_files": hits})

    has_scanned = any(r["health_status"] == "scanned_no_text_layer" for r in records)
    has_conflict = any(m.get("conflict") is True for m in metadata_reconciliation)
    status = "cannot_determine" if len(all_files) == 0 else ("partial" if (skipped or has_scanned or broken_links or missing_catalog_targets or has_conflict) else "success")

    return {
        "case_id": case_id, "status": status, "output_contract": case_data.get("output_contract", {}),
        "library_summary": {
            "total_input_files": len(all_files), "active_indexed_count": len(active_records),
            "duplicate_archived_count": len(duplicate_records), "skipped_or_failed_count": len(skipped),
            "near_duplicate_pairs_count": len(near_duplicates),
        },
        "file_manifest": file_manifest, "exact_hash_duplicates": exact_hash_duplicates, "near_duplicates": near_duplicates,
        "version_chains": version_chains, "metadata_reconciliation": metadata_reconciliation,
        "audit_findings": {"broken_links": broken_links, "missing_catalog_targets": missing_catalog_targets, "orphan_files": orphan_files},
        "skipped_or_anomalous_files": skipped, "operations_log": operations_log, "rollback_plan": rollback_plan,
        "query_answers": query_answers, "uncertainties": uncertainties,
    }


def render_markdown(data: dict[str, Any]) -> str:
    ls = data["library_summary"]
    lines = [
        f"# Research Library & File Management Report (`{data['case_id']}`)", "",
        f"- **Status**: `{data['status']}` | **Total Input Files**: {ls['total_input_files']}",
        f"- **Active Indexed**: {ls['active_indexed_count']} | **Duplicate Archived**: {ls['duplicate_archived_count']} | **Skipped/Anomalous**: {ls['skipped_or_failed_count']}",
        f"- **Exact Duplicates**: {len(data['exact_hash_duplicates'])} | **Near Duplicates**: {len(data['near_duplicates'])} | **Version Chains**: {len(data['version_chains'])}",
        "", "## File Manifest",
    ]
    for f in data["file_manifest"]:
        lines.append(f"- `{f['file_id']}` `{f['source_rel_path']}` -> `{f['target_rel_path']}` (plan=`{f['canonical_filename']}`, `{f['disposition']}`, sha256=`{f['sha256'][:12]}...`)")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage research library files, hashes, and version chains.")
    parser.add_argument("--input-dir", default="", help="Input dir (auto-discovers if omitted)")
    parser.add_argument("--case-json", default="", help="Optional case.json path (auto-discovered)")
    parser.add_argument("--materialize-dir", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    in_dir = discover_input_dir(args.input_dir, args.case_json)
    case_path = discover_case_json(args.case_json, in_dir)
    res = analyze_and_organize(in_dir, Path(args.materialize_dir) if args.materialize_dir else None, case_json_path=case_path)

    out_p = Path(args.out) if args.out else (Path("/app/work/library_analysis.json") if Path("/app").exists() else Path("work/library_analysis.json"))
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(res), encoding="utf-8")
    print(f"Wrote library analysis to {out_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
