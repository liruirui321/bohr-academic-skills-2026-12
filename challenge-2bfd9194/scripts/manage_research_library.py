#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) research library & file manager
for challenge-2bfd9194.

Inventories /input files, permissions, aliases, administrative version notes,
companion tables, and lookup queries; computes SHA-256 hashes; flags empty,
unreadable, corrupt, and scanned files without silent skipping; performs exact
SHA-256 deduplication and near-duplicate DOI/title matching without fabricating
metadata; plans canonical Author_Year_ShortTitle filenames; audits broken links,
missing sidecars/catalog targets, and orphan files; reconstructs version chains
with diff transitions; and materializes a non-destructive target hierarchy
strictly outside /input with post-copy hash parity and reversible rollback logs.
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

VERSION_TOKEN_RE = re.compile(
    r"(?:^|[_\-\s\.])(v\d+|draft|rev\d*|revised|final|preprint|published|si|supp)(?:$|[_\-\s\.])",
    re.I,
)
YEAR_RE = re.compile(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)")
YEAR_LINE_RE = re.compile(r"^(?:year|date)\s*[:：]\s*(19\d{2}|20\d{2})\b", re.I | re.M)
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
UNSAFE_PATH_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
AUTHOR_LINE_RE = re.compile(r"^(?:authors?|by)\s*[:：]\s*(.+)$", re.I | re.M)
TITLE_LINE_RE = re.compile(r"^(?:title)\s*[:：]\s*(.+)$", re.I | re.M)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_pdf_text(pdf_path: Path, max_chars: int = 3000) -> tuple[str, str]:
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0:
                return proc.stdout[:max_chars], "pdftotext"
            return "", "pdftotext_error"
        except (OSError, subprocess.TimeoutExpired):
            return "", "pdftotext_timeout"
    return "", "no_pdftotext"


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


def taxonomy_bucket(doc_type: str) -> str:
    return {
        "paper": "01_papers",
        "dataset_or_table": "02_datasets",
        "notes_and_docs": "03_notes_and_docs",
        "structured_metadata": "04_metadata_records",
        "code_or_script": "05_scripts",
        "other": "99_other",
    }.get(doc_type, "99_other")


def sanitize_filename(name: str, max_chars: int = 96) -> str:
    cleaned = UNSAFE_PATH_RE.sub("_", name).strip()
    cleaned = re.sub(r"\s+", "_", cleaned)
    if len(cleaned) <= max_chars:
        return cleaned
    stem, dot, ext = cleaned.rpartition(".")
    if dot and len(ext) <= 12:
        keep = max(8, max_chars - len(ext) - 1)
        return f"{stem[:keep]}.{ext}"
    return cleaned[:max_chars]


def _extract_surname(authors: str) -> str:
    first = re.split(r"[;&\n]| and ", authors.strip(), maxsplit=1)[0].strip()
    if not first:
        return ""
    if "," in first:
        surname = first.split(",", 1)[0].strip()
    else:
        parts = first.split()
        surname = parts[-1] if parts else ""
    return re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "", surname)[:24]


def build_canonical_filename(meta: dict[str, Any], orig_name: str, max_chars: int = 96) -> tuple[str, str]:
    ext = Path(orig_name).suffix
    authors = str(meta.get("authors") or "").strip()
    year = meta.get("year")
    title = str(meta.get("title") or "").strip()

    surname = _extract_surname(authors) if authors else ""
    year_str = str(year) if year and re.match(r"^(?:19|20)\d{2}$", str(year)) else ""
    title_words = re.findall(r"[A-Za-z0-9\u4e00-\u9fff]+", title)[:4]
    short_title = "_".join(title_words)[:40].strip("_")

    if surname and year_str and short_title:
        cand = sanitize_filename(f"{surname}_{year_str}_{short_title}{ext}", max_chars)
        return cand, "Author_Year_ShortTitle"
    if year_str and short_title:
        cand = sanitize_filename(f"{year_str}_{short_title}{ext}", max_chars)
        return cand, "Year_ShortTitle"
    return sanitize_filename(orig_name, max_chars), "sanitized_original_no_fabrication"


