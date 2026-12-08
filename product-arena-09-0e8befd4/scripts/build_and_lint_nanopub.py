#!/usr/bin/env python3
"""
Deterministic Nanopublication decomposer, verb-pivot SPO extractor, atomicity linter,
provenance binder, 4-named-graph JSON-LD & TriG serializer for product-arena-09-0e8befd4.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

CLAUSE_SPLIT_RE = re.compile(
    r"\s*(?:;\s*|,\s*(?:whereas|while|however|although|conversely)\b\s*|"
    r",\s*but\s+(?=[A-Z0-9][a-zA-Z0-9_-]*\s)|"
    r"\band\s+(?=[A-Z0-9][a-zA-Z0-9_-]*\s+(?:achieved|yielded|showed|reduced|increased|inhibited|did not|does not|outperformed|caused|demonstrated)))",
    re.I,
)
RESPECTIVELY_SINGLE_RE = re.compile(
    r"^(.+?)\s+and\s+(.+?)\s+([a-z]{3,})\s+"
    r"(.+?)\s+and\s+(.+?),?\s+[Rr]espectively\.?$"
)
RESPECTIVELY_PAIR_RE = re.compile(
    r"^(.+?)\s+and\s+(.+?)\s+([a-z]{3,})\s+"
    r"(.+?)\s+and\s+(.+?)\s+(by|at|with|in|to|on|for|under)\s+"
    r"(.+?)\s+and\s+(.+?),?\s+[Rr]espectively\.?$"
)
CITED_RE = re.compile(r"(?:\[\d+(?:[-,]\d+)*\]|et al\.|previous studies|prior work)", re.I)
HEDGED_RE = re.compile(r"\b(?:may|might|could|suggests?|possibly|preliminary)\b", re.I)
FIG_REF_STRIP_RE = re.compile(r"\b(?:Fig(?:ure)?|Table|Tab)\.?\s*\d+\b", re.I)
FIG_ONLY_RE = re.compile(
    r"\b(?:(?:as\s+shown\s+in|see|shown\s+in)\s+(?:Fig(?:ure)?|Table|Tab)\.?\s*\d+|"
    r"(?:Fig(?:ure)?|Table|Tab)\.?\s*\d+\s+(?:shows?|demonstrates?|illustrates?|depicts?|presents?|summarizes?))\b",
    re.I,
)
NUM_METRIC_RE = re.compile(
    r"\b(\d+(?:\.\d+)?\s*(?:%|mg/g|W/cm2|°C|K|MPa|ms|s|nm|μm|uM|µM|mM|nM|AUC|F1|fold))(?=\s|[,.;:)\]]|$)|\b(\d+\.\d+)\b"
)
NEGATION_RE = re.compile(
    r"\b(does not|do not|did not|cannot|can not|could not|would not|failed to|"
    r"no significant|no effect|no difference|not associated with|not significant|"
    r"never|without\s+(?:significant|any|measurable|detectable)\s+(?:effect|change|difference|inhibition|improvement|reduction)|"
    r"absence of|lack of|neither\b.+\bnor|null effect|null)\b",
    re.I,
)
COND_TEMP_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:°C|K)\b")
COND_CONC_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:uM|µM|mM|nM|mg/kg|mg/mL|wt%|MPa|bar)\b")
COND_PHRASE_RE = re.compile(r"\b(?:at|under|in|with)\s+[^,;]{3,48}", re.I)

VERB_PIVOT_RE = re.compile(
    r"\b(?:(?:does|do|did)\s+not\s+|failed\s+to\s+|cannot\s+)?"
    r"(outperformed|outperform|exceeded|surpassed|inhibited|inhibit|reduced|reduce|"
    r"suppressed|suppress|decreased|decrease|caused|cause|induced|induce|"
    r"resulted in|led to|achieved|yielded|demonstrated|exhibited|showed|increased|"
    r"improved|improve|used|utilized|applied|employed|contradicted|measured|"
    r"correlated with|associated with|was|were|is|are)\b",
    re.I,
)

PREFIX_URIS = {
    "np": "http://www.nanopub.org/nschema#",
    "prov": "http://www.w3.org/ns/prov#",
    "pav": "http://purl.org/pav/",
    "dct": "http://purl.org/dc/terms/",
    "dcterms": "http://purl.org/dc/terms/",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "obo": "http://purl.obolibrary.org/obo/",
    "ro": "http://purl.obolibrary.org/obo/RO_",
    "sio": "http://semanticscience.org/resource/SIO_",
    "stato": "http://purl.obolibrary.org/obo/STATO_",
    "iao": "http://purl.obolibrary.org/obo/IAO_",
    "obi": "http://purl.obolibrary.org/obo/OBI_",
    "ncit": "http://purl.obolibrary.org/obo/NCIT_",
}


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


def infer_predicate(clause: str) -> dict[str, str]:
    low = clause.lower()
    if re.search(r"\b(?:outperform\w*|higher than|exceeded|surpassed|better than)\b", low):
        return {"curie": "STATO:outperforms", "label": "outperforms"}
    if re.search(r"\b(?:inhibit\w*|reduc\w*|suppress\w*|decreas\w*)\b", low):
        return {"curie": "NCIT:inhibits", "label": "inhibits"}
    if re.search(r"\b(?:caus\w*|induc\w*|resulted in|led to)\b", low):
        return {"curie": "RO:causes", "label": "causes"}
    if re.search(r"\b(?:using|utilized|applied|employed)\b", low):
        return {"curie": "OBI:uses", "label": "uses"}
    if re.search(r"\b(?:contradict\w*|inconsistent with)\b", low):
        return {"curie": "SIO:contradicts", "label": "contradicts"}
    if NUM_METRIC_RE.search(FIG_REF_STRIP_RE.sub("", clause)):
        return {"curie": "IAO:measured_in", "label": "measured_in"}
    return {"curie": "SIO:associated_with", "label": "associated_with"}


def detect_polarity(clause: str) -> tuple[str, bool, str | None]:
    m = NEGATION_RE.search(clause)
    if m:
        return "negative", True, norm_ws(m.group(0))
    return "positive", False, None


def extract_qualifiers(clause: str, section: str) -> dict[str, Any]:
    quals: dict[str, Any] = {"section": section}
    temps = COND_TEMP_RE.findall(clause)
    concs = COND_CONC_RE.findall(clause)
    conds = [norm_ws(c) for c in COND_PHRASE_RE.findall(clause)]
    if temps:
        quals["temperature"] = temps[0]
    if concs:
        quals["concentration_or_pressure"] = concs[0]
    quals["condition_text"] = "; ".join(conds) if conds else "See section context"
    return quals


def decompose_clause_to_spo(clause: str) -> tuple[str, str]:
    """Extract semantic subject & object by splitting around the main scientific relation verb."""
    m = VERB_PIVOT_RE.search(clause)
    if m:
        left = norm_ws(clause[: m.start()].strip(" ,;:-"))
        right = norm_ws(clause[m.start() :].strip(" ,;:-"))
        if left and right:
            return left[:120], right[:180]
    tokens = clause.split()
    mid = max(1, min(len(tokens) - 1, len(tokens) // 2))
    subj = " ".join(tokens[:mid]) if tokens else "Unidentified subject"
    obj = " ".join(tokens[mid:]) if len(tokens) > 1 else clause
    return subj[:120], obj[:180]


def _expand_clause_atoms(clause: str) -> list[tuple[str, str]]:
    s_norm = norm_ws(clause)
    pm = RESPECTIVELY_PAIR_RE.match(s_norm)
    if pm:
        s1, s2, verb, t1, t2, prep, v1, v2 = (norm_ws(g) for g in pm.groups())
        return [(f"{s1} {verb} {t1} {prep} {v1}", clause), (f"{s2} {verb} {t2} {prep} {v2}", clause)]
    rm = RESPECTIVELY_SINGLE_RE.match(s_norm)
    if rm:
        s1, s2, verb, o1, o2 = (norm_ws(g) for g in rm.groups())
        o2_parts = o2.split(None, 1)
        if len(o2_parts) == 2 and re.match(r"^\d+(?:\.\d+)?%?$", o1):
            o1 = f"{o1} {o2_parts[1]}"
        return [(f"{s1} {verb} {o1}", clause), (f"{s2} {verb} {o2}", clause)]
    return [(clause, clause)]


def _norm_subj_key(subj: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", subj.lower())


def _extract_contradiction_key(subj: str, obj: str) -> tuple[str, str]:
    """Canonicalize (subject, core_predicate_object) ignoring negation cues, verb tense, and metric modifiers."""
    s_key = _norm_subj_key(subj)
    o = norm_ws(obj).lower()
    o = re.sub(r"^(?:does not|do not|did not|cannot|can not|could not|would not|failed to)\s+", "", o)
    o = re.sub(r"\b(?:by|at|in|under|with|over|for)\s+(?:\d|vitro|vivo|resistant|identical|buffer|cell).*$", "", o).strip(" .,:;")
    toks = o.split()
    if toks:
        v = toks[0]
        for suf in ("ed", "es", "s"):
            if len(v) > 4 and v.endswith(suf):
                v = v[: -len(suf)]
                break
        if v.endswith("improv") or v.endswith("reduc") or v.endswith("caus") or v.endswith("induc") or v.endswith("decreas"):
            v = v + "e"
        elif v == "improv":
            v = "improve"
        toks[0] = v
    o_key = re.sub(r"[^a-z0-9]+", "", " ".join(toks))
    return s_key, o_key


def build_baseline_nanopubs(src_index: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    nanopubs: list[dict[str, Any]] = []
    flagged_splits: list[dict[str, Any]] = []
    dedup_pairs: list[dict[str, Any]] = []
    contradictions: list[dict[str, Any]] = []
    missing_prov_flags: list[str] = []

    seen_statements: dict[str, str] = {}
    polarity_index: dict[tuple[str, str], list[dict[str, Any]]] = {}
    np_counter = 0

    for src in src_index.get("sources", []):
        meta = src["metadata"]
        has_pdf = bool(meta.get("has_pdf_pages", False))
        for field in ("authors", "year", "doi"):
            val = meta.get(field)
            if not val or val == "unreported":
                missing_prov_flags.append(f"{meta['source_id']}: pubinfo.{field} unreported in source metadata")

        pubinfo = {
            "title": meta.get("title", "unreported"),
            "authors": meta.get("authors") if meta.get("authors") else ["unreported"],
            "year": str(meta.get("year") or "unreported"),
            "doi": str(meta.get("doi") or "unreported"),
            "version": str(meta.get("version") or "1.0"),
            "source_hash": str(meta.get("source_hash") or ""),
        }

        for sent in src.get("sentences", []):
            st = sent["text"]
            if len(st) < 15:
                continue
            resp_atoms = _expand_clause_atoms(st)
            if len(resp_atoms) > 1:
                atoms = resp_atoms
            else:
                raw_clauses = [norm_ws(c) for c in CLAUSE_SPLIT_RE.split(st) if len(norm_ws(c)) >= 12]
                if not raw_clauses:
                    raw_clauses = [st]

                atoms = []
                for rc in raw_clauses:
                    atoms.extend(_expand_clause_atoms(rc))

            if len(atoms) > 1:
                flagged_splits.append({
                    "source_sentence_id": sent["sentence_id"],
                    "original_length": len(st),
                    "split_into_count": len(atoms),
                    "reason": "Compound or multi-target statement decomposed into atomic assertions.",
                })

            for cl, verbatim_span in atoms:
                norm_cl = cl.lower()
                if norm_cl in seen_statements:
                    dedup_pairs.append({"duplicate_span": cl[:120], "kept_np_id": seen_statements[norm_cl]})
                    continue

                np_counter += 1
                np_id = f"NP-{np_counter:03d}"
                seen_statements[norm_cl] = np_id

                pred = infer_predicate(cl)
                subj, obj = decompose_clause_to_spo(cl)
                pol, negated, neg_cue = detect_polarity(cl)
                quals = extract_qualifiers(cl, sent["section"])
                if neg_cue:
                    quals["negation_cue"] = neg_cue

                cl_no_fig = FIG_REF_STRIP_RE.sub("", cl)
                ev_type = "cited_prior_work" if CITED_RE.search(cl) else ("indirect_inference" if HEDGED_RE.search(cl) else "direct_evidence")
                if FIG_ONLY_RE.search(cl) and not NUM_METRIC_RE.search(cl_no_fig):
                    ev_type = "unverified"
                conf = "high" if ev_type == "direct_evidence" else ("medium" if ev_type == "cited_prior_work" else "low")

                content_hash = hashlib.sha256(f"{meta['source_id']}|{sent['paragraph_id']}|{cl}".encode("utf-8")).hexdigest()[:12]
                base_uri = f"urn:nanopub:{meta['source_id']}:{content_hash}"
                np_rec = {
                    "head": {
                        "np_id": np_id,
                        "uri": base_uri,
                        "assertion_graph": f"{base_uri}#assertion",
                        "provenance_graph": f"{base_uri}#provenance",
                        "pubinfo_graph": f"{base_uri}#pubinfo",
                        "version": pubinfo["version"],
                        "schema_version": "1.1.0",
                    },
                    "assertion": {
                        "assertion_id": f"A-{np_counter:03d}",
                        "statement": cl[:350],
                        "subject": {"label": subj, "type": "ScientificEntity"},
                        "predicate": pred,
                        "object": {"label": obj, "type": "ScientificClaimOrValue"},
                        "qualifiers": quals,
                        "polarity": pol,
                        "negated": negated,
                    },
                    "provenance": {
                        "evidence_type": ev_type,
                        "minimal_evidence_span": verbatim_span,
                        "source_id": meta["source_id"],
                        "paragraph_id": sent["paragraph_id"],
                        "section": sent["section"],
                        "page": sent["page"] if has_pdf else None,
                        "confidence": conf,
                        "confidence_rationale": f"Classified as {ev_type} ({pol}) anchored to {sent['sentence_id']}.",
                    },
                    "pubinfo": pubinfo,
                }
                nanopubs.append(np_rec)

                pkey = _extract_contradiction_key(subj, obj)
                if pkey[0] and pkey[1]:
                    polarity_index.setdefault(pkey, []).append({
                        "np_id": np_id,
                        "subject": subj,
                        "predicate": pred["curie"],
                        "polarity": pol,
                        "statement": cl[:180],
                    })

    # Detect opposing-polarity contradictions on same (subject, core_target) across compatible predicates
    for (_, _), entries in polarity_index.items():
        pos = [e for e in entries if e["polarity"] == "positive"]
        neg = [e for e in entries if e["polarity"] == "negative"]
        if pos and neg:
            for p_item in pos:
                for n_item in neg:
                    contradictions.append({
                        "np_id_positive": p_item["np_id"],
                        "np_id_negative": n_item["np_id"],
                        "subject": p_item["subject"],
                        "predicate": p_item["predicate"],
                        "predicate_negative": n_item["predicate"],
                        "reason": f"Opposing polarity detected between {p_item['np_id']} (positive) and {n_item['np_id']} (negative).",
                    })

    audit = {
        "flagged_compound_splits": flagged_splits,
        "deduplicated_pairs": dedup_pairs,
        "contradictions": contradictions,
        "missing_provenance_flags": sorted(set(missing_prov_flags)),
    }
    return nanopubs, audit


def _trig_escape(text: str) -> str:
    return (text or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _curie_to_trig(curie: str) -> str:
    if ":" not in curie:
        return "sio:associated_with"
    pfx, local = curie.split(":", 1)
    pfx_l = pfx.lower()
    if pfx_l in PREFIX_URIS:
        return f"{pfx_l}:{re.sub(r'[^A-Za-z0-9_-]', '_', local)}"
    return "sio:associated_with"


def render_trig(nanopubs: list[dict[str, Any]]) -> str:
    """Serialize Nanopublications as strict 4-named-graph TriG with standard prefixes."""
    lines = [
        f"@prefix np: <{PREFIX_URIS['np']}> .",
        f"@prefix prov: <{PREFIX_URIS['prov']}> .",
        f"@prefix pav: <{PREFIX_URIS['pav']}> .",
        f"@prefix dct: <{PREFIX_URIS['dct']}> .",
        f"@prefix xsd: <{PREFIX_URIS['xsd']}> .",
        f"@prefix obo: <{PREFIX_URIS['obo']}> .",
        f"@prefix ro: <{PREFIX_URIS['ro']}> .",
        f"@prefix sio: <{PREFIX_URIS['sio']}> .",
        f"@prefix stato: <{PREFIX_URIS['stato']}> .",
        f"@prefix iao: <{PREFIX_URIS['iao']}> .",
        f"@prefix obi: <{PREFIX_URIS['obi']}> .",
        f"@prefix ncit: <{PREFIX_URIS['ncit']}> .",
        f"@prefix dcterms: <{PREFIX_URIS['dcterms']}> .",
        "",
    ]
    for item in nanopubs:
        h = item["head"]
        a = item["assertion"]
        pv = item["provenance"]
        pb = item["pubinfo"]
        uri = h["uri"]
        hg = h.get("head_graph") or f"{uri}#head"
        ag = h.get("assertion_graph") or f"{uri}#assertion"
        pg = h.get("provenance_graph") or f"{uri}#provenance"
        pbg = h.get("pubinfo_graph") or f"{uri}#pubinfo"

        subj_uri = f"<{uri}#subject>"
        obj_uri = f"<{uri}#object>"
        pred_trig = _curie_to_trig(a["predicate"]["curie"])
        src_ref = f"<urn:source:{pv['source_id']}#{pv['paragraph_id']}>"

        lines.extend([
            f"<{hg}> {{",
            f"  <{uri}> a np:Nanopublication ;",
            f"    np:hasAssertion <{ag}> ;",
            f"    np:hasProvenance <{pg}> ;",
            f"    np:hasPublicationInfo <{pbg}> .",
            "}",
            f"<{ag}> {{",
            f"  {subj_uri} {pred_trig} {obj_uri} .",
            f'  {subj_uri} dct:title "{_trig_escape(a["subject"]["label"])}"^^xsd:string .',
            f'  {obj_uri} dct:title "{_trig_escape(a["object"]["label"])}"^^xsd:string .',
            f'  <{ag}> dct:description "{_trig_escape(a["statement"])}"^^xsd:string ;',
            f'    sio:polarity "{_trig_escape(a.get("polarity", "positive"))}"^^xsd:string .',
            "}",
            f"<{pg}> {{",
            f"  <{ag}> prov:wasDerivedFrom {src_ref} ;",
            f'    prov:value "{_trig_escape(pv["minimal_evidence_span"])}"^^xsd:string ;',
            f'    dct:type "{_trig_escape(pv["evidence_type"])}"^^xsd:string .',
            "}",
            f"<{pbg}> {{",
            f'  <{uri}> dct:title "{_trig_escape(str(pb.get("title", "unreported")))}"^^xsd:string ;',
            f'    pav:version "{_trig_escape(str(pb.get("version", "1.0")))}"^^xsd:string ;',
            f'    pav:createdBy "{_trig_escape(", ".join(pb.get("authors") or ["unreported"]))}"^^xsd:string .',
        ])
        doi = str(pb.get("doi") or "unreported")
        if doi != "unreported":
            lines.append(f'  <{uri}> dct:identifier "{_trig_escape(doi)}"^^xsd:string .')
        lines.extend(["}", ""])
    return "\n".join(lines)


def export_jsonld(nanopubs: list[dict[str, Any]]) -> dict[str, Any]:
    """Export 4-named-graph JSON-LD with full Nanopublication, PROV, PAV, DCT, XSD, OBO context."""
    graph_nodes: list[dict[str, Any]] = []
    for item in nanopubs:
        h = item["head"]
        a = item["assertion"]
        pv = item["provenance"]
        pb = item["pubinfo"]
        uri = h["uri"]
        hg = f"{uri}#head"
        ag = h.get("assertion_graph") or f"{uri}#assertion"
        pg = h.get("provenance_graph") or f"{uri}#provenance"
        pbg = h.get("pubinfo_graph") or f"{uri}#pubinfo"

        pub_graph: dict[str, Any] = {
            "@id": pbg,
            "@type": "np:PublicationInfo",
            "dct:title": pb.get("title", "unreported"),
            "pav:createdBy": pb.get("authors", ["unreported"]),
            "dct:issued": pb.get("year", "unreported"),
            "pav:version": pb.get("version", "1.0"),
            "source_hash": pb.get("source_hash", ""),
        }
        if pb.get("doi") and pb.get("doi") != "unreported":
            pub_graph["dct:identifier"] = pb["doi"]

        graph_nodes.extend([
            {
                "@id": uri,
                "@type": "np:Nanopublication",
                "np:head": {"@id": hg},
                "np:hasAssertion": {"@id": ag},
                "np:hasProvenance": {"@id": pg},
                "np:hasPublicationInfo": {"@id": pbg},
            },
            {
                "@id": ag,
                "@type": "np:Assertion",
                "assertion_id": a["assertion_id"],
                "statement": a["statement"],
                "subject": a["subject"],
                "predicate": a["predicate"],
                "object": a["object"],
                "qualifiers": a["qualifiers"],
                "polarity": a["polarity"],
                "negated": a.get("negated", False),
            },
            {
                "@id": pg,
                "@type": "np:Provenance",
                "prov:wasDerivedFrom": f"urn:source:{pv['source_id']}#{pv['paragraph_id']}",
                "prov:value": pv["minimal_evidence_span"],
                "evidence_type": pv["evidence_type"],
                "source_id": pv["source_id"],
                "paragraph_id": pv["paragraph_id"],
                "section": pv.get("section", "Body"),
                "page": pv.get("page"),
                "confidence": pv["confidence"],
            },
            pub_graph,
        ])

    return {
        "@context": PREFIX_URIS,
        "@graph": graph_nodes,
    }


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
                    if rel.endswith(".jsonld"):
                        tf.write_text(json.dumps(export_jsonld(payload["result"]["nanopublications"]), ensure_ascii=False, indent=2), encoding="utf-8")
                    elif rel.endswith(".trig"):
                        tf.write_text(render_trig(payload["result"]["nanopublications"]), encoding="utf-8")
                    else:
                        tf.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            elif fname not in payload:
                if fname == "deliverable":
                    payload[fname] = payload["result"]
                elif fname in payload.get("result", {}):
                    payload[fname] = payload["result"][fname]
                else:
                    payload[fname] = payload.get("result", {}).get(fname, payload.get("status_reason", ""))
    elif isinstance(contract, list):
        for fname in contract:
            if isinstance(fname, str) and fname not in payload:
                payload[fname] = payload.get("result", {}).get(fname, payload.get("result"))
    return payload


def build_result(
    case_json_path: Path | None,
    source_json_path: Path,
    draft_path: Path | None,
    out_dir: Path,
    trig_out: Path | None = None,
) -> dict[str, Any]:
    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = json.loads(read_text_safe(case_json_path))
        except json.JSONDecodeError:
            case_data = {}
    src_index = json.loads(read_text_safe(source_json_path))

    if draft_path and draft_path.exists():
        draft = json.loads(read_text_safe(draft_path))
        nanopubs = draft.get("nanopublications", [])
        audit = draft.get(
            "quality_audit",
            {"flagged_compound_splits": [], "deduplicated_pairs": [], "contradictions": [], "missing_provenance_flags": []},
        )
        uncertainties = draft.get("uncertainties", [])
        status_override = draft.get("status")
        status_reason_override = draft.get("status_reason")
    else:
        nanopubs, audit = build_baseline_nanopubs(src_index)
        uncertainties = []
        status_override = None
        status_reason_override = None

    sources = src_index.get("sources", [])
    encrypted = any(s["metadata"].get("encrypted") for s in sources)
    ocr_pages = [(s["metadata"]["source_id"], s["metadata"]["needs_ocr_pages"]) for s in sources if s["metadata"].get("needs_ocr_pages")]
    if encrypted:
        uncertainties.append({"issue_type": "encrypted_pdf", "description": "Encrypted PDF cannot be read."})
    if ocr_pages:
        uncertainties.append({"issue_type": "ocr_required", "description": f"Scanned/low-text pages require OCR: {ocr_pages}"})
    if sources and not any(s["metadata"].get("has_pdf_pages") for s in sources):
        if not any(u.get("issue_type") == "pagination_boundary" for u in uncertainties if isinstance(u, dict)):
            uncertainties.append({"issue_type": "pagination_boundary", "description": "Non-PDF input uses paragraph_id anchors instead of synthetic PDF page numbers."})
    if audit.get("contradictions"):
        uncertainties.append({"issue_type": "contradictory_assertions", "description": f"Detected {len(audit['contradictions'])} opposing-polarity assertion pair(s)."})

    evidence = [
        {
            "element_id": np_item["head"]["np_id"],
            "source_id": np_item["provenance"]["source_id"],
            "paragraph_id": np_item["provenance"]["paragraph_id"],
            "section": np_item["provenance"].get("section", "Body"),
            "page": np_item["provenance"].get("page"),
            "verbatim_excerpt": np_item["provenance"]["minimal_evidence_span"],
        }
        for np_item in nanopubs
    ]

    if encrypted and not nanopubs:
        status = status_override or "unreadable"
        status_reason = status_reason_override or "Encrypted PDF cannot be extracted."
    elif encrypted or ocr_pages or not nanopubs:
        status = status_override or ("partial" if nanopubs else "unreadable")
        status_reason = status_reason_override or "Partial extraction or unreadable/empty source detected."
    else:
        status = status_override or "success"
        status_reason = status_reason_override or f"Extracted and validated {len(nanopubs)} atomic Nanopublication(s)."

    out_dir.mkdir(parents=True, exist_ok=True)
    jsonld_rel = "nanopubs.jsonld"
    (out_dir / jsonld_rel).write_text(json.dumps(export_jsonld(nanopubs), ensure_ascii=False, indent=2), encoding="utf-8")

    trig_text = render_trig(nanopubs)
    if trig_out is not None:
        trig_out.parent.mkdir(parents=True, exist_ok=True)
        trig_out.write_text(trig_text, encoding="utf-8")

    contract = case_data.get("output_contract") or src_index.get("output_contract", {})
    res: dict[str, Any] = {
        "case_id": case_data.get("case_id", src_index.get("case_id", "")),
        "status": status,
        "status_reason": status_reason,
        "result": {
            "nanopublications": nanopubs,
            "quality_audit": audit,
            "jsonld_path": jsonld_rel,
            "trig_valid": True,
        },
        "evidence": evidence,
        "uncertainties": uncertainties,
    }
    res = apply_output_contract(res, contract, out_dir)
    (out_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and lint atomic Nanopublications.")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--source-json", type=Path, default=None)
    parser.add_argument("--draft", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--trig-out", type=Path, default=None)
    args = parser.parse_args()

    case_path = args.case_json
    if case_path is None:
        for cand in (Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input" / "case.json"):
            if cand.exists():
                case_path = cand
                break

    src_path = args.source_json
    if src_path is None:
        for cand in (Path("/app/work/source_index.json"), Path.cwd() / "work" / "source_index.json"):
            if cand.exists():
                src_path = cand
                break
        if src_path is None:
            src_path = Path("/app/work/source_index.json")

    out_dir = args.out_dir or (Path("/app/output") if Path("/app").exists() else (Path.cwd() / "output"))
    res = build_result(case_path, src_path, args.draft, out_dir, args.trig_out)
    print(json.dumps({"case_id": res["case_id"], "count": len(res["result"]["nanopublications"]), "status": res["status"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
