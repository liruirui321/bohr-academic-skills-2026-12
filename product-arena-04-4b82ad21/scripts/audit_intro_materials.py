#!/usr/bin/env python3
"""
Deterministic CARS 3-move, multi-axis Related-Work Comparison Matrix,
gap-to-citation traceability, and anti-cliche/laundry-list/superlative auditor
for product-arena-04-4b82ad21 (Introduction & Related Work Writing).

Zero third-party Python dependencies (Python 3.9+ stdlib).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

BIB_ENTRY_START_RE = re.compile(r"@([A-Za-z]+)\s*\{")
ANCHOR_RE = re.compile(
    r"\b(?:Fig(?:ure)?\.?\s*\d+[A-Za-z]?|Table\s*\d+[A-Za-z]?|Section\s*\d+(?:\.\d+)*|Eq\.?\s*\(\d+\))\b"
    r"|图\s*\d+[A-Za-z]?|表\s*\d+[A-Za-z]?|第[一二三四五六七八九十\d]+节"
)
NUM_UNIT_RE = re.compile(r"(?<![A-Za-z0-9_.])([+-]?\d+(?:\.\d+)?(?:\s*%|x|ms|s|Hz|GHz|GB|MB|°C|K|MPa)?)(?![A-Za-z0-9_.])")
CLICHE_PATTERNS = [
    re.compile(r"近年来[^。]{0,25}(?:受到|引起|获得)了?广泛关注"),
    re.compile(r"随着[^。]{0,30}的快速发展"),
    re.compile(r"具有重要的理论意义和(?:实际|应用)价值"),
    re.compile(r"in recent years,?\s+[^\.]{0,70}has attracted (?:widespread|extensive|increasing|much) attention", re.I),
    re.compile(r"with the rapid development of", re.I),
    re.compile(r"plays an increasingly important role in", re.I),
]
SUPERLATIVE_PATTERNS = [
    re.compile(r"\bfirst[-\s]+ever\b", re.I),
    re.compile(r"\bunprecedented\b", re.I),
    re.compile(r"\bfirst[-\s]+of[-\s]+its[-\s]+kind\b", re.I),
    re.compile(r"\bfor the first time in history\b", re.I),
    re.compile(r"首次提出|前所未有|填补了国内外空白"),
]
CHRONO_SENTENCE_RE = re.compile(r"(?:^|[.。;；\n]\s*)(?:In\s+(?:19|20)\d{2}[,\s]|(?:19|20)\d{2}\s*年)", re.M)
AUTHOR_SEQ_RE = re.compile(
    r"(?:^|[.。;；\n]\s*)(?:"
    r"(?:[A-Z][A-Za-z0-9-]+(?:\s+(?:et\s+al\.?|[A-Z][A-Za-z0-9-]*)){0,3})\s*\((?:19|20)\d{2}\)"
    r"|(?:Author\s+[A-Z]|[A-Z][A-Za-z-]+(?:\s+et\s+al\.?)?)\s+(?:did|proposed|introduced|developed|studied|presented|used|trained|tested)\b"
    r"|[\u4e00-\u9fff]{2,4}(?:等)?[（(](?:19|20)\d{2}[)）]\s*(?:提出|设计|采用|构建|研究)"
    r")",
    re.M,
)
CONTRAST_MARKERS_RE = re.compile(r"\b(?:whereas|conversely|in contrast|unlike|however|while|tradeoff|trade-off)\b|相比|然而|不同于|相反|权衡", re.I)

TEX_CITE_RE = re.compile(r"\\(?:cite[pt]?|textcite|parencite|autocite)\*?(?:\[[^\]]*\]){0,2}\{([^}]+)\}")
MD_CITE_RE = re.compile(r"\[@([A-Za-z0-9_.:-]+)\]")
BRACKET_CITE_RE = re.compile(r"\[\s*((?:R|Ref|REF|S|B)[A-Za-z0-9_-]*\d+(?:\s*,\s*(?:R|Ref|REF|S|B)[A-Za-z0-9_-]*\d+)*)\s*\]")
SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules"}

SETTING_RE = re.compile(r"(?:problem[_\s]+setting|setting|task|scenario|regime|application|问题设定|场景|任务|应用)\s*[:：]\s*([^.;。\n]+)", re.I)
METHOD_RE = re.compile(r"(?:method[_\s]+route|method|approach|architecture|model|framework|route|方法|模型|路线)\s*[:：]\s*([^.;。\n]+)", re.I)
DATASET_RE = re.compile(r"(?:dataset|corpus|benchmark|domain|data|数据集|语料|领域)\s*[:：]\s*([^.;。\n]+)", re.I)
METRIC_RE = re.compile(r"(?:evaluation[_\s]+metric|metric|evaluation|score|accuracy|f1|bleu|hits@\d+|rmse|指标|评价)\s*[:：]\s*([^.;。\n]+)", re.I)
LIMIT_RE = re.compile(r"(?:limitation|weakness|drawback|fails?|degrades?|cannot|restricted to|局限|不足|缺点|受限于)\s*[:：]?\s*([^.;。\n]+)", re.I)


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Return (input_dir, allow_recursive). Never rglob('.') over arbitrary cwd."""
    if explicit:
        return Path(explicit), True
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent, True
    for c in (Path("/input"), Path("/app/input"), Path("input"), Path("materials")):
        if c.exists() and c.is_dir():
            return c, True
    return Path("."), False


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands: list[Path] = []
    if explicit:
        cands.append(Path(explicit))
    if input_dir:
        cands.append(input_dir / "case.json")
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")])
    for c in cands:
        if c.exists() and c.is_file():
            return c
    if input_dir and input_dir.exists():
        found = sorted(input_dir.rglob("case.json"))
        if found:
            return found[0]
    return None


