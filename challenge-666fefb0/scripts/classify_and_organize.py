#!/usr/bin/env python3
"""
V2.1.0 Zero-dependency (Python 3.9+ stdlib) literature & material auto-classifier,
hierarchical controlled-taxonomy confidence & multi-label tie-break engine,
word-boundary controlled tag generator, fallback-safe auto-namer, bilingual version
differentiator, and idempotent batch organizer for challenge-666fefb0.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any

CLASSIFIER_VERSION = "2.1.0"

UNSAFE_PATH_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
YEAR_RE = re.compile(r"(?<![0-9])(19\d{2}|20\d{2})(?![0-9])")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
NEG_PREFIX_RE = re.compile(
    r"(?:\b(?:without|no|not|neither|nor|absence of|free of|exclude[sd]?|excluding|omitting|apart from|rule[sd]? out)\b|不含|没有|未采用|并非|排除|无)",
    re.I,
)
POS_TRANSITION_RE = re.compile(
    r"\b(?:but|however|while|whereas|and\s+(?:focuses|focus|studies|study|investigates|investigate|examines|examine|explores|explore|targets|target|uses|use|applies|apply)|instead\s+on)\b",
    re.I,
)

DEFAULT_SYNONYMS = {
    "x-ray diffraction": "xrd",
    "scanning electron microscopy": "sem",
    "transmission electron microscopy": "tem",
    "density functional theory": "dft",
    "machine learning": "machine_learning",
    "neural network": "machine_learning",
    "deep learning": "machine_learning",
    "electrochemical impedance spectroscopy": "eis",
    "cyclic voltammetry": "cv",
    "nuclear magnetic resonance": "nmr",
    "x-ray photoelectron spectroscopy": "xps",
}

DEFAULT_FALLBACK_TAXONOMY = {
    "literature_papers": ["abstract", "doi", "journal", "preprint", "arxiv", "introduction", "references"],
    "experimental_data": ["csv", "table", "measurement", "dataset", "spectrum", "curve"],
    "protocols_methods": ["protocol", "method", "procedure", "synthesis", "preparation"],
    "notes_drafts": ["notes", "draft", "todo", "meeting", "memo"],
}


def resolve_input_dir(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if p.exists():
            return p
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir() and any(cand.iterdir()):
            return cand
    if (Path.cwd() / "case.json").exists():
        return Path.cwd()
    return Path(explicit) if explicit else (Path.cwd() / "__no_input__")


def resolve_default_out(subpath: str) -> Path:
    if Path("/app").exists():
        return Path("/app") / subpath
    return Path.cwd() / subpath


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text_resilient(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def kw_in_text(kw: str, text_lower: str) -> bool:
    """Word-boundary match for ASCII keywords; substring match for CJK phrases."""
    k = kw.strip().lower()
    if not k or not text_lower:
        return False
    if CJK_RE.search(k):
        return k in text_lower
    pattern = rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])"
    return re.search(pattern, text_lower) is not None


def kw_in_positive_context(kw: str, text_lower: str) -> bool:
    """Match keyword only when at least one occurrence is outside a local negation clause."""
    k = kw.strip().lower()
    if not k or not text_lower:
        return False
    if CJK_RE.search(k):
        pattern = re.escape(k)
    else:
        pattern = rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])"
    for m in re.finditer(pattern, text_lower):
        prefix = text_lower[max(0, m.start() - 64):m.start()]
        local_clause = re.split(r"[,.;:!?()\[\]，。；：！？（）\n]", prefix)[-1]
        local_clause = POS_TRANSITION_RE.split(local_clause)[-1]
        if not NEG_PREFIX_RE.search(local_clause):
            return True
    return False


def extract_pdf_text(pdf_path: Path, max_chars: int = 3500) -> tuple[str, str]:
    try:
        raw = pdf_path.read_bytes()
    except OSError:
        return "", "read_error"
    if not raw.startswith(b"%PDF"):
        return "", "corrupt_pdf"

    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout[:max_chars], "pdftotext"
        except (OSError, subprocess.TimeoutExpired):
            pass

    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL)
    parts: list[str] = []
    for st in streams:
        data = st
        try:
            data = zlib.decompress(st)
        except zlib.error:
            pass
        lits = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", data)
        if lits:
            parts.append(" ".join(x.decode("latin-1", errors="replace") for x in lits))
    joined = "\n".join(parts)[:max_chars]
    if len(re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "", joined)) < 12:
        return "", "scanned_no_text_layer"
    return joined, "stdlib_fallback"


def extract_docx_text(path: Path, max_chars: int = 3500) -> str:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    parts: list[str] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" in zf.namelist():
                root = ET.fromstring(zf.read("word/document.xml"))
                for p in root.findall(f".//{w_ns}p"):
                    txt = "".join((t.text or "") for t in p.findall(f".//{w_ns}t")).strip()
                    if txt:
                        parts.append(txt)
    except (OSError, zipfile.BadZipFile, ET.ParseError):
        return ""
    return "\n".join(parts)[:max_chars]


def sanitize_token(text: str, max_len: int = 40) -> str:
    cleaned = UNSAFE_PATH_RE.sub("_", text).strip()
    cleaned = re.sub(r"\s+", "_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_.")
    return cleaned[:max_len] if len(cleaned) > max_len else cleaned


def infer_doc_and_version_role(rel_path: str, text: str, meta: dict[str, Any]) -> tuple[str, str]:
    low = f"{rel_path} {text[:800]} {meta.get('doc_type', '')}".lower()
    if any(k in low for k in ("supplementary", "supporting information", "appendix", "_si", "补充材料", "附录")):
        return "supplementary", "supplementary"
    if any(k in low for k in ("arxiv", "biorxiv", "medrxiv", "preprint", "预印本")):
        return "preprint", "preprint"
    if any(k in low for k in ("revised", "revision", "_rev", "修订版", "修改稿")):
        return "journal_article", "revised"
    if any(k in low for k in ("正式版", "终稿", "published")):
        return "journal_article", "published"
    if any(k in low for k in ("draft", "_v1", "草稿")):
        return "notes", "draft"
    if Path(rel_path).suffix.lower() in (".csv", ".tsv", ".xlsx", ".parquet"):
        return "dataset", "dataset"
    if any(k in low for k in ("receipt", "invoice", "reimbursement", "memo")):
        return "notes", "published"
    if kw_in_text("conference", low) and not kw_in_text("registration", low) or kw_in_text("proceedings", low):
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


def build_canonical_filename(ext: str, meta: dict[str, Any], doc_type: str, fallback_stem: str, max_len: int = 96) -> str:
    author = first_author_surname(meta.get("authors"))
    year = str(meta.get("year") or "undated")
    title = str(meta.get("title") or "").strip()
    if author and title:
        base = f"{author}-{year}-{sanitize_token(title, 48)}"
    else:
        base = f"{doc_type}-{year}-{sanitize_token(fallback_stem, 48)}"
    cand = f"{base}{ext.lower()}"
    if len(cand) > max_len:
        cand = f"{base[:max(12, max_len - len(ext))]}{ext.lower()}"
    return cand


def _clean_kw_list(raw_kws: Any, fallback: str) -> list[str]:
    if isinstance(raw_kws, list):
        kws = [str(x).lower().strip() for x in raw_kws if str(x).strip()]
    elif isinstance(raw_kws, str) and raw_kws.strip():
        kws = [raw_kws.lower().strip()]
    else:
        kws = []
    return kws or [fallback.lower().strip()]


def load_taxonomy(case_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse flat or hierarchical taxonomy into normalized entries preserving parent-child links."""
    raw = case_data.get("categories") or case_data.get("taxonomy") or {}
    entries: list[dict[str, Any]] = []

    if isinstance(raw, dict):
        for k, v in raw.items():
            k_str = str(k).strip()
            if isinstance(v, dict):
                parent_kws = _clean_kw_list(v.get("keywords"), k_str)
                children = v.get("children")
                if isinstance(children, dict) and children:
                    for ck, cv in children.items():
                        ck_str = str(ck).strip()
                        child_kws = _clean_kw_list(cv.get("keywords") if isinstance(cv, dict) else cv, ck_str)
                        entries.append({
                            "category": f"{k_str}/{ck_str}",
                            "leaf": ck_str,
                            "parent_category": k_str,
                            "keywords": child_kws,
                            "parent_keywords": parent_kws,
                        })
                else:
                    entries.append({
                        "category": k_str,
                        "leaf": k_str,
                        "parent_category": "",
                        "keywords": parent_kws,
                        "parent_keywords": [],
                    })
            else:
                parent_cat = k_str.split("/", 1)[0] if "/" in k_str else ""
                entries.append({
                    "category": k_str,
                    "leaf": k_str.split("/")[-1],
                    "parent_category": parent_cat,
                    "keywords": _clean_kw_list(v, k_str.split("/")[-1]),
                    "parent_keywords": [parent_cat.lower()] if parent_cat else [],
                })
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                name = str(item.get("name") or item.get("category") or "").strip()
                parent = str(item.get("parent") or "").strip()
                if name:
                    cat = f"{parent}/{name}" if parent and "/" not in name else name
                    entries.append({
                        "category": cat,
                        "leaf": name.split("/")[-1],
                        "parent_category": parent,
                        "keywords": _clean_kw_list(item.get("keywords"), name),
                        "parent_keywords": [parent.lower()] if parent else [],
                    })
            elif isinstance(item, str) and item.strip():
                entries.append({
                    "category": item.strip(),
                    "leaf": item.strip(),
                    "parent_category": "",
                    "keywords": [item.strip().lower()],
                    "parent_keywords": [],
                })

    if not entries:
        for k, kws in DEFAULT_FALLBACK_TAXONOMY.items():
            entries.append({"category": k, "leaf": k, "parent_category": "", "keywords": kws, "parent_keywords": []})
    return entries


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
            txt = read_text_resilient(p)
            for row in csv.DictReader(io.StringIO(txt), delimiter=delim):
                key = str(row.get("rel_path") or row.get("filename") or row.get("file") or "")
                if key:
                    meta_map[key] = dict(row)
    return meta_map