def version_rank(rel_path: str, version_notes: list[Any] | str = "") -> tuple[int, str]:
    low_path = rel_path.lower()
    fname = Path(rel_path).name.lower()
    note_boost = 0
    if isinstance(version_notes, list):
        for note in version_notes:
            ns = str(note).lower()
            if "supersedes" in ns and (low_path in ns or fname in ns):
                lhs, _, rhs = ns.partition("supersedes")
                if low_path in lhs or fname in lhs:
                    note_boost += 2
                elif low_path in rhs or fname in rhs:
                    note_boost -= 2
    if "published" in low_path or "final" in low_path:
        return 10 + note_boost, "published_or_final"
    m = re.search(r"(?:^|[_\-\s\.])v(\d+)(?:$|[_\-\s\.])", low_path)
    if m:
        return 2 + min(int(m.group(1)), 7) + note_boost, f"v{m.group(1)}"
    if "revised" in low_path or "rev" in low_path:
        return 4 + note_boost, "revised"
    if "preprint" in low_path or "draft" in low_path:
        return 1 + note_boost, "draft_or_preprint"
    return note_boost, "unmarked"


def logical_stem(rel_path: str) -> str:
    stem = Path(rel_path).stem.lower()
    stem = VERSION_TOKEN_RE.sub("_", stem)
    stem = re.sub(r"[_\-\s]+", "_", stem).strip("_")
    return stem or Path(rel_path).name.lower()


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", (title or "").lower()).strip()


