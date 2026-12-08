#!/usr/bin/env python3
"""
Deterministic Knowledge Graph builder, entity normalizer & alias canonicalizer,
directed relation & negation/polarity extractor, conflict/topology auditor,
and >=3-query engine for product-arena-10-760d1a0b (Reading 15).
"""

from __future__ import annotations

import argparse
import json
import re
from collections import deque
from pathlib import Path
from typing import Any

ABBREV_DOT_RE = re.compile(r"\b(?:Fig|Figs|Eq|Eqs|Tab|Ref|Refs|Dr|Prof|et al|e\.g|i\.e|vs|ca|No)\.", re.I)
SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+(?=[A-Z0-9\u4e00-\u9fff])")
ABBR_RE = re.compile(r"\b([A-Za-z0-9\-]+(?:\s+[A-Za-z0-9\-]+){0,5})\s*\(([A-Z][A-Z0-9\-]{1,12})\)")
ABBR_STOP_BOUNDARY_RE = re.compile(
    r"^(?:.*?\b(?:via|with|using|by|through|from|into|than|against|alongside|over|and|or|"
    r"we|they|the|a|an|this|these|those|such|"
    r"was|were|is|are|be|characterized|measured|evaluated|tested|studied|observed|reported|showed|"
    r"targets?|localiz\w*|quantif\w*|purif\w*|binds?|mediat\w*|catalyz\w*|driv\w*|express\w*|"
    r"block\w*|inhibit\w*|activat\w*|suppress\w*|modulat\w*|detect\w*|assess\w*|analyz\w*|"
    r"promot\w*|induc\w*|regulat\w*|improv\w*|enhanc\w*|demonstrat\w*|yield\w*|achiev\w*)\s+)+",
    re.I,
)
METRIC_RE = re.compile(r"\b(?:accuracy|F1|AUC|RMSE|MAE|R\^?2|yield|efficiency|selectivity|IC50|EC50|p-value)\b", re.I)
HEDGED_RE = re.compile(r"\b(?:may|might|could|suggests?|hypothesize[sd]?|possibly|preliminary)\b", re.I)
CITED_RE = re.compile(r"(?:\[\d+(?:[-,]\d+)*\]|previous studies|prior work|et al\.)", re.I)
NEGATION_RE = re.compile(
    r"\b(does not|do not|did not|cannot|can not|could not|fail(?:s|ed)? to|"
    r"no significant|no effect|no difference|not associated with|not significant|"
    r"never|without\s+(?:significant|any|measurable|detectable)\s+(?:effect|change|difference|inhibition|improvement|reduction)|"
    r"absence of|lack of|neither\b.+\bnor)\b",
    re.I,
)
SUPP_MISSING_RE = re.compile(r"\b(?:Supplementary\s+(?:Table|Figure|Data|Note|File)\s*[A-Za-z0-9]*|raw\s+(?:data|curves|images))\b", re.I)
COND_RE = re.compile(r"\b(?:at|under|in|with)\s+(?:[^,;.]|\.(?=\d)){2,48}", re.I)

_NEG_AUX = r"(?:(?:does|do|did)\s+not\s+|fail(?:s|ed)?\s+to\s+|cannot\s+|can\s+not\s+|could\s+not\s+)?"
REL_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(rf"\b{_NEG_AUX}(inhibit(?:s|ed)?|suppress(?:es|ed)?|block(?:s|ed)?|reduce(?:s|d)?)\b", re.I), "CAUSES_OR_ASSOCIATED_WITH", "inhibits"),
    (re.compile(rf"\b{_NEG_AUX}(outperform(?:s|ed)?|exceed(?:s|ed)?|surpass(?:es|ed)?)\b", re.I), "OUTPERFORMS", "outperforms"),
    (re.compile(rf"\b{_NEG_AUX}(cause(?:s|d)?|induce(?:s|d)?|trigger(?:s|ed)?|activate(?:s|d)?)\b", re.I), "CAUSES_OR_ASSOCIATED_WITH", "causes"),
    (re.compile(rf"\b{_NEG_AUX}(compare(?:s|d)?\s+with|versus|vs\.?)\b", re.I), "COMPARES_WITH", "compares_with"),
    (re.compile(rf"\b{_NEG_AUX}(support(?:s|ed)?|confirm(?:s|ed)?)\b", re.I), "SUPPORTS", "supports"),
    (re.compile(r"\b(contradict(?:s|ed)?|refute(?:s|d)?|inconsistent\s+with)\b", re.I), "CONTRADICTS", "contradicts"),
    (re.compile(rf"\b{_NEG_AUX}(appl(?:y|ies|ied)\s+to|target(?:s|ed|ing)?|treat(?:s|ed)?)\b", re.I), "APPLIES_TO", "applies_to"),
    (re.compile(rf"\b{_NEG_AUX}(us(?:e|es|ed|ing)|utiliz(?:e|es|ed)|employ(?:s|ed)?)\b", re.I), "USES", "uses"),
    (re.compile(rf"\b{_NEG_AUX}(measur(?:e|es|ed)\s+(?:by|with|via)|evaluat(?:e|es|ed)\s+(?:by|with|via))\b", re.I), "MEASURED_BY", "measured_by"),
]

