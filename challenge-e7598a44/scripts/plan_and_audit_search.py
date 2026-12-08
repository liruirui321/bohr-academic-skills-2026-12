#!/usr/bin/env python3
"""Zero-dependency (Python 3.9+ stdlib) research-question-driven search planner & auditor for challenge-e7598a44."""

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
NON_ALNUM_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff\s]+")
WS_RE = re.compile(r"\s+")

DOMAIN_SYNONYMS: dict[str, list[str]] = {
    "llzo": ["LLZO", "Li7La3Zr2O12", "garnet solid electrolyte", "garnet electrolyte"],
    "solid-state electrolyte": ["solid-state electrolyte", "solid electrolyte", "SSE", "ceramic electrolyte"],
    "atomic layer deposition": ["atomic layer deposition", "ALD", "conformal vapor deposition"],
    "al2o3": ["Al2O3", "alumina", "aluminum oxide"],
    "interface modification": ["interface modification", "interfacial engineering", "surface passivation", "interlayer"],
    "dendrite suppression": ["dendrite suppression", "dendrite inhibition", "Li dendrite mitigation"],
    "critical current density": ["critical current density", "CCD", "stripping plating limit"],
    "bare llzo": ["bare LLZO", "uncoated LLZO", "pristine LLZO", "unmodified interface"],
    "symmetric cell": ["symmetric cell", "Li|LLZO|Li", "lithium symmetric cycling"],
    "pyroptosis": ["pyroptosis", "细胞焦亡", "NLRP3 inflammasome", "gasdermin D"],
    "crispr": ["CRISPR", "Cas9", "prime editing", "genome editing"],
    "off-target": ["off-target", "off-target cleavage", "specificity", "indel"],
}
STOPWORDS = {
    "the", "and", "for", "with", "from", "into", "that", "this", "whether", "evaluate",
    "compare", "compared", "versus", "using", "based", "published", "between", "study",
    "studies", "effect", "effects", "under", "across", "among", "during", "local",
}


def norm_doi(val: Any) -> str:
    return DOI_PREFIX_RE.sub("", str(val or "").strip()).lower().strip()


def norm_title(val: Any) -> str:
    return WS_RE.sub(" ", NON_ALNUM_RE.sub(" ", str(val or "").lower())).strip()


def title_sim(t1: str, t2: str) -> float:
    s1, s2 = set(norm_title(t1).split()), set(norm_title(t2).split())
    return len(s1 & s2) / len(s1 | s2) if (s1 and s2) else 0.0


def reconstruct_openalex_abstract(inv_idx: Any) -> str:
    if not isinstance(inv_idx, dict):
        return ""
    pairs = sorted((p, str(w)) for w, ps in inv_idx.items() if isinstance(ps, list) for p in ps if isinstance(p, int))
    return " ".join(w for _, w in pairs)


def extract_pdf_preview(pdf_path: Path, max_chars: int = 1500) -> dict[str, Any]:
    pdftotext, text, method = shutil.which("pdftotext"), "", "none"
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0:
                text, method = proc.stdout[:max_chars], "pdftotext"
        except (OSError, subprocess.TimeoutExpired):
            pass
    cleaned = text.strip()
    return {"filename": pdf_path.name, "size_bytes": pdf_path.stat().st_size, "extraction_method": method, "needs_ocr": pdf_path.stat().st_size > 0 and len(cleaned) < 15, "preview": cleaned}