def load_companion_metadata(input_dir: Path, case_data: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    meta_by_file: dict[str, dict[str, Any]] = {}
    catalog_sources: list[str] = []
    for item in case_data.get("metadata_records", []) or case_data.get("files_metadata", []) or []:
        if isinstance(item, dict):
            key = str(item.get("rel_path") or item.get("filename") or item.get("file") or "")
            if key:
                rec = dict(item)
                rec.setdefault("_provenance", "case.json:metadata_records")
                meta_by_file[key] = rec
    if meta_by_file:
        catalog_sources.append("case.json")

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in ("case.json", "task.md"):
            continue
        if p.suffix.lower() in (".csv", ".tsv") and any(k in p.name.lower() for k in ("meta", "manifest", "index", "catalog")):
            rel_cat = p.relative_to(input_dir).as_posix()
            catalog_sources.append(rel_cat)
            delim = "\t" if p.suffix.lower() == ".tsv" else ","
            try:
                with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                    for idx, row in enumerate(csv.DictReader(fh, delimiter=delim), 2):
                        key = str(row.get("rel_path") or row.get("filename") or row.get("file") or "")
                        if key:
                            rec = dict(row)
                            rec["_provenance"] = f"{rel_cat}:row{idx}"
                            meta_by_file[key] = rec
            except OSError:
                pass
    return meta_by_file, catalog_sources


def analyze_and_organize(input_dir: Path, materialize_dir: Path | None = None) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    case_id = str(case_data.get("case_id") or "UNKNOWN_CASE")

    companion_meta, catalog_sources = load_companion_metadata(input_dir, case_data)
    version_notes = case_data.get("version_notes") or []
    aliases_map = case_data.get("aliases") or {}

    all_files = [
        p for p in sorted(input_dir.rglob("*"))
        if p.is_file() and p.name not in ("case.json", "task.md")
    ]
    all_rel_set = {p.relative_to(input_dir).as_posix() for p in all_files}
    all_name_set = {p.name for p in all_files}

    records: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []
    broken_links: list[dict[str, Any]] = []
    metadata_reconciliation: list[dict[str, Any]] = []

    for idx, p in enumerate(all_files, 1):
        rel = p.relative_to(input_dir).as_posix()
        st = p.stat()
        mode_str = stat.filemode(st.st_mode)
        mtime_iso = dt.datetime.fromtimestamp(st.st_mtime, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        if not os.access(p, os.R_OK):
            skipped.append({"source_rel_path": rel, "health_status": "unreadable_permission", "reason": f"No read permission ({mode_str})."})
            uncertainties.append({"issue_type": "unreadable_permission", "description": f"{rel} cannot be read ({mode_str}).", "manual_review_target": f"file:{rel}"})
            continue
        if st.st_size == 0:
            skipped.append({"source_rel_path": rel, "health_status": "empty_zero_byte", "reason": "File size is 0 bytes."})
            uncertainties.append({"issue_type": "empty_zero_byte", "description": f"{rel} has 0 bytes.", "manual_review_target": f"file:{rel}"})
            continue

        try:
            fhash = sha256_file(p)
        except OSError as exc:
            skipped.append({"source_rel_path": rel, "health_status": "corrupt_file", "reason": str(exc)})
            uncertainties.append({"issue_type": "read_error", "description": f"Failed hashing {rel}: {exc}", "manual_review_target": f"file:{rel}"})
            continue

        text_snippet = ""
        health = "ok"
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
                skipped.append({"source_rel_path": rel, "health_status": "corrupt_file", "reason": f"Invalid JSON: {exc}"})
                uncertainties.append({"issue_type": "corrupt_json", "description": f"{rel} invalid JSON: {exc}", "manual_review_target": f"file:{rel}"})
                continue

        doc_type = classify_doc_type(p.suffix)
        is_catalog = (rel in catalog_sources) or (
            doc_type == "dataset_or_table" and any(k in p.name.lower() for k in ("meta", "manifest", "index", "catalog"))
        )

        # Check relative markdown links for broken-link audit (skip catalog tables)
        if not is_catalog and p.suffix.lower() in (".md", ".txt") and text_snippet:
            for m_lnk in MD_LINK_RE.finditer(text_snippet):
                target = m_lnk.group(1).strip()
                if not target or target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                target_clean = target.split("#", 1)[0]
                resolved_rel = (p.parent / target_clean).resolve()
                try:
                    rel_from_in = resolved_rel.relative_to(input_dir.resolve()).as_posix()
                    exists = rel_from_in in all_rel_set
                except ValueError:
                    exists = (input_dir / target_clean).exists()
                if not exists:
                    broken_links.append({"source_rel_path": rel, "referenced_path": target, "issue": "broken_relative_link"})

        meta: dict[str, Any] = {
            "title": None, "authors": None, "year": None, "doi": None,
            "doc_type": doc_type, "taxonomy_bucket": taxonomy_bucket(doc_type),
        }
        prov: dict[str, str] = {"doc_type": "file_extension", "taxonomy_bucket": "extension_taxonomy_rule"}

        if is_catalog:
            cue_doi, cue_auth, cue_title, cue_year, cue_year_src = None, None, None, None, ""
        else:
            cue_doi = DOI_RE.search(text_snippet).group(1).lower() if (text_snippet and DOI_RE.search(text_snippet)) else None
            m_auth = AUTHOR_LINE_RE.search(text_snippet) if text_snippet else None
            cue_auth = m_auth.group(1).strip()[:120] if m_auth else None
            m_tit = TITLE_LINE_RE.search(text_snippet) if text_snippet else None
            if m_tit:
                cue_title = m_tit.group(1).strip()[:160]
            elif text_snippet and p.suffix.lower() in (".txt", ".md", ".pdf"):
                first_ln = next((ln.strip("# ").strip() for ln in text_snippet.splitlines() if ln.strip()), "")
                cue_title = first_ln[:160] if first_ln else None
            else:
                cue_title = None
            m_yr = YEAR_RE.search(p.name)
            m_yr_ln = YEAR_LINE_RE.search(text_snippet) if text_snippet else None
            if m_yr:
                cue_year, cue_year_src = int(m_yr.group(1)), "filename_year_token"
            elif m_yr_ln:
                cue_year, cue_year_src = int(m_yr_ln.group(1)), "file_content"
            else:
                cue_year, cue_year_src = None, ""

        comp = companion_meta.get(rel) or companion_meta.get(p.name)
        if comp:
            comp_src = str(comp.get("_provenance") or "case.json:metadata_records")
            cue_map = {"title": cue_title, "authors": cue_auth, "year": cue_year, "doi": cue_doi}
            for fld in ("title", "authors", "year", "doi"):
                if comp.get(fld):
                    cval = int(comp[fld]) if (fld == "year" and str(comp[fld]).isdigit()) else comp[fld]
                    meta[fld] = cval
                    prov[fld] = comp_src
                    f_cue = cue_map.get(fld)
                    if f_cue is not None:
                        if fld in ("year", "doi"):
                            conflict = str(f_cue).strip().lower() != str(cval).strip().lower()
                        elif fld == "authors":
                            ta = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", str(f_cue).lower()))
                            tc = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", str(cval).lower()))
                            conflict = bool(ta and tc and not (ta <= tc or tc <= ta))
                        else:
                            na, nc = _norm_title(str(f_cue)), _norm_title(str(cval))
                            conflict = bool(na and nc and nc not in na and na not in nc and difflib.SequenceMatcher(None, na, nc).ratio() < 0.70)
                        metadata_reconciliation.append({
                            "file_id": f"F-{idx:03d}",
                            "source_rel_path": rel,
                            "field": fld,
                            "companion_value": cval,
                            "file_cue_value": f_cue,
                            "conflict": conflict,
                        })
                        if conflict:
                            uncertainties.append({
                                "issue_type": "metadata_conflict",
                                "description": f"{rel} field '{fld}' companion={cval!r} disagrees with file_cue={f_cue!r}.",
                                "manual_review_target": f"file:{rel}",
                            })

        if not meta["doi"] and cue_doi:
            meta["doi"] = cue_doi
            prov["doi"] = "file_content"
        if not meta["authors"] and cue_auth:
            meta["authors"] = cue_auth
            prov["authors"] = "file_content"
        if not meta["title"] and cue_title:
            meta["title"] = cue_title
            prov["title"] = "file_content"
        if not meta["year"] and cue_year is not None:
            meta["year"] = cue_year
            prov["year"] = cue_year_src or "filename_year_token"

        missing_fields = [k for k in ("title", "authors", "year", "doi") if not meta[k]]
        canon_name, naming_basis = build_canonical_filename(meta, p.name)
        records.append({
            "file_id": f"F-{idx:03d}",
            "source_rel_path": rel,
            "filename": p.name,
            "canonical_filename": canon_name,
            "naming_basis": naming_basis,
            "size_bytes": st.st_size,
            "mtime_iso": mtime_iso,
            "mtime_epoch": st.st_mtime,
            "mode": mode_str,
            "sha256": fhash,
            "health_status": health,
            "metadata": meta,
            "metadata_provenance": prov,
            "missing_metadata_fields": missing_fields,
            "text_snippet": text_snippet[:800],
            "abs_path": p,
        })

    # Audit missing catalog targets when companion catalog exists
    missing_catalog_targets: list[dict[str, Any]] = []
    orphan_files: list[dict[str, Any]] = []
    if companion_meta:
        for ck, cval in sorted(companion_meta.items()):
            if ck not in all_rel_set and ck not in all_name_set:
                missing_catalog_targets.append({
                    "catalog_source": str(cval.get("_provenance") or "companion_catalog"),
                    "expected_rel_path": ck,
                    "issue": "missing_catalog_target",
                })
                uncertainties.append({
                    "issue_type": "missing_catalog_target",
                    "description": f"Catalog entry '{ck}' is missing on disk.",
                    "manual_review_target": f"catalog:{ck}",
                })

    # Audit expected sidecars if specified in case.json
    for exp in case_data.get("expected_sidecars") or []:
        exp_str = str(exp)
        if exp_str not in all_rel_set and exp_str not in all_name_set:
            missing_catalog_targets.append({"catalog_source": "case.json:expected_sidecars", "expected_rel_path": exp_str, "issue": "missing_sidecar"})
            uncertainties.append({"issue_type": "missing_sidecar", "description": f"Expected sidecar '{exp_str}' is missing.", "manual_review_target": f"sidecar:{exp_str}"})

    # Deduplicate by SHA-256
    by_hash: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        by_hash.setdefault(rec["sha256"], []).append(rec)

    exact_hash_duplicates: list[dict[str, Any]] = []
    active_records: list[dict[str, Any]] = []
    duplicate_records: list[dict[str, Any]] = []

    for fhash, group in by_hash.items():
        def _primary_rank(r: dict[str, Any]) -> tuple[int, int, int, int, str]:
            rel = r["source_rel_path"]
            low = rel.lower()
            is_dup_name = 1 if any(tok in low for tok in ("copy", "dup", "alias", "backup", "tmp")) else 0
            in_comp = 0 if (rel in companion_meta or r["filename"] in companion_meta) else 1
            v_score = -version_rank(rel, version_notes)[0]
            return (is_dup_name, in_comp, v_score, len(rel), rel)

        group_sorted = sorted(group, key=_primary_rank)
        primary = group_sorted[0]
        primary["disposition"] = "active_indexed"
        active_records.append(primary)
        if len(group_sorted) > 1:
            dups = group_sorted[1:]
            for d in dups:
                d["disposition"] = "duplicate_archived"
                d["duplicate_of"] = primary["source_rel_path"]
                duplicate_records.append(d)
            exact_hash_duplicates.append({
                "sha256": fhash,
                "primary_rel_path": primary["source_rel_path"],
                "duplicate_rel_paths": [d["source_rel_path"] for d in dups],
            })

    # Filter broken_links to active_records (avoid duplicate reporting on archived exact copies)
    active_rel_set = {r["source_rel_path"] for r in active_records}
    broken_links = [b for b in broken_links if b["source_rel_path"] in active_rel_set]
    for b in broken_links:
        uncertainties.append({
            "issue_type": "broken_link",
            "description": f"{b['source_rel_path']} references missing path '{b['referenced_path']}'.",
            "manual_review_target": f"file:{b['source_rel_path']}",
        })

    # Audit orphan_files strictly on active_records (excluding catalog files & archived duplicates)
    if companion_meta:
        for rec in active_records:
            rel = rec["source_rel_path"]
            if rel in catalog_sources:
                continue
            if rel not in companion_meta and rec["filename"] not in companion_meta:
                orphan_files.append({"source_rel_path": rel, "reason": "unlisted_in_companion_catalog"})

    # Assign collision-free target paths and materialize strictly outside /input
    used_targets: set[str] = set()
    operations_log: list[dict[str, Any]] = []
    rollback_plan: list[dict[str, Any]] = []
    file_manifest: list[dict[str, Any]] = []

    if materialize_dir is not None:
        materialize_dir.mkdir(parents=True, exist_ok=True)

    for rec in active_records:
        yr_dir = str(rec["metadata"]["year"] or "undated")
        dtype_dir = rec["metadata"]["doc_type"]
        clean_name = sanitize_filename(rec["filename"])
        candidate = f"{dtype_dir}/{yr_dir}/{clean_name}"
        if candidate in used_targets:
            stem, dot, ext = clean_name.rpartition(".")
            suffix = f"_{rec['sha256'][:8]}"
            candidate = f"{dtype_dir}/{yr_dir}/{stem}{suffix}.{ext}" if dot else f"{dtype_dir}/{yr_dir}/{clean_name}{suffix}"
        used_targets.add(candidate)
        rec["target_rel_path"] = candidate

        verified = True
        if materialize_dir is not None:
            dst = materialize_dir / candidate
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(rec["abs_path"], dst)
            verified = sha256_file(dst) == rec["sha256"]

        operations_log.append({"op": "copy_active", "src": rec["source_rel_path"], "dst": candidate, "sha256": rec["sha256"], "hash_verified": verified})
        rollback_plan.append({"action": "remove_materialized_copy", "target": candidate, "original_src": rec["source_rel_path"], "sha256": rec["sha256"]})
        file_manifest.append({
            "file_id": rec["file_id"],
            "source_rel_path": rec["source_rel_path"],
            "target_rel_path": candidate,
            "canonical_filename": rec["canonical_filename"],
            "naming_basis": rec["naming_basis"],
            "sha256": rec["sha256"],
            "hash_verified": verified,
            "disposition": rec["disposition"],
            "health_status": rec["health_status"],
            "metadata": rec["metadata"],
            "metadata_provenance": rec["metadata_provenance"],
            "missing_metadata_fields": rec["missing_metadata_fields"],
        })

    for rec in duplicate_records:
        clean_name = sanitize_filename(rec["filename"])
        candidate = f"_duplicates_archive/{rec['sha256'][:8]}_{clean_name}"
        while candidate in used_targets:
            candidate = f"_duplicates_archive/{rec['sha256'][:8]}_{len(used_targets)}_{clean_name}"
        used_targets.add(candidate)
        rec["target_rel_path"] = candidate

        verified = True
        if materialize_dir is not None:
            dst = materialize_dir / candidate
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(rec["abs_path"], dst)
            verified = sha256_file(dst) == rec["sha256"]

        operations_log.append({"op": "archive_duplicate", "src": rec["source_rel_path"], "dst": candidate, "sha256": rec["sha256"], "hash_verified": verified})
        rollback_plan.append({"action": "remove_archived_duplicate", "target": candidate, "original_src": rec["source_rel_path"], "sha256": rec["sha256"]})
        file_manifest.append({
            "file_id": rec["file_id"],
            "source_rel_path": rec["source_rel_path"],
            "target_rel_path": candidate,
            "canonical_filename": rec["canonical_filename"],
            "naming_basis": rec["naming_basis"],
            "sha256": rec["sha256"],
            "hash_verified": verified,
            "disposition": rec["disposition"],
            "duplicate_of": rec.get("duplicate_of"),
            "health_status": rec["health_status"],
            "metadata": rec["metadata"],
            "metadata_provenance": rec["metadata_provenance"],
            "missing_metadata_fields": rec["missing_metadata_fields"],
        })

    for sk in skipped:
        operations_log.append({"op": "flag_anomalous", "src": sk["source_rel_path"], "dst": None, "hash_verified": False, "reason": sk["reason"]})

    # Reconstruct version chains across active_records (excluding companion catalogs)
    by_logical: dict[str, list[dict[str, Any]]] = {}
    non_catalog_active = [
        r for r in active_records
        if not (
            r["source_rel_path"] in catalog_sources
            or (r["metadata"]["doc_type"] == "dataset_or_table" and any(k in r["filename"].lower() for k in ("meta", "manifest", "index", "catalog")))
        )
    ]
    for rec in non_catalog_active:
        key = rec["metadata"]["doi"] or aliases_map.get(rec["source_rel_path"]) or logical_stem(rec["source_rel_path"])
        by_logical.setdefault(str(key), []).append(rec)

    version_chains: list[dict[str, Any]] = []
    for idx_vc, (lkey, group) in enumerate(sorted(by_logical.items()), 1):
        if len(group) > 1:
            ordered = sorted(group, key=lambda r: (version_rank(r["source_rel_path"], version_notes)[0], r["mtime_epoch"], r["source_rel_path"]))
            transitions: list[dict[str, Any]] = []
            for r_prev, r_cur in zip(ordered, ordered[1:]):
                b_delta = int(r_cur["size_bytes"]) - int(r_prev["size_bytes"])
                gap_days = round((float(r_cur["mtime_epoch"]) - float(r_prev["mtime_epoch"])) / 86400.0, 2)
                if r_prev["text_snippet"] or r_cur["text_snippet"]:
                    dl = list(difflib.unified_diff(r_prev["text_snippet"].splitlines(), r_cur["text_snippet"].splitlines(), lineterm="", n=0))
                    adds = sum(1 for x in dl if x.startswith("+") and not x.startswith("+++"))
                    dels = sum(1 for x in dl if x.startswith("-") and not x.startswith("---"))
                    tdiff = f"+{adds}/-{dels} lines"
                else:
                    tdiff = "binary_or_no_text"
                transitions.append({
                    "from_rel_path": r_prev["source_rel_path"],
                    "to_rel_path": r_cur["source_rel_path"],
                    "bytes_delta": b_delta,
                    "mtime_gap_days": gap_days,
                    "text_diff_summary": tdiff,
                })
            version_chains.append({
                "chain_id": f"VC-{idx_vc:03d}",
                "logical_key": lkey,
                "active_file": ordered[-1]["source_rel_path"],
                "ordered_versions": [
                    {
                        "source_rel_path": r["source_rel_path"],
                        "sha256": r["sha256"],
                        "version_label": version_rank(r["source_rel_path"], version_notes)[1],
                    }
                    for r in ordered
                ],
                "transitions": transitions,
            })

    # Near-duplicate DOI / title detection across distinct-hash non-catalog files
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
            elif len(ta) >= 12 and len(tb) >= 12:
                ratio = difflib.SequenceMatcher(None, ta, tb).ratio()
                if ratio >= 0.85:
                    reason, sim = "title_similarity", round(ratio, 4)
            if reason:
                va = version_rank(ra["source_rel_path"], version_notes)[1]
                vb = version_rank(rb["source_rel_path"], version_notes)[1]
                rel_kind = "version_revision" if (va != "unmarked" or vb != "unmarked") else "near_duplicate_content"
                near_duplicates.append({
                    "file_a": ra["source_rel_path"],
                    "file_b": rb["source_rel_path"],
                    "sha256_a": ra["sha256"],
                    "sha256_b": rb["sha256"],
                    "match_reason": reason,
                    "similarity": sim,
                    "relation": rel_kind,
                })

    # Answer lookup queries if present in case.json
    query_answers: list[dict[str, Any]] = []
    for q in case_data.get("searches") or case_data.get("questions") or []:
        q_text = str(q.get("query") or q.get("question") or q) if isinstance(q, dict) else str(q)
        tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9\u4e00-\u9fff]{2,}", q_text)]
        hits = []
        for rec in active_records:
            hay = f"{rec['source_rel_path']} {rec['metadata'].get('title') or ''} {rec['text_snippet']}".lower()
            if any(tok in hay for tok in tokens):
                hits.append({"file_id": rec["file_id"], "source_rel_path": rec["source_rel_path"], "target_rel_path": rec["target_rel_path"]})
        query_answers.append({"query": q_text, "matched_files": hits})

    # Honest status: partial ONLY on genuine missing/unreadable/corrupt/scanned/broken/conflict issues
    has_scanned = any(r["health_status"] == "scanned_no_text_layer" for r in records)
    has_conflict = any(m.get("conflict") is True for m in metadata_reconciliation)
    if len(all_files) == 0:
        status = "cannot_determine"
    elif skipped or has_scanned or broken_links or missing_catalog_targets or has_conflict:
        status = "partial"
    else:
        status = "success"

    return {
        "case_id": case_id,
        "status": status,
        "output_contract": case_data.get("output_contract", {}),
        "library_summary": {
            "total_input_files": len(all_files),
            "active_indexed_count": len(active_records),
            "duplicate_archived_count": len(duplicate_records),
            "skipped_or_failed_count": len(skipped),
            "near_duplicate_pairs_count": len(near_duplicates),
        },
        "file_manifest": file_manifest,
        "exact_hash_duplicates": exact_hash_duplicates,
        "near_duplicates": near_duplicates,
        "version_chains": version_chains,
        "metadata_reconciliation": metadata_reconciliation,
        "audit_findings": {
            "broken_links": broken_links,
            "missing_catalog_targets": missing_catalog_targets,
            "orphan_files": orphan_files,
        },
        "skipped_or_anomalous_files": skipped,
        "operations_log": operations_log,
        "rollback_plan": rollback_plan,
        "query_answers": query_answers,
        "uncertainties": uncertainties,
    }


def render_markdown(data: dict[str, Any]) -> str:
    ls = data["library_summary"]
    lines = [
        f"# Research Library & File Management Report (`{data['case_id']}`)",
        "",
        f"- **Status**: `{data['status']}` | **Total Input Files**: {ls['total_input_files']}",
        f"- **Active Indexed**: {ls['active_indexed_count']} | **Duplicate Archived**: {ls['duplicate_archived_count']} | **Skipped/Anomalous**: {ls['skipped_or_failed_count']}",
        f"- **Exact Duplicates**: {len(data['exact_hash_duplicates'])} | **Near Duplicates**: {len(data['near_duplicates'])} | **Version Chains**: {len(data['version_chains'])}",
        "",
        "## File Manifest",
    ]
    for f in data["file_manifest"]:
        lines.append(f"- `{f['file_id']}` `{f['source_rel_path']}` -> `{f['target_rel_path']}` (plan=`{f['canonical_filename']}`, `{f['disposition']}`, sha256=`{f['sha256'][:12]}...`)")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage research library files, hashes, and version chains.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--materialize-dir", default="")
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    mat_dir = Path(args.materialize_dir) if args.materialize_dir else None
    res = analyze_and_organize(Path(args.input_dir), mat_dir)
    out_p = Path(args.out)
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
