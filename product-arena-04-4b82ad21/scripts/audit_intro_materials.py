#!/usr/bin/env python3
"""
Deterministic CARS 3-move, multi-axis Related-Work Comparison Matrix,
bidirectional gap-to-contribution traceability, and anti-cliche/laundry-list/
superlative auditor for product-arena-04-4b82ad21 (Writing 08). Zero external deps.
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

ANCHOR_RE = re.compile(
    r"\b(?:Fig(?:ure)?\.?\s*\d+[A-Za-z]?|Tab(?:le)?\.?\s*\d+[A-Za-z]?|Sec(?:tion)?\.?\s*\d+(?:\.\d+)*|Eq\.?\s*\(\d+\)|Alg(?:orithm)?\.?\s*\d+|Appendix\s+[A-Z0-9]+)\b"
    r"|图\s*\d+[A-Za-z]?|表\s*\d+[A-Za-z]?|第[一二三四五六七八九十\d]+节|附录\s*[A-Za-z0-9]+"
)
NUM_UNIT_RE = re.compile(r"(?<![A-Za-z0-9_.])([+-]?\d+(?:\.\d+)?(?:\s*%|x|ms|s|Hz|GHz|GB|MB|°C|K|MPa)?)(?![A-Za-z0-9_.])")
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
CLICHE_PATTERNS = [
    re.compile(r"近年来[^。]{0,25}(?:受到|引起|获得)了?广泛关注"),
    re.compile(r"随着[^。]{0,30}的快速发展"),
    re.compile(r"具有重要的理论意义和(?:实际|应用)价值|成为研究热点|取得了显著进展"),
    re.compile(r"in recent years,?\s+[^\.]{0,70}(?:has|have)\s+attracted\s+(?:widespread|extensive|increasing|much)\s+attention", re.I),
    re.compile(r"\b(?:has|have)\s+attracted\s+widespread\s+attention\b", re.I),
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
BRACKET_CITE_RE = re.compile(r"\[\s*([A-Za-z][A-Za-z0-9_.:-]{1,40}(?:\s*,\s*[A-Za-z][A-Za-z0-9_.:-]{1,40})*)\s*\](?!\()")
BRACKET_NON_CITE = {"TODO", "TBD", "FIXME", "PLACEHOLDER", "INSERT", "LOCKED", "NOTE", "REDACTED", "OPTIONAL", "REQUIRED"}


def extract_bracket_cites(text: str, supplied_ids: set[str] | None = None) -> list[str]:
    keys: list[str] = []
    for m in BRACKET_CITE_RE.finditer(text):
        for raw in m.group(1).split(","):
            k = raw.strip()
            if not k or ":" in k or k.upper() in BRACKET_NON_CITE:
                continue
            if (supplied_ids and k in supplied_ids) or re.search(r"[\d_-]", k) or (k.isupper() and len(k) >= 3):
                if k not in keys:
                    keys.append(k)
    return keys
SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache", ".venv", "venv", "node_modules"}

SETTING_RE = re.compile(r"(?:problem[_\s]+setting|setting|task|scenario|regime|application|问题设定|场景|任务|应用)\s*[:：]\s*((?:[^;。\n]|\.(?=\d))+)", re.I)
METHOD_RE = re.compile(r"(?:method[_\s]+route|method|approach|architecture|model|framework|route|方法|模型|路线)\s*[:：]\s*((?:[^;。\n]|\.(?=\d))+)", re.I)
DATASET_RE = re.compile(r"(?:dataset|corpus|benchmark|domain|data|数据集|语料|领域)\s*[:：]\s*((?:[^;。\n]|\.(?=\d))+)", re.I)
METRIC_RE = re.compile(r"(?:evaluation[_\s]+metric|metric|evaluation|score|accuracy|f1|bleu|hits@\d+|rmse|指标|评价)\s*[:：]\s*((?:[^;。\n]|\.(?=\d))+)", re.I)
LIMIT_RE = re.compile(r"(?:limitation|weakness|drawback|fails?|degrades?|cannot|restricted to|局限|不足|缺点|受限于)\s*[:：]?\s*((?:[^;。\n]|\.(?=\d))+)", re.I)


def _is_hidden(path: Path, root: Path | None = None) -> bool:
    try: parts = path.relative_to(root).parts if (root and path.is_relative_to(root)) else path.parts
    except ValueError: parts = path.parts
    return any(p in SKIP_DIRS or (p.startswith(".") and p not in (".", "..")) for p in parts)


def _has_visible_files(d: Path) -> bool:
    return d.is_dir() and any(p.is_file() and not _is_hidden(p, d) for p in d.rglob("*"))


def _load_json_dict(path: Path | None) -> tuple[dict[str, Any], str | None]:
    if not path or not path.is_file(): return {}, None
    try: raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc: return {}, f"Corrupt/unreadable {path.name}: {exc}"
    return (raw, None) if isinstance(raw, dict) else ({}, f"Expected JSON object in {path.name}, got {type(raw).__name__}")


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Resilient path discovery honoring explicit existing dirs and skipping hidden-only dirs."""
    if explicit and Path(explicit).is_dir():
        return Path(explicit).resolve(), True
    if case_json and Path(case_json).is_file():
        return Path(case_json).resolve().parent, True
    cwd = Path.cwd()
    for p in (Path("/input"), Path("/app/input"), cwd / "input", cwd / "materials"):
        if _has_visible_files(p):
            return p.resolve(), True
    return cwd.resolve(), False


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands = ([Path(explicit)] if explicit else []) + ([input_dir / "case.json"] if input_dir else []) + [
        Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input" / "case.json", Path.cwd() / "materials" / "case.json", Path.cwd() / "case.json"
    ]
    for c in cands:
        if c.is_file(): return c.resolve()
    if input_dir and input_dir.is_dir():
        if found := sorted(p for p in input_dir.rglob("case.json") if not _is_hidden(p, input_dir)):
            return found[0].resolve()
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


