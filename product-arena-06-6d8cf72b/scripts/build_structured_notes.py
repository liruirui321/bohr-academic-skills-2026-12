#!/usr/bin/env python3
"""
High-precision structured note synthesizer for product-arena-06-6d8cf72b (Reading 10).
Builds section_summaries[], prerequisite-bound paper_card (including problem, method,
key_results_with_verbatim_numbers, assumptions_and_limitations, glossary_terms),
granular claim-evidence-limitation knowledge_items[], bilingual terminology_map[],
missing_detail_flags[], and dynamically honors all output_contract fields in /app/output/result.json.

Zero third-party Python dependencies (Python 3.9+ stdlib).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

COND_RE = re.compile(r"\b(?:at|under|using|with|when|if|n\s*=|°C|K|MPa|mol|mg|hours?|days?|baseline|hyperparameters?|split)\b|条件下|采用|在.+下", re.I)
LIMIT_RE = re.compile(
    r"\b(?:limitation|however|cannot|failed|not reported|absent|restricted to|only tested|small sample|"
    r"single[- ]center|retrospective|generalizab(?:le|ility)|constrain(?:s|ed|ing|t)?|limits?|"
    r"assump(?:tion)?s?|assume[ds]?)\b|局限|不足|未报告|仅在|假设|前提",
    re.I,
)
RESULT_RE = re.compile(
    r"\b(?:reached|achieved|improved|increased|decreased|outperformed|significant|accuracy|power density|AUC|AUROC|F1|BLEU|RMSE|MAE|R2|R²|OR|HR|CI|p\s*[<=>])\b|"
    r"\d+(?:\.\d+)?\s*%?\s*±\s*\d+(?:\.\d+)?\s*%?|"
    r"\d+(?:\.\d+)?\s*(?:%|W/cm2|mg/cm2|mg/dL|ms|h|s)\b|提升|达到|降低",
    re.I,
)
NUM_TOKEN_RE = re.compile(
    r"(?:\d+(?:\.\d+)?\s*%?\s*±\s*\d+(?:\.\d+)?(?:\s*(?:%|W/cm2|mg/cm2|mg/dL|mmol/L|ms|h))?|"
    r"(?:p|P|HR|OR|RR|R2|R²|n|N)\s*[=<>≤≥]\s*-?\d+(?:\.\d+)?|"
    r"-?\d+(?:\.\d+)?\s*(?:%|W/cm2|mg/cm2|mg/dL|mmol/L|°C|K|MPa|ms|h))",
    re.I,
)
SAMPLE_RE = re.compile(r"(?:\b[nN]\s*=\s*\d+|\b\d+\s*(?:samples|patients|participants|subjects|cohorts|trials|例)|样本量\s*[:=]?\s*\d+)")
METHOD_SEC_RE = re.compile(r"(?:method|approach|experiment|setup|materials|algorithm|architecture|方法|实验)", re.I)
PROBLEM_SEC_RE = re.compile(r"(?:abstract|intro|background|problem|motivation|摘要|引言|前言|背景)", re.I)


def discover_case_json(explicit: str = "") -> Path | None:
    cands: list[Path] = []
    if explicit:
        cands.append(Path(explicit))
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")])
    for c in cands:
        if c.exists() and c.is_file():
            return c
    return None


def _trim_complete(text: str, max_len: int = 500) -> str:
    """Trim text cleanly at a sentence boundary (or word boundary) without cutting mid-word."""
    t = re.sub(r"\s+", " ", text or "").strip()
    if len(t) <= max_len:
        return t
    sub = t[:max_len]
    sent_ends = [m.end() for m in re.finditer(r"[.!?。；;](?=\s|$)", sub)]
    for pos in reversed(sent_ends):
        if pos >= max(40, int(max_len * 0.4)):
            return sub[:pos].strip()
    sp = sub.rfind(" ")
    return sub[:sp].strip() if sp >= max(40, int(max_len * 0.5)) else sub.strip()


def _synthesize_research_question(title: str, problem_raw: str) -> str:
    """Synthesize a concise research question distinct from the verbatim problem/abstract block."""
    clean_title = re.sub(r"\s+", " ", title or "").strip()
    if clean_title.lower() in ("untitled", "unknown", "document", "paper", ""):
        clean_title = ""
    sents = [s.strip() for s in re.split(r"(?<=[.!?。])\s+", re.sub(r"\s+", " ", problem_raw or "").strip()) if s.strip()]
    obj_sent = next(
        (s for s in sents if re.match(r"^(?:we|this\s+(?:study|paper|work)|here,?\s+we)\s+\w+", s, re.I)),
        "",
    )
    if obj_sent:
        m = re.match(r"^(?:we|this\s+(?:study|paper|work)|here,?\s+we)\s+([a-zA-Z]+)\s+(.+)$", obj_sent, re.I)
        if m:
            verb, rest = m.group(1).lower().rstrip("s"), m.group(2).rstrip(".。")
            if verb in ("propos", "analyz", "evaluat", "studie", "examin", "defin"):
                verb_map = {"propos": "propose", "analyz": "analyze", "evaluat": "evaluate", "studie": "study", "examin": "examine", "defin": "define"}
                verb = verb_map.get(verb, verb)
            prefix = f"In {clean_title}, how" if clean_title else "How"
            return _trim_complete(f"{prefix} to {verb} {rest}?", 280)
    core = sents[0].rstrip(".。") if sents else "the target research problem"
    if clean_title and clean_title.lower() not in core.lower():
        return _trim_complete(f"How does {clean_title} address: {core}?", 280)
    return _trim_complete(f"What mechanism or approach addresses: {core}?", 280)


def default_out_dir(explicit: str = "") -> Path:
    if explicit:
        return Path(explicit)
    return Path("/app/output") if Path("/app").exists() else Path("output")


def build_baseline_notes(parsed: dict[str, Any]) -> dict[str, Any]:
    docs = parsed.get("documents", [])
    primary = docs[0] if docs else {"source_id": "unknown", "title": "Unknown", "authors": [], "doi": None, "has_pdf_pages": False, "blocks": []}
    sid = primary["source_id"]
    has_pdf = bool(primary.get("has_pdf_pages", False))
    blocks = primary.get("blocks", [])

    sec_order: list[dict[str, Any]] = []
    sec_map: dict[str, dict[str, Any]] = {}
    for b in blocks:
        sec_name = b.get("section") or "Body"
        if sec_name not in sec_map:
            entry = {
                "heading": sec_name,
                "heading_level": int(b.get("heading_level") or 1) if b.get("is_heading") else 1,
                "paragraphs": [],
            }
            sec_map[sec_name] = entry
            sec_order.append(entry)
        if not b.get("is_heading"):
            sec_map[sec_name]["paragraphs"].append(b)

    section_summaries: list[dict[str, Any]] = []
    knowledge_items: list[dict[str, Any]] = []
    limitations: list[str] = []
    findings: list[str] = []
    cond_snippets: list[str] = []
    problem_snippets: list[str] = []
    method_snippets: list[str] = []
    key_results_verbatim: list[dict[str, Any]] = []
    assumptions_limits_struct: list[dict[str, Any]] = []
    full_blob = " ".join(b.get("text", "") for b in blocks)

    for idx, sec in enumerate(sec_order, start=1):
        plist = sec["paragraphs"]
        if not plist:
            continue
        p0 = plist[0]
        conds = [p["text"] for p in plist if COND_RE.search(p["text"])]
        lims = [p["text"] for p in plist if LIMIT_RE.search(p["text"])]
        res_hits = [p["text"] for p in plist if RESULT_RE.search(p["text"])]
        limitations.extend(lims[:2])
        if conds:
            cond_snippets.append(_trim_complete(conds[0], 450))
        if PROBLEM_SEC_RE.search(sec["heading"]) and not problem_snippets:
            problem_snippets.append(_trim_complete(" ".join(p["text"] for p in plist[:2]), 550))
        if METHOD_SEC_RE.search(sec["heading"]):
            method_snippets.append(_trim_complete(" ".join(p["text"] for p in plist[:3]), 600))

        prev_h = sec_order[idx - 2]["heading"] if idx >= 2 else None
        transition = (
            f"Follows from '{prev_h}' to address '{sec['heading']}'."
            if prev_h
            else f"Opening section '{sec['heading']}' establishing study scope."
        )
        key_res_txt = _trim_complete(res_hits[0] if res_hits else plist[-1]["text"], 450)

        section_summaries.append({
            "section_id": f"SEC-{idx}",
            "heading": sec["heading"],
            "heading_level": sec["heading_level"],
            "order_index": idx,
            "purpose": _trim_complete(p0["text"], 450),
            "method_or_approach": _trim_complete(conds[0], 450) if conds else "See section text; no distinct experimental condition stated in this section.",
            "key_results": key_res_txt,
            "conclusions": _trim_complete(plist[-1]["text"], 450),
            "conditions_and_prerequisites": _trim_complete(conds[0], 450) if conds else "No explicit condition reported in this section.",
            "transition_from_prev": transition,
            "provenance_anchor": {
                "source_id": sid,
                "section": sec["heading"],
                "paragraph_id": p0["paragraph_id"],
                "page": p0.get("page") if has_pdf else None,
                "verbatim_excerpt": _trim_complete(p0["text"], 360),
            },
        })

        for p in plist:
            txt = p["text"]
            anchor = {
                "source_id": sid,
                "section": sec["heading"],
                "paragraph_id": p["paragraph_id"],
                "page": p.get("page") if has_pdf else None,
                "verbatim_excerpt": _trim_complete(txt, 360),
            }
            items_to_add: list[tuple[str, str]] = []
            if RESULT_RE.search(txt):
                items_to_add.append(("Finding", "machine_verifiable"))
                num_tokens = [m.group(0).strip() for m in NUM_TOKEN_RE.finditer(txt)]
                if num_tokens:
                    key_results_verbatim.append({
                        "result_id": f"RES-{len(key_results_verbatim) + 1}",
                        "summary": _trim_complete(txt, 450),
                        "numbers_units": num_tokens,
                        "conditions": _trim_complete(conds[0], 450) if conds else "See section context.",
                        "provenance_anchor": anchor,
                    })
            if LIMIT_RE.search(txt):
                items_to_add.append(("Limitation", "human_review_required" if parsed.get("figures_tables_refs") else "machine_verifiable"))
                assumptions_limits_struct.append({
                    "limitation_id": f"LIM-{len(assumptions_limits_struct) + 1}",
                    "statement": _trim_complete(txt, 450),
                    "scope": sec["heading"],
                    "provenance_anchor": anchor,
                })
            if not items_to_add and COND_RE.search(txt):
                items_to_add.append(("Method", "machine_verifiable"))
            if not items_to_add:
                items_to_add.append(("Concept", "machine_verifiable"))

            for ki_type, vmode in items_to_add:
                knowledge_items.append({
                    "item_id": f"KI-{len(knowledge_items)+1}",
                    "item_type": ki_type,
                    "canonical_term": f"{sec['heading']} ({ki_type})",
                    "aliases": [],
                    "summary": _trim_complete(txt, 450),
                    "conditions": _trim_complete(conds[0], 450) if conds else "No specific prerequisite stated in this section.",
                    "limitation_note": _trim_complete(lims[0], 400) if lims else "None explicitly reported in section.",
                    "verification_mode": vmode,
                    "provenance_anchor": anchor,
                })
        if res_hits or any(k in sec["heading"].lower() for k in ("result", "finding", "conclusion", "结果", "结论")):
            findings.append(key_res_txt)

    if not findings and blocks:
        non_hd = [b for b in blocks if not b.get("is_heading")]
        if non_hd:
            findings.append(_trim_complete(non_hd[-1]["text"], 450))

    missing_detail_flags: list[dict[str, str]] = []
    if not SAMPLE_RE.search(full_blob):
        missing_detail_flags.append({"field": "sample_size", "detail": "No explicit sample size (n=...) found in extracted text."})
    if not limitations:
        missing_detail_flags.append({"field": "limitations", "detail": "No explicit limitation statements detected; verify scope boundaries manually."})
    if not parsed.get("figures_tables_refs"):
        missing_detail_flags.append({"field": "figures_and_tables", "detail": "No Figure/Table references detected in extracted text."})
    if not has_pdf:
        missing_detail_flags.append({"field": "pdf_pagination", "detail": "Non-PDF input; paragraph_id anchors used without fabricated page numbers."})

    non_hd_blocks = [b for b in blocks if not b.get("is_heading")]
    problem_txt = problem_snippets[0] if problem_snippets else (_trim_complete(non_hd_blocks[0]["text"], 450) if non_hd_blocks else "Unreadable or empty source.")
    method_txt = method_snippets[0] if method_snippets else (cond_snippets[0] if cond_snippets else "Not explicitly specified in extracted text.")
    research_q = _synthesize_research_question(str(primary.get("title", "")), problem_txt)
    term_map = parsed.get("terminology_candidates", [])

    paper_card = {
        "title": primary.get("title", "Unreported"),
        "authors": primary.get("authors", []),
        "doi": primary.get("doi"),
        "problem": problem_txt,
        "method": method_txt,
        "research_question": research_q,
        "data_and_corpus": f"Source `{sid}` ({len(blocks)} parsed blocks).",
        "method_and_conditions": method_snippets[0] if method_snippets else method_txt,
        "key_findings": findings or ["No verified findings extracted from readable text."],
        "key_results_with_verbatim_numbers": key_results_verbatim,
        "limitations_and_boundaries": limitations or ["No explicit limitation section extracted; verify against original paper."],
        "assumptions_and_limitations": assumptions_limits_struct,
        "glossary_terms": term_map,
        "not_reported": [f["detail"] for f in missing_detail_flags],
    }

    return {
        "paper_card": paper_card,
        "section_summaries": section_summaries,
        "knowledge_items": knowledge_items,
        "terminology_map": term_map,
        "missing_detail_flags": missing_detail_flags,
        "problem": problem_txt,
        "method": method_txt,
        "key_results_with_verbatim_numbers": key_results_verbatim,
        "assumptions_and_limitations": assumptions_limits_struct,
        "glossary_terms": term_map,
    }


def render_notes_md(res: dict[str, Any]) -> str:
    pc = res["result"]["paper_card"]
    lines = [
        f"# Structured Literature Notes: {pc.get('title', '')}",
        f"- `case_id`: `{res['case_id']}` | `status`: `{res['status']}`",
        "",
        "## Paper Card",
        f"- **Problem / Research Question**: {pc.get('problem') or pc.get('research_question', '')}",
        f"- **Data & Corpus**: {pc.get('data_and_corpus', '')}",
        f"- **Method & Conditions**: {pc.get('method_and_conditions', '')}",
        "- **Key Findings**:",
    ]
    for f in pc.get("key_findings", []):
        lines.append(f"  - {f}")
    if pc.get("key_results_with_verbatim_numbers"):
        lines.append("- **Key Results (Verbatim Numbers)**:")
        for kr in pc["key_results_with_verbatim_numbers"]:
            lines.append(f"  - [{', '.join(kr.get('numbers_units', []))}] {kr.get('summary', '')}")
    lines.append("- **Limitations & Boundaries**:")
    for l in pc.get("limitations_and_boundaries", []):
        lines.append(f"  - {l}")
    if res["result"].get("terminology_map"):
        lines.append("- **Glossary Terms**:")
        for tm in res["result"]["terminology_map"][:15]:
            lines.append(f"  - `{tm.get('canonical_term')}` ({', '.join(tm.get('aliases', []))})")
    lines.append("")
    lines.append("## Section-Aligned Summaries")
    for ss in res["result"]["section_summaries"]:
        anc = ss["provenance_anchor"]
        loc = f"page={anc['page']}, {anc['paragraph_id']}" if anc.get("page") is not None else anc["paragraph_id"]
        lines.append(f"### {ss['order_index']}. {ss['heading']} (`{loc}`)")
        lines.append(f"- **Transition**: {ss['transition_from_prev']}")
        lines.append(f"- **Conditions**: {ss['conditions_and_prerequisites']}")
        lines.append(f"- **Key Results**: {ss['key_results']}")
        lines.append("")
    return "\n".join(lines)


def build_result(case_json_path: Path | None, parsed_json_path: Path, draft_path: Path | None, out_dir: Path) -> dict[str, Any]:
    case_data = json.loads(case_json_path.read_text(encoding="utf-8")) if (case_json_path and case_json_path.exists()) else {}
    parsed = json.loads(parsed_json_path.read_text(encoding="utf-8"))

    if draft_path and draft_path.exists():
        notes = json.loads(draft_path.read_text(encoding="utf-8"))
        status_override = notes.get("status")
        status_reason_override = notes.get("status_reason")
        uncertainties = list(notes.get("uncertainties", []))
    else:
        notes = build_baseline_notes(parsed)
        status_override = None
        status_reason_override = None
        uncertainties = []

    docs = parsed.get("documents", [])
    encrypted = any(d.get("encrypted") for d in docs)
    ocr_pages = [(d["source_id"], d["needs_ocr_pages"]) for d in docs if d.get("needs_ocr_pages")]
    enc_issues = [(d["source_id"], d["encoding_issues"]) for d in docs if d.get("encoding_issues")]

    if encrypted:
        uncertainties.append({"issue_type": "encrypted_pdf", "description": "Source PDF is encrypted and cannot be read without decryption."})
    if ocr_pages:
        uncertainties.append({"issue_type": "ocr_required", "description": f"Scanned/low-text pages detected requiring OCR: {ocr_pages}"})
    if enc_issues:
        uncertainties.append({"issue_type": "symbol_encoding_uncertainty", "description": f"CID/PUA encoding artifacts detected: {enc_issues}"})

    evidence: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for ss in notes.get("section_summaries", []):
        anc = ss.get("provenance_anchor", {})
        if anc.get("verbatim_excerpt"):
            key = (anc.get("paragraph_id", ""), anc["verbatim_excerpt"][:60])
            if key not in seen:
                seen.add(key)
                evidence.append({"element_id": ss["section_id"], **anc})
    for ki in notes.get("knowledge_items", []):
        anc = ki.get("provenance_anchor", {})
        if anc.get("verbatim_excerpt"):
            key = (anc.get("paragraph_id", ""), anc["verbatim_excerpt"][:60])
            if key not in seen:
                seen.add(key)
                evidence.append({"element_id": ki["item_id"], **anc})

    if encrypted:
        status = status_override or "unreadable"
        status_reason = status_reason_override or "Encrypted PDF cannot be read."
    elif ocr_pages or enc_issues or not notes.get("section_summaries"):
        status = status_override or ("partial" if notes.get("section_summaries") else "unreadable")
        status_reason = status_reason_override or "Partial extraction due to OCR-required pages, encoding artifacts, or limited text."
    else:
        status = status_override or "success"
        status_reason = status_reason_override or f"Generated {len(notes['section_summaries'])} section-aligned summaries and {len(notes['knowledge_items'])} knowledge items."

    out_dir.mkdir(parents=True, exist_ok=True)
    notes_md_rel = "notes.md"
    result_payload = {
        "paper_card": notes["paper_card"],
        "section_summaries": notes["section_summaries"],
        "knowledge_items": notes["knowledge_items"],
        "terminology_map": notes.get("terminology_map", []),
        "missing_detail_flags": notes.get("missing_detail_flags", []),
        "notes_markdown_path": notes_md_rel,
    }
    for extra_k in ("problem", "method", "key_results_with_verbatim_numbers", "assumptions_and_limitations", "glossary_terms"):
        if extra_k in notes:
            result_payload[extra_k] = notes[extra_k]

    result_obj: dict[str, Any] = {
        "case_id": case_data.get("case_id", parsed.get("case_id", "")),
        "status": status,
        "status_reason": status_reason,
        "result": result_payload,
        "evidence": evidence,
        "uncertainties": uncertainties,
    }

    md_text = render_notes_md(result_obj)
    (out_dir / notes_md_rel).write_text(md_text, encoding="utf-8")

    # Dynamically honor any extra output_contract keys
    contract = case_data.get("output_contract", parsed.get("output_contract", {}))
    if isinstance(contract, dict):
        if "deliverable" in contract:
            result_obj["deliverable"] = {"format": "markdown+json", "file_path": notes_md_rel, "text": md_text}
        if "preserved_facts" in contract:
            result_obj["preserved_facts"] = {"paper_card": notes["paper_card"], "terminology_map": notes.get("terminology_map", [])}
        if "evidence_map" in contract:
            result_obj["evidence_map"] = evidence
        if "change_log" in contract:
            result_obj["change_log"] = [{"action": "structured_synthesis", "detail": status_reason}]
        for k, spec in contract.items():
            if k not in result_obj and not (isinstance(spec, dict) and spec.get("type") == "path"):
                result_obj[k] = result_payload

    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return result_obj


def main() -> int:
    parser = argparse.ArgumentParser(description="Build structured literature notes and paper card.")
    parser.add_argument("--case-json", type=str, default="")
    parser.add_argument("--parsed-json", type=Path, required=True)
    parser.add_argument("--draft", type=Path, default=None)
    parser.add_argument("--out-dir", type=str, default="")
    args = parser.parse_args()

    case_path = discover_case_json(args.case_json)
    out_dir = default_out_dir(args.out_dir)
    res = build_result(case_path, args.parsed_json, args.draft, out_dir)
    print(json.dumps({"case_id": res["case_id"], "status": res["status"], "sections": len(res["result"]["section_summaries"]), "items": len(res["result"]["knowledge_items"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
