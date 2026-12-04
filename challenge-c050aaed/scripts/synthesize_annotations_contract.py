#!/usr/bin/env python3
"""
Deterministic <2s Multi-Doc Annotation Synthesis & Contract Packager
for challenge-c050aaed (V2).

Builds structured_notes with strict backlinks, explainable knowledge_links,
and writes /app/output/result.json dynamically honoring live output_contract.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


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


def build_result_json(bundle: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    anns = bundle.get("extracted_annotations", [])
    low_ocr = bundle.get("low_ocr_annotation_ids", [])
    synthesis = bundle.get("multi_doc_synthesis", {})

    structured_notes = []
    ann_to_note: dict[str, str] = {}
    for i, a in enumerate(anns, 1):
        nid = f"N{i:03d}"
        ann_to_note[a["annotation_id"]] = nid
        cat = "open_doubt" if a["annotation_id"] in low_ocr or "doubt" in a.get("color_or_tag", "").lower() else (
            "methodology_note" if "method" in a.get("annotation_type", "") else "finding"
        )
        excerpt = a.get("annotated_text") or a.get("user_comment") or f"[{a['annotation_type']}]"
        structured_notes.append(
            {
                "note_id": nid,
                "note_category": cat,
                "summary": a.get("user_comment") or excerpt[:180],
                "source_annotation_ids": [a["annotation_id"]],
                "verbatim_excerpt": excerpt,
                "anchor_verification": a.get("anchor_verification", "unanchored_quote"),
                "verified_source_locator": a.get("verified_source_locator") or a.get("anchor_locator"),
            }
        )

    knowledge_links = []
    for lk in synthesis.get("candidate_links", []):
        src_note = ann_to_note.get(lk["source_ann_id"], "")
        tgt_note = ann_to_note.get(lk["target_ann_id"], "")
        if src_note and tgt_note:
            knowledge_links.append(
                {
                    "link_id": lk["link_id"],
                    "source_note_id": src_note,
                    "target_id": tgt_note,
                    "relation": lk["relation"],
                    "link_rationale": lk["link_rationale"],
                    "evidence_span": lk["evidence_span"],
                }
            )

    evidence = [
        {
            "element_id": n["note_id"],
            "source_document_id": anns[idx]["source_file"],
            "locator": anns[idx]["anchor_locator"],
            "verbatim_excerpt": n["verbatim_excerpt"],
        }
        for idx, n in enumerate(structured_notes[:20])
    ]

    uncertainties = []
    if low_ocr:
        uncertainties.append({"issue_type": "low_ocr_confidence", "description": f"Low-OCR annotations (<0.75): {low_ocr}"})
    unanchored = [a["annotation_id"] for a in anns if a.get("anchor_verification") == "unanchored_quote"]
    if unanchored:
        uncertainties.append({"issue_type": "unanchored_quote", "description": f"Annotations without verbatim source file anchor: {unanchored[:10]}"})

    status = "partial" if low_ocr else ("success" if anns else "cannot_determine")
    status_reason = (
        f"Synthesized {len(structured_notes)} structured note(s) and {len(knowledge_links)} knowledge link(s) "
        f"from {len(anns)} typed annotation(s) ({len(low_ocr)} low-OCR)."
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
            "knowledge_links": knowledge_links,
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
    print(json.dumps({"case_id": res["case_id"], "notes": len(res["result"]["structured_notes"]), "links": len(res["result"]["knowledge_links"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
