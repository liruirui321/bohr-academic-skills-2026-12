#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) research library & file manager
for challenge-2bfd9194.

Inventories /input files, aliases, administrative version notes, companion tables,
and lookup queries; computes SHA-256 hashes; flags empty/unreadable/corrupt/scanned
files without silent skipping; deduplicates by content hash; reconstructs version
chains; materializes a non-destructive target hierarchy with post-copy hash parity
and reversible rollback logs.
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
import tarfile
from pathlib import Path
from typing import Any


VERSION_TOKEN_RE = re.compile(r"(?:^|[_\-\s\.])(v\d+|draft|rev\d*|revised|final|preprint|published|si|supp)(?:$|[_\-\s\.])", re.I)
YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
UNSAFE_PATH_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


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
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        import fitz  # type: ignore
        with fitz.open(str(pdf_path)) as doc:
            chunks = [page.get_text("text") for page in doc[:4]]
        return ("\n".join(chunks))[:max_chars], "pymupdf"
    except Exception:
        return "", "no_pdftotext"


def classify_doc_type(suf: str) -> str:
    suf = suf.lower()
    if suf == ".pdf":
        return "paper"
    if suf in (".csv", ".tsv", ".xlsx", ".parquet"):
        return "dataset_or_table"
    if suf in (".md", ".txt", ".docx"):
        return "notes_and_docs"
    if suf in (".json", ".xml", ".bib", ".ris"):
        return "structured_metadata"
    return "other"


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


def version_rank(rel_path: str, note_text: str = "") -> tuple[int, str]:
    combined = f"{rel_path} {note_text}".lower()
    if "published" in combined or "final" in combined:
        return 4, "published_or_final"
    m = re.search(r"\bv(\d+)\b", combined)
    if m:
        return 2 + min(int(m.group(1)), 10), f"v{m.group(1)}"
    if "revised" in combined or "rev" in combined:
        return 3, "revised"
    if "preprint" in combined or "draft" in combined:
        return 1, "draft_or_preprint"
    return 0, "unmarked"


def logical_stem(rel_path: str) -> str:
    stem = Path(rel_path).stem.lower()
    stem = VERSION_TOKEN_RE.sub("_", stem)
    stem = re.sub(r"[_\-\s]+", "_", stem).strip("_")
    return stem or Path(rel_path).name.lower()