def _parse_ris_or_bib(path: Path) -> list[dict[str, Any]]:
    txt = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".bib":
        out: list[dict[str, Any]] = []
        for blk in re.split(r"@\w+\s*\{", txt)[1:]:
            rec: dict[str, Any] = {"source_file": path.name}
            if km := re.match(r"([^,\s]+)\s*,", blk):
                rec["paper_id"] = km.group(1).strip()
            for f in ("title", "abstract", "doi", "year", "author", "pmid", "supports_subquestions"):
                if fm := re.search(rf"\b{f}\s*=\s*[\{{\"]([^}}\"]+)[\}}\"]", blk, re.I):
                    v = fm.group(1).strip()
                    if f == "year" and v.isdigit():
                        rec["year"] = int(v)
                    elif f == "author":
                        rec["authors"] = [a.strip() for a in v.split(" and ") if a.strip()]
                    elif f == "supports_subquestions":
                        rec["supports_subquestions"] = [x.strip() for x in v.split(",") if x.strip()]
                    else:
                        rec[f] = v
            if rec.get("title") or rec.get("doi"):
                out.append(rec)
        return out

    ris_map = {"ID": "paper_id", "AN": "paper_id", "TI": "title", "T1": "title", "AB": "abstract", "N2": "abstract", "DO": "doi", "DI": "doi"}
    records: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    authors: list[str] = []
    for line in (ln.strip() for ln in txt.splitlines() if ln.strip()):
        if line.startswith("ER  -"):
            if cur:
                if authors:
                    cur["authors"] = authors
                cur.setdefault("source_file", path.name)
                records.append(cur)
                cur, authors = {}, []
            continue
        if m := re.match(r"^([A-Z0-9]{2})\s+-\s+(.*)$", line):
            tag, val = m.group(1), m.group(2).strip()
            if tag in ris_map:
                cur[ris_map[tag]] = val
            elif tag in ("PY", "Y1") and (ym := re.search(r"\d{4}", val)):
                cur["year"] = int(ym.group(0))
            elif tag in ("AU", "A1"):
                authors.append(val)
            elif tag == "KW":
                cur.setdefault("keywords", []).append(val)
    if cur:
        if authors:
            cur["authors"] = authors
        cur.setdefault("source_file", path.name)
        records.append(cur)
    return records


def discover_inputs(input_dir: Path) -> dict[str, Any]:
    case_path, task_path = input_dir / "case.json", input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""
    files_inventory, papers, subquestions, query_rounds, pdf_previews = [], [], [], [], []

    def add_papers(items: list[Any], prefix: str, is_syn: bool = False) -> None:
        for idx, x in enumerate(items):
            if isinstance(x, dict):
                cp = dict(x)
                if is_syn:
                    cp["is_synthetic_fixture"] = True
                cp.setdefault("source_file", f"{prefix}[{idx}]")
                papers.append(cp)

    for k in ("papers", "documents", "records", "candidates"):
        if isinstance(case_data.get(k), list):
            add_papers(case_data[k], f"case.json:{k}")
    for k in ("subquestions", "questions"):
        if isinstance(case_data.get(k), list):
            subquestions.extend(x for x in case_data[k] if isinstance(x, dict))
    for k in ("query_rounds", "search_rounds", "iteration_rounds", "queries"):
        if isinstance(case_data.get(k), list):
            query_rounds.extend(x for x in case_data[k] if isinstance(x, dict))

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
            if isinstance(obj, list):
                add_papers(obj, rel)
            elif isinstance(obj, dict):
                is_syn = bool(obj.get("is_synthetic_fixture"))
                for k in ("records", "papers"):
                    if isinstance(obj.get(k), list):
                        add_papers(obj[k], f"{rel}:{k}", is_syn=is_syn)
                if isinstance(obj.get("results"), list):
                    query_rounds.append({"round_id": obj.get("round_id") or p.stem, "target_subquestion_ids": obj.get("target_subquestion_ids") or [], "query_string": obj.get("query_string") or "", "results": obj["results"]})
        elif ext == ".jsonl":
            for idx, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines()):
                if ln.strip():
                    try:
                        if isinstance(obj := json.loads(ln), dict):
                            add_papers([obj], f"{rel}:line{idx}")
                    except json.JSONDecodeError:
                        pass
        elif ext in (".csv", ".tsv"):
            with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                add_papers([dict(r) for r in csv.DictReader(fh, delimiter="\t" if ext == ".tsv" else ",")], f"{rel}:row")
        elif ext in (".ris", ".bib"):
            for r in _parse_ris_or_bib(p):
                r.setdefault("source_file", rel)
                papers.append(r)
        elif ext == ".pdf":
            pdf_previews.append(extract_pdf_preview(p))

    return {
        "case_id": str(case_data.get("case_id", "")), "output_contract": case_data.get("output_contract", {}),
        "research_question": str(case_data.get("research_question") or case_data.get("question") or ""),
        "pico_input": case_data.get("pico_facets") or case_data.get("pico") or {},
        "time_window": str(case_data.get("time_window") or ""), "task_excerpt": task_text[:1000],
        "files_inventory": files_inventory, "papers": papers, "subquestions": subquestions,
        "query_rounds": query_rounds, "pdf_previews": pdf_previews,
    }