def score_taxonomy_confidence(
    taxonomy_entries: list[dict[str, Any]],
    rel_path: str,
    title: str,
    meta_tags: list[str],
    text_snippet: str,
    classification_mode: str = "multi_label",
) -> dict[str, Any]:
    """Weighted controlled-taxonomy scoring with word boundaries, parent alignment, and out-of-scope calibration."""
    title_l = title.lower()
    meta_l = " ".join(meta_tags).lower()
    path_l = rel_path.lower()
    body_l = text_snippet.lower()

    scored: list[dict[str, Any]] = []
    for order_idx, entry in enumerate(taxonomy_entries):
        cat = entry["category"]
        w_score = 0.0
        strong_hits = 0
        kw_evidence: list[dict[str, Any]] = []
        matched_kws: list[str] = []

        for kw in entry["keywords"]:
            hit_any = False
            for field_name, field_txt, weight, is_strong in (
                ("title", title_l, 3.0, True),
                ("metadata", meta_l, 2.5, True),
                ("path", path_l, 1.5, False),
                ("body", body_l, 1.0, False),
            ):
                checker = kw_in_positive_context if field_name in ("title", "body") else kw_in_text
                if checker(kw, field_txt):
                    w_score += weight
                    if is_strong:
                        strong_hits += 1
                    kw_evidence.append({"keyword": kw, "field": field_name, "weight": weight})
                    hit_any = True
            if hit_any and kw not in matched_kws:
                matched_kws.append(kw)

        # Hierarchical parent alignment bonus (only when child already has >= 1 direct hit)
        if w_score > 0 and entry["parent_keywords"]:
            for pkw in entry["parent_keywords"]:
                if kw_in_positive_context(pkw, title_l) or kw_in_text(pkw, meta_l) or kw_in_positive_context(pkw, body_l):
                    w_score += 0.5
                    kw_evidence.append({"keyword": pkw, "field": "parent_alignment", "weight": 0.5})

        if w_score > 0:
            scored.append({
                "category": cat,
                "parent_category": entry["parent_category"],
                "weighted_score": round(w_score, 3),
                "strong_hits": strong_hits,
                "order_idx": order_idx,
                "matched_keywords": matched_kws,
                "keyword_evidence": kw_evidence,
            })

    if not scored:
        return {
            "primary_category": "uncategorized",
            "parent_category": "",
            "secondary_categories": [],
            "competing_categories": [],
            "confidence": 0.0,
            "ambiguity_margin": 0.0,
            "boundary_status": "out_of_scope",
            "tie_break_reason": "no_taxonomy_match",
            "needs_human_confirmation": True,
            "matched_keywords": [],
            "keyword_evidence": [],
            "classification_mode_applied": classification_mode,
        }

    scored.sort(key=lambda x: (-x["weighted_score"], -x["strong_hits"], x["order_idx"], x["category"]))
    total_score = sum(x["weighted_score"] for x in scored)
    top = scored[0]
    second_score = scored[1]["weighted_score"] if len(scored) > 1 else 0.0

    dominance = top["weighted_score"] / total_score if total_score > 0 else 0.0
    evidence_strength = min(1.0, top["weighted_score"] / 6.0)
    conf = round(0.55 * dominance + 0.45 * evidence_strength, 4)
    if top["strong_hits"] == 0:
        conf = min(conf, 0.72 if top["weighted_score"] > 1.0 else 0.38)
    margin = round((top["weighted_score"] - second_score) / total_score, 4) if total_score > 0 else 0.0

    tied = len(scored) > 1 and scored[0]["weighted_score"] == scored[1]["weighted_score"]
    if tied:
        tie_reason = f"tie_broken_by_strong_hits_and_taxonomy_order ({top['category']} vs {scored[1]['category']})"
    else:
        tie_reason = "highest_weighted_taxonomy_score"

    near_tied = [
        x["category"]
        for x in scored[1:]
        if top["weighted_score"] > 0 and (
            x["weighted_score"] >= 0.75 * top["weighted_score"]
            or (top["weighted_score"] - x["weighted_score"]) <= 0.5
        )
    ]
    runner_ups = [
        x["category"]
        for x in scored[1:]
        if x["weighted_score"] >= max(1.5, 0.25 * top["weighted_score"])
        or x["category"] in near_tied
    ]
    if classification_mode == "single_label":
        sec_cats: list[str] = []
        competing_cats = near_tied
    else:
        sec_cats = runner_ups
        competing_cats = list(runner_ups)

    exact_tie = len(scored) > 1 and top["weighted_score"] == second_score
    low_margin = len(scored) > 1 and margin < 0.15
    multi_label_resolved = (
        classification_mode == "multi_label"
        and not exact_tie
        and top["strong_hits"] >= 1
        and len(sec_cats) >= 1
    )
    if top["strong_hits"] == 0 and top["weighted_score"] <= 1.0 and not exact_tie:
        b_status = "low_evidence_boundary"
    elif (low_margin and not multi_label_resolved) or conf < 0.45:
        b_status = "ambiguous_tie"
    else:
        b_status = "clear_match"

    needs_confirm = bool(conf < 0.45 or (low_margin and not multi_label_resolved) or b_status in ("ambiguous_tie", "low_evidence_boundary"))
    return {
        "primary_category": top["category"],
        "parent_category": top["parent_category"],
        "secondary_categories": sec_cats,
        "competing_categories": competing_cats,
        "confidence": conf,
        "ambiguity_margin": margin,
        "boundary_status": b_status,
        "tie_break_reason": tie_reason,
        "needs_human_confirmation": needs_confirm,
        "matched_keywords": top["matched_keywords"],
        "keyword_evidence": top["keyword_evidence"],
        "classification_mode_applied": classification_mode,
    }