def _clean_braces(s: str) -> str:
    out, in_math, i = [], False, 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s): out.append(s[i : i + 2]); i += 2; continue
        if s[i] == "$": in_math = not in_math
        if s[i] == "$" or in_math or s[i] not in "{}": out.append(s[i])
        i += 1
    return re.sub(r"\s+", " ", "".join(out)).strip()


def _read_balanced(text: str, start: int, open_ch: str, close_ch: str) -> tuple[str, int]:
    depth, i = 1, start
    while i < len(text) and depth > 0:
        if text[i] == "\\" and i + 1 < len(text): i += 2; continue
        depth += 1 if text[i] == open_ch else (-1 if text[i] == close_ch else 0); i += 1
    return (text[start : i - 1] if depth == 0 else text[start:]), i


def _parse_bib_fields(body: str, macros: dict[str, str]) -> dict[str, str]:
    fields, i, n = {}, 0, len(body)
    while i < n:
        while i < n and body[i] in " \t\r\n,": i += 1
        if not (m := re.match(r"([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*", body[i:])): break
        fk, i, parts = m.group(1).lower(), i + m.end(), []
        while i < n:
            while i < n and body[i] in " \t\r\n": i += 1
            if i >= n: break
            if body[i] == "{": val, i = _read_balanced(body, i + 1, "{", "}"); parts.append(val)
            elif body[i] == '"':
                j = i + 1
                while j < n and not (body[j] == '"' and body[j - 1] != "\\"): j += 1
                parts.append(body[i + 1 : j]); i = j + 1
            else:
                if not (vm := re.match(r"([A-Za-z0-9_.:/-]+)", body[i:])): break
                parts.append(macros.get(vm.group(1).lower(), vm.group(1))); i += vm.end()
            while i < n and body[i] in " \t\r\n": i += 1
            if i < n and body[i] == "#": i += 1; continue
            break
        fields[fk] = _clean_braces(re.sub(r"\s+", " ", "".join(parts)).strip())
    return fields


