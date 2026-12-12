#!/usr/bin/env python3
"""
Deterministic Multi-Doc Annotation Synthesis & Contract Packager for challenge-c050aaed.
Consolidates 4-category knowledge cards, enforces SHA-256 deduplication and bidirectional
backlink conservation, and writes /app/output/result.json honoring live output_contract.
"""

from __future__ import annotations
import argparse, json
from collections import defaultdict
from pathlib import Path
from typing import Any
from annotation_common import apply_output_contract, discover_out_dir, discover_work_file, load_json_safe, norm_cmp, write_json


def _verify_backlinks(notes: list[dict[str, Any]], links: list[dict[str, Any]], anns: list[dict[str, Any]]) -> dict[str, Any]:
    note_map = {n["note_id"]: n for n in notes}
    dangling = [str(ep) for lk in links for ep in (lk.get("source_note_id"), lk.get("target_id")) if ep not in note_map]
    outgoing, incoming = set(), set()
    for n in notes:
        nid = n["note_id"]
        for rn in n.get("related_notes", []):
            other, lid = rn.get("note_id", ""), rn.get("link_id", "")
            if other not in note_map: dangling.append(str(other))
            if rn.get("direction") == "outgoing": outgoing.add((nid, other, lid))
            elif rn.get("direction") == "incoming": incoming.add((other, nid, lid))
    asym = sorted(outgoing ^ incoming)
    covered = {aid for n in notes for aid in n.get("source_annotation_ids", [])}
    unlinked = [a["annotation_id"] for a in anns if a["annotation_id"] not in covered]
    return {"total_notes": len(notes), "total_links": len(links), "dangling_note_ids": sorted(set(dangling)), "asymmetric_links": asym, "unlinked_annotation_ids": unlinked, "conserved": not dangling and not asym and not unlinked}