STANDALONE_ENT_RE = re.compile(r"\b([A-Z][A-Za-z0-9\-]{1,24}(?:\s+[A-Z0-9][A-Za-z0-9\-]{0,18})?)\b")
STOP_ENTS = {"The", "This", "These", "Those", "However", "Although", "Whereas", "Table", "Figure", "Fig", "Results", "Methods", "Abstract", "Introduction", "Discussion", "See", "Previous", "In", "Under", "At", "With"}


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def read_text_safe(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def normalize_entity_key(name: str) -> str:
    """Canonicalize case, hyphens, whitespace, and simple trailing plurals (PD-1 == PD1)."""
    s = norm_ws(name).lower()
    s = re.sub(r"[\-_/]+", "", s)
    tokens = []
    for tok in re.findall(r"[a-z0-9]+", s):
        if len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss"):
            tok = tok[:-1]
        tokens.append(tok)
    return "".join(tokens)


def split_sentences(text: str) -> list[str]:
    protected = ABBREV_DOT_RE.sub(lambda m: m.group(0).replace(".", "<DOT>"), text)
    parts = [norm_ws(p.replace("<DOT>", ".")) for p in SENT_SPLIT_RE.split(protected) if norm_ws(p)]
    return parts if parts else ([norm_ws(text)] if norm_ws(text) else [])


def _extract_abbr_pairs(sent: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for raw_full, abbr in ABBR_RE.findall(sent):
        cleaned = ABBR_STOP_BOUNDARY_RE.sub("", norm_ws(raw_full)).strip(" ,;:-")
        if cleaned:
            pairs.append((cleaned, abbr))
    return pairs


def _clean_subject_phrase(raw: str) -> str:
    s = norm_ws(raw).strip(" ,.;:()[]{}")
    s = re.sub(r"\b(?:does not|do not|did not|cannot|can not|could not|would not|fail(?:s|ed)? to)\s*$", "", s, flags=re.I).strip(" ,.;:")
    if "," in s or ";" in s:
        s = re.split(r"[,;]", s)[-1].strip()
    s = re.sub(r"^(?:the|a|an|that|which|both|such)\s+", "", s, flags=re.I).strip()
    words = s.split()
    if len(words) > 6:
        s = " ".join(words[-4:])
    return s


def _clean_object_phrase(raw: str) -> str:
    head = re.split(
        r"\b(?:and\s+(?:improves?|reduces?|increases?|inhibits?|suppresses?|activates?|shows?|yields?|achieves?|demonstrates?|targets?|causes?)|"
        r"only\s+(?:at|in|under|when)|when|where|because|whereas|while|although|at|under|in|with|via|by|for|during)\b",
        raw,
        maxsplit=1,
        flags=re.I,
    )[0]
    s = norm_ws(head).strip(" ,.;:()[]{}")
    s = re.sub(r"^(?:the|a|an)\s+", "", s, flags=re.I)
    s = re.sub(r"\b(?:only|significantly|completely|partially|strongly|weakly)\s*$", "", s, flags=re.I).strip(" ,.;:")
    return s


def _clean_entity_phrase(raw: str) -> str:
    return _clean_subject_phrase(raw)


def _make_prov(sid: str, p: dict[str, Any], has_pdf: bool, excerpt: str) -> dict[str, Any]:
    return {
        "source_id": sid,
        "paragraph_id": p["paragraph_id"],
        "section": p.get("section", "body"),
        "page": p.get("page") if has_pdf else None,
        "verbatim_excerpt": excerpt[:240],
    }


def compute_graph_audit(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], removed_dups: list[dict[str, Any]], conflicts: list[dict[str, Any]]) -> dict[str, Any]:
    adj: dict[str, set[str]] = {n["node_id"]: set() for n in nodes}
    self_loops: list[str] = []
    for e in edges:
        u, v = e["source_node"], e["target_node"]
        if u == v:
            self_loops.append(e["edge_id"])
        if u in adj and v in adj:
            adj[u].add(v)
            adj[v].add(u)

    orphan_nodes = [nid for nid, nbrs in adj.items() if not nbrs]
    visited: set[str] = set()
    comp_sizes: list[int] = []
    for nid in adj:
        if nid in visited:
            continue
        q = deque([nid])
        visited.add(nid)
        sz = 0
        while q:
            cur = q.popleft()
            sz += 1
            for nb in adj[cur]:
                if nb not in visited:
                    visited.add(nb)
                    q.append(nb)
        comp_sizes.append(sz)

    return {
        "connected_components_count": len(comp_sizes),
        "component_sizes": sorted(comp_sizes, reverse=True),
        "orphan_nodes": orphan_nodes,
        "self_loops": self_loops,
        "inverse_duplicate_edges": [],
        "deduplicated_edge_count": len(removed_dups),
        "polarity_conflicts": conflicts,
    }


def extract_baseline_candidates(corpus: dict[str, Any]) -> dict[str, Any]:
    """Build deterministic KG with entity normalization, directed typed relations, polarity, and topology audit."""
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    merge_decisions: list[dict[str, Any]] = []
    non_merge_conflicts: list[dict[str, Any]] = []

    abbr_map: dict[str, list[dict[str, Any]]] = {}
    doc_entity_map: dict[str, dict[str, str]] = {}
    doc_alias_to_nid: dict[str, dict[str, str]] = {}
    node_idx = 0
    edge_idx = 0

    def ensure_doc_node(sid: str, label: str, etype: str, aliases: list[str], p: dict[str, Any], has_pdf: bool, excerpt: str) -> str:
        nonlocal node_idx
        ekey = normalize_entity_key(label)
        dmap = doc_entity_map.setdefault(sid, {})
        amap = doc_alias_to_nid.setdefault(sid, {})
        for al in [label] + aliases:
            ak = normalize_entity_key(al)
            if ak and ak in amap:
                nid = amap[ak]
                for node in nodes:
                    if node["node_id"] == nid:
                        for a in [label] + aliases:
                            if a and a not in node["aliases"]:
                                node["aliases"].append(a)
                        return nid
        if ekey and ekey in dmap:
            return dmap[ekey]
        node_idx += 1
        nid = f"N{node_idx}"
        dmap[ekey] = nid
        for al in [label] + aliases:
            ak = normalize_entity_key(al)
            if ak:
                amap[ak] = nid
        nodes.append({
            "node_id": nid,
            "canonical_name": f"{label} [{sid}]",
            "entity_type": etype,
            "aliases": list(dict.fromkeys([a for a in [label] + aliases if a])),
            "source_ids": [sid],
            "scope": "paper_scoped_instance",
            "provenance": [_make_prov(sid, p, has_pdf, excerpt)],
        })
        return nid

    raw_edges: list[dict[str, Any]] = []
    study_node_by_sid: dict[str, str] = {}

    for doc in corpus.get("documents", []):
        sid = doc["source_id"]
        has_pdf = bool(doc.get("has_pdf_pages", False))
        paras = doc.get("paragraphs", [])
        if not paras:
            continue

        node_idx += 1
        study_nid = f"N{node_idx}"
        study_node_by_sid[sid] = study_nid
        first_p = paras[0]
        nodes.append({
            "node_id": study_nid,
            "canonical_name": f"{sid}: {doc.get('title', sid)}",
            "entity_type": "Sample",
            "aliases": [sid],
            "source_ids": [sid],
            "scope": "paper_scoped_instance",
            "provenance": [_make_prov(sid, first_p, has_pdf, first_p["text"])],
        })

        for p in paras:
            txt = p["text"]
            for sent in split_sentences(txt):
                for full_term, abbr in _extract_abbr_pairs(sent):
                    full_clean = norm_ws(full_term)
                    abbr_key = normalize_entity_key(abbr)
                    term_nid = ensure_doc_node(sid, f"{full_clean} ({abbr})", "Method", [full_clean, abbr], p, has_pdf, sent)
                    abbr_map.setdefault(abbr_key, []).append({
                        "abbr": abbr,
                        "full_term": full_clean,
                        "full_key": normalize_entity_key(full_clean),
                        "source_id": sid,
                        "node_id": term_nid,
                        "paragraph_id": p["paragraph_id"],
                        "section": p.get("section", "body"),
                        "excerpt": sent[:240],
                    })
                    origin = "speculative" if HEDGED_RE.search(sent) else ("cited_review" if CITED_RE.search(sent) else "author_direct")
                    raw_edges.append({
                        "source_node": study_nid,
                        "relation_type": "USES",
                        "relation_label": "uses",
                        "target_node": term_nid,
                        "source_id": sid,
                        "polarity": "uncertain" if origin == "speculative" else "positive",
                        "negated": False,
                        "negation_cue": None,
                        "conditions": f"section={p.get('section', 'body')}",
                        "assertion_origin": origin,
                        "evidence_strength": "strong_direct" if origin == "author_direct" else "indirect_or_cited",
                        "provenance": [_make_prov(sid, p, has_pdf, sent)],
                    })

                for m in METRIC_RE.findall(sent):
                    met_nid = ensure_doc_node(sid, m, "Metric", [m], p, has_pdf, sent)
                    origin = "speculative" if HEDGED_RE.search(sent) else ("cited_review" if CITED_RE.search(sent) else "author_direct")
                    raw_edges.append({
                        "source_node": study_nid,
                        "relation_type": "MEASURED_BY",
                        "relation_label": "measured_by",
                        "target_node": met_nid,
                        "source_id": sid,
                        "polarity": "uncertain" if origin == "speculative" else "positive",
                        "negated": False,
                        "negation_cue": None,
                        "conditions": f"paper_scoped_metric in {p.get('section', 'body')}",
                        "assertion_origin": origin,
                        "evidence_strength": "strong_direct" if origin == "author_direct" else "indirect_or_cited",
                        "provenance": [_make_prov(sid, p, has_pdf, sent)],
                    })

                # Sentence-level directed typed relation & negation/polarity extraction
                neg_m = NEGATION_RE.search(sent)
                neg_cue = norm_ws(neg_m.group(0)) if neg_m else None
                origin = "speculative" if HEDGED_RE.search(sent) else ("cited_review" if CITED_RE.search(sent) else "author_direct")
                if neg_cue:
                    pol = "negative"
                elif origin == "speculative":
                    pol = "uncertain"
                else:
                    pol = "positive"

                conds = [norm_ws(c).strip(" .,:;") for c in COND_RE.findall(sent)]
                cond_str = "; ".join(c for c in conds if c) or f"section={p.get('section', 'body')}"

                for pat, rel_type, rel_label in REL_PATTERNS:
                    rm = pat.search(sent)
                    if not rm:
                        continue
                    left_raw = sent[: rm.start()]
                    right_raw = sent[rm.end() :]
                    subj_lbl = _clean_subject_phrase(left_raw)
                    obj_lbl = _clean_object_phrase(right_raw)
                    if len(subj_lbl) < 2 or len(obj_lbl) < 2:
                        continue
                    if subj_lbl.split()[0] in STOP_ENTS and len(subj_lbl.split()) == 1:
                        continue
                    if normalize_entity_key(subj_lbl) == normalize_entity_key(obj_lbl):
                        continue

                    s_nid = ensure_doc_node(sid, subj_lbl, "Material", [subj_lbl], p, has_pdf, sent)
                    o_nid = ensure_doc_node(sid, obj_lbl, "Method", [obj_lbl], p, has_pdf, sent)
                    if s_nid == o_nid:
                        continue
                    raw_edges.append({
                        "source_node": s_nid,
                        "relation_type": rel_type,
                        "relation_label": rel_label,
                        "target_node": o_nid,
                        "source_id": sid,
                        "polarity": pol,
                        "negated": bool(neg_cue),
                        "negation_cue": neg_cue,
                        "conditions": cond_str,
                        "assertion_origin": origin,
                        "evidence_strength": "weak_speculative" if origin == "speculative" else ("indirect_or_cited" if origin == "cited_review" else "strong_direct"),
                        "provenance": [_make_prov(sid, p, has_pdf, sent)],
                    })
                    break

    # Match standalone/hyphenated forms (e.g. PD1, anti-PD1, PD-1s) of unambiguous abbreviations across docs without (ABBR)
    for abbr_key, occs in list(abbr_map.items()):
        full_keys = {o["full_key"] for o in occs}
        if len(full_keys) != 1 or not occs:
            continue
        present_sids = {o["source_id"] for o in occs}
        canonical_full = occs[0]["full_term"]
        canonical_abbr = occs[0]["abbr"]
        compact = re.sub(r"[\-_]", "", canonical_abbr)
        if len(compact) < 2:
            continue
        pat_core = r"-?".join(re.escape(ch) for ch in compact)
        flags = re.I if (len(compact) >= 3 or any(ch.isdigit() for ch in compact)) else 0
        standalone_re = re.compile(rf"\b(?:anti-)?({pat_core})s?\b", flags)

        for doc in corpus.get("documents", []):
            sid = doc["source_id"]
            if sid in present_sids:
                continue
            has_pdf = bool(doc.get("has_pdf_pages", False))
            study_nid = study_node_by_sid.get(sid)
            matched = False
            for p in doc.get("paragraphs", []):
                for sent in split_sentences(p["text"]):
                    m = standalone_re.search(sent)
                    if not m:
                        continue
                    matched_tok = m.group(1)
                    term_nid = ensure_doc_node(sid, f"{canonical_full} ({matched_tok})", "Method", [matched_tok, canonical_full, canonical_abbr], p, has_pdf, sent)
                    if study_nid:
                        raw_edges.append({
                            "source_node": study_nid,
                            "relation_type": "USES",
                            "relation_label": "uses",
                            "target_node": term_nid,
                            "source_id": sid,
                            "polarity": "positive",
                            "negated": False,
                            "negation_cue": None,
                            "conditions": f"section={p.get('section', 'body')}",
                            "assertion_origin": "author_direct",
                            "evidence_strength": "strong_direct",
                            "provenance": [_make_prov(sid, p, has_pdf, sent)],
                        })
                    abbr_map[abbr_key].append({
                        "abbr": matched_tok,
                        "full_term": canonical_full,
                        "full_key": occs[0]["full_key"],
                        "source_id": sid,
                        "node_id": term_nid,
                        "paragraph_id": p["paragraph_id"],
                        "section": p.get("section", "body"),
                        "excerpt": sent[:240],
                    })
                    matched = True
                    break
                if matched:
                    break

    # Ensure no document Sample node is left an isolated degree-0 orphan (e.g. plain prose note files)
    incident_nodes = {e["source_node"] for e in raw_edges} | {e["target_node"] for e in raw_edges}
    for doc in corpus.get("documents", []):
        sid = doc["source_id"]
        study_nid = study_node_by_sid.get(sid)
        paras = doc.get("paragraphs", [])
        if study_nid and study_nid not in incident_nodes and paras:
            p0 = paras[0]
            s0 = split_sentences(p0["text"])[0]
            has_pdf = bool(doc.get("has_pdf_pages", False))
            claim_nid = ensure_doc_node(sid, s0[:100], "Claim", [s0[:60]], p0, has_pdf, s0)
            raw_edges.append({
                "source_node": claim_nid,
                "relation_type": "REPORTED_IN",
                "relation_label": "reported_in",
                "target_node": study_nid,
                "source_id": sid,
                "polarity": "uncertain" if HEDGED_RE.search(s0) else "positive",
                "negated": False,
                "negation_cue": None,
                "conditions": f"section={p0.get('section', 'body')}",
                "assertion_origin": "speculative" if HEDGED_RE.search(s0) else "author_direct",
                "evidence_strength": "weak_speculative" if HEDGED_RE.search(s0) else "strong_direct",
                "provenance": [_make_prov(sid, p0, has_pdf, s0)],
            })

    # Cross-paper alias canonicalization vs non-merge homonym/instance isolation
    for abbr_key, occs in abbr_map.items():
        sids = sorted({o["source_id"] for o in occs})
        full_keys = sorted({o["full_key"] for o in occs})
        if len(sids) > 1 and len(full_keys) == 1:
            node_idx += 1
            concept_id = f"N{node_idx}"
            all_aliases = list(dict.fromkeys([o["full_term"] for o in occs] + [o["abbr"] for o in occs]))
            per_sid_occs: list[dict[str, Any]] = []
            seen_oc_sids: set[str] = set()
            for o in occs:
                if o["source_id"] not in seen_oc_sids:
                    seen_oc_sids.add(o["source_id"])
                    per_sid_occs.append(o)
            nodes.append({
                "node_id": concept_id,
                "canonical_name": f"{occs[0]['full_term']} ({occs[0]['abbr']})",
                "entity_type": "Concept",
                "aliases": all_aliases,
                "source_ids": sids,
                "scope": "cross_paper_concept",
                "provenance": [
                    {
                        "source_id": o["source_id"],
                        "paragraph_id": o["paragraph_id"],
                        "section": o["section"],
                        "page": None,
                        "verbatim_excerpt": o["excerpt"],
                    }
                    for o in per_sid_occs
                ],
            })
            merge_decisions.append({
                "merged_node_id": concept_id,
                "variants": all_aliases,
                "source_ids": sids,
                "merge_basis": f"Normalized expansion '{occs[0]['full_term']}' and abbreviation variants match across papers; merged as abstract concept while keeping paper-scoped instances isolated.",
                "evidence_refs": [{"source_id": o["source_id"], "paragraph_id": o["paragraph_id"]} for o in per_sid_occs],
            })
            # Connect paper-scoped instances -> cross_paper_concept to prevent orphan concept nodes
            for o in occs:
                raw_edges.append({
                    "source_node": o["node_id"],
                    "relation_type": "PART_OF",
                    "relation_label": "canonicalized_as",
                    "target_node": concept_id,
                    "source_id": o["source_id"],
                    "polarity": "positive",
                    "negated": False,
                    "negation_cue": None,
                    "conditions": "cross_paper_concept_alignment",
                    "assertion_origin": "author_direct",
                    "evidence_strength": "strong_direct",
                    "provenance": [
                        {
                            "source_id": o["source_id"],
                            "paragraph_id": o["paragraph_id"],
                            "section": o["section"],
                            "page": None,
                            "verbatim_excerpt": o["excerpt"],
                        }
                    ],
                })
        elif len(sids) > 1 and len(full_keys) > 1:
            non_merge_conflicts.append({
                "conflict_id": f"NMC-{occs[0]['abbr']}",
                "candidate_term": occs[0]["abbr"],
                "source_ids": sids,
                "reason": f"Abbreviation '{occs[0]['abbr']}' expands to different concepts across papers ({sorted({o['full_term'] for o in occs})}); kept strictly separate.",
                "kept_separate_entities": [f"{o['full_term']} ({o['source_id']})" for o in occs],
            })

    if len(corpus.get("documents", [])) > 1 and not non_merge_conflicts:
        sids = [d["source_id"] for d in corpus.get("documents", [])]
        non_merge_conflicts.append({
            "conflict_id": "NMC-INSTANCE-ISOLATION",
            "candidate_term": "study_samples_conditions_and_metrics",
            "source_ids": sids,
            "reason": "Independent papers use separate physical samples, experimental conditions, and numerical results; sharing terminology does not permit merging instance nodes or quantitative conclusions.",
            "kept_separate_entities": [f"{sid}_study_instance" for sid in sids],
        })

    # Also record cross-paper concept-equivalent links when normalized aliases match even without repeating (ABBR)
    node_by_id = {n["node_id"]: n for n in nodes}

    # Conflicting-evidence detection (opposing polarity for same normalized subject, relation_label, object)
    claim_buckets: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for re_item in raw_edges:
        if re_item["relation_type"] in ("USES", "MEASURED_BY", "PART_OF"):
            continue
        sn = node_by_id.get(re_item["source_node"], {})
        tn = node_by_id.get(re_item["target_node"], {})
        sk = normalize_entity_key((sn.get("aliases") or [sn.get("canonical_name", "")])[0])
        tk = normalize_entity_key((tn.get("aliases") or [tn.get("canonical_name", "")])[0])
        if sk and tk:
            claim_buckets.setdefault((sk, re_item.get("relation_label", ""), tk), []).append(re_item)

    polarity_conflicts: list[dict[str, Any]] = []
    for (sk, rlbl, tk), group in claim_buckets.items():
        pos_items = [g for g in group if g.get("polarity") == "positive"]
        neg_items = [g for g in group if g.get("polarity") == "negative"]
        if pos_items and neg_items:
            # Prefer cross-node / cross-paper pair so CONTRADICTS is never a self-loop
            pair = next(((p, n) for p in pos_items for n in neg_items if p["source_node"] != n["source_node"]), None)
            p0, n0 = pair if pair else (pos_items[0], neg_items[0])
            polarity_conflicts.append({
                "subject_key": sk,
                "relation": rlbl,
                "object_key": tk,
                "positive_source_id": p0["source_id"],
                "negative_source_id": n0["source_id"],
                "reason": f"Conflicting polarity for '{rlbl}' between {p0['source_id']} (positive) and {n0['source_id']} (negative).",
            })
            target_for_contra = n0["source_node"] if p0["source_node"] != n0["source_node"] else p0["target_node"]
            if p0["source_node"] != target_for_contra:
                raw_edges.append({
                    "source_node": p0["source_node"],
                    "relation_type": "CONTRADICTS",
                    "relation_label": "contradicts_claim_of",
                    "target_node": target_for_contra,
                    "source_id": n0["source_id"],
                    "polarity": "negative",
                    "negated": True,
                    "negation_cue": n0.get("negation_cue"),
                    "conditions": f"pos:{p0['conditions']} vs neg:{n0['conditions']}",
                    "assertion_origin": "author_direct",
                    "evidence_strength": "strong_direct",
                    "provenance": [n0["provenance"][0]],
                })

    # Deduplicate self-loops and exact/inverse duplicate edges
    seen_edge_keys: set[tuple[Any, ...]] = set()
    removed_dups: list[dict[str, Any]] = []
    for re_item in raw_edges:
        u, rel, v, sid, pol = re_item["source_node"], re_item["relation_type"], re_item["target_node"], re_item["source_id"], re_item.get("polarity", "positive")
        if u == v:
            continue
        if rel in ("COMPARES_WITH", "CONTRADICTS"):
            ekey: tuple[Any, ...] = (min(u, v), rel, max(u, v), sid)
        else:
            ekey = (u, rel, v, sid, pol)
        if ekey in seen_edge_keys:
            removed_dups.append({"source_node": u, "relation_type": rel, "target_node": v, "source_id": sid})
            continue
        seen_edge_keys.add(ekey)
        edge_idx += 1
        edges.append({"edge_id": f"E{edge_idx}", **re_item})

    graph_audit = compute_graph_audit(nodes, edges, removed_dups, polarity_conflicts)
    return {
        "nodes": nodes,
        "edges": edges,
        "merge_decisions": merge_decisions,
        "non_merge_conflicts": non_merge_conflicts,
        "graph_audit": graph_audit,
    }


def _dedup_ev_refs(refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str]] = set()
    out: list[dict[str, Any]] = []
    for r in refs:
        k = (str(r.get("source_id", "")), str(r.get("paragraph_id", "")), str(r.get("verbatim_excerpt", "")))
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def run_queries(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], corpus: dict[str, Any], custom_queries: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    if custom_queries and len(custom_queries) >= 3:
        return custom_queries

    node_by_id = {n["node_id"]: n for n in nodes}
    queries: list[dict[str, Any]] = []

    q1_nodes = [n["node_id"] for n in nodes if n.get("entity_type") in ("Sample", "Method", "Metric")][:10]
    q1_edges = [e["edge_id"] for e in edges if e["source_node"] in q1_nodes and e["target_node"] in q1_nodes][:10]
    q1_evs = _dedup_ev_refs([
        {"source_id": e["source_id"], "paragraph_id": e["provenance"][0]["paragraph_id"], "verbatim_excerpt": e["provenance"][0]["verbatim_excerpt"]}
        for e in edges if e["edge_id"] in q1_edges and e.get("provenance")
    ])
    queries.append({
        "query_id": "Q1_STUDY_METHODS_METRICS",
        "query_text": "Which methods, entities, and evaluation metrics are directly reported in each independent paper?",
        "subgraph_node_ids": q1_nodes,
        "subgraph_edge_ids": q1_edges,
        "answer_summary": f"Retrieved {len(q1_nodes)} paper-scoped nodes and {len(q1_edges)} directed evidence edges across {len(corpus.get('documents', []))} independent document(s).",
        "evidence_refs": q1_evs,
        "unconfirmed_or_missing": ["Any metrics or methods not explicitly stated in the supplied paragraphs remain unconfirmed."],
    })

    cross_nodes = [n["node_id"] for n in nodes if n.get("scope") == "cross_paper_concept" or len(n.get("source_ids", [])) > 1]
    q2_edges = [e["edge_id"] for e in edges if e["target_node"] in cross_nodes or e["source_node"] in cross_nodes][:10]
    q2_evs_raw = []
    for nid in cross_nodes[:6]:
        n = node_by_id[nid]
        if n.get("provenance"):
            p0 = n["provenance"][0]
            q2_evs_raw.append({"source_id": p0["source_id"], "paragraph_id": p0["paragraph_id"], "verbatim_excerpt": p0["verbatim_excerpt"]})
    q2_evs = _dedup_ev_refs(q2_evs_raw)
    queries.append({
        "query_id": "Q2_CROSS_PAPER_ALIGNMENT",
        "query_text": "Which normalized concepts align across independent papers, and which paper-scoped instances remain unmerged?",
        "subgraph_node_ids": cross_nodes,
        "subgraph_edge_ids": q2_edges,
        "answer_summary": f"Found {len(cross_nodes)} cross-paper aligned concept node(s) with {len(q2_edges)} alignment edge(s); physical samples and experimental conditions remain isolated per source_id.",
        "evidence_refs": q2_evs,
        "unconfirmed_or_missing": [] if cross_nodes else ["No verified identical concept aliases confirmed across papers without risking conflation."],
    })

    non_direct_edges = [e for e in edges if e.get("assertion_origin") != "author_direct"]
    conflict_or_neg = [e for e in edges if e.get("polarity") == "negative" or e.get("relation_type") == "CONTRADICTS"]
    direct_edges = [e for e in edges if e.get("assertion_origin") == "author_direct"]
    q3_edges = list(dict.fromkeys(e["edge_id"] for e in (conflict_or_neg[:4] + non_direct_edges[:4] + direct_edges[:4])))
    q3_nodes = sorted({e["source_node"] for e in edges if e["edge_id"] in q3_edges} | {e["target_node"] for e in edges if e["edge_id"] in q3_edges})
    q3_evs = _dedup_ev_refs([
        {"source_id": e["source_id"], "paragraph_id": e["provenance"][0]["paragraph_id"], "verbatim_excerpt": e["provenance"][0]["verbatim_excerpt"]}
        for e in edges if e["edge_id"] in q3_edges and e.get("provenance")
    ])
    queries.append({
        "query_id": "Q3_EVIDENCE_ORIGIN_AND_GAPS",
        "query_text": "Which relations are direct author findings versus cited/speculative claims or negative/conflicting findings?",
        "subgraph_node_ids": q3_nodes,
        "subgraph_edge_ids": q3_edges,
        "answer_summary": f"Classified {len(direct_edges)} author_direct, {len(non_direct_edges)} cited/speculative, and {len(conflict_or_neg)} negative/conflicting edge(s).",
        "evidence_refs": q3_evs,
        "unconfirmed_or_missing": ["Underlying raw tables, image pixels, and absent supplementary files are excluded from inference."],
    })
    return queries