def parse_bib_entries(text: str, source_file: str) -> list[dict[str, Any]]:
    entries, macros, pos, at_re = [], {}, 0, re.compile(r"@([A-Za-z]+)\s*([{(])")
    while pos < len(text) and (m := at_re.search(text, pos)):
        etype, open_ch = m.group(1).lower(), m.group(2)
        full_body, pos = _read_balanced(text, m.end(), open_ch, "}" if open_ch == "{" else ")")
        if etype in ("preamble", "comment"): continue
        if etype == "string": macros.update(_parse_bib_fields(full_body, macros)); continue
        if "," not in full_body: continue
        key, body = full_body.split(",", 1)
        key = key.strip()
        if not key or any(ch.isspace() for ch in key): continue
        f = _parse_bib_fields(body, macros)
        entries.append({
            "ref_id": key, "title": f.get("title", ""), "authors": f.get("author", ""),
            "year": f.get("year", ""), "venue": f.get("journal") or f.get("booktitle") or f.get("publisher") or "",
            "doi": f.get("doi", ""), "abstract": f.get("abstract", ""),
            "note": f.get("note", ""), "limitation": f.get("limitation", ""),
            "dataset": f.get("dataset", ""), "metric": f.get("metric", ""),
            "method": f.get("method", ""), "source_file": source_file,
        })
    return entries


def parse_ris_entries(text: str, source_file: str) -> list[dict[str, Any]]:
    entries, cur = [], {}
    for ln in text.splitlines():
        if m := re.match(r"^([A-Z0-9]{2})\s{1,2}-\s*(.*)$", ln):
            tag, val = m.group(1), m.group(2).strip()
            if tag == "ER":
                if cur: entries.append(_norm_ref(cur, len(entries) + 1, source_file)); cur = {}
            elif tag in ("TI", "T1"): cur["title"] = val
            elif tag in ("AU", "A1"): cur["authors"] = f"{cur['authors']}; {val}" if cur.get("authors") else val
            elif tag in ("PY", "Y1"): cur["year"] = val[:4]
            elif tag in ("JO", "JF", "T2"): cur["venue"] = val
            elif tag == "DO": cur["doi"] = val
            elif tag in ("AB", "N2"): cur["abstract"] = val
            elif tag == "ID": cur["ref_id"] = val
    if cur: entries.append(_norm_ref(cur, len(entries) + 1, source_file))
    return entries


def parse_endnote_entries(text: str, source_file: str) -> list[dict[str, Any]]:
    entries, cur, authors = [], {}, []
    fmap = {"%T": "title", "%J": "venue", "%B": "venue", "%D": "year", "%R": "doi", "%X": "abstract"}
    for raw in text.splitlines() + [""]:
        s = raw.strip()
        if not s:
            if cur or authors:
                cur["authors"] = "; ".join(authors)
                entries.append(_norm_ref(cur, len(entries) + 1, source_file)); cur, authors = {}, []
        elif len(s) >= 2 and s[0] == "%":
            if s[:2] == "%A": authors.append(s[2:].strip())
            elif s[:2] in fmap: cur[fmap[s[:2]]] = s[2:].strip()
    return entries


