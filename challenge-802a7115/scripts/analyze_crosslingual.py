#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) cross-language literature analyzer
for challenge-802a7115.

Inventories /input (case.json, task.md, Crossref/EuropePMC/publisher payloads,
CSV/TSV, and PDFs via pdftotext), detects script/body language, classifies
views (original_body, publisher_full_translation, english_abstract_only,
bilingual_edition, exact_duplicate), deduplicates views into canonical works,
and audits term alignment and source/DOI/attribution boundaries.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
WS_RE = re.compile(r"\s+")
PT_DIACRITIC_RE = re.compile(r"[ãõçáéíóúâêôà]", re.I)
PT_STOP_RE = re.compile(r"\b(?:para|com|uma|dos|das|não|entre|sobre|método|estudo|análise|população|pesquisa)\b", re.I)
DE_STOP_RE = re.compile(r"[äöüß]|\b(?:und|der|die|das|mit|für|untersuchung|analyse)\b", re.I)
ES_STOP_RE = re.compile(r"[ñ¿¡]|\b(?:para|con|una|los|las|sobre|estudio|análisis)\b", re.I)
EN_STOP_RE = re.compile(r"\b(?:the|and|with|for|from|study|analysis|method|results|using|based)\b", re.I)

ALLOWED_VIEW_TYPES = {
    "original_body",
    "publisher_full_translation",
    "english_abstract_only",
    "bilingual_edition",
    "exact_duplicate",
    "unknown_view",
}


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    s = DOI_PREFIX_RE.sub("", str(val).strip())
    return s.lower().strip()


def norm_text(val: Any) -> str:
    if not val:
        return ""
    s = unicodedata.normalize("NFKC", str(val)).lower()
    s = re.sub(r"[^\w\s]", " ", s, flags=re.UNICODE)
    return WS_RE.sub(" ", s).strip()


def detect_language(text: str, hint: str = "") -> str:
    hint_l = (hint or "").strip().lower()
    if hint_l in ("en", "english"):
        return "en"
    if hint_l in ("pt", "portuguese", "pt-br", "pt_br"):
        return "pt"
    if hint_l in ("zh", "zh-cn", "zh-tw", "chinese"):
        return "zh"
    if hint_l in ("ja", "japanese"):
        return "ja"
    if hint_l in ("de", "german"):
        return "de"
    if hint_l in ("es", "spanish"):
        return "es"
    if hint_l in ("fr", "french"):
        return "fr"

    t = (text or "").strip()
    if not t:
        return "unknown"
    cjk = sum(1 for ch in t if "\u4e00" <= ch <= "\u9fff")
    kana = sum(1 for ch in t if "\u3040" <= ch <= "\u30ff")
    if kana >= 2:
        return "ja"
    if cjk >= 3:
        return "zh"
    pt_hits = len(PT_DIACRITIC_RE.findall(t)) + 2 * len(PT_STOP_RE.findall(t))
    en_hits = len(EN_STOP_RE.findall(t))
    de_hits = len(DE_STOP_RE.findall(t))
    es_hits = len(ES_STOP_RE.findall(t))
    scores = {"pt": pt_hits, "en": en_hits, "de": de_hits, "es": es_hits}
    best_lang, best_score = max(scores.items(), key=lambda kv: kv[1])
    if best_score > 0:
        return best_lang
    return "en" if re.search(r"[a-zA-Z]{3,}", t) else "unknown"


def title_jaccard(t1: str, t2: str) -> float:
    s1 = set(norm_text(t1).split())
    s2 = set(norm_text(t2).split())
    if not s1 or not s2:
        return 0.0
    return len(s1 & s2) / len(s1 | s2)