def classify_and_organize(input_dir: Path, materialize_dir: Path | None = None, max_tags: int = 6) -> dict[str, Any]:
    if not input_dir.exists():
        return {
            "classifier_version": CLASSIFIER_VERSION,
            "case_id": "",
            "status": "failed",
            "classification_summary": {"total_input_files": 0, "classified_active_count": 0, "duplicate_archived_count": 0, "unhandled_or_anomalous_count": 0},
            "classified_items": [],
            "controlled_tag_index": {},
            "version_groups": [],
            "unhandled_or_anomalous_files": [],
            "operations_log": [],
            "rollback_plan": [],
            "uncertainties": [{"issue_type": "missing_input_dir", "description": f"Input dir missing: {input_dir}"}],
        }

    case_path = input_dir / "case.json"
    case_data: dict[str, Any] = {}
    if case_path.exists():
        try:
            loaded = json.loads(read_text_resilient(case_path))
            if isinstance(loaded, dict):
                case_data = loaded
        except json.JSONDecodeError:
            case_data = {}

    case_id = str(case_data.get("case_id") or "")
    classification_mode = str(case_data.get("classification_mode") or "multi_label").lower()
    if classification_mode not in ("single_label", "multi_label"):
        classification_mode = "multi_label"

    taxonomy_entries = load_taxonomy(case_data)
    companion_meta = load_companion_meta(input_dir, case_data)
    synonym_map = dict(DEFAULT_SYNONYMS)
    if isinstance(case_data.get("synonym_map"), dict):
        for k, v in case_data["synonym_map"].items():
            synonym_map[str(k).lower()] = str(v).lower()

    all_files = [p for p in sorted(input_dir.rglob("*")) if p.is_file() and p.name not in ("case.json", "task.md")]

    readable_items: list[dict[str, Any]] = []
    unhandled: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []

    if not case_path.exists():
        uncertainties.append({"issue_type": "missing_case_json", "severity": "info", "description": "case.json absent; operated via flexible input discovery.", "manual_review_target": "input_dir"})

    for idx, p in enumerate(all_files, 1):
        rel = p.relative_to(input_dir).as_posix()
        st = p.stat()
        if not os.access(p, os.R_OK):
            unhandled.append({"source_rel_path": rel, "health_status": "unreadable_permission", "reason": f"No read permission ({stat.filemode(st.st_mode)})."})
            uncertainties.append({"issue_type": "unreadable_permission", "severity": "blocking", "description": f"{rel} unreadable.", "manual_review_target": f"file:{rel}"})
            continue
        if st.st_size == 0:
            unhandled.append({"source_rel_path": rel, "health_status": "empty_zero_byte", "reason": "File size is 0 bytes."})
            uncertainties.append({"issue_type": "empty_zero_byte", "severity": "blocking", "description": f"{rel} has 0 bytes.", "manual_review_target": f"file:{rel}"})
            continue
        try:
            fhash = sha256_file(p)
        except OSError as exc:
            unhandled.append({"source_rel_path": rel, "health_status": "corrupt_file", "reason": str(exc)})
            uncertainties.append({"issue_type": "read_error", "severity": "blocking", "description": f"Failed hashing {rel}: {exc}", "manual_review_target": f"file:{rel}"})
            continue

        text_snippet = ""
        if p.suffix.lower() == ".pdf":
            text_snippet, method = extract_pdf_text(p)
            if method == "corrupt_pdf":
                unhandled.append({"source_rel_path": rel, "health_status": "corrupt_file", "reason": "PDF missing %PDF header."})
                uncertainties.append({"issue_type": "corrupt_file", "severity": "blocking", "description": f"PDF {rel} has corrupt header.", "manual_review_target": f"file:{rel}"})
                continue
            if method == "scanned_no_text_layer" or not text_snippet.strip():
                unhandled.append({"source_rel_path": rel, "health_status": "scanned_no_text_layer", "reason": "PDF has no extractable text layer."})
                uncertainties.append({"issue_type": "scanned_no_text_layer", "severity": "blocking", "description": f"PDF {rel} yielded empty text.", "manual_review_target": f"file:{rel}"})
                continue
        elif p.suffix.lower() == ".docx":
            text_snippet = extract_docx_text(p)
        elif p.suffix.lower() in (".txt", ".md", ".json", ".csv", ".tsv", ".bib", ".ris"):
            try:
                raw_txt = read_text_resilient(p)
                if p.suffix.lower() == ".json":
                    json.loads(raw_txt)
                text_snippet = raw_txt[:3500]
            except json.JSONDecodeError as exc:
                unhandled.append({"source_rel_path": rel, "health_status": "corrupt_file", "reason": f"Invalid JSON: {exc}"})
                uncertainties.append({"issue_type": "corrupt_json", "severity": "blocking", "description": f"{rel} invalid JSON: {exc}", "manual_review_target": f"file:{rel}"})
                continue

        comp = companion_meta.get(rel) or companion_meta.get(p.name) or {}
        meta: dict[str, Any] = {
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
        if not meta["title"] and text_snippet and p.suffix.lower() in (".txt", ".md", ".pdf", ".docx"):
            lines_ne = [ln.strip() for ln in text_snippet.splitlines() if ln.strip()]
            first_ln = lines_ne[0] if lines_ne else ""
            second_ln = lines_ne[1] if len(lines_ne) > 1 else ""
            has_setext_underline = bool(second_ln and re.match(r"^(?:={3,}|-{3,})\s*$", second_ln))
            is_explicit_heading = bool(
                re.match(r"^(?:#{1,3}\s+|(?:title|标题|题名)\s*[:：]\s*)", first_ln, re.I)
                or has_setext_underline
                or p.suffix.lower() in (".pdf", ".docx")
            )
            if first_ln and is_explicit_heading:
                cleaned_title = re.sub(r"^(?:#{1,3}\s+|(?:title|标题|题名)\s*[:：]\s*)", "", first_ln, flags=re.I).strip()
                meta["title"] = cleaned_title[:140]
        if not meta["authors"] and text_snippet:
            m_au = re.search(r"^(?:authors?|作者)[:：]\s*(.+)$", text_snippet[:600], re.M | re.I)
            if m_au:
                meta["authors"] = [m_au.group(1).strip()]
        if not meta["year"]:
            m_yr = YEAR_RE.search(p.name) or re.search(r"(?:year|年份|published)[:：\s]*\b(19\d{2}|20\d{2})\b", text_snippet[:400], re.I)
            if m_yr:
                meta["year"] = int(m_yr.group(1))

        doc_type, version_role = infer_doc_and_version_role(rel, text_snippet, meta)
        meta_tags = [str(t) for t in comp.get("tags", [])] if isinstance(comp.get("tags"), list) else []
        tax_score = score_taxonomy_confidence(
            taxonomy_entries, rel, str(meta.get("title") or ""), meta_tags, text_snippet, classification_mode
        )
        primary_cat = tax_score["primary_category"]
        secondary_cats = tax_score["secondary_categories"]
        basis = (
            f"Matched taxonomy '{primary_cat}' (conf={tax_score['confidence']}, margin={tax_score['ambiguity_margin']}, "
            f"tie_break={tax_score['tie_break_reason']}) via {tax_score['matched_keywords']}."
            if tax_score["matched_keywords"]
            else f"No taxonomy keyword matched; classified under 'uncategorized' ({doc_type})."
        )

        hay = f"{rel} {meta.get('title') or ''} {text_snippet}".lower()
        raw_tags: list[str] = []
        for phrase, canon in synonym_map.items():
            if kw_in_positive_context(phrase, hay) or kw_in_positive_context(canon, hay):
                raw_tags.append(canon)
        if primary_cat != "uncategorized":
            raw_tags.append(sanitize_token(primary_cat.split("/")[-1].lower(), 32))
        for sc in secondary_cats:
            raw_tags.append(sanitize_token(sc.split("/")[-1].lower(), 32))
        for t in meta_tags:
            tl = t.lower().strip()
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
            "parent_category": tax_score["parent_category"],
            "secondary_categories": secondary_cats,
            "competing_categories": tax_score["competing_categories"],
            "classification_confidence": tax_score["confidence"],
            "ambiguity_margin": tax_score["ambiguity_margin"],
            "boundary_status": tax_score["boundary_status"],
            "tie_break_reason": tax_score["tie_break_reason"],
            "needs_human_confirmation": tax_score["needs_human_confirmation"],
            "classification_mode_applied": tax_score["classification_mode_applied"],
            "controlled_tags": controlled_tags,
            "keyword_evidence": tax_score["keyword_evidence"],
            "classification_basis": basis,
            "canonical_filename": canon_fname,
            "abs_path": p,
        })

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
        cat_dir = "/".join(sanitize_token(seg, 40) for seg in item["primary_category"].split("/") if seg) or "uncategorized"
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
            "metadata": {k: v for k, v in item["metadata"].items() if k != "doc_type"},
            "primary_category": item["primary_category"],
            "parent_category": item["parent_category"],
            "secondary_categories": item["secondary_categories"],
            "competing_categories": item["competing_categories"],
            "classification_confidence": item["classification_confidence"],
            "ambiguity_margin": item["ambiguity_margin"],
            "boundary_status": item["boundary_status"],
            "tie_break_reason": item["tie_break_reason"],
            "needs_human_confirmation": item["needs_human_confirmation"],
            "classification_mode_applied": item["classification_mode_applied"],
            "doc_type": item["doc_type"],
            "version_role": item["version_role"],
            "controlled_tags": item["controlled_tags"],
            "keyword_evidence": item["keyword_evidence"],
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
        clean_stem = re.sub(
            r"[_\-\s]*(preprint|published|v\d+|draft|rev\d*|si|预印本|正式版|终稿|修订版|补充材料)$",
            "",
            item["abs_path"].stem.lower(),
        )
        if clean_stem:
            cand_keys.append(f"stem:{clean_stem}")
        raw_t = re.sub(r"（(预印本|正式版|终稿|修订版|草稿)）|\((preprint|published|revised|draft)\)", "", str(item["metadata"].get("title") or ""), flags=re.I)
        norm_t = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", raw_t.lower()).strip()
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

    for it in classified_items:
        if it["primary_category"] == "uncategorized":
            uncertainties.append({
                "issue_type": "out_of_scope",
                "severity": "review",
                "description": f"{it['source_rel_path']} matched no taxonomy keywords; quarantined under 'uncategorized'.",
                "manual_review_target": f"file:{it['source_rel_path']}",
            })
        elif it["boundary_status"] == "ambiguous_tie" and it["needs_human_confirmation"]:
            uncertainties.append({
                "issue_type": "ambiguous_tie",
                "severity": "review",
                "description": f"{it['source_rel_path']} has ambiguous classification tie ({it['primary_category']} vs {it['competing_categories']}, margin={it['ambiguity_margin']}).",
                "manual_review_target": f"file:{it['source_rel_path']}",
            })

    has_uncat = any(it["primary_category"] == "uncategorized" for it in classified_items)
    has_ties = any(it["boundary_status"] == "ambiguous_tie" and it["needs_human_confirmation"] for it in classified_items)
    if len(all_files) == 0:
        status = "cannot_determine"
    elif unhandled or has_uncat or has_ties:
        status = "partial"
    else:
        status = "success"

    cs = {
        "total_input_files": len(all_files),
        "classified_active_count": len(active_items),
        "duplicate_archived_count": len(dup_items),
        "unhandled_or_anomalous_count": len(unhandled),
    }
    status_reason = (
        "No input files found in finite snapshot."
        if len(all_files) == 0
        else (
            f"Classified {cs['classified_active_count']} active files, archived {cs['duplicate_archived_count']} duplicates, "
            f"and flagged {cs['unhandled_or_anomalous_count']} unhandled files."
        )
    )

    return {
        "classifier_version": CLASSIFIER_VERSION,
        "input_dir": str(input_dir),
        "case_id": case_id,
        "status": status,
        "status_reason": status_reason,
        "output_contract": case_data.get("output_contract", {}),
        "classification_summary": cs,
        "classified_items": classified_items,
        "controlled_tag_index": controlled_tag_index,
        "version_groups": version_groups,
        "unhandled_or_anomalous_files": unhandled,
        "operations_log": operations_log,
        "rollback_plan": rollback_plan,
        "uncertainties": uncertainties,
    }