def build_result_json(bundle: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    anns, low_ocr, needs_ocr = bundle.get("extracted_annotations", []), bundle.get("low_ocr_annotation_ids", []), bundle.get("needs_ocr_files", [])
    synthesis = bundle.get("multi_doc_synthesis", {})
    dup_sha = {d["sha256_prefix"]: d.get("canonical_source") for d in bundle.get("duplicate_groups", []) if isinstance(d, dict)}

    notes, ann_to_note, dedup_idx = [], {}, {}
    for a in anns:
        sha, qn = a.get("sha256_prefix", "unknown"), norm_cmp(a.get("annotated_text") or a.get("user_comment") or "")
        dkey = (sha, int(a.get("page", 1)), qn)
        if sha in dup_sha and qn and dkey in dedup_idx:
            note = notes[dedup_idx[dkey]]
            if a["annotation_id"] not in note["source_annotation_ids"]: note["source_annotation_ids"].append(a["annotation_id"])
            if a["source_file"] not in note["duplicate_sources"]: note["duplicate_sources"].append(a["source_file"])
            ann_to_note[a["annotation_id"]] = note["note_id"]; continue

        nid = f"N{len(notes) + 1:03d}"
        ann_to_note[a["annotation_id"]] = nid
        cat = a.get("card_category") or ("limitation" if a["annotation_id"] in low_ocr or "doubt" in a.get("color_or_tag", "").lower() else ("method" if "method" in a.get("annotation_type", "") else "empirical_finding"))
        if cat not in ("method", "claim", "empirical_finding", "limitation"): cat = "claim"
        excerpt = a.get("annotated_text") or a.get("user_comment") or f"[{a['annotation_type']}]"
        note_obj = {
            "note_id": nid, "note_category": cat, "canonical_concept": a.get("canonical_concept") or a.get("topic") or "general",
            "source_file": dup_sha.get(sha, a["source_file"]) if sha in dup_sha else a["source_file"],
            "duplicate_sources": [a["source_file"]] if sha in dup_sha else [], "version_tag": a.get("version_tag", "unversioned"),
            "summary": a.get("user_comment") or excerpt[:180], "source_annotation_ids": [a["annotation_id"]], "verbatim_excerpt": excerpt,
            "anchor_verification": a.get("anchor_verification", "unanchored_quote"), "verified_source_locator": a.get("verified_source_locator") or a.get("anchor_locator"),
            "related_notes": [],
        }
        if sha in dup_sha and qn: dedup_idx[dkey] = len(notes)
        notes.append(note_obj)

    note_by_id, links, seen_edges = {n["note_id"]: n for n in notes}, [], set()
    for lk in synthesis.get("candidate_links", []):
        sn, tn, rel = ann_to_note.get(lk["source_ann_id"], ""), ann_to_note.get(lk["target_ann_id"], ""), lk["relation"]
        if not sn or not tn or sn == tn or sn not in note_by_id or tn not in note_by_id or (sn, tn, rel) in seen_edges: continue
        seen_edges.add((sn, tn, rel)); lid = lk["link_id"]
        links.append({"link_id": lid, "source_note_id": sn, "target_id": tn, "relation": rel, "shared_concept": lk.get("shared_topic", ""), "link_rationale": lk["link_rationale"], "evidence_span": lk["evidence_span"]})
        note_by_id[sn]["related_notes"].append({"note_id": tn, "link_id": lid, "relation": rel, "direction": "outgoing"})
        note_by_id[tn]["related_notes"].append({"note_id": sn, "link_id": lid, "relation": rel, "direction": "incoming"})

    card_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for n in notes: card_groups[(n["canonical_concept"], n["note_category"])].append(n)
    cards = [{"card_id": f"KC-{i:03d}", "canonical_concept": c, "card_category": cat, "note_ids": [x["note_id"] for x in items], "source_files": sorted({x["source_file"] for x in items}), "consolidated_summary": " | ".join(x["summary"] for x in items[:3])} for i, ((c, cat), items) in enumerate(sorted(card_groups.items()), 1)]
    ce_out = [{**ce, "note_ids": mn} for ce in synthesis.get("contradictions_and_evolutions", []) if len(mn := sorted({ann_to_note[aid] for aid in ce.get("annotation_ids", []) if aid in ann_to_note})) >= 2]
    ann_by_id = {a["annotation_id"]: a for a in anns}
    evidence = [{"element_id": n["note_id"], "source_document_id": ann_by_id.get(n["source_annotation_ids"][0], {}).get("source_file", n["source_file"]), "locator": n["verified_source_locator"] or ann_by_id.get(n["source_annotation_ids"][0], {}).get("anchor_locator", "page=1"), "verbatim_excerpt": n["verbatim_excerpt"]} for n in notes[:20]]

    unanchored = [a["annotation_id"] for a in anns if a.get("anchor_verification") == "unanchored_quote"]
    fuzzy = [a["annotation_id"] for a in anns if a.get("anchor_verification") == "fuzzy_anchor"]
    num_mismatch = [a["annotation_id"] for a in anns if a.get("anchor_mismatch")]
    uncertainties = [{"issue_type": t, "description": d} for cond, t, d in (
        (low_ocr, "low_ocr_confidence", f"Low-OCR annotations (<0.75): {low_ocr}"),
        (unanchored, "unanchored_quote", f"Annotations without verbatim source anchor: {unanchored[:10]}"),
        (num_mismatch, "numeric_anchor_mismatch", f"Annotations with numeric mismatch against source: {num_mismatch[:10]}"),
        (fuzzy, "anchor_drift_or_paraphrase", f"Annotations with fuzzy/paraphrased or cross-version anchors: {fuzzy[:10]}"),
        (needs_ocr, "encrypted_or_unreadable_source", f"Files needing OCR or unreadable/empty: {needs_ocr}"),
    ) if cond] + [{"issue_type": "parse_warning", "description": w} for w in bundle.get("parse_warnings", [])]

    has_gaps = bool(low_ocr or unanchored or fuzzy or num_mismatch or needs_ocr or bundle.get("parse_warnings"))
    status = "partial" if (has_gaps and (anns or needs_ocr)) else ("success" if anns else "cannot_determine")
    payload: dict[str, Any] = {
        "case_id": bundle.get("case_id", ""), "status": status,
        "status_reason": f"Consolidated {len(notes)} structured note(s) into {len(cards)} knowledge card(s) and {len(links)} bidirectional link(s) from {len(anns)} annotation(s) ({len(unanchored)} unanchored, {len(low_ocr)} low-OCR).",
        "result": {"document_inventory": bundle.get("document_inventory", []), "duplicate_groups": bundle.get("duplicate_groups", []), "extracted_annotations": anns, "structured_notes": notes, "knowledge_cards": cards, "canonical_concepts": synthesis.get("canonical_concepts", []), "knowledge_links": links, "contradictions_and_evolutions": ce_out, "backlink_conservation": _verify_backlinks(notes, links, anns), "multi_doc_synthesis": synthesis.get("topic_clusters", []), "retrieval_index": bundle.get("retrieval_index", {})},
        "evidence": evidence, "uncertainties": uncertainties,
    }
    payload = apply_output_contract(payload, bundle.get("output_contract", {}), out_dir)
    write_json(out_dir / "result.json", payload)
    return payload


def main() -> int:
    ap = argparse.ArgumentParser(description="Synthesize multi-doc annotations & build result.json.")
    ap.add_argument("--bundle-json", default=""); ap.add_argument("--out-dir", default="")
    args = ap.parse_args()
    bpath = discover_work_file(args.bundle_json, "annotation_bundle.json")
    bundle, err = load_json_safe(bpath)
    if err or not isinstance(bundle, dict):
        raise ValueError(f"Invalid bundle JSON ({bpath}): {err}")
    res = build_result_json(bundle, discover_out_dir(args.out_dir))
    print(json.dumps({"case_id": res["case_id"], "status": res["status"], "notes": len(res["result"]["structured_notes"]), "links": len(res["result"]["knowledge_links"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
