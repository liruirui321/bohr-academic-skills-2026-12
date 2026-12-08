#!/usr/bin/env python3
"""
Deterministic CARS 3-move, multi-axis Related-Work Comparison Matrix,
bidirectional gap-to-contribution traceability, and anti-cliche/laundry-list/
superlative auditor for product-arena-04-4b82ad21 (Writing 08, V2.2).
Zero third-party Python dependencies (Python 3.9+ stdlib).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

BIB_ENTRY_START_RE = re.compile(r"@([A-Za-z]+)\s*\{")
ANCHOR_RE = re.compile(
    r"\b(?:Fig(?:ure)?\.?\s*\d+[A-Za-z]?|Table\s*\d+[A-Za-z]?|Section\s*\d+(?:\.\d+)*|Eq\.?\s*\(\d+\))\b"
    r"|图\s*\d+[A-Za-z]?|表\s*\d+[A-Za-z]?|第[一二三四五六七八九十\d]+节"
)
NUM_UNIT_RE = re.compile(r"(?<![A-Za-z0-9_.])([+-]?\d+(?:\.\d+)?(?:\s*%|x|ms|s|Hz|GHz|GB|MB|°C|K|MPa)?)(?![A-Za-z0-9_.])")
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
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
    r"|[\u4e00-\u9fff]{2,4}(?:等)?[（(](?:19|20)\d{2}[)）]\s*(?:提出|设计|采用|构建|研究))",
    re.M,
)
CONTRAST_MARKERS_RE = re.compile(r"\b(?:whereas|conversely|in contrast|unlike|however|while|tradeoff|trade-off)\b|相比|然而|不同于|相反|权衡", re.I)
TEX_CITE_RE = re.compile(r"\\(?:cite[pt]?|textcite|parencite|autocite)\*?(?:\[[^\]]*\]){0,2}\{([^}]+)\}")
MD_CITE_RE = re.compile(r"\[@([A-Za-z0-9_.:-]+)\]")
BRACKET_CITE_RE = re.compile(r"\[\s*((?:R|Ref|REF|S|B)[A-Za-z0-9_-]*\d+(?:\s*,\s*(?:R|Ref|REF|S|B)[A-Za-z0-9_-]*\d+)*)\s*\]")
SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules"}

SETTING_RE = re.compile(r"(?:problem[_\s]+setting|setting|task|scenario|regime|application|问题设定|场景|任务|应用)\s*[:：]\s*((?:[^;。\n]|\.(?=\d))+)", re.I)
METHOD_RE = re.compile(r"(?:method[_\s]+route|method|approach|architecture|model|framework|route|方法|模型|路线)\s*[:：]\s*((?:[^;。\n]|\.(?=\d))+)", re.I)
DATASET_RE = re.compile(r"(?:dataset|corpus|benchmark|domain|data|数据集|语料|领域)\s*[:：]\s*((?:[^;。\n]|\.(?=\d))+)", re.I)
METRIC_RE = re.compile(r"(?:evaluation[_\s]+metric|metric|evaluation|score|accuracy|f1|bleu|hits@\d+|rmse|指标|评价)\s*[:：]\s*((?:[^;。\n]|\.(?=\d))+)", re.I)
LIMIT_RE = re.compile(r"(?:limitation|weakness|drawback|fails?|degrades?|cannot|restricted to|局限|不足|缺点|受限于)\s*[:：]?\s*((?:[^;。\n]|\.(?=\d))+)", re.I)


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Resilient path discovery preferring non-empty dirs; never crashes on absent /input."""
    cands: list[tuple[Path, bool]] = []
    if explicit and Path(explicit).is_dir():
        cands.append((Path(explicit), True))
    if case_json and Path(case_json).is_file():
        cands.append((Path(case_json).resolve().parent, True))
    for p in (Path("/input"), Path("/app/input"), Path.cwd() / "input", Path.cwd() / "materials"):
        if p.is_dir():
            cands.append((p, True))
    cands.append((Path.cwd(), False))
    for p, rec in cands:
        if any(p.iterdir()):
            return p, rec
    return Path.cwd(), False


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands: list[Path] = [Path(explicit)] if explicit else []
    if input_dir:
        cands.append(input_dir / "case.json")
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input" / "case.json", Path.cwd() / "case.json"])
    for c in cands:
        if c.is_file():
            return c
    if input_dir and input_dir.is_dir():
        found = sorted(input_dir.rglob("case.json"))
        if found:
            return found[0]
    return None


