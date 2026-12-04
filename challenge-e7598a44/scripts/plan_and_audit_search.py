#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) research-question-driven search planner,
multi-round marginal gain tracker, and subquestion-evidence auditor for challenge-e7598a44.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
WS_RE = re.compile(r"\s+")


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    return DOI_PREFIX_RE.sub("", str(val).strip()).lower().strip()


def norm_title(val: Any) -> str:
    if not val:
        return ""
    return WS_RE.sub(" ", NON_ALNUM_RE.sub(" ", str(val).lower())).strip()


def extract_pdf_preview(pdf_path: Path, max_chars: int = 1500) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    text, method = "", "none"
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0:
                text = proc.stdout[:max_chars]
                method = "pdftotext"
        except (OSError, subprocess.TimeoutExpired):
            pass
    return {"filename": pdf_path.name, "size_bytes": pdf_path.stat().st_size, "extraction_method": method, "preview": text.strip()}


def load_tabular(path: Path) -> list[dict[str, Any]]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        return [dict(row) for row in csv.DictReader(fh, delimiter=delim)]


def discover_inputs(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    files_inventory: list[dict[str, Any]] = []
    papers: list[dict[str, Any]] = []
    subquestions: list[dict[str, Any]] = []
    query_rounds: list[dict[str, Any]] = []
    pdf_previews: list[dict[str, Any]] = []

    for key in ("papers", "documents", "records", "candidates"):
        if isinstance(case_data.get(key), list):
            papers.extend(x for x in case_data[key] if isinstance(x, dict))
    for key in ("subquestions", "questions"):
        if isinstance(case_data.get(key), list):
            subquestions.extend(x for x in case_data[key] if isinstance(x, dict))
    for key in ("query_rounds", "search_rounds", "iteration_rounds", "queries"):
        if isinstance(case_data.get(key), list):
            query_rounds.extend(x for x in case_data[key] if isinstance(x, dict))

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
                if isinstance(obj.get("records"), list):
                    papers.extend(x for x in obj["records"] if isinstance(x, dict))
                if isinstance(obj.get("results"), list):
                    query_rounds.append({"round_id": obj.get("round_id") or p.stem, "query_string": obj.get("query_string") or "", "results": obj["results"]})
            elif isinstance(obj, list):
                papers.extend(x for x in obj if isinstance(x, dict))
        elif ext in (".csv", ".tsv"):
            papers.extend(load_tabular(p))
        elif ext == ".pdf":
            pdf_previews.append(extract_pdf_preview(p))

    return {
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "research_question": str(case_data.get("research_question") or case_data.get("question") or ""),
        "task_excerpt": task_text[:1000],
        "files_inventory": files_inventory,
        "papers": papers,
        "subquestions": subquestions,
        "query_rounds": query_rounds,
        "pdf_previews": pdf_previews,
    }


def analyze(input_dir: Path) -> dict[str, Any]:
    inv = discover_inputs(input_dir)
    uncertainties: list[dict[str, Any]] = []

    # Normalize subquestions or synthesize a single primary subquestion placeholder from research_question
    subqs: list[dict[str, Any]] = []
    raw_subqs = inv["subquestions"]
    if not raw_subqs and inv["research_question"]:
        raw_subqs = [{"subquestion_id": "SQ-1", "question_text": inv["research_question"]}]

    for idx, sq in enumerate(raw_subqs, start=1):
        sqid = str(sq.get("subquestion_id") or sq.get("id") or f"SQ-{idx}")
        qtext = str(sq.get("question_text") or sq.get("question") or sq.get("text") or "").strip()
        facets = sq.get("facets") if isinstance(sq.get("facets"), dict) else {}
        normalized_facets = {
            "object": str(facets.get("object") or sq.get("object") or "unspecified"),
            "mechanism": str(facets.get("mechanism") or sq.get("mechanism") or "unspecified"),
            "method": str(facets.get("method") or sq.get("method") or "unspecified"),
            "time_window": str(facets.get("time_window") or sq.get("time_window") or "unspecified"),
            "comparison": str(facets.get("comparison") or sq.get("comparison") or "unspecified"),
            "evidence_requirement": str(facets.get("evidence_requirement") or sq.get("evidence_requirement") or "unspecified"),
        }
        subqs.append({
            "subquestion_id": sqid,
            "question_text": qtext,
            "facets": normalized_facets,
            "priority": int(sq.get("priority", idx)),
            "depends_on": list(sq.get("depends_on") or []),
            "keywords": [k.lower() for k in (sq.get("keywords") or []) if str(k).strip()],
        })

    # Normalize papers corpus
    corpus: list[dict[str, Any]] = []
    seen_paper_keys: set[str] = set()
    for idx, p in enumerate(inv["papers"], start=1):
        pid = str(p.get("paper_id") or p.get("record_id") or p.get("id") or f"P-{idx:03d}")
        doi = norm_doi(p.get("doi") or p.get("DOI"))
        title = str(p.get("title") or "").strip()
        abstract = str(p.get("abstract") or "").strip()
        dedup_key = doi or norm_title(title) or pid
        is_dup = dedup_key in seen_paper_keys
        seen_paper_keys.add(dedup_key)
        corpus.append({
            "paper_id": pid,
            "doi": doi or "missing",
            "title": title,
            "abstract": abstract,
            "text_blob": f"{title} {abstract}".lower(),
            "supports_subquestions": [str(x) for x in (p.get("supports_subquestions") or [])],
            "conflicts_with": [str(x) for x in (p.get("conflicts_with") or [])],
            "is_duplicate_export": is_dup or bool(p.get("is_synthetic_fixture")),
        })

    # Track iteration rounds & diminishing marginal returns
    seen_hits: set[str] = set()
    iteration_rounds: list[dict[str, Any]] = []
    for r_idx, rnd in enumerate(inv["query_rounds"], start=1):
        rid = str(rnd.get("round_id") or f"R{r_idx}")
        results = rnd.get("results") or []
        new_hits = 0
        dup_hits = 0
        for res_item in results:
            key = norm_doi(res_item.get("doi")) or norm_title(res_item.get("title")) or str(res_item.get("id") or "") if isinstance(res_item, dict) else str(res_item)
            if not key:
                continue
            if key in seen_hits:
                dup_hits += 1
            else:
                seen_hits.add(key)
                new_hits += 1
        diminishing = new_hits == 0
        if diminishing:
            uncertainties.append({
                "issue_type": "diminishing_return_round",
                "description": f"Query round {rid} yielded 0 new evidence hits (duplicate_hits={dup_hits}).",
                "manual_review_target": f"round:{rid}",
            })
        iteration_rounds.append({
            "round_id": rid,
            "target_subquestion_ids": list(rnd.get("target_subquestion_ids") or []),
            "query_string": str(rnd.get("query_string") or ""),
            "new_evidence_hits": new_hits,
            "duplicate_hits": dup_hits,
            "is_diminishing_return": diminishing,
        })

    # Align subquestions to papers
    matrix: list[dict[str, Any]] = []
    for sq in subqs:
        sqid = sq["subquestion_id"]
        matched_ids: list[str] = []
        has_conflict = False
        for p in corpus:
            if sqid in p["supports_subquestions"] or (sq["keywords"] and any(kw in p["text_blob"] for kw in sq["keywords"])):
                matched_ids.append(p["paper_id"])
                if p["conflicts_with"]:
                    has_conflict = True
        if not matched_ids:
            cstatus = "unsupported_in_snapshot"
            uncertainties.append({
                "issue_type": "subquestion_gap",
                "subquestion_id": sqid,
                "description": f"Subquestion {sqid} has 0 supporting papers in local snapshot.",
                "manual_review_target": f"subquestion:{sqid}",
            })
        elif has_conflict:
            cstatus = "conflicting_evidence"
            uncertainties.append({
                "issue_type": "conflicting_evidence",
                "subquestion_id": sqid,
                "description": f"Subquestion {sqid} exhibits conflicting evidence across supporting papers.",
                "manual_review_target": f"subquestion:{sqid}",
            })
        else:
            cstatus = "supported"
        matrix.append({
            "subquestion_id": sqid,
            "coverage_status": cstatus,
            "supporting_paper_ids": matched_ids,
        })

    stop_reason = "snapshot_boundary_reached"
    if all(m["coverage_status"] == "supported" for m in matrix) and matrix:
        stop_reason = "evidence_sufficient"
    elif any(m["coverage_status"] == "conflicting_evidence" for m in matrix):
        stop_reason = "manual_review_required"

    return {
        "case_id": inv["case_id"],
        "output_contract": inv["output_contract"],
        "boundary_declaration": {
            "mode": "finite_local_snapshot",
            "live_database_recall": "not_checked_offline",
            "human_review_fabricated": False,
        },
        "files_inventory": inv["files_inventory"],
        "pdf_previews": inv["pdf_previews"],
        "subquestions": subqs,
        "iteration_rounds": iteration_rounds,
        "subquestion_evidence_matrix": matrix,
        "stopping_decision": {"stop_reason": stop_reason, "rationale": f"Evaluated {len(subqs)} subquestions across {len(corpus)} local records."},
        "uncertainties": uncertainties,
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# Question-Driven Search Audit (`{report['case_id']}`)",
        "",
        f"- Subquestions: **{len(report['subquestions'])}** | Rounds: **{len(report['iteration_rounds'])}** | Stop reason: `{report['stopping_decision']['stop_reason']}`",
        "",
        "## Subquestion Coverage Matrix",
        "| Subquestion | Status | Supporting Papers |",
        "| --- | --- | --- |",
    ]
    for m in report["subquestion_evidence_matrix"]:
        lines.append(f"| {m['subquestion_id']} | {m['coverage_status']} | {', '.join(m['supporting_paper_ids']) or 'none'} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Plan and audit research-question-driven literature search.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    res = analyze(Path(args.input_dir))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        Path(args.md_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.md_out).write_text(render_markdown(res), encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "stop_reason": res["stopping_decision"]["stop_reason"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
