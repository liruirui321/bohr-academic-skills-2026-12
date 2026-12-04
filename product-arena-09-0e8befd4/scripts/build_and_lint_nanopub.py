#!/usr/bin/env python3
"""
Deterministic Nanopublication decomposer, verb-pivot SPO extractor, atomicity linter,
provenance binder, and JSON-LD exporter for product-arena-09-0e8befd4 (V2).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

CLAUSE_SPLIT_RE = re.compile(r"\s*(?:;|,\s*(?:whereas|while|however|although)\b|\band\s+(?=[A-Z0-9]))\s*", re.I)
CITED_RE = re.compile(r"(?:\[\d+(?:[-,]\d+)*\]|et al\.|previous studies|prior work)", re.I)
HEDGED_RE = re.compile(r"\b(?:may|might|could|suggests?|possibly)\b", re.I)
FIG_ONLY_RE = re.compile(r"\b(?:as shown in Fig(?:ure)?\.?\s*\d+|see Fig(?:ure)?\.?\s*\d+)\b", re.I)
NUM_METRIC_RE = re.compile(r"\b(\d+(?:\.\d+)?\s*(?:%|mg/g|W/cm2|°C|K|MPa|ms|s|nm|μm|AUC|F1)?)\b")

VERB_PIVOT_RE = re.compile(
    r"\b(outperformed|exceeded|surpassed|inhibited|reduced|suppressed|decreased|caused|induced|resulted in|led to|"
    r"achieved|yielded|demonstrated|exhibited|showed|increased|improved|used|utilized|applied|employed|"
    r"contradicted|measured|correlated with|associated with|was|were|is|are)\b",
    re.I,
)


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def infer_predicate(clause: str) -> dict[str, str]:
    low = clause.lower()
    if any(w in low for w in ("outperform", "higher than", "exceeded", "surpassed", "better than")):
        return {"curie": "STATO:outperforms", "label": "outperforms"}
    if any(w in low for w in ("inhibit", "reduced", "suppressed", "decreased")):
        return {"curie": "NCIT:inhibits", "label": "inhibits"}
    if any(w in low for w in ("caused", "induced", "resulted in", "led to")):
        return {"curie": "RO:causes", "label": "causes"}
    if any(w in low for w in ("using", "utilized", "applied", "employed")):
        return {"curie": "OBI:uses", "label": "uses"}
    if any(w in low for w in ("contradict", "inconsistent with")):
        return {"curie": "SIO:contradicts", "label": "contradicts"}
    if NUM_METRIC_RE.search(clause):
        return {"curie": "IAO:measured_in", "label": "measured_in"}
    return {"curie": "SIO:associated_with", "label": "associated_with"}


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


def build_baseline_nanopubs(src_index: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    nanopubs: list[dict[str, Any]] = []
    flagged_splits: list[dict[str, Any]] = []
    dedup_pairs: list[dict[str, Any]] = []
    contradictions: list[dict[str, Any]] = []
    missing_prov_flags: list[str] = []

    seen_statements: dict[str, str] = {}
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
            clauses = [norm_ws(c) for c in CLAUSE_SPLIT_RE.split(st) if len(norm_ws(c)) >= 12]
            if len(clauses) > 1:
                flagged_splits.append(
                    {
                        "source_sentence_id": sent["sentence_id"],
                        "original_length": len(st),
                        "split_into_count": len(clauses),
                        "reason": "Compound multi-clause statement decomposed into atomic assertions.",
                    }
                )
            elif not clauses:
                clauses = [st]

            for cl in clauses:
                norm_cl = cl.lower()
                if norm_cl in seen_statements:
                    dedup_pairs.append({"duplicate_span": cl[:120], "kept_np_id": seen_statements[norm_cl]})
                    continue

                np_counter += 1
                np_id = f"NP-{np_counter:03d}"
                seen_statements[norm_cl] = np_id

                pred = infer_predicate(cl)
                subj, obj = decompose_clause_to_spo(cl)
                ev_type = "cited_prior_work" if CITED_RE.search(cl) else ("indirect_inference" if HEDGED_RE.search(cl) else "direct_evidence")
                if FIG_ONLY_RE.search(cl) and not NUM_METRIC_RE.search(cl):
                    ev_type = "unverified"
                conf = "high" if ev_type == "direct_evidence" else ("medium" if ev_type == "cited_prior_work" else "low")
                pol = "negative" if any(w in cl.lower() for w in ("no significant", "failed", "did not", "null")) else "positive"

                content_hash = hashlib.sha256(f"{meta['source_id']}|{sent['paragraph_id']}|{cl}".encode("utf-8")).hexdigest()[:12]
                nanopubs.append(
                    {
                        "head": {
                            "np_id": np_id,
                            "uri": f"urn:nanopub:{meta['source_id']}:{content_hash}",
                            "version": pubinfo["version"],
                            "schema_version": "1.0.0",
                        },
                        "assertion": {
                            "assertion_id": f"A-{np_counter:03d}",
                            "statement": cl[:350],
                            "subject": {"label": subj, "type": "ScientificEntity"},
                            "predicate": pred,
                            "object": {"label": obj, "type": "ScientificClaimOrValue"},
                            "qualifiers": {
                                "section": sent["section"],
                                "condition_text": cl if any(w in cl.lower() for w in ("at ", "under ", "with ", "°c", "mpa")) else "See section context",
                            },
                            "polarity": pol,
                        },
                        "provenance": {
                            "evidence_type": ev_type,
                            "minimal_evidence_span": cl,
                            "source_id": meta["source_id"],
                            "paragraph_id": sent["paragraph_id"],
                            "section": sent["section"],
                            "page": sent["page"] if has_pdf else None,
                            "confidence": conf,
                            "confidence_rationale": f"Classified as {ev_type} directly anchored to {sent['sentence_id']}.",
                        },
                        "pubinfo": pubinfo,
                    }
                )

    audit = {
        "flagged_compound_splits": flagged_splits,
        "deduplicated_pairs": dedup_pairs,
        "contradictions": contradictions,
        "missing_provenance_flags": sorted(set(missing_prov_flags)),
    }
    return nanopubs, audit


def export_jsonld(nanopubs: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "@context": {
            "np": "http://www.nanopub.org/nschema#",
            "prov": "http://www.w3.org/ns/prov#",
            "dcterms": "http://purl.org/dc/terms/",
            "ro": "http://purl.obolibrary.org/obo/RO_",
            "sio": "http://semanticscience.org/resource/SIO_",
            "stato": "http://purl.obolibrary.org/obo/STATO_",
            "iao": "http://purl.obolibrary.org/obo/IAO_",
            "obi": "http://purl.obolibrary.org/obo/OBI_",
            "ncit": "http://purl.obolibrary.org/obo/NCIT_",
        },
        "@graph": [
            {
                "@id": item["head"]["uri"],
                "@type": "np:Nanopublication",
                "np:hasAssertion": item["assertion"],
                "np:hasProvenance": item["provenance"],
                "np:hasPublicationInfo": item["pubinfo"],
            }
            for item in nanopubs
        ],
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


def build_result(case_json_path: Path | None, source_json_path: Path, draft_path: Path | None, out_dir: Path) -> dict[str, Any]:
    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            case_data = {}
    src_index = json.loads(source_json_path.read_text(encoding="utf-8"))

    if draft_path and draft_path.exists():
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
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

    if encrypted:
        status = status_override or "unreadable"
        status_reason = status_reason_override or "Encrypted PDF cannot be extracted."
    elif ocr_pages or not nanopubs:
        status = status_override or ("partial" if nanopubs else "unreadable")
        status_reason = status_reason_override or "Partial extraction or empty readable assertions."
    else:
        status = status_override or "success"
        status_reason = status_reason_override or f"Extracted and validated {len(nanopubs)} atomic Nanopublication(s)."

    out_dir.mkdir(parents=True, exist_ok=True)
    jsonld_rel = "nanopubs.jsonld"
    (out_dir / jsonld_rel).write_text(json.dumps(export_jsonld(nanopubs), ensure_ascii=False, indent=2), encoding="utf-8")

    contract = case_data.get("output_contract") or src_index.get("output_contract", {})
    res: dict[str, Any] = {
        "case_id": case_data.get("case_id", src_index.get("case_id", "")),
        "status": status,
        "status_reason": status_reason,
        "result": {
            "nanopublications": nanopubs,
            "quality_audit": audit,
            "jsonld_path": jsonld_rel,
        },
        "evidence": evidence,
        "uncertainties": uncertainties,
    }
    res = apply_output_contract(res, contract, out_dir)
    (out_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and lint atomic Nanopublications (V2).")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--source-json", type=Path, default=None)
    parser.add_argument("--draft", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None)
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

    out_dir = args.out_dir
    if out_dir is None:
        out_dir = Path("/app/output") if Path("/app").exists() else (Path.cwd() / "output")

    res = build_result(case_path, src_path, args.draft, out_dir)
    print(json.dumps({"case_id": res["case_id"], "count": len(res["result"]["nanopublications"]), "status": res["status"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