def resolve_app_path(raw: str, fallback_rel: Path) -> Path:
    p = Path(raw)
    return Path.cwd() / fallback_rel if raw.startswith("/app/") and not Path("/app").exists() and not p.exists() else p


def _norm_ref(raw: dict[str, Any], idx: int, source_file: str) -> dict[str, Any]:
    return {
        **raw,
        "ref_id": str(raw.get("ref_id") or raw.get("id") or raw.get("key") or raw.get("citation_key") or f"REF-{idx}"),
        "title": str(raw.get("title", "")),
        "authors": ", ".join(raw["authors"]) if isinstance(raw.get("authors"), list) else str(raw.get("authors") or raw.get("author") or ""),
        "year": str(raw.get("year", "")),
        "venue": str(raw.get("venue") or raw.get("journal") or raw.get("booktitle") or ""),
        "key_finding": str(raw.get("key_finding") or raw.get("summary") or ""),
        "limitation": str(raw.get("limitation") or raw.get("weakness") or ""),
        "source_file": source_file,
    }


def parse_bib_entries(text: str, source_file: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    pos = 0
    while m := BIB_ENTRY_START_RE.search(text, pos):
        etype, depth, i = m.group(1).lower(), 1, m.end()
        while i < len(text) and depth > 0:
            depth += 1 if text[i] == "{" else (-1 if text[i] == "}" else 0)
            i += 1
        full_body = text[m.end():i - 1] if depth == 0 else text[m.end():]
        pos = i
        if etype in ("string", "preamble", "comment") or "," not in full_body:
            continue
        key, body = full_body.split(",", 1)
        key = key.strip()
        if not key or any(ch.isspace() for ch in key):
            continue
        fields: dict[str, str] = {}
        for fm in re.finditer(r"([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|[^,\n]+)", body):
            fv = fm.group(2).strip()
            if (fv.startswith("{") and fv.endswith("}")) or (fv.startswith('"') and fv.endswith('"')):
                fv = fv[1:-1]
            fields[fm.group(1).lower()] = re.sub(r"\s+", " ", fv).strip()
        entries.append({
            "ref_id": key, "title": fields.get("title", ""), "authors": fields.get("author", ""),
            "year": fields.get("year", ""), "venue": fields.get("journal") or fields.get("booktitle") or "",
            "doi": fields.get("doi", ""), "abstract": fields.get("abstract", ""),
            "note": fields.get("note", ""), "limitation": fields.get("limitation", ""),
            "dataset": fields.get("dataset", ""), "metric": fields.get("metric", ""),
            "method": fields.get("method", ""), "source_file": source_file,
        })
    return entries


def parse_ris_entries(text: str, source_file: str) -> list[dict[str, Any]]:
    entries, cur = [], {}
    for ln in text.splitlines():
        if m := re.match(r"^([A-Z0-9]{2})\s{1,2}-\s*(.*)$", ln):
            tag, val = m.group(1), m.group(2).strip()
            if tag == "ER":
                if cur:
                    entries.append(_norm_ref(cur, len(entries) + 1, source_file))
                    cur = {}
            elif tag in ("TI", "T1"):
                cur["title"] = val
            elif tag in ("AU", "A1"):
                cur["authors"] = f"{cur['authors']}; {val}" if cur.get("authors") else val
            elif tag in ("PY", "Y1"):
                cur["year"] = val[:4]
            elif tag in ("JO", "JF", "T2"):
                cur["venue"] = val
            elif tag == "DO":
                cur["doi"] = val
            elif tag in ("AB", "N2"):
                cur["abstract"] = val
            elif tag == "ID":
                cur["ref_id"] = val
    if cur:
        entries.append(_norm_ref(cur, len(entries) + 1, source_file))
    return entries


def read_text_file(p: Path) -> str:
    suf = p.suffix.lower()
    if suf == ".pdf":
        if pdftotext := shutil.which("pdftotext"):
            proc = subprocess.run([pdftotext, str(p), "-"], capture_output=True, text=True, check=False, timeout=30)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout
        return ""
    if suf == ".docx":
        w_ns, parts = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}", []
        try:
            with zipfile.ZipFile(p, "r") as zf:
                if "word/document.xml" in zf.namelist():
                    root = ET.fromstring(zf.read("word/document.xml"))
                    for para in root.findall(f".//{w_ns}p"):
                        if t := "".join((x.text or "") for x in para.findall(f".//{w_ns}t")).strip():
                            parts.append(t)
        except Exception:
            return ""
        return "\n".join(parts)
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
    if not m:
        return fallback
    return m.group(1).split(". ")[0].strip().rstrip(".") or fallback