def extract_pdf_preview(pdf_path: Path, max_chars: int = 2000) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    text = ""
    method = "none"
    if pdftotext:
        try:
            proc = subprocess.run(
                [pdftotext, str(pdf_path), "-"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0:
                text = proc.stdout[:max_chars]
                method = "pdftotext"
        except (OSError, subprocess.TimeoutExpired):
            pass
    return {
        "filename": pdf_path.name,
        "size_bytes": pdf_path.stat().st_size,
        "extraction_method": method,
        "detected_language": detect_language(text),
        "preview": text.strip(),
    }


def load_tabular(path: Path) -> list[dict[str, Any]]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        return [dict(row) for row in csv.DictReader(fh, delimiter=delim)]


def classify_view(raw: dict[str, Any], body_text: str, abstract_text: str) -> tuple[str, bool]:
    explicit = str(raw.get("view_type") or raw.get("edition_type") or raw.get("version_type") or "").strip().lower()
    if explicit in ALLOWED_VIEW_TYPES:
        full_access = bool(raw.get("full_body_accessible", explicit not in ("english_abstract_only", "exact_duplicate", "unknown_view")))
        return explicit, full_access
    if raw.get("is_exact_duplicate") is True:
        return "exact_duplicate", False
    if raw.get("is_translation") is True or raw.get("translation_of") or raw.get("translated_from_doi"):
        return "publisher_full_translation", bool(body_text or raw.get("full_body_accessible", True))
    if raw.get("abstract_only") is True or (abstract_text and not body_text and raw.get("full_body_accessible") is False):
        return "english_abstract_only", False
    if body_text:
        return "original_body", True
    if abstract_text and not body_text:
        return "english_abstract_only", False
    return "unknown_view", bool(raw.get("full_body_accessible", False))


def normalize_view(raw: dict[str, Any], idx: int) -> dict[str, Any]:
    vid = str(raw.get("view_id") or raw.get("id") or raw.get("record_id") or f"VIEW-{idx:03d}")
    title = raw.get("title") or ""
    if isinstance(title, list):
        title = str(title[0]) if title else ""
    title = str(title).strip()
    abstract = str(raw.get("abstract") or raw.get("english_abstract") or "").strip()
    body = str(raw.get("body") or raw.get("full_text") or raw.get("body_excerpt") or "").strip()
    doi = norm_doi(raw.get("doi") or raw.get("DOI")) or "missing"
    source = str(raw.get("source") or raw.get("source_db") or raw.get("publisher") or "unspecified").strip()
    attribution = str(raw.get("attribution") or raw.get("authors") or raw.get("author") or source).strip()
    if isinstance(raw.get("authors"), list):
        attribution = "; ".join(
            str(a.get("name") or a.get("family") or a) if isinstance(a, dict) else str(a)
            for a in raw["authors"]
        ) or source

    vtype, full_access = classify_view(raw, body, abstract)
    body_lang_hint = str(raw.get("body_language") or raw.get("language") or "")
    body_lang = detect_language(body or title, body_lang_hint)
    if vtype == "english_abstract_only" and not body and raw.get("original_body_language"):
        body_lang = detect_language("", str(raw["original_body_language"]))
    meta_lang = detect_language(f"{title} {abstract}", str(raw.get("metadata_language") or ""))
    work_hint = str(raw.get("work_id") or raw.get("canonical_work_id") or "").strip()
    trans_of = norm_doi(raw.get("translation_of") or raw.get("translated_from_doi"))

    return {
        "view_id": vid,
        "work_hint": work_hint,
        "translation_of_doi": trans_of,
        "title": title,
        "norm_title": norm_text(title),
        "doi": doi,
        "source": source,
        "attribution": attribution,
        "view_type": vtype,
        "body_language": body_lang,
        "metadata_language": meta_lang,
        "full_body_accessible": full_access,
        "abstract_preview": abstract[:300],
        "body_preview": body[:300],
        "year": raw.get("year") or raw.get("pub_year"),
    }


def discover_inputs(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    files_inventory: list[dict[str, Any]] = []
    raw_views: list[dict[str, Any]] = []
    questions: list[dict[str, Any]] = []
    term_entries: list[dict[str, Any]] = []
    pdf_previews: list[dict[str, Any]] = []

    for key in ("views", "works", "documents", "records", "corpus", "candidates"):
        if isinstance(case_data.get(key), list):
            raw_views.extend(x for x in case_data[key] if isinstance(x, dict))
    for key in ("questions", "research_questions", "queries"):
        if isinstance(case_data.get(key), list):
            questions.extend(x for x in case_data[key] if isinstance(x, dict))
    if isinstance(case_data.get("glossary"), list):
        term_entries.extend(x for x in case_data["glossary"] if isinstance(x, dict))

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        files_inventory.append({"path": rel, "bytes": p.stat().st_size, "ext": p.suffix.lower()})
        if rel in ("case.json", "task.md"):
            continue
        ext = p.suffix.lower()
        if ext == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                if isinstance(obj.get("message"), dict) and isinstance(obj["message"].get("items"), list):
                    for item in obj["message"]["items"]:
                        if isinstance(item, dict):
                            raw_views.append({"source": "crossref_local", **item})
                elif isinstance(obj.get("resultList"), dict) and isinstance(obj["resultList"].get("result"), list):
                    for item in obj["resultList"]["result"]:
                        if isinstance(item, dict):
                            raw_views.append({"source": "europepmc_local", **item})
                elif isinstance(obj.get("records"), list):
                    raw_views.extend(x for x in obj["records"] if isinstance(x, dict))
                elif isinstance(obj.get("views"), list):
                    raw_views.extend(x for x in obj["views"] if isinstance(x, dict))
            elif isinstance(obj, list):
                raw_views.extend(x for x in obj if isinstance(x, dict))
        elif ext in (".csv", ".tsv"):
            raw_views.extend(load_tabular(p))
        elif ext == ".pdf":
            pdf_previews.append(extract_pdf_preview(p))

    return {
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:1000],
        "files_inventory": files_inventory,
        "raw_views": raw_views,
        "questions": questions,
        "term_entries": term_entries,
        "pdf_previews": pdf_previews,
    }


def analyze(input_dir: Path, title_threshold: float = 0.85) -> dict[str, Any]:
    inv = discover_inputs(input_dir)
    views = [normalize_view(rv, i) for i, rv in enumerate(inv["raw_views"], start=1)]
    uncertainties: list[dict[str, Any]] = []

    canonical_works: list[dict[str, Any]] = []
    work_by_doi: dict[str, str] = {}
    work_by_hint: dict[str, str] = {}
    seen_exact_sig: dict[tuple[str, str, str], str] = {}

    exact_dup_count = 0
    abstract_only_count = 0

    for v in views:
        sig = (v["doi"], v["norm_title"], v["body_language"])
        if v["view_type"] == "exact_duplicate" or (v["doi"] != "missing" and sig in seen_exact_sig):
            if v["view_type"] != "exact_duplicate":
                v["view_type"] = "exact_duplicate"
                v["full_body_accessible"] = False
            exact_dup_count += 1
        elif v["doi"] != "missing":
            seen_exact_sig[sig] = v["view_id"]

        if v["view_type"] == "english_abstract_only":
            abstract_only_count += 1
            uncertainties.append({
                "issue_type": "abstract_only_boundary",
                "view_id": v["view_id"],
                "description": f"View {v['view_id']} provides English abstract only; full body ({v['body_language']}) is not accessible for body-level verification.",
                "manual_review_target": f"view:{v['view_id']}",
            })
        if v["doi"] == "missing":
            uncertainties.append({
                "issue_type": "missing_doi",
                "view_id": v["view_id"],
                "description": f"View {v['view_id']} lacks a normalized DOI; rely on work_id/title attribution.",
                "manual_review_target": f"view:{v['view_id']}",
            })

        assigned_wid: str | None = None
        if v["work_hint"] and v["work_hint"] in work_by_hint:
            assigned_wid = work_by_hint[v["work_hint"]]
        elif v["translation_of_doi"] and v["translation_of_doi"] in work_by_doi:
            assigned_wid = work_by_doi[v["translation_of_doi"]]
        elif v["doi"] != "missing" and v["doi"] in work_by_doi:
            assigned_wid = work_by_doi[v["doi"]]
        else:
            for cw in canonical_works:
                if v["norm_title"] and cw["norm_title"] and title_jaccard(v["norm_title"], cw["norm_title"]) >= title_threshold:
                    assigned_wid = cw["canonical_work_id"]
                    break

        if assigned_wid is None:
            assigned_wid = v["work_hint"] or f"WORK-{len(canonical_works) + 1:03d}"
            canonical_works.append({
                "canonical_work_id": assigned_wid,
                "primary_title": v["title"],
                "norm_title": v["norm_title"],
                "dois": [v["doi"]] if v["doi"] != "missing" else [],
                "view_ids": [v["view_id"]],
                "languages_observed": sorted({v["body_language"], v["metadata_language"]}),
                "has_accessible_full_body": v["full_body_accessible"],
            })
        else:
            for cw in canonical_works:
                if cw["canonical_work_id"] == assigned_wid:
                    cw["view_ids"].append(v["view_id"])
                    if v["doi"] != "missing" and v["doi"] not in cw["dois"]:
                        cw["dois"].append(v["doi"])
                    cw["languages_observed"] = sorted(set(cw["languages_observed"]) | {v["body_language"], v["metadata_language"]})
                    cw["has_accessible_full_body"] = cw["has_accessible_full_body"] or v["full_body_accessible"]
                    break

        v["canonical_work_id"] = assigned_wid
        if v["work_hint"]:
            work_by_hint[v["work_hint"]] = assigned_wid
        if v["doi"] != "missing":
            work_by_doi[v["doi"]] = assigned_wid

    for cw in canonical_works:
        cw.pop("norm_title", None)

    corpus_summary = {
        "raw_view_count": len(views),
        "unique_work_count": len(canonical_works),
        "exact_duplicate_count": exact_dup_count,
        "english_abstract_only_count": abstract_only_count,
    }

    return {
        "case_id": inv["case_id"],
        "output_contract": inv["output_contract"],
        "boundary_declaration": {
            "mode": "local_source_bound",
            "live_remote_coverage": "not_checked_offline",
            "unseen_language_claim": False,
            "new_study_claim": False,
        },
        "files_inventory": inv["files_inventory"],
        "pdf_previews": inv["pdf_previews"],
        "corpus_summary": corpus_summary,
        "view_inventory": views,
        "canonical_works": canonical_works,
        "questions": inv["questions"],
        "term_entries": inv["term_entries"],
        "uncertainties": uncertainties,
    }


def render_markdown(report: dict[str, Any]) -> str:
    cs = report["corpus_summary"]
    lines = [
        f"# Cross-Language Literature Analysis (`{report['case_id']}`)",
        "",
        f"- Raw views: **{cs['raw_view_count']}** | Unique canonical works: **{cs['unique_work_count']}** | Exact duplicates: **{cs['exact_duplicate_count']}** | English-abstract-only: **{cs['english_abstract_only_count']}**",
        f"- Boundary: `live_remote_coverage={report['boundary_declaration']['live_remote_coverage']}`",
        "",
        "## View Inventory",
        "| View ID | Canonical Work | View Type | Body Lang | Full Body? | Source | DOI |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for v in report["view_inventory"]:
        lines.append(
            f"| {v['view_id']} | {v['canonical_work_id']} | {v['view_type']} | {v['body_language']} | {v['full_body_accessible']} | {v['source']} | {v['doi']} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze cross-language views and canonical works from local sources.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    parser.add_argument("--title-threshold", type=float, default=0.85)
    args = parser.parse_args()

    res = analyze(Path(args.input_dir), title_threshold=args.title_threshold)
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(res), encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "corpus_summary": res["corpus_summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