def parse_bib_entries(text: str, source_file: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    pos = 0
    while True:
        m = BIB_ENTRY_START_RE.search(text, pos)
        if not m:
            break
        etype = m.group(1).lower()
        depth = 1
        i = m.end()
        while i < len(text) and depth > 0:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        full_body = text[m.end() : i - 1] if depth == 0 else text[m.end() :]
        pos = i
        if etype in ("string", "preamble", "comment"):
            continue
        comma_idx = full_body.find(",")
        if comma_idx == -1:
            continue
        key = full_body[:comma_idx].strip()
        if not key or any(ch.isspace() for ch in key):
            continue
        body = full_body[comma_idx + 1 :]
        fields: dict[str, str] = {}
        for fm in re.finditer(r"([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|[^,\n]+)", body):
            fk = fm.group(1).lower()
            fv = fm.group(2).strip()
            if (fv.startswith("{") and fv.endswith("}")) or (fv.startswith('"') and fv.endswith('"')):
                fv = fv[1:-1]
            fields[fk] = re.sub(r"\s+", " ", fv).strip()
        entries.append({
            "ref_id": key,
            "title": fields.get("title", ""),
            "authors": fields.get("author", ""),
            "year": fields.get("year", ""),
            "venue": fields.get("journal") or fields.get("booktitle") or "",
            "doi": fields.get("doi", ""),
            "abstract": fields.get("abstract", ""),
            "note": fields.get("note", ""),
            "limitation": fields.get("limitation", ""),
            "source_file": source_file,
        })
    return entries


def read_text_file(p: Path) -> str:
    if p.suffix.lower() == ".pdf":
        pdftotext = shutil.which("pdftotext")
        if pdftotext:
            proc = subprocess.run([pdftotext, str(p), "-"], capture_output=True, text=True, check=False, timeout=30)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout
        return ""
    return p.read_text(encoding="utf-8", errors="replace")


def extract_dimension(ref: dict[str, Any], key_aliases: tuple[str, ...], regex: re.Pattern[str], fallback: str = "not_reported_in_source") -> str:
    for k in key_aliases:
        val = ref.get(k)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, list) and val:
            return ", ".join(str(x) for x in val)
    blob = " ".join(str(ref.get(f, "")) for f in ("abstract", "summary", "key_finding", "note", "title"))
    m = regex.search(blob)
    if m:
        return m.group(1).strip()
    return fallback


