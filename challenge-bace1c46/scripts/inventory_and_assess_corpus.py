#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib, probes pdftotext) corpus & quality-appraisal
inventory script for challenge-bace1c46.

Inventories /input (case.json, task.md, PDFs, Crossref/EuropePMC/publisher payloads,
retained reference graphs, query logs, incremental import states), determines each
document's actual text_availability (full_text vs abstract_only vs metadata_only),
detects preprint/retraction/metadata conflicts, and outputs quality_inventory.json
+ quality_inventory.md under /app/work.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    return DOI_PREFIX_RE.sub("", str(val).strip()).lower().strip()


def extract_pdf_text(pdf_path: Path) -> tuple[str, str]:
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout, "pdftotext"
    return "", "pdf_unextracted"


def infer_design_hint(text: str) -> str:
    low = text.lower()
    if any(k in low for k in ("randomized controlled", "randomised controlled", "double-blind", "allocation concealment")):
        return "rct"
    if any(k in low for k in ("systematic review", "meta-analysis", "prisma")):
        return "systematic_review"
    if any(k in low for k in ("prospective cohort", "retrospective cohort", "hazard ratio", "cox proportional")):
        return "observational_cohort"
    if any(k in low for k in ("cross-sectional", "prevalence survey")):
        return "cross_sectional"
    if any(k in low for k in ("sensitivity", "specificity", "roc curve", "diagnostic accuracy")):
        return "diagnostic_accuracy"
    if any(k in low for k in ("benchmark", "ablation", "baseline", "in vivo", "in vitro")):
        return "preclinical_or_computational"
    return "unknown_design"


def classify_text_availability(full_text: str, abstract: str, has_methods: bool) -> str:
    ft_len = len(full_text.strip())
    ab_len = len(abstract.strip())
    if ft_len >= 1200 or (ft_len >= 400 and has_methods):
        return "full_text"
    if ab_len >= 40 or ft_len >= 40:
        return "abstract_only"
    return "metadata_only"


def collect_documents(input_dir: Path, case_data: dict[str, Any]) -> dict[str, Any]:
    docs: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    # 1. Documents inside case.json
    raw_docs = []
    for key in ("documents", "corpus", "articles", "studies", "papers", "candidate_documents"):
        val = case_data.get(key)
        if isinstance(val, list):
            raw_docs.extend(val)

    for idx, item in enumerate(raw_docs, 1):
        if not isinstance(item, dict):
            continue
        doc_id = str(item.get("doc_id") or item.get("id") or item.get("paper_id") or f"DOC-{idx:03d}")
        title = str(item.get("title") or "").strip()
        abstract = str(item.get("abstract") or "").strip()
        full_text = str(item.get("full_text") or item.get("body_text") or item.get("text") or "").strip()
        if not full_text and isinstance(item.get("sections"), dict):
            full_text = "\n".join(f"{k}: {v}" for k, v in item["sections"].items())
        pdf_rel = item.get("pdf_path") or item.get("file_path") or item.get("file")
        extraction_src = "case_json"
        if not full_text and pdf_rel:
            cand = input_dir / str(pdf_rel)
            if cand.exists() and cand.suffix.lower() == ".pdf":
                full_text, extraction_src = extract_pdf_text(cand)
            elif cand.exists() and cand.suffix.lower() in (".txt", ".md"):
                full_text = cand.read_text(encoding="utf-8", errors="replace")
                extraction_src = "text_file"

        combined = f"{title}\n{abstract}\n{full_text}"
        has_methods = bool(re.search(r"\b(methods?|methodology|materials and methods|experimental|participants)\b", combined, re.I))
        avail = classify_text_availability(full_text, abstract, has_methods)
        status_str = f"{item.get('status', '')} {item.get('publication_type', '')} {combined[:400]}".lower()
        is_retracted = bool(item.get("retracted")) or ("retract" in status_str) or ("withdrawn" in status_str)
        is_preprint = bool(item.get("is_preprint")) or any(k in status_str for k in ("preprint", "biorxiv", "medrxiv", "arxiv"))

        seen_ids.add(doc_id)
        docs.append({
            "doc_id": doc_id,
            "title": title,
            "doi": norm_doi(item.get("doi") or item.get("DOI")),
            "pmid": str(item.get("pmid") or ""),
            "year": item.get("year") or item.get("pub_year"),
            "source_db": str(item.get("source_db") or item.get("source") or "local_case"),
            "text_availability": avail,
            "has_methods_section": has_methods,
            "full_text_chars": len(full_text),
            "abstract_chars": len(abstract),
            "extraction_source": extraction_src,
            "study_design_hint": infer_design_hint(combined),
            "is_retracted": is_retracted,
            "is_preprint": is_preprint,
        })

    # 2. Standalone PDFs / JSONs (Crossref/EuropePMC/publisher/reference_graph) in /input
    aux_files: list[dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        if rel in ("case.json", "task.md"):
            continue
        suf = p.suffix.lower()
        if suf == ".pdf" and all(rel not in str(d.get("extraction_source", "")) for d in docs):
            txt, method = extract_pdf_text(p)
            has_m = bool(re.search(r"\b(methods?|methodology|participants)\b", txt, re.I))
            avail = classify_text_availability(txt, "", has_m)
            did = p.stem
            if did not in seen_ids:
                seen_ids.add(did)
                docs.append({
                    "doc_id": did,
                    "title": p.stem,
                    "doi": "",
                    "pmid": "",
                    "year": None,
                    "source_db": "local_pdf",
                    "text_availability": avail,
                    "has_methods_section": has_m,
                    "full_text_chars": len(txt),
                    "abstract_chars": 0,
                    "extraction_source": f"{method}:{rel}",
                    "study_design_hint": infer_design_hint(txt),
                    "is_retracted": "retract" in txt[:600].lower(),
                    "is_preprint": any(k in txt[:600].lower() for k in ("preprint", "biorxiv", "medrxiv")),
                })
        else:
            aux_files.append({"path": rel, "bytes": p.stat().st_size})

    inc_states = case_data.get("incremental_import_states", [])
    query_rounds = case_data.get("search_rounds", []) or case_data.get("queries", [])
    ref_graph = case_data.get("reference_graph", {})

    return {
        "case_id": case_data.get("case_id", ""),
        "output_contract": case_data.get("output_contract", {}),
        "document_count": len(docs),
        "documents": docs,
        "query_round_count": len(query_rounds) if isinstance(query_rounds, list) else 0,
        "incremental_import_count": len(inc_states) if isinstance(inc_states, list) else 0,
        "has_reference_graph": bool(ref_graph),
        "auxiliary_files": aux_files,
        "live_remote_coverage": "not_checked_offline",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Inventory local corpus and text availability for challenge-bace1c46.")
    ap.add_argument("--input-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--md-out", required=False, type=Path)
    args = ap.parse_args()

    case_path = args.input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    inv = collect_documents(args.input_dir, case_data)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(inv, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.md_out:
        lines = [f"# Quality Appraisal Corpus Inventory (`case_id={inv['case_id']}`)", ""]
        lines.append(f"- Documents: {inv['document_count']}, Query rounds: {inv['query_round_count']}, Incremental imports: {inv['incremental_import_count']}")
        for d in inv["documents"]:
            lines.append(f"- `{d['doc_id']}` | avail=`{d['text_availability']}` | design=`{d['study_design_hint']}` | retracted={d['is_retracted']} | preprint={d['is_preprint']}")
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text("\n".join(lines), encoding="utf-8")

    print(f"Inventoried {inv['document_count']} document(s) for case_id={inv['case_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