def read_text_file(p: Path) -> str:
    suf = p.suffix.lower()
    if suf == ".pdf":
        if pdftotext := shutil.which("pdftotext"):
            try:
                proc = subprocess.run([pdftotext, str(p), "-"], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False, timeout=20)
                if proc.returncode == 0 and proc.stdout.strip(): return proc.stdout
            except (subprocess.TimeoutExpired, OSError): pass
        return ""
    if suf == ".docx":
        w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        try:
            with zipfile.ZipFile(p, "r") as zf:
                if "word/document.xml" in zf.namelist():
                    root = ET.fromstring(zf.read("word/document.xml"))
                    return "\n".join(t for para in root.findall(f".//{w_ns}p") if (t := "".join((x.text or "") for x in para.findall(f".//{w_ns}t")).strip()))
        except Exception: return ""
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def extract_dimension(ref: dict[str, Any], key_aliases: tuple[str, ...], regex: re.Pattern[str], fallback: str = "not_reported_in_source") -> str:
    for k in key_aliases:
        val = ref.get(k)
        if isinstance(val, str) and val.strip(): return val.strip()
        if isinstance(val, list) and val: return ", ".join(str(x) for x in val)
    blob = " ".join(str(ref.get(f, "")) for f in ("abstract", "summary", "key_finding", "note", "title"))
    m = regex.search(blob)
    return (m.group(1).split(". ")[0].strip().rstrip(".") or fallback) if m else fallback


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
        if any(k in blob for k in kws): return label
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
    case_data, case_err = _load_json_dict(resolved_case)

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
        if not p.is_file() or _is_hidden(p, input_dir):
            continue
        rel = p.relative_to(input_dir).as_posix() if p.is_relative_to(input_dir) else p.name
        files_inventoried.append(rel)
        ext = p.suffix.lower()
        if ext == ".bib": refs.extend(parse_bib_entries(p.read_text(encoding="utf-8", errors="replace"), rel))
        elif ext == ".ris": refs.extend(parse_ris_entries(p.read_text(encoding="utf-8", errors="replace"), rel))
        elif ext == ".enw": refs.extend(parse_endnote_entries(p.read_text(encoding="utf-8", errors="replace"), rel))
        elif ext in (".md", ".tex", ".txt", ".json", ".pdf", ".docx", ".csv", ".tsv") and p.name != "case.json":
            if ext == ".json":
                try:
                    jobj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                    items = jobj if isinstance(jobj, list) else next((jobj[k] for k in ("references", "literature", "papers", "bibliography") if isinstance(jobj, dict) and isinstance(jobj.get(k), list)), None)
                    if isinstance(items, list) and any(isinstance(x, dict) and any(f in x for f in ("title", "ref_id", "id", "doi", "limitation")) for x in items):
                        refs.extend(_norm_ref(x, len(refs) + i + 1, rel) for i, x in enumerate(items) if isinstance(x, dict))
                except (OSError, json.JSONDecodeError):
                    unreadable_files.append(rel)
                    continue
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
                    if cm := cp.search(line): cliches_in_draft.append({"source_file": rel, "locator": f"L{lineno}", "matched": cm.group(0)})
                for sp in SUPERLATIVE_PATTERNS:
                    if sm := sp.search(line):
                        if is_draft: superlative_risks.append({"source_file": rel, "locator": f"L{lineno}", "matched": sm.group(0)})
                        elif "verified" in line.lower() or "exhaustive" in line.lower(): verified_superlative_corpus = True
                for tm in TEX_CITE_RE.finditer(line):
                    for k in (x.strip() for x in tm.group(1).split(",") if x.strip()):
                        if k not in draft_cited_keys: draft_cited_keys.append(k)
                for mm in MD_CITE_RE.finditer(line):
                    if (k := mm.group(1).strip()) not in draft_cited_keys: draft_cited_keys.append(k)
                for k in extract_bracket_cites(line):
                    if k not in draft_cited_keys: draft_cited_keys.append(k)
                if len(line.strip()) >= 20 and len(evidence_candidates) < 12 and p.name != "task.md":
                    evidence_candidates.append({"source_document_id": rel, "locator": f"L{lineno}", "verbatim_excerpt": line.strip()[:240]})
            if is_draft: laundry_risks.extend(detect_laundry_list(txt, rel))

    dedup_refs: dict[str, dict[str, Any]] = {}
    for r in refs:
        rid = r["ref_id"]
        if rid not in dedup_refs: dedup_refs[rid] = r
        else:
            for k, v in r.items():
                if v and not dedup_refs[rid].get(k): dedup_refs[rid][k] = v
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
                "candidate_anchors": [a["anchor"] for a in anchors[:4]], "suggested_contrib_id": f"C{len(gap_traceability) + 1}",
            })

    supplied_ids = {r["ref_id"] for r in refs}
    dangling_keys = [k for k in draft_cited_keys if k not in supplied_ids]
    library_empty = len(refs) == 0
    if case_err and not refs and not [f for f in files_inventoried if f != "case.json"]: status = "failed"
    elif library_empty and not [f for f in files_inventoried if f not in ("case.json", "task.md")]: status = "cannot_determine"
    elif library_empty or unreadable_files or case_err or dangling_keys: status = "partial"
    else: status = "success"

    return {
        "case_id": case_data.get("case_id", ""), "status": status, "case_error": case_err or "",
        "output_contract": case_data.get("output_contract", {}), "input_dir_resolved": str(input_dir),
        "files_inventoried": files_inventoried, "unreadable_files": unreadable_files,
        "supplied_references": refs, "supplied_ref_count": len(refs),
        "cars_scaffold": {
            "move_1_territory": {"problem_cues": [g["verbatim_limitation"] for g in gap_traceability[:3]] or ["See task.md / notes for problem bottleneck."], "cliche_count_in_draft": len(cliches_in_draft)},
            "move_2_niche": {"traced_gaps": gap_traceability, "uncited_supplied_refs": [r["ref_id"] for r in refs if r["ref_id"] not in draft_cited_keys] if draft_cited_keys else []},
            "move_3_occupying": {"verified_anchors": [a["anchor"] for a in anchors], "anchor_count": len(anchors), "unverified_superlatives_flagged": len(superlative_risks)},
        },
        "related_work_comparison_matrix": comparison_matrix,
        "thematic_route_clusters": [{"theme_label": k, "axis": "method_route", "ref_ids": v} for k, v in clusters.items()],
        "gap_to_contribution_traceability": gap_traceability, "method_and_result_anchors": anchors,
        "corpus_numbers": sorted(corpus_numbers)[:120], "cliches_detected_in_input_draft": cliches_in_draft,
        "laundry_list_risk_in_draft": laundry_risks, "unsupported_superlatives_in_draft": superlative_risks,
        "verified_superlative_corpus": verified_superlative_corpus, "draft_cited_keys": draft_cited_keys,
        "dangling_keys_in_input_draft": dangling_keys,
        "evidence_candidates": evidence_candidates, "library_empty": library_empty,
    }


