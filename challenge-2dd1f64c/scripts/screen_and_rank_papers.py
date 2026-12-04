#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) all-record literature screening, duplicate
clustering, conflict escalation, and explainable priority ranking engine for
challenge-2dd1f64c.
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
ARXIV_VER_RE = re.compile(r"^(?:arxiv:)?(.+?)(v\d+)$", re.I)
ARXIV_PREFIX_RE = re.compile(r"^arxiv:", re.I)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
WS_RE = re.compile(r"\s+")


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    return DOI_PREFIX_RE.sub("", str(val).strip()).lower().strip()


def norm_id(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", "", str(val)).upper().strip()


def parse_arxiv(val: Any) -> str:
    if not val:
        return ""
    s = ARXIV_PREFIX_RE.sub("", str(val).strip())
    m = ARXIV_VER_RE.match(s)
    return (m.group(1) if m else s).lower()


def norm_title(val: Any) -> str:
    if not val:
        return ""
    s = NON_ALNUM_RE.sub(" ", str(val).lower())
    return WS_RE.sub(" ", s).strip()


def title_jaccard(t1: str, t2: str) -> float:
    s1 = set(norm_title(t1).split())
    s2 = set(norm_title(t2).split())
    if not s1 or not s2:
        return 0.0
    return len(s1 & s2) / len(s1 | s2)


def first_author_surname(authors: Any) -> str:
    if not authors:
        return ""
    if isinstance(authors, list) and authors:
        first = authors[0]
        if isinstance(first, dict):
            name = str(first.get("family") or first.get("last") or first.get("name") or "")
        else:
            name = str(first)
    else:
        name = str(authors).split(";")[0].split(" and ")[0]
    name = name.strip()
    if "," in name:
        return norm_title(name.split(",", 1)[0])
    parts = norm_title(name).split()
    return parts[-1] if parts else ""


def parse_year(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, dict) and "date-parts" in val:
        parts = val.get("date-parts", [[]])[0]
        if parts:
            try:
                return int(parts[0])
            except (ValueError, TypeError):
                return None
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    return int(m.group(1)) if m else None


def extract_pdf_snippet(pdf_path: Path, max_chars: int = 2000) -> str:
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        return ""
    try:
        proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
        if proc.returncode == 0:
            return proc.stdout[:max_chars]
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ""


def normalize_record(raw: dict[str, Any], idx: int, source_loc: str) -> dict[str, Any]:
    rid = str(raw.get("record_id") or raw.get("ref_id") or raw.get("id") or f"REC-{idx:03d}")
    title_raw = raw.get("title") or raw.get("paper_title") or ""
    title = str(title_raw[0]) if isinstance(title_raw, list) and title_raw else str(title_raw or "").strip()
    abstract = str(raw.get("abstract") or raw.get("abstractText") or raw.get("summary") or "").strip()
    doi = norm_doi(raw.get("doi") or raw.get("DOI"))
    pmid = norm_id(raw.get("pmid") or raw.get("PMID"))
    pmcid = norm_id(raw.get("pmcid") or raw.get("PMCID"))
    arxiv_id = parse_arxiv(raw.get("arxiv_id") or raw.get("arxiv"))
    year = parse_year(raw.get("year") or raw.get("pub_year") or raw.get("published_year") or raw.get("issued"))
    surname = first_author_surname(raw.get("authors") or raw.get("author") or raw.get("authorString"))
    study_type = str(raw.get("study_type") or raw.get("pub_type") or raw.get("type") or "").lower()

    opinions: list[str] = []
    for k in ("opinions", "reviewer_opinions", "annotations", "labels"):
        val = raw.get(k)
        if isinstance(val, list):
            for x in val:
                if isinstance(x, dict):
                    op = str(x.get("decision") or x.get("label") or x.get("opinion") or "").lower().strip()
                else:
                    op = str(x).lower().strip()
                if op:
                    opinions.append(op)
        elif isinstance(val, dict):
            for _, v in val.items():
                op = str(v).lower().strip()
                if op:
                    opinions.append(op)
    for k in ("opinion", "reviewer_label", "fixture_label"):
        if raw.get(k):
            opinions.append(str(raw[k]).lower().strip())

    if doi:
        ckey = f"doi:{doi}"
    elif pmid:
        ckey = f"pmid:{pmid}"
    elif pmcid:
        ckey = f"pmcid:{pmcid}"
    elif arxiv_id:
        ckey = f"arxiv:{arxiv_id}"
    else:
        ckey = f"tay:{norm_title(title)}|{surname}|{year or 'unk'}"

    return {
        "record_id": rid,
        "canonical_key": ckey,
        "title": title,
        "norm_title": norm_title(title),
        "abstract": abstract,
        "doi": doi,
        "pmid": pmid,
        "pmcid": pmcid,
        "arxiv_id": arxiv_id,
        "year": year,
        "first_author_surname": surname,
        "study_type": study_type,
        "opinions": opinions,
        "source_loc": source_loc,
        "raw": raw,
    }


def same_study(a: dict[str, Any], b: dict[str, Any], thresh: float = 0.88) -> bool:
    if a["doi"] and b["doi"] and a["doi"] == b["doi"]:
        return True
    if a["pmid"] and b["pmid"] and a["pmid"] == b["pmid"]:
        return True
    if a["pmcid"] and b["pmcid"] and a["pmcid"] == b["pmcid"]:
        return True
    if a["arxiv_id"] and b["arxiv_id"] and a["arxiv_id"] == b["arxiv_id"]:
        return True
    if a["norm_title"] and b["norm_title"]:
        if a["norm_title"] == b["norm_title"] and (
            not a["first_author_surname"] or not b["first_author_surname"] or a["first_author_surname"] == b["first_author_surname"]
        ):
            return True
        if title_jaccard(a["title"], b["title"]) >= thresh and a["first_author_surname"] and a["first_author_surname"] == b["first_author_surname"]:
            return True
    return False


def is_conflicting(opinions: list[str]) -> bool:
    pos = any(o in ("include", "keep", "relevant", "accept", "保留", "纳入") for o in opinions)
    neg = any(o in ("exclude", "drop", "irrelevant", "reject", "排除", "不相关") for o in opinions)
    return pos and neg


def analyze_directory(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    case_id = str(case_data.get("case_id") or "UNKNOWN_CASE")

    criteria = case_data.get("screening_criteria") or case_data.get("criteria") or {}
    inc_terms = [str(x).lower().strip() for x in (criteria.get("include_terms") or case_data.get("include_terms") or []) if str(x).strip()]
    title_terms = [str(x).lower().strip() for x in (criteria.get("title_terms") or inc_terms) if str(x).strip()]
    exc_types = [str(x).lower().strip() for x in (criteria.get("exclude_study_types") or case_data.get("exclude_study_types") or []) if str(x).strip()]
    year_min = parse_year(criteria.get("year_min") or case_data.get("year_min"))
    year_max = parse_year(criteria.get("year_max") or case_data.get("year_max"))

    if not inc_terms:
        q = str(case_data.get("research_question") or case_data.get("topic") or "")
        inc_terms = [w.lower() for w in re.findall(r"[A-Za-z0-9\u4e00-\u9fff-]{3,}", q) if w.lower() not in {"and", "the", "for", "with", "from"}][:5]
        title_terms = list(inc_terms)

    raw_records: list[dict[str, Any]] = []
    for k in ("candidates", "records", "papers", "exports", "results"):
        val = case_data.get(k)
        if isinstance(val, list):
            for idx, item in enumerate(val):
                if isinstance(item, dict):
                    raw_records.append(normalize_record(item, len(raw_records) + 1, f"case.json:{k}[{idx}]"))
    for r_idx, rnd in enumerate(case_data.get("search_rounds", []) or []):
        if isinstance(rnd, dict):
            for h_idx, item in enumerate(rnd.get("results", []) or []):
                if isinstance(item, dict):
                    raw_records.append(normalize_record(item, len(raw_records) + 1, f"case.json:search_rounds[{r_idx}].results[{h_idx}]"))

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in ("case.json", "task.md"):
            continue
        rel = p.relative_to(input_dir).as_posix()
        suf = p.suffix.lower()
        if suf == ".json":
            try:
                pay = json.loads(p.read_text(encoding="utf-8"))
                items: list[dict[str, Any]] = []
                if isinstance(pay, list):
                    items = [x for x in pay if isinstance(x, dict)]
                elif isinstance(pay, dict):
                    if isinstance(pay.get("message"), dict) and isinstance(pay["message"].get("items"), list):
                        items.extend(x for x in pay["message"]["items"] if isinstance(x, dict))
                    if isinstance(pay.get("resultList"), dict) and isinstance(pay["resultList"].get("result"), list):
                        items.extend(x for x in pay["resultList"]["result"] if isinstance(x, dict))
                    for k in ("candidates", "records", "items", "results", "papers"):
                        if isinstance(pay.get(k), list):
                            items.extend(x for x in pay[k] if isinstance(x, dict))
                for idx, item in enumerate(items):
                    raw_records.append(normalize_record(item, len(raw_records) + 1, f"{rel}[{idx}]"))
            except (OSError, json.JSONDecodeError):
                pass
        elif suf in (".csv", ".tsv"):
            delim = "\t" if suf == ".tsv" else ","
            with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                for idx, row in enumerate(csv.DictReader(fh, delimiter=delim), 2):
                    raw_records.append(normalize_record(dict(row), len(raw_records) + 1, f"{rel}:row{idx}"))
        elif suf == ".pdf":
            txt = extract_pdf_snippet(p)
            raw_records.append(normalize_record({"record_id": p.stem, "title": p.stem, "abstract": txt}, len(raw_records) + 1, rel))

    # Cluster duplicates
    clusters: list[dict[str, Any]] = []
    all_record_audit: list[dict[str, Any]] = []
    duplicates_merged = 0

    for rec in raw_records:
        found = None
        for cl in clusters:
            if same_study(rec, cl["primary"]):
                found = cl
                break
        if found is None:
            clusters.append({
                "primary": rec,
                "member_ids": [rec["record_id"]],
                "all_opinions": list(rec["opinions"]),
            })
            all_record_audit.append({"record_id": rec["record_id"], "canonical_key": rec["canonical_key"], "disposition": "primary_screened", "source_loc": rec["source_loc"]})
        else:
            duplicates_merged += 1
            found["member_ids"].append(rec["record_id"])
            found["all_opinions"].extend(rec["opinions"])
            if not found["primary"]["abstract"] and rec["abstract"]:
                found["primary"]["abstract"] = rec["abstract"]
            all_record_audit.append({"record_id": rec["record_id"], "canonical_key": found["primary"]["canonical_key"], "disposition": "duplicate_merged", "source_loc": rec["source_loc"]})

    duplicate_clusters = [
        {"canonical_key": cl["primary"]["canonical_key"], "member_record_ids": cl["member_ids"]}
        for cl in clusters if len(cl["member_ids"]) > 1
    ]

    conflicting_opinions: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []
    ranked: list[dict[str, Any]] = []

    for cl in clusters:
        p = cl["primary"]
        title_low = p["title"].lower()
        body_low = p["abstract"].lower()
        full_low = f"{title_low} {body_low} {p['study_type']}"

        title_hits = [t for t in title_terms if t in title_low]
        method_hits = [t for t in inc_terms if t in body_low] if body_low else []
        title_score = len(title_hits) / len(title_terms) if title_terms else 0.0
        method_score = len(method_hits) / len(inc_terms) if inc_terms else 0.0

        excluded_hit = [et for et in exc_types if et in full_low]
        out_of_window = False
        if p["year"] is not None:
            if (year_min is not None and p["year"] < year_min) or (year_max is not None and p["year"] > year_max):
                out_of_window = True

        if excluded_hit or out_of_window:
            constraint_score = 0.0
        elif p["year"] is None and (year_min is not None or year_max is not None):
            constraint_score = 0.5
        else:
            constraint_score = 1.0

        comp = round(0.55 * method_score + 0.25 * title_score + 0.20 * constraint_score, 4)
        conflict = is_conflicting(cl["all_opinions"])

        if conflict:
            decision = "maybe"
            rel_tier = "indirectly_relevant"
            role = "method_reference"
            conf = "low"
            escalate = True
            rationale = f"Conflicting opinions {sorted(set(cl['all_opinions']))} detected; escalated to human review."
            conflicting_opinions.append({
                "canonical_key": p["canonical_key"],
                "opinions": sorted(set(cl["all_opinions"])),
                "resolution": "escalate_human_review",
            })
            uncertainties.append({
                "issue_type": "conflicting_opinions",
                "description": f"{p['canonical_key']} has conflicting fixture opinions {sorted(set(cl['all_opinions']))}.",
                "manual_review_target": f"canonical:{p['canonical_key']}",
            })
        elif excluded_hit or out_of_window:
            decision = "exclude"
            rel_tier = "irrelevant"
            role = "out_of_scope"
            conf = "high"
            escalate = False
            reasons = []
            if excluded_hit:
                reasons.append(f"excluded_study_type={excluded_hit}")
            if out_of_window:
                reasons.append(f"year={p['year']} outside [{year_min},{year_max}]")
            rationale = "Excluded: " + "; ".join(reasons) + "."
        elif comp >= 0.65 and method_score >= 0.50:
            decision = "include"
            rel_tier = "directly_relevant"
            role = "core_evidence"
            conf = "high"
            escalate = False
            rationale = f"Included: matched method terms {method_hits} in abstract/body and passed constraints (score={comp})."
        elif comp >= 0.35 or (not body_low and title_hits):
            decision = "maybe"
            rel_tier = "uncertain_insufficient_info" if not body_low else "indirectly_relevant"
            role = "background" if not body_low else "method_reference"
            conf = "low" if not body_low else "medium"
            escalate = not body_low
            if not body_low:
                rationale = f"Abstract missing despite title match {title_hits}; escalated as maybe."
                uncertainties.append({
                    "issue_type": "missing_abstract",
                    "description": f"{p['canonical_key']} lacks abstract text for methodological verification.",
                    "manual_review_target": f"canonical:{p['canonical_key']}",
                })
            else:
                rationale = f"Partial match (score={comp}, method_hits={method_hits}); held for secondary check."
        else:
            decision = "exclude"
            rel_tier = "irrelevant"
            role = "out_of_scope"
            conf = "high"
            escalate = False
            rationale = f"Low methodological & topic relevance (score={comp})."

        excerpt = (p["abstract"][:180] if p["abstract"] else p["title"][:180]).strip()
        ranked.append({
            "canonical_key": p["canonical_key"],
            "record_id": p["record_id"],
            "title": p["title"],
            "year": p["year"],
            "relevance_tier": rel_tier,
            "screening_decision": decision,
            "evidence_role": role,
            "composite_score": comp,
            "method_evidence_score": round(method_score, 4),
            "title_match_score": round(title_score, 4),
            "confidence": conf,
            "escalate_human_review": escalate,
            "rationale": rationale,
            "evidence_excerpt": excerpt,
        })

    prio_map = {"include": 3, "maybe": 2, "exclude": 1}
    ranked.sort(key=lambda x: (-prio_map[x["screening_decision"]], -x["composite_score"], -x["method_evidence_score"], -(x["year"] or 0), x["canonical_key"]))
    for idx, item in enumerate(ranked, 1):
        item["rank"] = idx

    summary = {
        "raw_candidate_count": len(raw_records),
        "unique_paper_count": len(ranked),
        "duplicate_merged_count": duplicates_merged,
        "include_count": sum(1 for x in ranked if x["screening_decision"] == "include"),
        "maybe_count": sum(1 for x in ranked if x["screening_decision"] == "maybe"),
        "exclude_count": sum(1 for x in ranked if x["screening_decision"] == "exclude"),
    }

    return {
        "case_id": case_id,
        "output_contract": case_data.get("output_contract", {}),
        "screening_summary": summary,
        "ranked_unique_papers": ranked,
        "duplicate_clusters": duplicate_clusters,
        "conflicting_opinions": conflicting_opinions,
        "all_record_audit": all_record_audit,
        "uncertainties": uncertainties,
        "boundary_disclosure": {
            "snapshot_scope": "finite_snapshot_only",
            "human_review_fabricated": False,
        },
    }


def render_markdown(data: dict[str, Any]) -> str:
    s = data["screening_summary"]
    lines = [
        f"# Literature Screening & Ranking Report (`{data['case_id']}`)",
        "",
        f"- **Raw Records**: {s['raw_candidate_count']} -> **Unique Studies**: {s['unique_paper_count']} (merged duplicates={s['duplicate_merged_count']})",
        f"- **Decisions**: include={s['include_count']}, maybe={s['maybe_count']}, exclude={s['exclude_count']}",
        "",
        "## Ranked Screening Decisions",
    ]
    for p in data["ranked_unique_papers"]:
        lines.append(f"{p['rank']}. `[{p['screening_decision'].upper()}]` `{p['canonical_key']}` (score={p['composite_score']}) — {p['title']}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Screen and rank candidate papers.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    res = analyze_directory(Path(args.input_dir))
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(res), encoding="utf-8")
    print(f"Wrote screening analysis to {out_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