def build_result_payload(analysis_data: dict[str, Any], out_dir: Path | None = None) -> dict[str, Any]:
    cs = analysis_data.get("classification_summary") or {}
    items = list(analysis_data.get("classified_items") or [])
    evidence = [
        {
            "element_id": f"EV-{idx}",
            "source_document_id": it.get("source_rel_path", "input"),
            "locator": "file_metadata_and_text",
            "verbatim_excerpt": it.get("source_rel_path", ""),
        }
        for idx, it in enumerate(items[:5], 1)
    ]
    payload: dict[str, Any] = {
        "case_id": str(analysis_data.get("case_id") or ""),
        "status": str(analysis_data.get("status") or "success"),
        "status_reason": str(analysis_data.get("status_reason") or "Auto-classification complete."),
        "result": {
            "classification_summary": cs,
            "classified_items": items,
            "controlled_tag_index": analysis_data.get("controlled_tag_index") or {},
            "version_groups": analysis_data.get("version_groups") or [],
            "unhandled_or_anomalous_files": analysis_data.get("unhandled_or_anomalous_files") or [],
            "operations_log": analysis_data.get("operations_log") or [],
            "rollback_plan": analysis_data.get("rollback_plan") or [],
        },
        "evidence": evidence,
        "uncertainties": list(analysis_data.get("uncertainties") or []),
    }
    contract = analysis_data.get("output_contract") or {}
    if out_dir is not None and isinstance(contract, dict):
        report_md = render_markdown(analysis_data)
        for key, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                vp = str(spec["value"])
                if vp != "result.json":
                    tp = out_dir / vp
                    tp.parent.mkdir(parents=True, exist_ok=True)
                    if vp.endswith(".json"):
                        tp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                    else:
                        tp.write_text(report_md, encoding="utf-8")
                    payload.setdefault(key, vp)
            elif key not in payload:
                payload[key] = payload["result"].get(key, payload["status_reason"])
    return payload