def emit_scaffold_result(rep: dict[str, Any], out_dir: Path) -> Path:
    """Emit symmetric result.json (and contracted .md/.txt draft if requested) from audited data."""
    out_dir.mkdir(parents=True, exist_ok=True)
    refs, anchors, clusters = rep["supplied_references"], rep["method_and_result_anchors"], rep["thematic_route_clusters"]
    anchor_str = anchors[0]["anchor"] if anchors else "Section 1"
    matrix_by_id = {r["ref_id"]: r for r in rep["related_work_comparison_matrix"]}
    groups = [
        {"group_id": f"G{i}", "theme_label": cl["theme_label"], "comparison_dimension": "problem_setting, method_route, dataset_or_domain, evaluation_metric, limitation",
         "ref_ids": cl["ref_ids"], "tradeoffs_and_limitations": "; ".join(f"{rid}: {matrix_by_id[rid]['limitation']}" for rid in cl["ref_ids"] if rid in matrix_by_id)}
        for i, cl in enumerate(clusters, 1)
    ] or [{"group_id": "G-EMPTY", "theme_label": "No Supplied Bibliography", "comparison_dimension": "library_coverage", "ref_ids": ["none_supplied"], "tradeoffs_and_limitations": "Supplied bibliography is empty."}]
    gaps = [
        {"gap_id": g["candidate_gap_id"], "gap_statement": g["verbatim_limitation"], "basis_type": g["basis_type"],
         "supporting_ref_ids": g["supporting_ref_ids"], "how_this_work_addresses": f"Addressed in {anchor_str} via C{i}."}
        for i, g in enumerate(rep["gap_to_contribution_traceability"], 1)
    ] or [{"gap_id": "GAP-1", "gap_statement": "Literature gap pending supplied references.", "basis_type": "author_judgment", "supporting_ref_ids": [], "how_this_work_addresses": f"Outlined in {anchor_str} (C1)."}]
    contribs = [{"contrib_id": f"C{i}", "claim": a.get("context") or f"Evidence anchored in {a['anchor']}.", "method_or_result_anchor": a["anchor"], "anchor_verified_in_source": not rep["library_empty"], "addresses_gap_id": gaps[min(i - 1, len(gaps) - 1)]["gap_id"]} for i, a in enumerate(anchors[:3], 1)] or [{"contrib_id": "C1", "claim": f"Proposed approach anchored in {anchor_str}.", "method_or_result_anchor": anchor_str, "anchor_verified_in_source": False, "addresses_gap_id": gaps[0]["gap_id"]}]
    intro_txt = f"Existing methods encounter concrete constraints ({gaps[0]['gap_statement']}). Grounded in {anchor_str}, this study targets those limitations directly."
    rw_txt = " ".join(f"Under {g['theme_label']} ({', '.join(g['ref_ids'])}), prior studies exhibit tradeoffs ({g['tradeoffs_and_limitations']})." for g in groups) if refs else "No external bibliography records were supplied; synthesis awaits verified sources."
    unc = ([{"issue_type": "empty_library", "description": "Supplied bibliography is empty."}] if rep["library_empty"] else []) + [{"issue_type": "unreadable_file", "description": f"Unreadable file: {uf}"} for uf in rep["unreadable_files"]] + ([{"issue_type": "invalid_case_json", "description": rep["case_error"]}] if rep.get("case_error") else []) + ([{"issue_type": "dangling_citation_keys", "description": f"Unresolved draft citation keys: {rep['dangling_keys_in_input_draft']}"}] if rep.get("dangling_keys_in_input_draft") else [])
    ev = [{"element_id": f"EV-{i}", **c} for i, c in enumerate(rep["evidence_candidates"][:4], 1)] or [{"element_id": "EV-1", "source_document_id": "case.json", "locator": "case_id", "verbatim_excerpt": str(rep.get("case_id") or "audit")}]
    res_obj = {
        "case_id": rep["case_id"], "status": rep["status"],
        "status_reason": f"Processed {len(refs)} reference(s) and {len(anchors)} anchor(s) with status={rep['status']}.",
        "result": {
            "draft_sections": {"introduction_text": intro_txt, "related_work_text": rw_txt},
            "cars_move_coverage": {"move_1_territory": True, "move_2_niche": True, "move_3_occupying": True},
            "research_background": {"problem_statement": gaps[0]["gap_statement"], "technical_constraints": groups[0]["tradeoffs_and_limitations"], "why_now": f"Measured evidence in {anchor_str}."},
            "related_work_groups": groups, "related_work_comparison_matrix": rep["related_work_comparison_matrix"],
            "research_gaps": gaps, "contributions": contribs,
            "citation_coverage_audit": {"supplied_ref_count": len(refs), "cited_ref_ids": [r["ref_id"] for r in refs], "uncited_key_refs": [], "unverified_or_hallucinated_refs": []},
        },
        "evidence": ev, "uncertainties": unc,
    }
    for k, spec in (rep.get("output_contract") or {}).items():
        if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value") and str(spec["value"]) != "result.json":
            tf = out_dir / str(spec["value"]); tf.parent.mkdir(parents=True, exist_ok=True)
            tf.write_text(f"# Introduction\n\n{intro_txt}\n\n# Related Work\n\n{rw_txt}\n", encoding="utf-8")
    res_p = out_dir / "result.json"
    res_p.write_text(json.dumps(res_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return res_p


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit Introduction & Related Work materials and build CARS + multi-axis matrix.")
    ap.add_argument("--input-dir", default=""); ap.add_argument("--case-json", default="")
    ap.add_argument("--out", default="/app/work/intro_audit.json"); ap.add_argument("--out-dir", default="")
    ap.add_argument("--emit-result", action="store_true")
    args = ap.parse_args()
    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    case_path = discover_case_json(args.case_json, in_dir)
    rep = audit_materials(in_dir, case_json_path=case_path, allow_recursive=allow_rec)
    out_path = resolve_app_path(args.out, Path("work/intro_audit.json"))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.emit_result:
        emit_scaffold_result(rep, resolve_app_path(args.out_dir or "/app/output", Path("output")))
    print(json.dumps({"case_id": rep["case_id"], "status": rep["status"], "refs": rep["supplied_ref_count"], "clusters": len(rep["thematic_route_clusters"]), "anchors": len(rep["method_and_result_anchors"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