def infer_route_cluster(ref: dict[str, Any], matrix_row: dict[str, Any]) -> str:
    explicit_theme = str(ref.get("theme") or ref.get("axis") or ref.get("category") or "").strip()
    if explicit_theme:
        return explicit_theme
    blob = f"{ref.get('title', '')} {matrix_row.get('method_route', '')} {ref.get('abstract', '')} {ref.get('key_finding', '')}".lower()
    if any(k in blob for k in ("lexical", "string", "rule", "heuristic", "symbolic", "bm25", "tf-idf", "edit distance")):
        return "Lexical / Rule-Based Axis"
    if any(k in blob for k in ("hybrid", "ensemble", "retrieval", "rag", "dual-stream")):
        return "Hybrid / Retrieval-Augmented Axis"
    if any(k in blob for k in ("gnn", "graph", "neural", "transformer", "attention", "deep", "embedding", "llm", "diffusion")):
        return "Neural / Representation Learning Axis"
    if any(k in blob for k in ("bayesian", "probabilistic", "statistical", "regression", "mcmc", "svm", "linear")):
        return "Statistical / Probabilistic Axis"
    if any(k in blob for k in ("mechanistic", "physics", "pde", "kinetic", "thermodynamic", "simulation")):
        return "Mechanistic / Physics-Based Axis"
    mr = matrix_row.get("method_route", "")
    if mr and mr != "not_reported_in_source":
        return mr[:48]
    return "General Domain Route"


def detect_laundry_list(txt: str, rel: str) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    chrono = CHRONO_SENTENCE_RE.findall(txt)
    if len(chrono) >= 2:
        hits.append({"source_file": rel, "pattern_type": "chronological_year_openers", "count": len(chrono)})
    auth_seq = AUTHOR_SEQ_RE.findall(txt)
    has_contrast = bool(CONTRAST_MARKERS_RE.search(txt))
    if len(auth_seq) >= 3 or (len(auth_seq) >= 2 and not has_contrast):
        hits.append({"source_file": rel, "pattern_type": "sequential_author_summary", "count": len(auth_seq)})
    return hits