def infer_route_cluster(ref: dict[str, Any], matrix_row: dict[str, Any]) -> str:
    if explicit := str(ref.get("theme") or ref.get("axis") or ref.get("category") or ref.get("paradigm") or "").strip():
        return explicit
    blob = f"{ref.get('title', '')} {matrix_row.get('method_route', '')} {ref.get('abstract', '')} {ref.get('key_finding', '')}".lower()
    axes = [
        (("lexical", "string", "rule", "heuristic", "symbolic", "bm25", "tf-idf", "edit distance"), "Lexical / Rule-Based Axis"),
        (("hybrid", "ensemble", "retrieval", "rag", "dual-stream", "multi-stage"), "Hybrid / Retrieval-Augmented Axis"),
        (("gnn", "graph", "neural", "transformer", "attention", "deep", "embedding", "llm", "diffusion", "pretrain"), "Neural / Representation Learning Axis"),
        (("bayesian", "probabilistic", "statistical", "regression", "mcmc", "svm", "linear", "causal", "econometric"), "Statistical / Probabilistic Axis"),
        (("mechanistic", "physics", "pde", "kinetic", "thermodynamic", "simulation", "fem", "molecular"), "Mechanistic / Simulation Axis"),
        (("cohort", "clinical", "trial", "randomized", "rct", "retrospective", "epidemiol"), "Clinical / Cohort Study Axis"),
        (("hardware", "fpga", "compiler", "scheduling", "cache", "distributed", "latency"), "Systems / Optimization Axis"),
    ]
    for kws, label in axes:
        if any(k in blob for k in kws):
            return label
    mr = matrix_row.get("method_route", "")
    return mr[:48] if mr and mr != "not_reported_in_source" else "General Domain Route"


def detect_laundry_list(txt: str, rel: str) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    if len(chrono := CHRONO_SENTENCE_RE.findall(txt)) >= 2:
        hits.append({"source_file": rel, "pattern_type": "chronological_year_openers", "count": len(chrono)})
    auth_seq = AUTHOR_SEQ_RE.findall(txt)
    if len(auth_seq) >= 3 or (len(auth_seq) >= 2 and not CONTRAST_MARKERS_RE.search(txt)):
        hits.append({"source_file": rel, "pattern_type": "sequential_author_summary", "count": len(auth_seq)})
    return hits


