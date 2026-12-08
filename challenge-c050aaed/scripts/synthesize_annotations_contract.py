#!/usr/bin/env python3
"""
Deterministic <2s Multi-Doc Annotation Synthesis & Contract Packager
for challenge-c050aaed (V3).

Consolidates 4-category knowledge cards (method, claim, empirical_finding, limitation),
deduplicates identical-SHA annotations while preserving version provenance, enforces
bidirectional backlink conservation (A -> B always has B <- A, zero dangling IDs),
and writes /app/output/result.json honoring live output_contract.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any


def _norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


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


def _verify_backlink_conservation(
    structured_notes: list[dict[str, Any]],
    knowledge_links: list[dict[str, Any]],
    annotations: list[dict[str, Any]],
) -> dict[str, Any]:
    note_map = {n["note_id"]: n for n in structured_notes}
    dangling_ids: list[str] = []
    for lk in knowledge_links:
        for ep in (lk.get("source_note_id"), lk.get("target_id")):
            if ep not in note_map:
                dangling_ids.append(str(ep))

    outgoing_pairs: set[tuple[str, str, str]] = set()
    incoming_pairs: set[tuple[str, str, str]] = set()
    for n in structured_notes:
        nid = n["note_id"]
        for rn in n.get("related_notes", []):
            other = rn.get("note_id", "")
            lid = rn.get("link_id", "")
            if other not in note_map:
                dangling_ids.append(str(other))
            if rn.get("direction") == "outgoing":
                outgoing_pairs.add((nid, other, lid))
            elif rn.get("direction") == "incoming":
                incoming_pairs.add((other, nid, lid))

    asymmetric = sorted(list(outgoing_pairs ^ incoming_pairs))
    covered_anns = {aid for n in structured_notes for aid in n.get("source_annotation_ids", [])}
    unlinked_anns = [a["annotation_id"] for a in annotations if a["annotation_id"] not in covered_anns]
    return {
        "total_notes": len(structured_notes),
        "total_links": len(knowledge_links),
        "dangling_note_ids": sorted(set(dangling_ids)),
        "asymmetric_links": asymmetric,
        "unlinked_annotation_ids": unlinked_anns,
        "conserved": not dangling_ids and not asymmetric and not unlinked_anns,
    }


def build_result_json(bundle: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    anns = bundle.get("extracted_annotations", [])
    low_ocr = bundle.get("low_ocr_annotation_ids", [])
    needs_ocr_files = bundle.get("needs_ocr_files", [])
    synthesis = bundle.get("multi_doc_synthesis", {})

    dup_sha_set = {d["sha256_prefix"]: d.get("canonical_source") for d in bundle.get("duplicate_groups", []) if isinstance(d, dict)}

    # Consolidate exact SHA-256 duplicate annotations (same hash, page, normalized quote)
    structured_notes: list[dict[str, Any]] = []
    ann_to_note: dict[str, str] = {}
    dedup_key_to_idx: dict[tuple[str, int, str], int] = {}

    for a in anns:
        sha = a.get("sha256_prefix", "unknown")
        quote_norm = _norm_cmp(a.get("annotated_text") or a.get("user_comment") or "")
        dedup_key = (sha, int(a.get("page", 1)), quote_norm)

        if sha in dup_sha_set and quote_norm and dedup_key in dedup_key_to_idx:
            note = structured_notes[dedup_key_to_idx[dedup_key]]
            if a["annotation_id"] not in note["source_annotation_ids"]:
                note["source_annotation_ids"].append(a["annotation_id"])
            if a["source_file"] not in note["duplicate_sources"]:
                note["duplicate_sources"].append(a["source_file"])
            ann_to_note[a["annotation_id"]] = note["note_id"]
            continue

        nid = f"N{len(structured_notes) + 1:03d}"
        ann_to_note[a["annotation_id"]] = nid
        cat = a.get("card_category") or (
            "limitation" if a["annotation_id"] in low_ocr or "doubt" in a.get("color_or_tag", "").lower()
            else ("method" if "method" in a.get("annotation_type", "") else "empirical_finding")
        )
        if cat not in ("method", "claim", "empirical_finding", "limitation"):
            cat = "claim"
        excerpt = a.get("annotated_text") or a.get("user_comment") or f"[{a['annotation_type']}]"
        note_obj = {
            "note_id": nid,
            "note_category": cat,
            "canonical_concept": a.get("canonical_concept") or a.get("topic") or "general",
            "source_file": dup_sha_set.get(sha, a["source_file"]) if sha in dup_sha_set else a["source_file"],
            "duplicate_sources": [a["source_file"]] if sha in dup_sha_set else [],
            "version_tag": a.get("version_tag", "unversioned"),
            "summary": a.get("user_comment") or excerpt[:180],
            "source_annotation_ids": [a["annotation_id"]],
            "verbatim_excerpt": excerpt,
            "anchor_verification": a.get("anchor_verification", "unanchored_quote"),
            "verified_source_locator": a.get("verified_source_locator") or a.get("anchor_locator"),
            "related_notes": [],
        }
        if sha in dup_sha_set and quote_norm:
            dedup_key_to_idx[dedup_key] = len(structured_notes)
        structured_notes.append(note_obj)

    note_by_id = {n["note_id"]: n for n in structured_notes}

    # Build bidirectional knowledge links (no self-links, no dangling IDs, symmetrical related_notes)
    knowledge_links: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()
    for lk in synthesis.get("candidate_links", []):
        src_note = ann_to_note.get(lk["source_ann_id"], "")
        tgt_note = ann_to_note.get(lk["target_ann_id"], "")
        if not src_note or not tgt_note or src_note == tgt_note:
            continue
        if src_note not in note_by_id or tgt_note not in note_by_id:
            continue
        rel = lk["relation"]
        edge_key = (src_note, tgt_note, rel)
        if edge_key in seen_edges:
            continue
        seen_edges.add(edge_key)
        lid = lk["link_id"]
        knowledge_links.append(
            {
                "link_id": lid,
                "source_note_id": src_note,
                "target_id": tgt_note,
                "relation": rel,
                "shared_concept": lk.get("shared_topic", ""),
                "link_rationale": lk["link_rationale"],
                "evidence_span": lk["evidence_span"],
            }
        )
        note_by_id[src_note]["related_notes"].append({"note_id": tgt_note, "link_id": lid, "relation": rel, "direction": "outgoing"})
        note_by_id[tgt_note]["related_notes"].append({"note_id": src_note, "link_id": lid, "relation": rel, "direction": "incoming"})

    # Knowledge cards grouped by (canonical_concept, note_category)
    card_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for n in structured_notes:
        card_groups[(n["canonical_concept"], n["note_category"])].append(n)
    knowledge_cards = [
        {
            "card_id": f"KC-{i:03d}",
            "canonical_concept": concept,
            "card_category": cat,
            "note_ids": [x["note_id"] for x in items],
            "source_files": sorted({x["source_file"] for x in items}),
            "consolidated_summary": " | ".join(x["summary"] for x in items[:3]),
        }
        for i, ((concept, cat), items) in enumerate(sorted(card_groups.items()), 1)
    ]

    # Map contradictions_and_evolutions to note_ids
    ce_out = []
    for ce in synthesis.get("contradictions_and_evolutions", []):
        mapped_notes = sorted({ann_to_note[aid] for aid in ce.get("annotation_ids", []) if aid in ann_to_note})
        if len(mapped_notes) >= 2:
            ce_out.append({**ce, "note_ids": mapped_notes})

    backlink_report = _verify_backlink_conservation(structured_notes, knowledge_links, anns)

    ann_by_id = {a["annotation_id"]: a for a in anns}
    evidence = []
    for n in structured_notes[:20]:
        first_aid = n["source_annotation_ids"][0]
        src_ann = ann_by_id.get(first_aid, {})
        evidence.append(
            {
                "element_id": n["note_id"],
                "source_document_id": src_ann.get("source_file", n["source_file"]),
                "locator": n["verified_source_locator"] or src_ann.get("anchor_locator", "page=1"),
                "verbatim_excerpt": n["verbatim_excerpt"],
            }
        )

    uncertainties = []
    if low_ocr:
        uncertainties.append({"issue_type": "low_ocr_confidence", "description": f"Low-OCR annotations (<0.75): {low_ocr}"})
    unanchored = [a["annotation_id"] for a in anns if a.get("anchor_verification") == "unanchored_quote"]
    if unanchored:
        uncertainties.append({"issue_type": "unanchored_quote", "description": f"Annotations without verbatim source anchor: {unanchored[:10]}"})
    fuzzy = [a["annotation_id"] for a in anns if a.get("anchor_verification") == "fuzzy_anchor"]
    num_mismatch = [a["annotation_id"] for a in anns if a.get("anchor_mismatch")]
    if num_mismatch:
        uncertainties.append({"issue_type": "numeric_anchor_mismatch", "description": f"Annotations with numeric mismatch against source: {num_mismatch[:10]}"})
    if fuzzy:
        uncertainties.append({"issue_type": "anchor_drift_or_paraphrase", "description": f"Annotations with fuzzy/paraphrased or cross-version anchors: {fuzzy[:10]}"})
    if needs_ocr_files:
        uncertainties.append({"issue_type": "encrypted_or_unreadable_source", "description": f"Files needing OCR or unreadable/empty: {needs_ocr_files}"})

    has_gaps = bool(low_ocr or unanchored or fuzzy or num_mismatch or needs_ocr_files)
    status = "partial" if (has_gaps and (anns or needs_ocr_files)) else ("success" if anns else "cannot_determine")
    status_reason = (
        f"Consolidated {len(structured_notes)} structured note(s) into {len(knowledge_cards)} knowledge card(s) and "
        f"{len(knowledge_links)} bidirectional link(s) from {len(anns)} annotation(s) ({len(unanchored)} unanchored, {len(low_ocr)} low-OCR)."
    )

    payload: dict[str, Any] = {
        "case_id": bundle.get("case_id", ""),
        "status": status,
        "status_reason": status_reason,
        "result": {
            "document_inventory": bundle.get("document_inventory", []),
            "duplicate_groups": bundle.get("duplicate_groups", []),
            "extracted_annotations": anns,
            "structured_notes": structured_notes,
            "knowledge_cards": knowledge_cards,
            "canonical_concepts": synthesis.get("canonical_concepts", []),
            "knowledge_links": knowledge_links,
            "contradictions_and_evolutions": ce_out,
            "backlink_conservation": backlink_report,
            "multi_doc_synthesis": synthesis.get("topic_clusters", []),
            "retrieval_index": bundle.get("retrieval_index", {}),
        },
        "evidence": evidence,
        "uncertainties": uncertainties,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    payload = apply_output_contract(payload, bundle.get("output_contract", {}), out_dir)
    (out_dir / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Synthesize multi-doc annotations & build result.json.")
    parser.add_argument("--bundle-json", default="/app/work/annotation_bundle.json")
    parser.add_argument("--out-dir", default="/app/output")
    args = parser.parse_args()

    bpath = Path(args.bundle_json)
    if args.bundle_json == "/app/work/annotation_bundle.json" and not bpath.exists():
        bpath = Path.cwd() / "work" / "annotation_bundle.json"
    bundle = json.loads(bpath.read_text(encoding="utf-8"))

    out_dir = Path(args.out_dir)
    if args.out_dir == "/app/output" and not Path("/app").exists():
        out_dir = Path.cwd() / "output"
    res = build_result_json(bundle, out_dir)
    print(json.dumps({"case_id": res["case_id"], "status": res["status"], "notes": len(res["result"]["structured_notes"]), "links": len(res["result"]["knowledge_links"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