def audit_materials(input_dir: Path, case_json_path: Path | None = None, allow_recursive: bool = True) -> dict[str, Any]:
    resolved_case = case_json_path or discover_case_json("", input_dir)
    case_data: dict[str, Any] = {}
    if resolved_case and resolved_case.exists():
        try:
            case_data = json.loads(resolved_case.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            case_data = {}

    refs: list[dict[str, Any]] = []
    for key in ("references", "literature", "papers", "bibliography"):
        cand_list = case_data.get(key)
        if isinstance(cand_list, list):
            for ref in cand_list:
                if isinstance(ref, dict):
                    refs.append({
                        **ref,
                        "ref_id": str(ref.get("ref_id") or ref.get("id") or ref.get("key") or f"REF-{len(refs)+1}"),
                        "title": str(ref.get("title", "")),
                        "authors": ", ".join(ref["authors"]) if isinstance(ref.get("authors"), list) else str(ref.get("authors", "")),
                        "year": str(ref.get("year", "")),
                        "venue": str(ref.get("venue") or ref.get("journal") or ""),
                        "key_finding": str(ref.get("key_finding") or ref.get("summary") or ""),
                        "limitation": str(ref.get("limitation") or ""),
                        "source_file": "case.json",
                    })

    anchors: list[dict[str, str]] = []
    cliches_in_draft: list[dict[str, Any]] = []
    laundry_risks: list[dict[str, Any]] = []
    superlative_risks: list[dict[str, Any]] = []
    draft_cited_keys: list[str] = []
    files_inventoried: list[str] = []
    unreadable_files: list[str] = []
    corpus_numbers: set[str] = set()
    evidence_candidates: list[dict[str, Any]] = []
    verified_superlative_corpus = False

    walker = input_dir.rglob("*") if allow_recursive else input_dir.iterdir()
    for p in sorted(walker):
        if not p.is_file() or any(sd in p.parts for sd in SKIP_DIRS):
            continue
        rel = p.relative_to(input_dir).as_posix()
        files_inventoried.append(rel)
        ext = p.suffix.lower()
        if ext == ".bib":
            refs.extend(parse_bib_entries(p.read_text(encoding="utf-8", errors="replace"), rel))
        elif ext in (".md", ".tex", ".txt", ".json", ".pdf", ".csv", ".tsv") and rel != "case.json":
            txt = read_text_file(p)
            if not txt.strip():
                unreadable_files.append(rel)
                continue
            is_draft = any(tok in rel.lower() for tok in ("draft", "intro", "related"))
            for nm in NUM_UNIT_RE.findall(txt):
                if nm.strip():
                    corpus_numbers.add(nm.strip())
            for lineno, line in enumerate(txt.splitlines(), start=1):
                for am in ANCHOR_RE.finditer(line):
                    anchors.append({"anchor": am.group(0), "source_file": rel, "locator": f"L{lineno}", "context": line.strip()[:160]})
                for cp in CLICHE_PATTERNS:
                    cm = cp.search(line)
                    if cm:
                        cliches_in_draft.append({"source_file": rel, "locator": f"L{lineno}", "matched": cm.group(0)})
                for sp in SUPERLATIVE_PATTERNS:
                    sm = sp.search(line)
                    if sm:
                        if is_draft:
                            superlative_risks.append({"source_file": rel, "locator": f"L{lineno}", "matched": sm.group(0)})
                        elif "verified" in line.lower() or "exhaustive" in line.lower():
                            verified_superlative_corpus = True
                for tm in TEX_CITE_RE.finditer(line):
                    for k in [x.strip() for x in tm.group(1).split(",") if x.strip()]:
                        if k not in draft_cited_keys:
                            draft_cited_keys.append(k)
                for mm in MD_CITE_RE.finditer(line):
                    k = mm.group(1).strip()
                    if k not in draft_cited_keys:
                        draft_cited_keys.append(k)
                for bm in BRACKET_CITE_RE.finditer(line):
                    for k in [x.strip() for x in bm.group(1).split(",") if x.strip()]:
                        if k not in draft_cited_keys:
                            draft_cited_keys.append(k)
                if line.strip() and len(line.strip()) >= 20 and len(evidence_candidates) < 12 and rel != "task.md":
                    evidence_candidates.append({"source_document_id": rel, "locator": f"L{lineno}", "verbatim_excerpt": line.strip()[:240]})
            if is_draft:
                laundry_risks.extend(detect_laundry_list(txt, rel))

    # Deduplicate refs by ref_id while preserving order (merge richer fields)
    dedup_refs: dict[str, dict[str, Any]] = {}
    for r in refs:
        rid = r["ref_id"]
        if rid not in dedup_refs:
            dedup_refs[rid] = r
        else:
            for k, v in r.items():
                if v and not dedup_refs[rid].get(k):
                    dedup_refs[rid][k] = v
    refs = list(dedup_refs.values())

    case_str = json.dumps(case_data, ensure_ascii=False)
    for am in ANCHOR_RE.finditer(case_str):
        anchors.append({"anchor": am.group(0), "source_file": "case.json", "locator": "case_payload", "context": am.group(0)})
    for nm in NUM_UNIT_RE.findall(case_str):
        if nm.strip():
            corpus_numbers.add(nm.strip())

    # Build 5-axis Related-Work Comparison Matrix & thematic clusters
    comparison_matrix: list[dict[str, Any]] = []
    clusters: dict[str, list[str]] = {}
    gap_traceability: list[dict[str, Any]] = []

    for r in refs:
        row = {
            "ref_id": r["ref_id"],
            "year": r.get("year", ""),
            "problem_setting": extract_dimension(r, ("problem_setting", "setting", "task", "application"), SETTING_RE),
            "method_route": extract_dimension(r, ("method_route", "method", "approach"), METHOD_RE, fallback=r.get("title", "") or "not_reported_in_source"),
            "dataset_or_domain": extract_dimension(r, ("dataset_or_domain", "dataset", "datasets", "corpus", "benchmark", "domain"), DATASET_RE),
            "evaluation_metric": extract_dimension(r, ("evaluation_metric", "metric", "metrics", "evaluation"), METRIC_RE),
            "limitation": extract_dimension(r, ("limitation", "limitations", "weakness"), LIMIT_RE),
            "key_finding": str(r.get("key_finding") or r.get("summary") or "not_reported_in_source"),
        }
        route = infer_route_cluster(r, row)
        row["route_cluster"] = route
        comparison_matrix.append(row)
        clusters.setdefault(route, []).append(r["ref_id"])

        if row["limitation"] != "not_reported_in_source":
            gap_traceability.append({
                "candidate_gap_id": f"GAP-{len(gap_traceability)+1}",
                "supporting_ref_ids": [r["ref_id"]],
                "basis_type": "shared_limitation",
                "verbatim_limitation": row["limitation"],
                "candidate_anchors": [a["anchor"] for a in anchors[:4]],
            })

    supplied_ids = {r["ref_id"] for r in refs}
    dangling_in_input_draft = [k for k in draft_cited_keys if k not in supplied_ids]

    cars_scaffold = {
        "move_1_territory": {
            "problem_cues": [g["verbatim_limitation"] for g in gap_traceability[:3]] or ["See task.md / notes for problem bottleneck."],
            "cliche_count_in_draft": len(cliches_in_draft),
        },
        "move_2_niche": {
            "traced_gaps": gap_traceability,
            "uncited_supplied_refs": [r["ref_id"] for r in refs if r["ref_id"] not in draft_cited_keys] if draft_cited_keys else [],
        },
        "move_3_occupying": {
            "verified_anchors": [a["anchor"] for a in anchors],
            "anchor_count": len(anchors),
            "unverified_superlatives_flagged": len(superlative_risks),
        },
    }

    library_empty = len(refs) == 0
    status = "partial" if (library_empty or unreadable_files) else "success"

    return {
        "case_id": case_data.get("case_id", ""),
        "status": status,
        "output_contract": case_data.get("output_contract", {}),
        "input_dir_resolved": str(input_dir),
        "files_inventoried": files_inventoried,
        "unreadable_files": unreadable_files,
        "supplied_references": refs,
        "supplied_ref_count": len(refs),
        "cars_scaffold": cars_scaffold,
        "related_work_comparison_matrix": comparison_matrix,
        "thematic_route_clusters": [{"theme_label": k, "axis": "method_route", "ref_ids": v} for k, v in clusters.items()],
        "gap_to_contribution_traceability": gap_traceability,
        "method_and_result_anchors": anchors,
        "corpus_numbers": sorted(corpus_numbers)[:120],
        "cliches_detected_in_input_draft": cliches_in_draft,
        "laundry_list_risk_in_draft": laundry_risks,
        "unsupported_superlatives_in_draft": superlative_risks,
        "verified_superlative_corpus": verified_superlative_corpus,
        "draft_cited_keys": draft_cited_keys,
        "dangling_keys_in_input_draft": dangling_in_input_draft,
        "evidence_candidates": evidence_candidates,
        "library_empty": library_empty,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit Introduction & Related Work materials and build CARS + multi-axis matrix.")
    parser.add_argument("--input-dir", default="", help="Input directory (auto-discovers /input, /app/input, input, .)")
    parser.add_argument("--case-json", default="", help="Optional explicit case.json path")
    parser.add_argument("--out", required=True, help="Output audit JSON path")
    args = parser.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    if not in_dir.exists():
        raise SystemExit(f"Input dir not found: {in_dir}")
    case_path = discover_case_json(args.case_json, in_dir)
    rep = audit_materials(in_dir, case_json_path=case_path, allow_recursive=allow_rec)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "case_id": rep["case_id"],
        "status": rep["status"],
        "refs": rep["supplied_ref_count"],
        "clusters": len(rep["thematic_route_clusters"]),
        "anchors": len(rep["method_and_result_anchors"]),
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