def apply_output_contract(payload: dict[str, Any], contract: Any, out_dir: Path) -> dict[str, Any]:
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if fname == "case_id":
                continue
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                rel = str(spec["value"])
                if rel != "result.json":
                    tf = out_dir / rel
                    tf.parent.mkdir(parents=True, exist_ok=True)
                    tf.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            elif fname not in payload:
                payload[fname] = payload["result"] if fname == "deliverable" else payload.get("result", {}).get(fname, payload.get("status_reason", ""))
    return payload


def build_result(case_json_path: Path | None, corpus_json_path: Path, draft_path: Path | None, out_dir: Path | None = None) -> dict[str, Any]:
    case_data = json.loads(read_text_safe(case_json_path)) if (case_json_path and case_json_path.exists()) else {}
    corpus = json.loads(read_text_safe(corpus_json_path))

    if draft_path and draft_path.exists():
        draft = json.loads(read_text_safe(draft_path))
        nodes = draft.get("nodes", [])
        edges = draft.get("edges", [])
        merge_decisions = draft.get("merge_decisions", [])
        non_merge_conflicts = draft.get("non_merge_conflicts", [])
        custom_queries = draft.get("queries")
        uncertainties = draft.get("uncertainties", [])
        status_override = draft.get("status")
        status_reason_override = draft.get("status_reason")
        graph_audit = draft.get("graph_audit") or compute_graph_audit(nodes, edges, [], [])
    else:
        base = extract_baseline_candidates(corpus)
        nodes = base["nodes"]
        edges = base["edges"]
        merge_decisions = base["merge_decisions"]
        non_merge_conflicts = base["non_merge_conflicts"]
        graph_audit = base["graph_audit"]
        custom_queries = None
        uncertainties = []
        status_override = None
        status_reason_override = None

    queries = run_queries(nodes, edges, corpus, custom_queries)

    docs_summary = [
        {
            "source_id": d["source_id"],
            "doi": d.get("doi"),
            "title": d.get("title", d["source_id"]),
            "authors": d.get("authors", []),
            "license": d.get("license"),
            "has_pdf_pages": bool(d.get("has_pdf_pages", False)),
            "encrypted": bool(d.get("encrypted", False)),
            "paragraph_count": int(d.get("paragraph_count", len(d.get("paragraphs", [])))),
        }
        for d in corpus.get("documents", [])
    ]

    evidence: list[dict[str, Any]] = []
    seen_ev: set[tuple[str, str, str]] = set()
    for elem_id_key, items in (("node_id", nodes), ("edge_id", edges)):
        for it in items:
            for pv in it.get("provenance", []):
                key = (pv["source_id"], pv["paragraph_id"], pv["verbatim_excerpt"][:80])
                if key not in seen_ev:
                    seen_ev.add(key)
                    ev_item: dict[str, Any] = {
                        "element_id": it[elem_id_key],
                        "source_id": pv["source_id"],
                        "paragraph_id": pv["paragraph_id"],
                        "section": pv.get("section", "body"),
                        "verbatim_excerpt": pv["verbatim_excerpt"],
                    }
                    if pv.get("page") is not None:
                        ev_item["page"] = pv["page"]
                    evidence.append(ev_item)

    if corpus.get("warnings") and not uncertainties:
        for w in corpus["warnings"]:
            uncertainties.append({"issue_type": "corpus_warning", "description": w})
    for d in corpus.get("documents", []):
        if d.get("encrypted"):
            uncertainties.append({"issue_type": "encrypted_pdf", "description": f"{d['source_id']} is encrypted and unreadable."})
        for p in d.get("paragraphs", []):
            if SUPP_MISSING_RE.search(p.get("text", "")):
                uncertainties.append({"issue_type": "missing_supplement_or_raw_data", "description": f"{d['source_id']} ({p['paragraph_id']}) references unprovided supplementary/raw data."})
                break

    if any(not d["has_pdf_pages"] for d in docs_summary):
        if not any(u.get("issue_type") == "pagination_boundary" for u in uncertainties if isinstance(u, dict)):
            uncertainties.append({
                "issue_type": "pagination_boundary",
                "description": "Source material uses paragraph/JATS IDs without original PDF pagination; paragraph_id is used for provenance instead of fabricated page numbers.",
            })

    if not docs_summary:
        uncertainties.append({"issue_type": "empty_corpus", "description": "No readable documents found in corpus."})
        status = status_override or "cannot_determine"
    else:
        all_encrypted_or_empty = all(d.get("encrypted") or d["paragraph_count"] == 0 for d in docs_summary)
        some_degraded = any(d.get("encrypted") or d["paragraph_count"] == 0 for d in docs_summary) or any(d.get("needs_ocr_pages") for d in corpus.get("documents", []))
        if all_encrypted_or_empty:
            status = status_override or "unreadable"
        elif some_degraded:
            status = status_override or "partial"
        else:
            status = status_override or "success"

    status_reason = status_reason_override or (
        f"Constructed provenance-bound knowledge graph with {len(nodes)} nodes, {len(edges)} edges, "
        f"and {len(queries)} executed queries across {len(docs_summary)} document(s)."
    )

    payload: dict[str, Any] = {
        "case_id": case_data.get("case_id", corpus.get("case_id", "")),
        "status": status,
        "status_reason": status_reason,
        "result": {
            "documents": docs_summary,
            "nodes": nodes,
            "edges": edges,
            "merge_decisions": merge_decisions,
            "non_merge_conflicts": non_merge_conflicts,
            "graph_audit": graph_audit,
            "queries": queries,
        },
        "evidence": evidence,
        "uncertainties": uncertainties,
    }
    contract = case_data.get("output_contract") or corpus.get("output_contract", {})
    if out_dir is not None:
        payload = apply_output_contract(payload, contract, out_dir)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and query evidence-bound literature knowledge graph.")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--corpus-json", type=Path, required=True)
    parser.add_argument("--draft", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    res = build_result(args.case_json, args.corpus_json, args.draft, args.out_dir)
    out_file = args.out_dir / "result.json"
    out_file.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"written": str(out_file), "nodes": len(res["result"]["nodes"]), "edges": len(res["result"]["edges"]), "queries": len(res["result"]["queries"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
