#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) literature & material auto-classifier,
controlled tag generator, fallback-safe auto-namer, version differentiator,
and idempotent batch organizer for challenge-666fefb0.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Any


UNSAFE_PATH_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")

DEFAULT_SYNONYMS = {
    "x-ray diffraction": "xrd",
    "scanning electron microscopy": "sem",
    "transmission electron microscopy": "tem",
    "density functional theory": "dft",
    "machine learning": "machine_learning",
    "neural network": "machine_learning",
}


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
        if proc.returncode == 0:
            return proc.stdout[:max_chars], "pdftotext"
        return "", "pdftotext_error"
    except (OSError, subprocess.TimeoutExpired):
        return "", "pdftotext_timeout"


def sanitize_token(text: str, max_len: int = 40) -> str:
    cleaned = UNSAFE_PATH_RE.sub("_", text).strip()
    cleaned = re.sub(r"\s+", "_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_.")
    return cleaned[:max_len] if len(cleaned) > max_len else cleaned


def infer_doc_and_version_role(rel_path: str, text: str, meta: dict[str, Any]) -> tuple[str, str]:
    low = f"{rel_path} {text[:800]} {meta.get('doc_type', '')}".lower()
    if any(k in low for k in ("supplementary", "supporting information", "appendix", "_si")):
        return "supplementary", "supplementary"
    if any(k in low for k in ("arxiv", "biorxiv", "medrxiv", "preprint")):
        return "preprint", "preprint"
    if any(k in low for k in ("revised", "revision", "_rev")):
        return "journal_article", "revised"
    if any(k in low for k in ("draft", "_v1")):
        return "notes", "draft"
    if Path(rel_path).suffix.lower() in (".csv", ".tsv", ".xlsx", ".parquet"):
        return "dataset", "dataset"
    if "conference" in low or "proceedings" in low:
        return "conference_paper", "published"
    if Path(rel_path).suffix.lower() == ".pdf" or meta.get("doi"):
        return "journal_article", "published"
    return "notes", "published"


def first_author_surname(authors: Any) -> str:
    if not authors:
        return ""
    if isinstance(authors, list) and authors:
        first = authors[0]
        name = str(first.get("family") or first.get("last") or first.get("name") or "") if isinstance(first, dict) else str(first)
    else:
        name = str(authors).split(";")[0].split(" and ")[0]
    name = name.strip()
    if "," in name:
        return sanitize_token(name.split(",", 1)[0], 24)
    parts = sanitize_token(name, 48).split("_")
    return parts[-1] if parts else ""


def build_canonical_filename(ext: str, meta: dict[str, Any], doc_type: str, fallback_stem: str, max_chars: int = 96) -> str:
    author = first_author_surname(meta.get("authors"))
    year = str(meta.get("year") or "undated")
    title = str(meta.get("title") or "").strip()
    if author and title:
        base = f"{author}-{year}-{sanitize_token(title, 48)}"
    else:
        base = f"{doc_type}-{year}-{sanitize_token(fallback_stem, 48)}"
    cand = f"{base}{ext.lower()}"
    if len(cand) > max_chars:
        cand = f"{base[:max(12, max_chars - len(ext))]}{ext.lower()}"
    return cand


def load_taxonomy(case_data: dict[str, Any]) -> dict[str, list[str]]:
    raw = case_data.get("categories") or case_data.get("taxonomy") or {}
    tax: dict[str, list[str]] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            kws = [str(x).lower().strip() for x in (v if isinstance(v, list) else [v]) if str(x).strip()]
            tax[str(k)] = kws or [str(k).lower()]
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                name = str(item.get("name") or item.get("category") or "")
                kws = [str(x).lower().strip() for x in (item.get("keywords") or [name]) if str(x).strip()]
                if name:
                    tax[name] = kws
            elif isinstance(item, str) and item.strip():
                tax[item.strip()] = [item.strip().lower()]
    return tax


