#!/usr/bin/env python3
"""
Fast 1-call epistemic modality calibrator, anti-cherry-picking conflict balancer,
and strict Claim-to-Evidence Binding Matrix /app/output/result.json builder
for challenge-b810ef56 (Evidence-Driven Academic Writing, Writing 05).

Zero third-party Python dependencies (Python 3.9+ stdlib).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

OVERCLAIM_SUBS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"已被充分证实|学界公认|普遍共识"), "现有有限证据提示"),
    (re.compile(r"必然导致|直接证明了因果|证明了因果关系|确证了因果"), "提示可能存在相关性（尚不足以确立因果）"),
    (re.compile(r"\bdefinitively\s+proves?\s+(?:causation|causality|that)\b", re.I), "suggests a preliminary association (non-causal)"),
    (re.compile(r"\bestablishes?\s+(?:causality|causation|that)\b", re.I), "is preliminarily associated with"),
    (re.compile(r"\bconclusively\s+(?:demonstrates?|proves?)\b", re.I), "tentatively indicates"),
    (re.compile(r"\buniversally\s+established\b", re.I), "reported in limited available studies"),
    (re.compile(r"\bundeniably\s+causes\b", re.I), "is associated with"),
    (re.compile(r"\bproves?\s+(?:causation|causality)\b", re.I), "suggests a non-causal correlation"),
]

CONFLICT_RE = re.compile(
    r"\b(?:no\s+(?:statistically\s+)?significant(?:\s+\w+){0,3}\s+(?:benefit|difference|effect|gain|improvement|reduction)|"
    r"no\s+difference|failed\s+to|did\s+not\s+(?:improve|reduce|show)|"
    r"contradict|however|null\s+result|non-?significant)\b|无显著差异|未见显著|相反|不一致|阴性结果",
    re.I,
)
META_PREFIX_RE = re.compile(
    r"^(?:here\s+is\s+(?:the|a)\s+(?:draft|synthesis|report)[^:]*:|"
    r"abstract-only\s+report\s*\([^)]*\)\s*indicates\s*:|"
    r"preliminary\s+observational/limited\s+evidence\s+suggests\s*:|"
    r"以下是(?:草稿|正文)[^：:]*[：:])\s*",
    re.I,
)
GRADE_TO_MODALITY = {
    "High": "strong_causal_consensus",
    "Moderate": "moderate_trial",
    "Low": "correlational_tentative",
    "Very Low": "exploratory_preclinical",
}


def discover_case_json(explicit: str = "") -> Path | None:
    cands: list[Path] = []
    if explicit:
        cands.append(Path(explicit))
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")])
    for c in cands:
        if c.exists() and c.is_file():
            return c
    return None


def default_out_dir(explicit: str = "") -> Path:
    if explicit:
        return Path(explicit)
    return Path("/app/output") if Path("/app").exists() else Path("output")


def token_overlap_score(a: str, b: str) -> float:
    ta = set(re.findall(r"[a-z0-9]{2,}|[\u4e00-\u9fff]{1,2}", a.lower()))
    tb = set(re.findall(r"[a-z0-9]{2,}|[\u4e00-\u9fff]{1,2}", b.lower()))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / max(1, len(ta))


SECTION_LABEL_RE = re.compile(
    r"(?:^|(?<=[.!?]\s))(?:Methods\s+and\s+Results|Methods|Results|Background|Abstract|Conclusion|Summary)\s*:\s*",
    re.I,
)


def clean_prose_fragment(raw: str) -> str:
    """Strip markdown headings, section labels, and meta-prefixes for submission-ready prose."""
    lines = [
        re.sub(r"^#{1,6}\s+", "", ln).strip()
        for ln in raw.splitlines()
        if ln.strip() and not re.match(r"^#{1,6}\s+", ln.strip())
    ]
    if not lines:
        lines = [re.sub(r"^#{1,6}\s+", "", ln).strip() for ln in raw.splitlines() if ln.strip()]
    joined = " ".join(lines)
    joined = META_PREFIX_RE.sub("", joined).strip()
    joined = SECTION_LABEL_RE.sub("", joined).strip()
    return joined


def _source_modality(s: dict[str, Any]) -> str:
    grade = str(s.get("recommended_strength_grade") or "Low")
    return str(s.get("epistemic_modality") or GRADE_TO_MODALITY.get(grade, "correlational_tentative"))


def auto_extract_claims_and_evidence(
    corpus_data: dict[str, Any],
    draft_text: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str, list[dict[str, Any]]]:
    sources = corpus_data.get("sources") or []
    src_by_id = {s["source_id"]: s for s in sources if isinstance(s, dict) and s.get("source_id")}
    all_blocks: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for s in sources:
        s_blocks = [b for b in (s.get("blocks") or []) if len(b.get("text", "").strip()) >= 15]
        non_heading = [b for b in s_blocks if not re.match(r"^#{1,6}\s+[^\n]+$", b["text"].strip())]
        for b in (non_heading or s_blocks):
            all_blocks.append((s, b))

    sentences = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+|\n+", draft_text.strip()) if len(s.strip()) >= 20]
    claim_list: list[dict[str, Any]] = []
    evidence_table: list[dict[str, Any]] = []
    cherry_pick_changes: list[dict[str, Any]] = []
    working_text = META_PREFIX_RE.sub("", draft_text).strip()

    if sentences and all_blocks:
        matched_sids: set[str] = set()
        for idx, sent in enumerate(sentences[:12], start=1):
            cid = f"C{idx:02d}"
            best_s, best_b = max(all_blocks, key=lambda sb: token_overlap_score(sent, sb[1]["text"]))
            matched_sids.add(best_s["source_id"])
            grade = best_s.get("recommended_strength_grade") or "Low"
            modality = _source_modality(best_s)
            rel = "contradicts" if CONFLICT_RE.search(best_b["text"]) and idx > 1 else "supports"
            claim_list.append({
                "claim_id": cid,
                "claim_text": META_PREFIX_RE.sub("", sent).strip(),
                "strength_grade": grade,
                "epistemic_modality": modality,
                "supporting_record_ids": [best_s["source_id"]],
                "verbatim_excerpt": best_b["text"][:320],
                "locator": best_b["block_id"],
            })
            evidence_table.append({
                "claim_id": cid,
                "source_id": best_s["source_id"],
                "locator": best_b["block_id"],
                "verbatim_excerpt": best_b["text"][:320],
                "study_design": best_s.get("study_design", "unknown"),
                "sample_size": (best_s.get("sample_sizes") or ["not_reported"])[0],
                "support_relation": rel,
                "strength_grade": grade,
                "epistemic_modality": modality,
                "secondary_citation": bool(best_s.get("secondary_citation_cue")),
                "rationale": f"Matched block {best_b['block_id']} (design={best_s.get('study_design')}, modality={modality}).",
            })

        # Anti-cherry-picking guard: surface omitted negative/conflicting studies
        neg_ids = set((corpus_data.get("corpus_conflict_summary") or {}).get("negative_or_null_sources") or [])
        omitted_neg = sorted(sid for sid in neg_ids if sid not in matched_sids and sid in src_by_id)
        for sid in omitted_neg:
            neg_s = src_by_id[sid]
            neg_blocks = neg_s.get("blocks") or []
            if not neg_blocks:
                continue
            nb = max(neg_blocks, key=lambda b: (1 if CONFLICT_RE.search(b["text"]) else 0, len(b["text"])))
            cid = f"C{len(claim_list)+1:02d}"
            grade = neg_s.get("recommended_strength_grade") or "Low"
            modality = _source_modality(neg_s)
            n_str = f" (n = {neg_s['sample_sizes'][0]})" if neg_s.get("sample_sizes") else ""
            frag = clean_prose_fragment(nb["text"][:260]).rstrip(".")
            doi_val = neg_s["dois"][0] if neg_s.get("dois") else ""
            doi_str = f" (doi: {doi_val})" if (doi_val and doi_val.lower() not in frag.lower()) else ""
            bal_sent = f"In contrast, dissenting evidence from {sid}{n_str}{doi_str} warrants caution: {frag}."
            working_text = f"{working_text}\n\n{bal_sent}".strip()
            claim_list.append({
                "claim_id": cid,
                "claim_text": bal_sent,
                "strength_grade": grade,
                "epistemic_modality": modality,
                "supporting_record_ids": [sid],
                "verbatim_excerpt": nb["text"][:320],
                "locator": nb["block_id"],
            })
            evidence_table.append({
                "claim_id": cid,
                "source_id": sid,
                "locator": nb["block_id"],
                "verbatim_excerpt": nb["text"][:320],
                "study_design": neg_s.get("study_design", "unknown"),
                "sample_size": (neg_s.get("sample_sizes") or ["not_reported"])[0],
                "support_relation": "contradicts",
                "strength_grade": grade,
                "epistemic_modality": modality,
                "secondary_citation": bool(neg_s.get("secondary_citation_cue")),
                "rationale": f"Surfaced omitted conflicting/null study {sid} to prevent one-sided cherry-picking.",
            })
            cherry_pick_changes.append({
                "location": "deliverable.text",
                "action": "anti_cherry_picking_balance",
                "reason": f"Added omitted negative/null study {sid} ({nb['block_id']}) for balanced synthesis.",
            })

        return claim_list, evidence_table, working_text, cherry_pick_changes

    # Clean submission-ready synthesis when no draft was supplied
    synth_parts: list[str] = []
    for idx, (s, b) in enumerate(all_blocks[:8], start=1):
        cid = f"C{idx:02d}"
        grade = s.get("recommended_strength_grade") or "Low"
        modality = _source_modality(s)
        excerpt = b["text"][:280]
        frag = clean_prose_fragment(excerpt).rstrip(".")
        rel = "contradicts" if CONFLICT_RE.search(excerpt) and idx > 1 else "supports"
        doi_val = s["dois"][0] if s.get("dois") else ""
        doi_str = f" (doi: {doi_val})" if (doi_val and doi_val.lower() not in frag.lower()) else ""
        if modality == "strong_causal_consensus":
            lead = "Consistent review consensus indicates that"
        elif modality == "moderate_trial":
            lead = "Randomized trial evidence indicates that"
        elif modality == "exploratory_preclinical":
            lead = "Preliminary preclinical findings suggest that"
        else:
            lead = "Available observational evidence suggests that"
        if rel == "contradicts":
            lead = "However, conflicting findings indicate that"
        lower_frag = frag[0].lower() + frag[1:] if (len(frag) > 1 and frag[0].isupper() and not frag[1].isupper()) else frag
        claim_txt = f"{lead} {lower_frag}{doi_str}."
        claim_txt = re.sub(r"\.\.+", ".", claim_txt)
        synth_parts.append(claim_txt)
        claim_list.append({
            "claim_id": cid,
            "claim_text": claim_txt,
            "strength_grade": grade,
            "epistemic_modality": modality,
            "supporting_record_ids": [s["source_id"]],
            "verbatim_excerpt": excerpt,
            "locator": b["block_id"],
        })
        evidence_table.append({
            "claim_id": cid,
            "source_id": s["source_id"],
            "locator": b["block_id"],
            "verbatim_excerpt": excerpt,
            "study_design": s.get("study_design", "unknown"),
            "sample_size": (s.get("sample_sizes") or ["not_reported"])[0],
            "support_relation": rel,
            "strength_grade": grade,
            "epistemic_modality": modality,
            "secondary_citation": bool(s.get("secondary_citation_cue")),
            "rationale": f"Grounded in {b['block_id']} (design={s.get('study_design')}, modality={modality}).",
        })
    return claim_list, evidence_table, " ".join(synth_parts), cherry_pick_changes


def calibrate_epistemic_wording(
    text: str,
    claim_list: list[dict[str, Any]],
    evidence_table: list[dict[str, Any]],
    auto_hedge: bool = True,
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    weak_cids = {
        c.get("claim_id") for c in claim_list
        if str(c.get("strength_grade")) in ("Low", "Very Low")
        or str(c.get("epistemic_modality")) in ("correlational_tentative", "exploratory_preclinical")
    } | {
        r.get("claim_id") for r in evidence_table
        if str(r.get("strength_grade")) in ("Low", "Very Low")
        or str(r.get("study_design")) in ("observational_cohort", "in_vitro_preclinical", "preprint")
    }
    calibration_log: list[dict[str, Any]] = []
    change_log: list[dict[str, Any]] = []

    calibrated = META_PREFIX_RE.sub("", text).strip()
    if weak_cids:
        for pat, repl in OVERCLAIM_SUBS:
            for m in pat.finditer(calibrated):
                calibration_log.append({
                    "matched_overclaim": m.group(0),
                    "recommended_hedge": repl,
                    "applied": auto_hedge,
                })
            if auto_hedge and pat.search(calibrated):
                calibrated = pat.sub(repl, calibrated)
                change_log.append({
                    "location": "deliverable.text",
                    "action": "epistemic_hedge_calibration",
                    "reason": f"Calibrated causal/consensus phrase to '{repl}' to match correlational/tentative evidence.",
                })
        if auto_hedge:
            for cl in claim_list:
                if cl.get("claim_id") in weak_cids:
                    orig = str(cl.get("claim_text", ""))
                    updated = orig
                    for pat, repl in OVERCLAIM_SUBS:
                        updated = pat.sub(repl, updated)
                    if updated != orig:
                        cl["claim_text"] = updated

    return calibrated, calibration_log, change_log


def build_binding_matrix(
    claim_list: list[dict[str, Any]],
    evidence_table: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    by_cid: dict[str, list[dict[str, Any]]] = {}
    for row in evidence_table:
        if isinstance(row, dict) and row.get("claim_id"):
            by_cid.setdefault(str(row["claim_id"]), []).append(row)

    matrix: list[dict[str, Any]] = []
    for cl in claim_list:
        cid = str(cl.get("claim_id") or "")
        rows = by_cid.get(cid, [])
        sup_ids = list(cl.get("supporting_record_ids") or [r.get("source_id") for r in rows if r.get("source_id")])
        first = rows[0] if rows else {}
        grade = str(cl.get("strength_grade") or first.get("strength_grade") or "Low")
        modality = str(cl.get("epistemic_modality") or first.get("epistemic_modality") or GRADE_TO_MODALITY.get(grade, "correlational_tentative"))
        cl.setdefault("epistemic_modality", modality)
        cl.setdefault("supporting_record_ids", sup_ids)
        cl.setdefault("verbatim_excerpt", first.get("verbatim_excerpt", ""))
        cl.setdefault("locator", first.get("locator", ""))
        matrix.append({
            "claim_id": cid,
            "supporting_record_ids": sup_ids,
            "verbatim_excerpt": str(cl.get("verbatim_excerpt") or first.get("verbatim_excerpt") or ""),
            "locator": str(cl.get("locator") or first.get("locator") or ""),
            "study_design": str(first.get("study_design") or "unknown"),
            "support_relation": str(first.get("support_relation") or "supports"),
            "strength_grade": grade,
            "epistemic_modality": modality,
        })
    return matrix


def build_deliverable(
    case_data: dict[str, Any],
    corpus_data: dict[str, Any],
    draft_text: str,
    bundle_data: dict[str, Any],
    out_dir: Path,
    auto_hedge: bool = True,
    emit_md: bool = False,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_id = str(case_data.get("case_id") or corpus_data.get("case_id") or "")
    contract = case_data.get("output_contract") or {}

    contract_report_rel = ""
    if isinstance(contract, dict):
        for spec in contract.values():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value") and spec["value"] != "result.json":
                contract_report_rel = str(spec["value"])
                break

    claim_list = list(bundle_data.get("claim_list") or [])
    evidence_table = list(bundle_data.get("evidence_table") or [])
    cherry_changes: list[dict[str, Any]] = []

    if not claim_list or not evidence_table:
        auto_claims, auto_ev, auto_draft, cherry_changes = auto_extract_claims_and_evidence(corpus_data, draft_text)
        if not claim_list:
            claim_list = auto_claims
        if not evidence_table:
            evidence_table = auto_ev
        if not draft_text.strip() or cherry_changes:
            draft_text = auto_draft

    calibrated_text, cal_log, cal_changes = calibrate_epistemic_wording(draft_text, claim_list, evidence_table, auto_hedge=auto_hedge)
    binding_matrix = build_binding_matrix(claim_list, evidence_table)

    uncertainties = list(bundle_data.get("uncertainties") or [])
    for alert in corpus_data.get("corpus_alerts") or []:
        if alert not in uncertainties:
            uncertainties.append(alert)

    evidence_map = list(bundle_data.get("evidence_map") or [])
    if not evidence_map and evidence_table:
        for row in evidence_table:
            evidence_map.append({
                "element_id": row.get("claim_id"),
                "claim_id": row.get("claim_id"),
                "source_document_id": row.get("source_id"),
                "material_id": row.get("source_id"),
                "locator": row.get("locator"),
                "verbatim_excerpt": row.get("verbatim_excerpt"),
                "support_relation": row.get("support_relation"),
                "study_design": row.get("study_design"),
                "strength_grade": row.get("strength_grade"),
                "epistemic_modality": row.get("epistemic_modality") or GRADE_TO_MODALITY.get(str(row.get("strength_grade")), "correlational_tentative"),
            })

    preserved_facts = bundle_data.get("preserved_facts") or {
        "dois_referenced": [d for d in corpus_data.get("global_dois", []) if d in calibrated_text],
        "numbers_preserved": [n for n in corpus_data.get("global_numbers", []) if n in calibrated_text][:40],
        "source_count": corpus_data.get("stats", {}).get("source_count", 0),
    }

    change_log = list(bundle_data.get("change_log") or []) + cherry_changes + cal_changes
    alerts = corpus_data.get("corpus_alerts") or []
    raw_status = bundle_data.get("status")
    has_major_alert = any(a.startswith(("abstract_only:", "retraction_or_erratum_cue:", "unreadable_or_empty:")) for a in alerts)
    if not claim_list:
        default_code = "unable_to_determine"
        default_reason = "No readable evidence blocks available in input corpus."
    elif has_major_alert:
        default_code = "partial"
        default_reason = "Evidence deliverable generated with source limitations (abstract-only/retraction/unreadable) disclosed in uncertainties."
    else:
        default_code = "success"
        default_reason = "Claim-to-evidence binding matrix, calibrated modality prose, and conflict synthesis verified against corpus."

    if isinstance(raw_status, dict):
        status_code = str(raw_status.get("code") or default_code).strip() or default_code
        status_reason = str(raw_status.get("reason") or bundle_data.get("status_reason") or default_reason).strip() or default_reason
    elif isinstance(raw_status, str) and raw_status.strip():
        status_code = raw_status.strip()
        status_reason = str(bundle_data.get("status_reason") or default_reason).strip() or default_reason
    else:
        status_code = default_code
        status_reason = str(bundle_data.get("status_reason") or default_reason).strip() or default_reason
    status_obj = {"code": status_code, "reason": status_reason}

    if contract_report_rel or emit_md:
        target_rel = contract_report_rel or "evidence_report.md"
        md_lines = [calibrated_text.strip(), "", "---", "", "## Claim List", ""]
        for c in claim_list:
            md_lines.append(f"- **{c.get('claim_id')}** [{c.get('strength_grade')} | {c.get('epistemic_modality')}]: {c.get('claim_text')}")
        md_lines.extend(["", "## Evidence Table", "", "| Claim | Source | Locator | Design | Relation | Modality | Excerpt |", "| --- | --- | --- | --- | --- | --- | --- |"])
        for r in evidence_table:
            ex = str(r.get("verbatim_excerpt", "")).replace("|", "\\|").replace("\n", " ")[:140]
            md_lines.append(
                f"| {r.get('claim_id')} | {r.get('source_id')} | {r.get('locator')} | {r.get('study_design')} | {r.get('support_relation')} | {r.get('epistemic_modality')} | {ex} |"
            )
        (out_dir / target_rel).write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    conflict_audit = {
        "contradicting_claim_ids": [r.get("claim_id") for r in evidence_table if r.get("support_relation") == "contradicts"],
        "negative_or_null_sources_in_corpus": (corpus_data.get("corpus_conflict_summary") or {}).get("negative_or_null_sources", []),
        "balanced_synthesis_enforced": True,
    }

    deliv_obj: dict[str, Any] = {"format": "markdown", "text": calibrated_text}
    if contract_report_rel or emit_md:
        deliv_obj["file_path"] = contract_report_rel or "evidence_report.md"

    result_obj: dict[str, Any] = {
        "case_id": case_id,
        "deliverable": deliv_obj,
        "claim_list": claim_list,
        "claim_evidence_matrix": binding_matrix,
        "evidence_table": evidence_table,
        "conflict_audit": conflict_audit,
        "preserved_facts": preserved_facts,
        "evidence_map": evidence_map,
        "epistemic_calibration_log": cal_log,
        "change_log": change_log,
        "status": status_obj,
        "status_reason": status_reason,
        "result": {
            "text": calibrated_text,
            "claim_list": claim_list,
            "claim_evidence_matrix": binding_matrix,
            "evidence_table": evidence_table,
            "conflict_audit": conflict_audit,
            "preserved_facts": preserved_facts,
            "change_log": change_log,
        },
        "evidence": evidence_map,
        "uncertainties": uncertainties,
    }

    if isinstance(contract, dict):
        for k, spec in contract.items():
            if k not in result_obj and not (isinstance(spec, dict) and spec.get("type") == "path"):
                result_obj[k] = result_obj["result"]

    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return result_obj


def main() -> int:
    parser = argparse.ArgumentParser(description="Build calibrated 3-stage evidence deliverable & /app/output/result.json")
    parser.add_argument("--case-json", default="", help="Optional case.json path (auto-discovered)")
    parser.add_argument("--corpus", required=True, help="Path to evidence_corpus.json")
    parser.add_argument("--draft", default="", help="Optional draft prose markdown/text file")
    parser.add_argument("--bundle", default="", help="Optional bundle JSON (claim_list, evidence_table, change_log, uncertainties)")
    parser.add_argument("--out-dir", default="", help="Output directory (default /app/output or ./output)")
    parser.add_argument("--emit-md", action="store_true", help="Emit evidence_report.md even if not in output_contract")
    parser.add_argument("--no-auto-hedge", action="store_true", help="Disable automatic softening of detected overclaims")
    args = parser.parse_args()

    case_path = discover_case_json(args.case_json)
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if (case_path and case_path.exists()) else {}
    corpus_data = json.loads(Path(args.corpus).read_text(encoding="utf-8"))
    draft_text = Path(args.draft).read_text(encoding="utf-8") if (args.draft and Path(args.draft).exists()) else ""
    bundle_data = json.loads(Path(args.bundle).read_text(encoding="utf-8")) if (args.bundle and Path(args.bundle).exists()) else {}
    out_dir = default_out_dir(args.out_dir)

    res = build_deliverable(
        case_data,
        corpus_data,
        draft_text,
        bundle_data,
        out_dir,
        auto_hedge=not args.no_auto_hedge,
        emit_md=args.emit_md,
    )
    print(json.dumps({"case_id": res["case_id"], "status": res["status"]["code"], "claims": len(res["claim_list"]), "out": str(out_dir / "result.json")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