def load_companion_metadata(input_dir: Path, case_data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    meta_by_file: dict[str, dict[str, Any]] = {}
    for item in case_data.get("metadata_records", []) or case_data.get("files_metadata", []) or []:
        if isinstance(item, dict):
            key = str(item.get("rel_path") or item.get("filename") or item.get("file") or "")
            if key:
                meta_by_file[key] = item
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in ("case.json", "task.md"):
            continue
        if p.suffix.lower() in (".csv", ".tsv") and any(k in p.name.lower() for k in ("meta", "manifest", "index", "catalog")):
            delim = "\t" if p.suffix.lower() == ".tsv" else ","
            try:
                with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                    for idx, row in enumerate(csv.DictReader(fh, delimiter=delim), 2):
                        key = str(row.get("rel_path") or row.get("filename") or row.get("file") or "")
                        if key:
                            rec = dict(row)
                            rec["_provenance"] = f"{p.relative_to(input_dir).as_posix()}:row{idx}"
                            meta_by_file[key] = rec
            except OSError:
                pass
    return meta_by_file


def analyze_and_organize(
    input_dir: Path,
    materialize_dir: Path | None = None,
    bundle_dir: Path | None = None,
) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    case_id = str(case_data.get("case_id") or "UNKNOWN_CASE")

    companion_meta = load_companion_metadata(input_dir, case_data)
    version_notes = case_data.get("version_notes") or []
    aliases_map = case_data.get("aliases") or {}

    all_files = [
        p for p in sorted(input_dir.rglob("*"))
        if p.is_file() and p.name not in ("case.json", "task.md")
    ]

    records: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []
    metadata_reconciliation: list[dict[str, Any]] = []
    permission_snapshot: list[dict[str, Any]] = []

    for idx, p in enumerate(all_files, 1):
        rel = p.relative_to(input_dir).as_posix()
        st = p.stat()
        mode_str = stat.filemode(st.st_mode)
        mtime_iso = dt.datetime.fromtimestamp(st.st_mtime, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        permission_snapshot.append({
            "source_rel_path": rel,
            "mode": mode_str,
            "size_bytes": st.st_size,
            "mtime_iso": mtime_iso,
            "readable": bool(os.access(p, os.R_OK)),
        })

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
        elif p.suffix.lower() in (".txt", ".md", ".json", ".csv", ".tsv", ".bib", ".ris"):
            try:
                text_snippet = p.read_text(encoding="utf-8", errors="replace")[:3000]
                if p.suffix.lower() == ".json":
                    json.loads(p.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                health = "corrupt_file"
                skipped.append({"source_rel_path": rel, "health_status": "corrupt_file", "reason": f"Invalid JSON: {exc}"})
                uncertainties.append({"issue_type": "corrupt_json", "description": f"{rel} invalid JSON: {exc}", "manual_review_target": f"file:{rel}"})
                continue

        # Metadata extraction with provenance & companion vs file reconciliation
        meta: dict[str, Any] = {"title": None, "authors": None, "year": None, "doi": None, "doc_type": classify_doc_type(p.suffix)}
        prov: dict[str, str] = {"doc_type": "file_extension"}

        cue_doi = DOI_RE.search(text_snippet).group(1).lower() if (text_snippet and DOI_RE.search(text_snippet)) else None
        first_ln = next((ln.strip("# ").strip() for ln in text_snippet.splitlines() if ln.strip()), "") if (text_snippet and p.suffix.lower() in (".txt", ".md", ".pdf")) else ""
        cue_title = first_ln[:160] if first_ln else None
        m_yr = YEAR_RE.search(p.name)
        cue_year = int(m_yr.group(1)) if m_yr else None

        comp = companion_meta.get(rel) or companion_meta.get(p.name)
        if comp:
            comp_src = str(comp.get("_provenance") or "case.json:metadata_records")
            cue_vals = {"title": cue_title, "year": cue_year, "doi": cue_doi}
            for fld in ("title", "authors", "year", "doi"):
                if comp.get(fld):
                    cval = comp[fld]
                    meta[fld] = cval
                    prov[fld] = comp_src
                    f_cue = cue_vals.get(fld)
                    if f_cue is not None and str(f_cue).strip().lower() != str(cval).strip().lower():
                        conflict = True if fld in ("year", "doi") else (str(cval).strip().lower() not in str(f_cue).strip().lower())
                        metadata_reconciliation.append({
                            "file_id": f"F-{idx:03d}",
                            "source_rel_path": rel,
                            "field": fld,
                            "companion_value": cval,
                            "file_cue_value": f_cue,
                            "resolved_value": cval,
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
        if not meta["title"] and cue_title:
            meta["title"] = cue_title
            prov["title"] = "file_content"
        if not meta["year"] and cue_year is not None:
            meta["year"] = cue_year
            prov["year"] = "filename_year_token"

        missing_fields = [k for k in ("title", "authors", "year", "doi") if not meta[k]]
        records.append({
            "file_id": f"F-{idx:03d}",
            "source_rel_path": rel,
            "filename": p.name,
            "size_bytes": st.st_size,
            "mtime_iso": mtime_iso,
            "mtime_epoch": st.st_mtime,
            "mode": mode_str,
            "sha256": fhash,
            "health_status": health,
            "metadata": meta,
            "metadata_provenance": prov,
            "missing_metadata_fields": missing_fields,
            "text_snippet": text_snippet[:600],
            "abs_path": p,
        })

    # Deduplicate by SHA-256
    by_hash: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        by_hash.setdefault(rec["sha256"], []).append(rec)

    exact_hash_duplicates: list[dict[str, Any]] = []
    active_records: list[dict[str, Any]] = []
    duplicate_records: list[dict[str, Any]] = []

    for fhash, group in by_hash.items():
        group_sorted = sorted(group, key=lambda r: (len(r["source_rel_path"]), r["source_rel_path"]))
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

    # Assign collision-free target paths and materialize if requested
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

        verified = False
        if materialize_dir is not None:
            dst = materialize_dir / candidate
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(rec["abs_path"], dst)
            verified = sha256_file(dst) == rec["sha256"]
        else:
            verified = True

        operations_log.append({"op": "copy_active", "src": rec["source_rel_path"], "dst": candidate, "sha256": rec["sha256"], "hash_verified": verified})
        rollback_plan.append({"action": "remove_materialized_copy", "target": candidate, "original_src": rec["source_rel_path"], "sha256": rec["sha256"]})
        file_manifest.append({
            "file_id": rec["file_id"],
            "source_rel_path": rec["source_rel_path"],
            "target_rel_path": candidate,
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

        verified = False
        if materialize_dir is not None:
            dst = materialize_dir / candidate
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(rec["abs_path"], dst)
            verified = sha256_file(dst) == rec["sha256"]
        else:
            verified = True

        operations_log.append({"op": "archive_duplicate", "src": rec["source_rel_path"], "dst": candidate, "sha256": rec["sha256"], "hash_verified": verified})
        rollback_plan.append({"action": "remove_archived_duplicate", "target": candidate, "original_src": rec["source_rel_path"], "sha256": rec["sha256"]})
        file_manifest.append({
            "file_id": rec["file_id"],
            "source_rel_path": rec["source_rel_path"],
            "target_rel_path": candidate,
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

    # Reconstruct version chains across active_records (exclude companion catalogs/manifests)
    by_logical: dict[str, list[dict[str, Any]]] = {}
    notes_str = " ".join(str(x) for x in version_notes)
    for rec in active_records:
        if rec["metadata"].get("doc_type") == "structured_metadata" or (
            rec["metadata"].get("doc_type") == "dataset_or_table"
            and any(k in rec["filename"].lower() for k in ("meta", "manifest", "index", "catalog"))
        ):
            continue
        key = rec["metadata"]["doi"] or aliases_map.get(rec["source_rel_path"]) or logical_stem(rec["source_rel_path"])
        by_logical.setdefault(str(key), []).append(rec)

    version_chains: list[dict[str, Any]] = []
    for idx_vc, (lkey, group) in enumerate(sorted(by_logical.items()), 1):
        if len(group) > 1:
            ordered = sorted(group, key=lambda r: (version_rank(r["source_rel_path"], notes_str)[0], r["mtime_iso"], r["source_rel_path"]))
            transitions: list[dict[str, Any]] = []
            for r_prev, r_cur in zip(ordered, ordered[1:]):
                b_delta = int(r_cur["size_bytes"]) - int(r_prev["size_bytes"])
                gap_days = round((float(r_cur["mtime_epoch"]) - float(r_prev["mtime_epoch"])) / 86400.0, 2)
                if r_prev["text_snippet"] or r_cur["text_snippet"]:
                    diff_lns = list(difflib.unified_diff(
                        r_prev["text_snippet"].splitlines(),
                        r_cur["text_snippet"].splitlines(),
                        lineterm="",
                        n=0,
                    ))
                    adds = sum(1 for x in diff_lns if x.startswith("+") and not x.startswith("+++"))
                    dels = sum(1 for x in diff_lns if x.startswith("-") and not x.startswith("---"))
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
                        "version_label": version_rank(r["source_rel_path"], notes_str)[1],
                    }
                    for r in ordered
                ],
                "transitions": transitions,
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

    bundle_artifacts: dict[str, Any] = {}
    if bundle_dir is not None:
        bundle_dir.mkdir(parents=True, exist_ok=True)
        perm_p = bundle_dir / "permission_snapshot.json"
        perm_p.write_text(json.dumps(permission_snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
        man_lines = [f"{it['sha256']}  {it['target_rel_path']}" for it in file_manifest]
        man_p = bundle_dir / "MANIFEST.sha256"
        man_p.write_text("\n".join(man_lines) + ("\n" if man_lines else ""), encoding="utf-8")
        bundle_artifacts = {"permission_snapshot": perm_p.name, "manifest_sha256": man_p.name}
        if materialize_dir is not None and materialize_dir.exists():
            tar_p = bundle_dir / "library_bundle.tar.gz"
            with tarfile.open(tar_p, "w:gz") as tf:
                for it in file_manifest:
                    fp = materialize_dir / it["target_rel_path"]
                    if fp.exists():
                        tf.add(fp, arcname=it["target_rel_path"])
            bundle_artifacts["archive_tar_gz"] = tar_p.name
            bundle_artifacts["archive_member_count"] = len(file_manifest)

    return {
        "case_id": case_id,
        "output_contract": case_data.get("output_contract", {}),
        "library_summary": {
            "total_input_files": len(all_files),
            "active_indexed_count": len(active_records),
            "duplicate_archived_count": len(duplicate_records),
            "skipped_or_failed_count": len(skipped),
        },
        "file_manifest": file_manifest,
        "exact_hash_duplicates": exact_hash_duplicates,
        "version_chains": version_chains,
        "metadata_reconciliation": metadata_reconciliation,
        "permission_snapshot": permission_snapshot,
        "bundle_artifacts": bundle_artifacts,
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
        f"- **Total Input Files**: {ls['total_input_files']}",
        f"- **Active Indexed**: {ls['active_indexed_count']} | **Duplicate Archived**: {ls['duplicate_archived_count']} | **Skipped/Anomalous**: {ls['skipped_or_failed_count']}",
        f"- **Exact Hash Duplicate Groups**: {len(data['exact_hash_duplicates'])} | **Version Chains**: {len(data['version_chains'])}",
        "",
        "## File Manifest",
    ]
    for f in data["file_manifest"]:
        lines.append(f"- `{f['file_id']}` `{f['source_rel_path']}` -> `{f['target_rel_path']}` (`{f['disposition']}`, sha256=`{f['sha256'][:12]}...`)")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage research library files, hashes, and version chains.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--materialize-dir", default="")
    parser.add_argument("--bundle-dir", default="")
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    mat_dir = Path(args.materialize_dir) if args.materialize_dir else None
    bnd_dir = Path(args.bundle_dir) if args.bundle_dir else None
    res = analyze_and_organize(Path(args.input_dir), mat_dir, bnd_dir)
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