def _expand_terms(seed_terms: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in seed_terms:
        val = str(raw).strip()
        if not val or val.lower() == "unspecified":
            continue
        for cand in [val] + DOMAIN_SYNONYMS.get(val.lower(), []):
            if (cl := cand.lower()) not in seen:
                seen.add(cl)
                out.append(cand)
    return out


def _make_clause(terms: list[str]) -> str:
    parts = [f'"{t}"' if " " in t else t for t in terms]
    return ("(" + " OR ".join(parts) + ")" if len(parts) > 1 else parts[0]) if parts else ""


def build_pico_decomposition(inv: dict[str, Any], subqs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pico_in = inv.get("pico_input") if isinstance(inv.get("pico_input"), dict) else {}
    spec = [
        ("population", ("population", "object"), ("object",)),
        ("intervention_or_method", ("intervention_or_method", "intervention", "exposure", "method"), ("method", "mechanism")),
        ("comparator", ("comparator", "comparison", "control"), ("comparison",)),
        ("outcome", ("outcome", "evidence_requirement", "endpoint"), ("evidence_requirement",)),
        ("constraints", ("constraints", "time_window", "study_design"), ("time_window",)),
    ]
    facets_out: list[dict[str, Any]] = []
    for fname, pkeys, sqkeys in spec:
        seeds: list[str] = []
        has_explicit = False
        for k in pkeys:
            v = pico_in.get(k)
            if isinstance(v, list) and v:
                seeds.extend(str(x) for x in v)
                has_explicit = True
            elif isinstance(v, str) and v.strip():
                seeds.extend(x.strip() for x in re.split(r"[;,]", v) if x.strip())
                has_explicit = True
        if not has_explicit:
            for sq in subqs:
                for sk in sqkeys:
                    if (fv := str(sq.get("facets", {}).get(sk) or "").strip()) and fv.lower() != "unspecified":
                        seeds.append(fv)
        if not seeds and inv["research_question"] and "population" in pkeys:
            seeds.extend(w for w in re.findall(r"[A-Za-z0-9\-]{3,}", inv["research_question"]) if w.lower() not in STOPWORDS)
            seeds = seeds[:3]
        terms = _expand_terms(seeds)
        if fname == "constraints" and inv.get("time_window") and (tw := inv["time_window"].strip()) and tw not in terms:
            terms.append(tw)
        facets_out.append({"facet_name": fname, "required": bool(terms), "core_terms": terms[:2], "synonyms_or_mesh": terms, "boolean_clause": _make_clause(terms)})
    return facets_out


def _term_in_text(term: str, text_blob: str) -> bool:
    tl = term.strip().lower()
    if not tl:
        return False
    if re.fullmatch(r"[a-z0-9\-]+", tl) and len(tl) <= 6:
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(tl)}(?![a-z0-9])", text_blob))
    return tl in text_blob


def query_facet_coverage(query_string: str, pico_facets: list[dict[str, Any]]) -> tuple[dict[str, bool], list[str]]:
    ql = (query_string or "").lower()
    present_map, dropped = {}, []
    for pf in pico_facets:
        fname = pf["facet_name"]
        terms = [t.lower() for t in pf.get("synonyms_or_mesh", []) if t.strip()]
        if fname == "constraints":
            hit = any(_term_in_text(t, ql) for t in terms) or bool(re.search(r"\b20\d{2}\b", ql))
        else:
            hit = any(_term_in_text(t, ql) or (len(t.split()) > 1 and all(_term_in_text(tok, ql) for tok in t.split() if len(tok) >= 3)) for t in terms)
        present_map[fname] = hit
        if pf.get("required") and not hit:
            dropped.append(fname)
    return present_map, dropped


def synthesize_boolean_query(pico_facets: list[dict[str, Any]], title_abstract_guard: bool = False) -> str:
    clauses = [
        f"{pf['boolean_clause']}[Title/Abstract]" if (title_abstract_guard and pf["facet_name"] != "constraints") else pf["boolean_clause"]
        for pf in pico_facets if pf.get("required") and pf.get("boolean_clause")
    ]
    return " AND ".join(clauses)


def _eval_record_facets(pico_facets: list[dict[str, Any]], text_blob: str, explicit_facets: list[str], year_val: Any) -> tuple[list[str], list[str]]:
    matched_f, missing_f = [], []
    for pf in pico_facets:
        if not pf["required"]:
            continue
        fn = pf["facet_name"]
        if fn in explicit_facets or any(fn + ":" in ef for ef in explicit_facets):
            hit = True
        elif fn == "constraints":
            tw = re.findall(r"(20\d{2})", " ".join(pf["synonyms_or_mesh"]))
            hit = (int(tw[0]) <= year_val <= int(tw[-1])) if (len(tw) >= 2 and isinstance(year_val, int)) else any(_term_in_text(t, text_blob) for t in pf["synonyms_or_mesh"])
        else:
            hit = any(_term_in_text(t, text_blob) for t in pf["synonyms_or_mesh"])
        (matched_f if hit else missing_f).append(fn)
    return matched_f, missing_f


def _is_off_topic_core(core_facet_names: list[str], matched_facets: list[str]) -> bool:
    core_hits = [fn for fn in matched_facets if fn != "constraints"]
    return len(core_facet_names) >= 2 and (len(core_hits) == 0 or (len(core_hits) == 1 and not {"population", "outcome"}.issubset(core_hits)))


def analyze(input_dir: Path) -> dict[str, Any]:
    inv = discover_inputs(input_dir)
    uncertainties: list[dict[str, Any]] = [
        {"issue_type": "scanned_pdf_needs_ocr", "description": f"PDF '{p['filename']}' yielded negligible embedded text ({len(p.get('preview', ''))} chars); OCR required.", "manual_review_target": f"pdf:{p['filename']}"}
        for p in inv["pdf_previews"] if p.get("needs_ocr")
    ]

    raw_subqs = inv["subquestions"] or ([{"subquestion_id": "SQ-1", "question_text": inv["research_question"]}] if inv["research_question"] else [])
    subqs: list[dict[str, Any]] = []
    for idx, sq in enumerate(raw_subqs, start=1):
        facets = sq.get("facets") if isinstance(sq.get("facets"), dict) else {}
        norm_f = {k: str(facets.get(k) or sq.get(k) or (inv.get("time_window") if k == "time_window" else "") or "unspecified") for k in ("object", "mechanism", "method", "time_window", "comparison", "evidence_requirement")}
        subqs.append({
            "subquestion_id": str(sq.get("subquestion_id") or sq.get("id") or f"SQ-{idx}"),
            "question_text": str(sq.get("question_text") or sq.get("question") or sq.get("text") or "").strip(),
            "facets": norm_f, "priority": int(sq.get("priority", idx)),
            "depends_on": list(sq.get("depends_on") or []),
            "keywords": [k.lower() for k in (sq.get("keywords") or []) if str(k).strip()],
        })

    pico_facets = build_pico_decomposition(inv, subqs)
    required_facet_names = [f["facet_name"] for f in pico_facets if f["required"]]
    core_facet_names = [f for f in required_facet_names if f != "constraints"]
    master_boolean_query = synthesize_boolean_query(pico_facets, title_abstract_guard=False)

    corpus: list[dict[str, Any]] = []
    seen_doi_titles: dict[str, tuple[str, str]] = {}
    seen_title_dois: list[tuple[str, str, str]] = []
    seen_paper_keys: set[str] = set()
    synthetic_fixture_count = 0

    for idx, p in enumerate(inv["papers"], start=1):
        pid = str(p.get("paper_id") or p.get("record_id") or p.get("id") or f"P-{idx:03d}")
        doi, pmid = norm_doi(p.get("doi") or p.get("DOI")), str(p.get("pmid") or "").strip()
        title = str(p.get("title") or "").strip()
        ntitle = norm_title(title)
        abstract = str(p.get("abstract") or reconstruct_openalex_abstract(p.get("abstract_inverted_index")) or "").strip()
        is_syn = bool(p.get("is_synthetic_fixture"))
        synthetic_fixture_count += int(is_syn)

        id_conflict = title_dup_conflict = False
        if doi and doi in seen_doi_titles:
            prev_pid, prev_title = seen_doi_titles[doi]
            if title and prev_title and title_sim(title, prev_title) < 0.35:
                id_conflict = True
                uncertainties.append({"issue_type": "identifier_conflict", "paper_id": pid, "description": f"Record {pid} shares DOI {doi} with {prev_pid} but has incompatible title (sim={title_sim(title, prev_title):.2f}); kept separate.", "manual_review_target": f"paper:{pid}"})
        elif doi:
            seen_doi_titles[doi] = (pid, title)

        if ntitle and len(ntitle) >= 12 and doi and not id_conflict:
            for prev_pid, prev_nt, prev_doi in seen_title_dois:
                if prev_doi and prev_doi != doi and (ntitle == prev_nt or (sim := title_sim(ntitle, prev_nt)) >= 0.92):
                    sim_v = 1.0 if ntitle == prev_nt else sim
                    id_conflict = title_dup_conflict = True
                    uncertainties.append({"issue_type": "identifier_conflict", "paper_id": pid, "description": f"Record {pid} shares identical/near-identical title with {prev_pid} (sim={sim_v:.2f}) but has conflicting DOI ({doi} vs {prev_doi}); deduplicated.", "manual_review_target": f"paper:{pid}"})
                    break
        if ntitle and doi and not title_dup_conflict:
            seen_title_dois.append((pid, ntitle, doi))

        dedup_key = f"conflict:{pid}" if (id_conflict and not title_dup_conflict) else (doi or (f"pmid:{pmid}" if pmid else "") or ntitle or pid)
        is_dup = title_dup_conflict or ((not id_conflict) and (dedup_key in seen_paper_keys))
        seen_paper_keys.add(dedup_key)

        corpus.append({
            "paper_id": pid, "doi": doi or "missing", "pmid": pmid, "year": p.get("year"),
            "title": title, "abstract": abstract, "source_file": str(p.get("source_file") or "case.json"),
            "text_blob": f"{title} {abstract}".lower(),
            "explicit_facets": sorted({str(x).lower() for x in (p.get("matched_facets") or p.get("facets") or []) if str(x).strip()}),
            "supports_subquestions": [str(x) for x in (p.get("supports_subquestions") or [])],
            "conflicts_with": [str(x) for x in (p.get("conflicts_with") or [])],
            "stance": str(p.get("stance") or ""),
            "is_off_topic_noise": bool(p.get("is_off_topic_noise")),
            "is_synthetic_fixture": is_syn, "is_duplicate_export": is_dup or is_syn, "identifier_conflict": id_conflict,
        })

    if synthetic_fixture_count > 0:
        uncertainties.append({"issue_type": "synthetic_fixture_quarantined", "description": f"Quarantined {synthetic_fixture_count} synthetic duplicate/conflict fixture record(s) as input audit fixtures.", "manual_review_target": "synthetic_fixtures"})

    eligible_corpus = [p for p in corpus if not p["is_duplicate_export"]]
    record_facet_matrix: list[dict[str, Any]] = []
    facet_cover_map: dict[str, list[str]] = {fn: [] for fn in required_facet_names}
    record_match_tier: dict[str, str] = {}

    for p in eligible_corpus:
        matched_f, missing_f = _eval_record_facets(pico_facets, p["text_blob"], p["explicit_facets"], p.get("year"))
        is_off = bool(p["is_off_topic_noise"]) or (not p["supports_subquestions"] and _is_off_topic_core(core_facet_names, matched_f))
        if not is_off:
            for fn in matched_f:
                facet_cover_map[fn].append(p["paper_id"])
        sat_all = (not is_off) and bool(required_facet_names) and not missing_f
        tier = "off_topic_noise" if is_off else ("full_facet_match" if sat_all else ("partial_facet_match" if matched_f else "off_topic_noise"))
        record_match_tier[p["paper_id"]] = tier
        record_facet_matrix.append({"paper_id": p["paper_id"], "title": p["title"], "matched_facets": matched_f, "missing_facets": missing_f, "satisfies_all_required_facets": sat_all, "match_tier": tier, "locator": p["source_file"], "verbatim_excerpt": (p["abstract"] or p["title"])[:280]})

    _, master_dropped = query_facet_coverage(master_boolean_query, pico_facets)
    q_facet_matrix = [
        {"facet_name": pf["facet_name"], "required": pf["required"], "boolean_clause": pf["boolean_clause"], "covered_record_count": len(cov := facet_cover_map.get(pf["facet_name"], [])), "covered_record_ids": cov, "query_clause_present": bool(pf["boolean_clause"]), "has_facet_gap": pf["required"] and len(cov) == 0}
        for pf in pico_facets
    ]

    seen_hits: set[str] = set()
    iteration_rounds, round_diagnostics, query_refinements = [], [], []
    corpus_by_key: dict[str, dict[str, Any]] = {}
    noise_keys: set[str] = set()
    for p in corpus:
        is_n = bool(p["is_off_topic_noise"]) or record_match_tier.get(p["paper_id"], "partial_facet_match") == "off_topic_noise"
        for k in (p["doi"] if p["doi"] != "missing" else "", norm_title(p["title"])):
            if k:
                corpus_by_key[k] = p
                if is_n:
                    noise_keys.add(k)

    for r_idx, rnd in enumerate(inv["query_rounds"], start=1):
        rid, qstr, results = str(rnd.get("round_id") or f"R{r_idx}"), str(rnd.get("query_string") or ""), rnd.get("results") or []
        new_hits = dup_hits = noise_hits = 0
        for item in results:
            if isinstance(item, dict):
                r_doi, r_nt = norm_doi(item.get("doi")), norm_title(item.get("title"))
                key = r_doi or r_nt or str(item.get("id") or "")
                linked_p = corpus_by_key.get(r_doi) or corpus_by_key.get(r_nt)
                if bool(item.get("is_off_topic_noise")) or (key in noise_keys):
                    is_noise = True
                elif linked_p is not None:
                    is_noise = record_match_tier.get(linked_p["paper_id"]) == "off_topic_noise"
                else:
                    mf, _ = _eval_record_facets(pico_facets, f"{item.get('title', '')} {item.get('abstract', '')}".lower(), [], item.get("year"))
                    is_noise = _is_off_topic_core(core_facet_names, mf)
            else:
                key, is_noise = str(item), False
            if not key:
                continue
            noise_hits += int(is_noise)
            if key in seen_hits:
                dup_hits += 1
            else:
                seen_hits.add(key)
                new_hits += int(not is_noise)

        total_hits = len(results)
        prec = round(new_hits / total_hits, 4) if total_hits > 0 else 0.0
        diminishing = new_hits == 0
        _, dropped_in_round = query_facet_coverage(qstr, pico_facets)

        if total_hits == 0:
            diag, action, proposed_q, guard = "overly_narrow_zero_hit", "broaden_with_synonyms", master_boolean_query, "Expand narrow phrase with controlled MeSH/domain OR synonyms while keeping core AND facets intact."
        elif dropped_in_round and (noise_hits > 0 or prec < 0.6):
            diag, action, proposed_q, guard = "noisy_low_precision", "narrow_with_missing_facet", synthesize_boolean_query(pico_facets, title_abstract_guard=True), f"Restore dropped AND facet(s) {dropped_in_round} and bind terms to [Title/Abstract]."
        elif diminishing:
            diag, action, proposed_q, guard = "diminishing_return_spin", "stop_diminishing_returns", master_boolean_query, "Halt duplicate synonym spinning; switch to citation snowballing or manual review."
        else:
            diag, action, proposed_q, guard = "productive_round", "continue_or_converge", master_boolean_query, "Keep all required PICO AND clauses balanced."

        if diminishing:
            uncertainties.append({"issue_type": "diminishing_return_round", "description": f"Query round {rid} yielded 0 new relevant hits (duplicate_hits={dup_hits}, noise_hits={noise_hits}, diagnosis={diag}).", "manual_review_target": f"round:{rid}"})
        if dropped_in_round and (diag != "productive_round" or r_idx == len(inv["query_rounds"])):
            extra = f" (precision_proxy={prec}, noise_hits={noise_hits}, diagnosis={diag})" if diag == "noisy_low_precision" else ""
            uncertainties.append({"issue_type": "query_facet_drop", "description": f"Query round {rid} omitted required facet(s): {', '.join(dropped_in_round)}{extra}.", "manual_review_target": f"round:{rid}"})

        iteration_rounds.append({"round_id": rid, "target_subquestion_ids": list(rnd.get("target_subquestion_ids") or []), "query_string": qstr, "new_evidence_hits": new_hits, "duplicate_hits": dup_hits, "noise_hits": noise_hits, "precision_proxy": prec, "dropped_facets": dropped_in_round, "diagnosis": diag, "is_diminishing_return": diminishing})
        round_diagnostics.append({"round_id": rid, "diagnosis": diag, "precision_proxy": prec, "dropped_facets": dropped_in_round, "new_evidence_hits": new_hits})
        if diag != "productive_round":
            query_refinements.append({"target_round_id": rid, "diagnosis": diag, "action": action, "proposed_boolean_query": proposed_q, "precision_guard": guard})

    facet_map_sq, sq_dropped = query_facet_coverage(master_boolean_query, pico_facets)
    query_plan = [
        {
            "plan_id": f"QP-{idx + 1}", "subquestion_id": sq["subquestion_id"],
            "execution_mode": "prerequisite" if (idx == 0 and not sq["depends_on"]) or any(sq["subquestion_id"] in s["depends_on"] for s in subqs) else "parallel",
            "term_expansions": _expand_terms(sq["keywords"] + [v for v in sq["facets"].values() if v != "unspecified"]),
            "boolean_query": master_boolean_query, "facets_covered": [k for k, v in facet_map_sq.items() if v], "dropped_facets": sq_dropped,
        }
        for idx, sq in enumerate(subqs)
    ]

    matrix: list[dict[str, Any]] = []
    for sq in subqs:
        sqid = sq["subquestion_id"]
        matched_ids, stances, has_conflict = [], set(), False
        sq_terms = [t.lower() for t in (sq["keywords"] or []) if t.strip()] or [v.lower() for k, v in sq["facets"].items() if k != "time_window" and v.lower() != "unspecified"]
        for p in eligible_corpus:
            if p["is_off_topic_noise"]:
                continue
            if sqid in p["supports_subquestions"] or (record_match_tier.get(p["paper_id"]) != "off_topic_noise" and sq_terms and any(kw in p["text_blob"] for kw in sq_terms)):
                matched_ids.append(p["paper_id"])
                has_conflict = has_conflict or bool(p["conflicts_with"])
                if p["stance"]:
                    stances.add(p["stance"].lower())
        if len(stances) > 1 or "contradicts" in stances or "mixed" in stances:
            has_conflict = True
        if not matched_ids:
            cstatus = "unsupported_in_snapshot"
            uncertainties.append({"issue_type": "subquestion_gap", "subquestion_id": sqid, "description": f"Subquestion {sqid} has 0 supporting papers in local snapshot.", "manual_review_target": f"subquestion:{sqid}"})
        elif has_conflict:
            cstatus = "conflicting_evidence"
            uncertainties.append({"issue_type": "conflicting_evidence", "subquestion_id": sqid, "description": f"Subquestion {sqid} exhibits conflicting evidence across supporting papers ({', '.join(matched_ids)}).", "manual_review_target": f"subquestion:{sqid}"})
        else:
            cstatus = "supported"
        matrix.append({"subquestion_id": sqid, "coverage_status": cstatus, "supporting_paper_ids": matched_ids})

    evidence_candidates = [
        {"element_id": f"EV-{idx}", "paper_id": rf["paper_id"], "source_document_id": rf["locator"].split(":")[0], "locator": rf["locator"], "verbatim_excerpt": rf["verbatim_excerpt"]}
        for idx, rf in enumerate([r for r in record_facet_matrix if r["match_tier"] != "off_topic_noise" and r["verbatim_excerpt"]][:6], start=1)
    ]

    blocker_types = {"conflicting_evidence", "identifier_conflict", "subquestion_gap", "scanned_pdf_needs_ocr", "diminishing_return_round", "query_facet_drop", "synthetic_fixture_quarantined"}
    has_blockers = any(isinstance(u, dict) and u.get("issue_type") in blocker_types for u in uncertainties)

    if any(m["coverage_status"] == "conflicting_evidence" for m in matrix):
        stop_reason = "manual_review_required"
    elif any(m["coverage_status"] in ("unsupported_in_snapshot", "partial_gap") for m in matrix) or any(q["has_facet_gap"] for q in q_facet_matrix) or any(u.get("issue_type") == "scanned_pdf_needs_ocr" for u in uncertainties):
        stop_reason = "snapshot_boundary_reached"
    elif iteration_rounds and all(r["is_diminishing_return"] for r in iteration_rounds):
        stop_reason = "marginal_gain_exhausted"
    elif has_blockers:
        stop_reason = "partial_coverage_with_gaps"
    elif matrix and all(m["coverage_status"] == "supported" for m in matrix):
        stop_reason = "evidence_sufficient"
    else:
        stop_reason = "snapshot_boundary_reached"

    full_ids = [r["paper_id"] for r in record_facet_matrix if r["match_tier"] == "full_facet_match"]
    partial_ids = [r["paper_id"] for r in record_facet_matrix if r["match_tier"] == "partial_facet_match"]
    off_ids = [r["paper_id"] for r in record_facet_matrix if r["match_tier"] == "off_topic_noise"]

    return {
        "case_id": inv["case_id"], "status": "partial" if (has_blockers or stop_reason != "evidence_sufficient") else "success",
        "output_contract": inv["output_contract"],
        "boundary_declaration": {"mode": "finite_local_snapshot", "live_database_recall": "not_checked_offline", "human_review_fabricated": False},
        "files_inventory": inv["files_inventory"], "pdf_previews": inv["pdf_previews"],
        "pico_decomposition": pico_facets, "master_boolean_query": master_boolean_query, "master_dropped_facets": master_dropped,
        "subquestions": subqs, "query_plan": query_plan, "iteration_rounds": iteration_rounds,
        "round_diagnostics": round_diagnostics, "query_refinements": query_refinements,
        "question_facet_coverage_matrix": q_facet_matrix, "record_facet_matrix": record_facet_matrix,
        "facet_summary": {"required_facets": required_facet_names, "full_facet_match_count": len(full_ids), "full_facet_match_ids": full_ids, "partial_facet_match_count": len(partial_ids), "partial_facet_match_ids": partial_ids, "off_topic_noise_count": len(off_ids), "off_topic_noise_ids": off_ids, "eligible_record_count": len(eligible_corpus), "synthetic_fixture_count": synthetic_fixture_count},
        "subquestion_evidence_matrix": matrix, "evidence_candidates": evidence_candidates,
        "stopping_decision": {"stop_reason": stop_reason, "rationale": f"Evaluated {len(subqs)} subquestions and {len(required_facet_names)} PICO facets across {len(eligible_corpus)} eligible records ({len(full_ids)} full-facet matches)."},
        "uncertainties": uncertainties,
    }


def render_markdown(report: dict[str, Any]) -> str:
    fs = report.get("facet_summary", {})
    lines = [
        f"# Question-Driven Search Audit (`{report['case_id']}`)", "",
        f"- Status: `{report['status']}` | Stop reason: `{report['stopping_decision']['stop_reason']}`",
        f"- Eligible records: **{fs.get('eligible_record_count', 0)}** | Full-facet matches: **{fs.get('full_facet_match_count', 0)}** | Partial-facet matches: **{fs.get('partial_facet_match_count', 0)}**",
        f"- Master Boolean Query: `{report.get('master_boolean_query', '')}`", "",
        "## Question-Facet Coverage Matrix", "| Facet | Required | Covered Records | Query Clause Present | Gap? |", "| --- | --- | --- | --- | --- |",
    ]
    for qf in report.get("question_facet_coverage_matrix", []):
        lines.append(f"| {qf['facet_name']} | {qf['required']} | {', '.join(qf['covered_record_ids']) or 'none'} | {qf['query_clause_present']} | {qf['has_facet_gap']} |")
    lines.extend(["", "## Subquestion Coverage Matrix", "| Subquestion | Status | Supporting Papers |", "| --- | --- | --- |"])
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
    print(json.dumps({"case_id": res["case_id"], "status": res["status"], "stop_reason": res["stopping_decision"]["stop_reason"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