def load_companion_meta(input_dir: Path, case_data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    meta_map: dict[str, dict[str, Any]] = {}
    for item in case_data.get("metadata_records", []) or case_data.get("files_metadata", []) or []:
        if isinstance(item, dict):
            key = str(item.get("rel_path") or item.get("filename") or item.get("file") or "")
            if key:
                meta_map[key] = item
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in ("case.json", "task.md"):
            continue
        if p.suffix.lower() in (".csv", ".tsv") and any(k in p.name.lower() for k in ("meta", "manifest", "catalog")):
            delim = "\t" if p.suffix.lower() == ".tsv" else ","
            with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                for row in csv.DictReader(fh, delimiter=delim):
                    key = str(row.get("rel_path") or row.get("filename") or row.get("file") or "")
                    if key:
                        meta_map[key] = dict(row)
    return meta_map


def classify_and_organize(input_dir: Path, materialize_dir: Path | None = None, max_tags: int = 6) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    case_id = str(case_data.get("case_id") or "UNKNOWN_CASE")
    taxonomy = load_taxonomy(case_data)
    companion_meta = load_companion_meta(input_dir, case_data)
    synonym_map = dict(DEFAULT_SYNONYMS)
    if isinstance(case_data.get("synonym_map"), dict):
        for k, v in case_data["synonym_map"].items():
            synonym_map[str(k).lower()] = str(v).lower()

    all_files = [p for p in sorted(input_dir.rglob("*")) if p.is_file() and p.name not in ("case.json", "task.md")]

    readable_items: list[dict[str, Any]] = []
    unhandled: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []

    for idx, p in enumerate(all_files, 1):
        rel = p.relative_to(input_dir).as_posix()
        st = p.stat()
        if not os.access(p, os.R_OK):
            unhandled.append({"source_rel_path": rel, "health_status": "unreadable_permission", "reason": f"No read permission ({stat.filemode(st.st_mode)})."})
            uncertainties.append({"issue_type": "unreadable_permission", "description": f"{rel} unreadable.", "manual_review_target": f"file:{rel}"})
            continue
        if st.st_size == 0:
            unhandled.append({"source_rel_path": rel, "health_status": "empty_zero_byte", "reason": "File size is 0 bytes."})
            uncertainties.append({"issue_type": "empty_zero_byte", "description": f"{rel} has 0 bytes.", "manual_review_target": f"file:{rel}"})
            continue
        try:
            fhash = sha256_file(p)
        except OSError as exc:
            unhandled.append({"source_rel_path": rel, "health_status": "corrupt_file", "reason": str(exc)})
            uncertainties.append({"issue_type": "read_error", "description": f"Failed hashing {rel}: {exc}", "manual_review_target": f"file:{rel}"})
            continue

        text_snippet = ""
        if p.suffix.lower() == ".pdf":
            text_snippet, method = extract_pdf_text(p)
            if method == "pdftotext" and not text_snippet.strip():
                unhandled.append({"source_rel_path": rel, "health_status": "scanned_no_text_layer", "reason": "PDF has no extractable text layer."})
                uncertainties.append({"issue_type": "scanned_no_text_layer", "description": f"PDF {rel} yielded empty text.", "manual_review_target": f"file:{rel}"})
                continue
        elif p.suffix.lower() in (".txt", ".md", ".json", ".csv", ".tsv", ".bib", ".ris"):
            try:
                raw_txt = p.read_text(encoding="utf-8", errors="replace")
                if p.suffix.lower() == ".json":
                    json.loads(raw_txt)
                text_snippet = raw_txt[:3000]
            except json.JSONDecodeError as exc:
                unhandled.append({"source_rel_path": rel, "health_status": "corrupt_file", "reason": f"Invalid JSON: {exc}"})
                uncertainties.append({"issue_type": "corrupt_json", "description": f"{rel} invalid JSON: {exc}", "manual_review_target": f"file:{rel}"})
                continue

        comp = companion_meta.get(rel) or companion_meta.get(p.name) or {}
        meta = {
            "title": comp.get("title"),
            "authors": comp.get("authors"),
            "year": comp.get("year"),
            "doi": comp.get("doi"),
            "doc_type": comp.get("doc_type"),
        }
        if not meta["doi"] and text_snippet:
            m_doi = DOI_RE.search(text_snippet)
            if m_doi:
                meta["doi"] = m_doi.group(1).lower()
        if not meta["title"] and text_snippet and p.suffix.lower() in (".txt", ".md", ".pdf"):
            first_ln = next((ln.strip("# ").strip() for ln in text_snippet.splitlines() if ln.strip()), "")
            if first_ln:
                meta["title"] = first_ln[:140]
        if not meta["year"]:
            m_yr = YEAR_RE.search(p.name)
            if m_yr:
                meta["year"] = int(m_yr.group(1))

        doc_type, version_role = infer_doc_and_version_role(rel, text_snippet, meta)
        hay = f"{rel} {meta.get('title') or ''} {text_snippet}".lower()

        # Classification against taxonomy
        matched_cats: list[tuple[str, int, list[str]]] = []
        for cat, kws in taxonomy.items():
            hits = [kw for kw in kws if kw in hay]
            if hits:
                matched_cats.append((cat, len(hits), hits))
        matched_cats.sort(key=lambda x: (-x[1], x[0]))

        if matched_cats:
            primary_cat = matched_cats[0][0]
            secondary_cats = [x[0] for x in matched_cats[1:]]
            basis = f"Matched taxonomy category '{primary_cat}' via keywords {matched_cats[0][2]}."
        else:
            primary_cat = "uncategorized"
            secondary_cats = []
            basis = f"No taxonomy keyword matched; classified under 'uncategorized' ({doc_type})."

        # Controlled tags (normalized + capped)
        raw_tags: list[str] = []
        for phrase, canon in synonym_map.items():
            if phrase in hay or canon in hay:
                raw_tags.append(canon)
        for c, _, _ in matched_cats:
            raw_tags.append(sanitize_token(c.lower(), 32))
        if isinstance(comp.get("tags"), list):
            for t in comp["tags"]:
                tl = str(t).lower().strip()
                raw_tags.append(synonym_map.get(tl, sanitize_token(tl, 32)))
        controlled_tags: list[str] = []
        for t in raw_tags:
            if t and t not in controlled_tags:
                controlled_tags.append(t)
            if len(controlled_tags) >= max_tags:
                break

        canon_fname = build_canonical_filename(p.suffix, meta, doc_type, p.stem)
        readable_items.append({
            "file_id": f"C-{idx:03d}",
            "source_rel_path": rel,
            "sha256": fhash,
            "metadata": meta,
            "doc_type": doc_type,
            "version_role": version_role,
            "primary_category": primary_cat,
            "secondary_categories": secondary_cats,
            "controlled_tags": controlled_tags,
            "classification_basis": basis,
            "canonical_filename": canon_fname,
            "abs_path": p,
        })

    # Deduplicate by SHA-256
    by_hash: dict[str, list[dict[str, Any]]] = {}
    for item in readable_items:
        by_hash.setdefault(item["sha256"], []).append(item)

    active_items: list[dict[str, Any]] = []
    dup_items: list[dict[str, Any]] = []
    for fhash, grp in by_hash.items():
        grp_sorted = sorted(
            grp,
            key=lambda x: (
                1 if any(k in x["source_rel_path"].lower() for k in ("alias", "copy", "dup")) else 0,
                0 if x["metadata"].get("authors") or x["metadata"].get("title") else 1,
                len(x["source_rel_path"]),
                x["source_rel_path"],
            ),
        )
        active_items.append(grp_sorted[0])
        for d in grp_sorted[1:]:
            d["duplicate_of"] = grp_sorted[0]["source_rel_path"]
            dup_items.append(d)

    if materialize_dir is not None:
        materialize_dir.mkdir(parents=True, exist_ok=True)

    used_targets: set[str] = set()
    classified_items: list[dict[str, Any]] = []
    operations_log: list[dict[str, Any]] = []
    rollback_plan: list[dict[str, Any]] = []
    controlled_tag_index: dict[str, list[str]] = {}

    for item in active_items:
        yr_dir = str(item["metadata"].get("year") or "undated")
        cat_dir = sanitize_token(item["primary_category"], 40) or "uncategorized"
        fname = item["canonical_filename"]
        target = f"{cat_dir}/{item['doc_type']}/{yr_dir}/{fname}"
        if target in used_targets:
            stem, dot, ext = fname.rpartition(".")
            fname = f"{stem}_{item['sha256'][:8]}.{ext}" if dot else f"{fname}_{item['sha256'][:8]}"
            target = f"{cat_dir}/{item['doc_type']}/{yr_dir}/{fname}"
        used_targets.add(target)

        verified = True
        if materialize_dir is not None:
            dst = materialize_dir / target
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item["abs_path"], dst)
            verified = sha256_file(dst) == item["sha256"]

        for tag in item["controlled_tags"]:
            controlled_tag_index.setdefault(tag, []).append(item["file_id"])

        classified_items.append({
            "file_id": item["file_id"],
            "source_rel_path": item["source_rel_path"],
            "target_rel_path": target,
            "canonical_filename": fname,
            "primary_category": item["primary_category"],
            "secondary_categories": item["secondary_categories"],
            "doc_type": item["doc_type"],
            "version_role": item["version_role"],
            "controlled_tags": item["controlled_tags"],
            "classification_basis": item["classification_basis"],
            "sha256": item["sha256"],
            "hash_verified": verified,
            "disposition": "classified_active",
        })
        operations_log.append({"op": "classify_copy", "src": item["source_rel_path"], "dst": target, "sha256": item["sha256"], "hash_verified": verified})
        rollback_plan.append({"action": "remove_copy", "target": target, "original_src": item["source_rel_path"], "sha256": item["sha256"]})

    for d in dup_items:
        fname = d["canonical_filename"]
        target = f"_duplicates_archive/{d['sha256'][:8]}_{fname}"
        while target in used_targets:
            target = f"_duplicates_archive/{d['sha256'][:8]}_{len(used_targets)}_{fname}"
        used_targets.add(target)
        verified = True
        if materialize_dir is not None:
            dst = materialize_dir / target
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(d["abs_path"], dst)
            verified = sha256_file(dst) == d["sha256"]
        operations_log.append({"op": "archive_duplicate", "src": d["source_rel_path"], "dst": target, "sha256": d["sha256"], "hash_verified": verified})
        rollback_plan.append({"action": "remove_copy", "target": target, "original_src": d["source_rel_path"], "sha256": d["sha256"]})

    # Group logical versions across DOI, clean stem, or normalized title
    prec = {"published": 4, "revised": 3, "preprint": 2, "supplementary": 1, "draft": 0, "dataset": 2}
    n_act = len(active_items)
    parent = list(range(n_act))

    def find_root(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find_root(a), find_root(b)
        if ra != rb:
            parent[rb] = ra

    key_owner: dict[str, int] = {}
    for idx_a, item in enumerate(active_items):
        cand_keys: list[str] = []
        if item["metadata"].get("doi"):
            cand_keys.append(f"doi:{str(item['metadata']['doi']).lower()}")
        clean_stem = re.sub(r"[_\-\s]*(preprint|published|v\d+|draft|rev\d*|si)$", "", item["abs_path"].stem.lower())
        if clean_stem:
            cand_keys.append(f"stem:{clean_stem}")
        norm_t = re.sub(r"[^a-z0-9]+", " ", str(item["metadata"].get("title") or "").lower()).strip()
        if norm_t:
            cand_keys.append(f"title:{norm_t}")
        for ck in cand_keys:
            if ck in key_owner:
                union(key_owner[ck], idx_a)
            else:
                key_owner[ck] = idx_a

    by_logical: dict[int, list[dict[str, Any]]] = {}
    for idx_a, item in enumerate(active_items):
        by_logical.setdefault(find_root(idx_a), []).append(item)

    version_groups: list[dict[str, Any]] = []
    vg_idx = 0
    for root_id in sorted(by_logical):
        grp = by_logical[root_id]
        if len(grp) > 1:
            vg_idx += 1
            ordered = sorted(grp, key=lambda x: (prec.get(x["version_role"], 0), x["source_rel_path"]))
            lkey = next((str(x["metadata"]["doi"]) for x in reversed(ordered) if x["metadata"].get("doi")), ordered[-1]["abs_path"].stem)
            version_groups.append({
                "group_id": f"VG-{vg_idx:03d}",
                "logical_key": lkey,
                "primary_keep": ordered[-1]["source_rel_path"],
                "archived_versions": [x["source_rel_path"] for x in ordered[:-1]],
            })

    return {
        "case_id": case_id,
        "output_contract": case_data.get("output_contract", {}),
        "classification_summary": {
            "total_input_files": len(all_files),
            "classified_active_count": len(active_items),
            "duplicate_archived_count": len(dup_items),
            "unhandled_or_anomalous_count": len(unhandled),
        },
        "classified_items": classified_items,
        "controlled_tag_index": controlled_tag_index,
        "version_groups": version_groups,
        "unhandled_or_anomalous_files": unhandled,
        "operations_log": operations_log,
        "rollback_plan": rollback_plan,
        "uncertainties": uncertainties,
    }


def render_markdown(data: dict[str, Any]) -> str:
    cs = data["classification_summary"]
    lines = [
        f"# Auto-Classification & Batch Organization Report (`{data['case_id']}`)",
        "",
        f"- **Total Files**: {cs['total_input_files']} | **Classified Active**: {cs['classified_active_count']} | **Duplicate Archived**: {cs['duplicate_archived_count']} | **Unhandled**: {cs['unhandled_or_anomalous_count']}",
        f"- **Controlled Tags**: {list(data['controlled_tag_index'].keys())}",
        "",
        "## Classified Items",
    ]
    for it in data["classified_items"]:
        lines.append(f"- `{it['file_id']}` `{it['source_rel_path']}` -> `{it['target_rel_path']}` (cat=`{it['primary_category']}`, tags={it['controlled_tags']})")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-classify, tag, rename, and organize research files.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--materialize-dir", default="")
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    mat_dir = Path(args.materialize_dir) if args.materialize_dir else None
    res = classify_and_organize(Path(args.input_dir), mat_dir)
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(res), encoding="utf-8")
    print(f"Wrote classification analysis to {out_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