def audit_materials(input_dir: Path, case_json_path: Path | None = None, allow_recursive: bool = True) -> dict[str, Any]:
    resolved_case = case_json_path or discover_case_json("", input_dir)
    case_data: dict[str, Any] = {}
    if resolved_case and resolved_case.is_file():
        try:
            case_data = json.loads(resolved_case.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            case_data = {}

    refs: list[dict[str, Any]] = []
    for key in ("references", "literature", "papers", "bibliography"):
        if isinstance(cand := case_data.get(key), list):
            refs.extend(_norm_ref(r, len(refs) + i + 1, "case.json") for i, r in enumerate(cand) if isinstance(r, dict))

    anchors, cliches_in_draft, laundry_risks, superlative_risks = [], [], [], []
    draft_cited_keys, files_inventoried, unreadable_files, evidence_candidates = [], [], [], []
    corpus_numbers: set[str] = set()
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
        elif ext == ".ris":
            refs.extend(parse_ris_entries(p.read_text(encoding="utf-8", errors="replace"), rel))
        elif ext in (".md", ".tex", ".txt", ".json", ".pdf", ".docx", ".csv", ".tsv") and p.name != "case.json":
            if ext == ".json":
                try:
                    jobj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                    items = jobj if isinstance(jobj, list) else next((jobj[k] for k in ("references", "literature", "papers", "bibliography") if isinstance(jobj, dict) and isinstance(jobj.get(k), list)), None)
                    if isinstance(items, list) and any(isinstance(x, dict) and any(f in x for f in ("title", "ref_id", "id", "doi", "limitation")) for x in items):
                        refs.extend(_norm_ref(x, len(refs) + i + 1, rel) for i, x in enumerate(items) if isinstance(x, dict))
                except json.JSONDecodeError:
                    pass
            txt = read_text_file(p)
            if not txt.strip():
                unreadable_files.append(rel)
                continue
            is_draft = any(tok in rel.lower() for tok in ("draft", "intro", "related"))
            corpus_numbers.update(nm.strip() for nm in NUM_UNIT_RE.findall(txt) if nm.strip())
            for lineno, line in enumerate(txt.splitlines(), 1):
                for am in ANCHOR_RE.finditer(line):
                    anchors.append({"anchor": am.group(0), "source_file": rel, "locator": f"L{lineno}", "context": line.strip()[:160]})
                for cp in CLICHE_PATTERNS:
                    if cm := cp.search(line):
                        cliches_in_draft.append({"source_file": rel, "locator": f"L{lineno}", "matched": cm.group(0)})
                for sp in SUPERLATIVE_PATTERNS:
                    if sm := sp.search(line):
                        if is_draft:
                            superlative_risks.append({"source_file": rel, "locator": f"L{lineno}", "matched": sm.group(0)})
                        elif "verified" in line.lower() or "exhaustive" in line.lower():
                            verified_superlative_corpus = True
                for tm in TEX_CITE_RE.finditer(line):
                    for k in (x.strip() for x in tm.group(1).split(",") if x.strip()):
                        if k not in draft_cited_keys:
                            draft_cited_keys.append(k)
                for mm in MD_CITE_RE.finditer(line):
                    if (k := mm.group(1).strip()) not in draft_cited_keys:
                        draft_cited_keys.append(k)
                for bm in BRACKET_CITE_RE.finditer(line):
                    for k in (x.strip() for x in bm.group(1).split(",") if x.strip()):
                        if k not in draft_cited_keys:
                            draft_cited_keys.append(k)
                if len(line.strip()) >= 20 and len(evidence_candidates) < 12 and p.name != "task.md":
                    evidence_candidates.append({"source_document_id": rel, "locator": f"L{lineno}", "verbatim_excerpt": line.strip()[:240]})
            if is_draft:
                laundry_risks.extend(detect_laundry_list(txt, rel))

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
    anchors.extend({"anchor": am.group(0), "source_file": "case.json", "locator": "case_payload", "context": am.group(0)} for am in ANCHOR_RE.finditer(case_str))
    corpus_numbers.update(nm.strip() for nm in NUM_UNIT_RE.findall(case_str) if nm.strip())

    comparison_matrix, clusters, gap_traceability = [], {}, []
    for r in refs:
        row = {
            "ref_id": r["ref_id"], "year": r.get("year", ""),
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
            gid = f"GAP-{len(gap_traceability) + 1}"
            gap_traceability.append({
                "candidate_gap_id": gid, "supporting_ref_ids": [r["ref_id"]],
                "basis_type": "shared_limitation", "verbatim_limitation": row["limitation"],
                "candidate_anchors": [a["anchor"] for a in anchors[:4]],
                "suggested_contrib_id": f"C{len(gap_traceability) + 1}",
            })

    supplied_ids = {r["ref_id"] for r in refs}
    library_empty = len(refs) == 0
    return {
        "case_id": case_data.get("case_id", ""),
        "status": "partial" if (library_empty or unreadable_files) else "success",
        "output_contract": case_data.get("output_contract", {}),
        "input_dir_resolved": str(input_dir),
        "files_inventoried": files_inventoried,
        "unreadable_files": unreadable_files,
        "supplied_references": refs,
        "supplied_ref_count": len(refs),
        "cars_scaffold": {
            "move_1_territory": {"problem_cues": [g["verbatim_limitation"] for g in gap_traceability[:3]] or ["See task.md / notes for problem bottleneck."], "cliche_count_in_draft": len(cliches_in_draft)},
            "move_2_niche": {"traced_gaps": gap_traceability, "uncited_supplied_refs": [r["ref_id"] for r in refs if r["ref_id"] not in draft_cited_keys] if draft_cited_keys else []},
            "move_3_occupying": {"verified_anchors": [a["anchor"] for a in anchors], "anchor_count": len(anchors), "unverified_superlatives_flagged": len(superlative_risks)},
        },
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
        "dangling_keys_in_input_draft": [k for k in draft_cited_keys if k not in supplied_ids],
        "evidence_candidates": evidence_candidates,
        "library_empty": library_empty,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit Introduction & Related Work materials and build CARS + multi-axis matrix.")
    ap.add_argument("--input-dir", default="", help="Input directory (auto-discovers /input, /app/input, input, materials, .)")
    ap.add_argument("--case-json", default="", help="Optional explicit case.json path")
    ap.add_argument("--out", default="/app/work/intro_audit.json", help="Output audit JSON path")
    args = ap.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    case_path = discover_case_json(args.case_json, in_dir)
    rep = audit_materials(in_dir, case_json_path=case_path, allow_recursive=allow_rec)
    out_path = resolve_app_path(args.out, Path("work/intro_audit.json"))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"case_id": rep["case_id"], "status": rep["status"], "refs": rep["supplied_ref_count"], "clusters": len(rep["thematic_route_clusters"]), "anchors": len(rep["method_and_result_anchors"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