def render_markdown(data: dict[str, Any]) -> str:
    cs = data["classification_summary"]
    lines = [
        f"# Auto-Classification & Batch Organization Report (`{data['case_id'] or 'AUTO'}`)",
        "",
        f"- **Status**: `{data.get('status', 'success')}`",
        f"- **Total Files**: {cs['total_input_files']} | **Classified Active**: {cs['classified_active_count']} | **Duplicate Archived**: {cs['duplicate_archived_count']} | **Unhandled**: {cs['unhandled_or_anomalous_count']}",
        f"- **Controlled Tags**: {list(data['controlled_tag_index'].keys())}",
        "",
        "## Classified Items",
    ]
    for it in data["classified_items"]:
        lines.append(
            f"- `{it['file_id']}` `{it['source_rel_path']}` -> `{it['target_rel_path']}` "
            f"(cat=`{it['primary_category']}`, conf={it['classification_confidence']}, tags={it['controlled_tags']})"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-classify, tag, rename, and organize research files.")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--materialize-dir", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--md-out", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--emit-result", action="store_true", help="Optionally emit draft result.json to --out-dir.")
    args = parser.parse_args()

    in_dir = resolve_input_dir(args.input_dir or None)
    mat_dir = Path(args.materialize_dir) if args.materialize_dir else resolve_default_out("work/classified_library")
    out_p = Path(args.out) if args.out else resolve_default_out("work/classification_analysis.json")

    res = classify_and_organize(in_dir, mat_dir)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(res), encoding="utf-8")
    if args.emit_result:
        out_dir = Path(args.out_dir) if args.out_dir else resolve_default_out("output")
        out_dir.mkdir(parents=True, exist_ok=True)
        payload = build_result_payload(res, out_dir)
        (out_dir / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote classification analysis (active={res['classification_summary']['classified_active_count']}) -> {out_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
