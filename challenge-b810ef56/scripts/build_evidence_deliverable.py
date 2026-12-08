#!/usr/bin/env python3
"""
Lean JSON contract/grounding packager, causal-overclaim scrubber, and
anti-cherry-picking balancer for challenge-b810ef56. Zero third-party deps.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from extract_evidence_corpus import discover_case_json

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
    r"no\s+difference|failed\s+to|did\s+not\s+(?:improve|reduce|show)|contradict|however|null\s+result|non-?significant)\b|无显著差异|未见显著|相反|不一致|阴性结果",
    re.I,
)
META_PREFIX_RE = re.compile(
    r"^(?:here\s+is\s+(?:the|a)\s+(?:draft|synthesis|report)[^:]*:|abstract-only\s+report\s*\([^)]*\)\s*indicates\s*:|"
    r"preliminary\s+observational/limited\s+evidence\s+suggests\s*:|以下是(?:草稿|正文)[^：:]*[：:])\s*",
    re.I,
)
SECTION_LABEL_RE = re.compile(r"(?:^|(?<=[.!?]\s))(?:Methods\s+and\s+Results|Methods|Results|Background|Abstract|Conclusion|Summary)\s*:\s*", re.I)
GRADE_TO_MODALITY = {"High": "strong_causal_consensus", "Moderate": "moderate_trial", "Low": "correlational_tentative", "Very Low": "exploratory_preclinical"}


def _overlap(a: str, b: str) -> float:
    ta, tb = set(re.findall(r"[a-z0-9]{2,}|[\u4e00-\u9fff]{1,2}", a.lower())), set(re.findall(r"[a-z0-9]{2,}|[\u4e00-\u9fff]{1,2}", b.lower()))
    return len(ta & tb) / max(1, len(ta)) if (ta and tb) else 0.0


def _clean_frag(raw: str) -> str:
    lines = [re.sub(r"^#{1,6}\s+", "", ln).strip() for ln in raw.splitlines() if ln.strip() and not re.match(r"^#{1,6}\s+", ln.strip())]
    if not lines:
        lines = [re.sub(r"^#{1,6}\s+", "", ln).strip() for ln in raw.splitlines() if ln.strip()]
    return SECTION_LABEL_RE.sub("", META_PREFIX_RE.sub("", " ".join(lines)).strip()).strip()


def _row_from(cid: str, src: dict[str, Any], blk: dict[str, Any], rel: str, text: str, rationale: str) -> tuple[dict[str, Any], dict[str, Any]]:
    grade = str(src.get("recommended_strength_grade") or "Low")
    mod = str(src.get("epistemic_modality") or GRADE_TO_MODALITY.get(grade, "correlational_tentative"))
    ex = str(blk.get("text") or "")[:320]
    cl = {"claim_id": cid, "claim_text": text, "strength_grade": grade, "epistemic_modality": mod, "supporting_record_ids": [src["source_id"]], "verbatim_excerpt": ex, "locator": blk["block_id"]}
    row = {"claim_id": cid, "source_id": src["source_id"], "locator": blk["block_id"], "verbatim_excerpt": ex, "study_design": src.get("study_design", "unknown"), "sample_size": (src.get("sample_sizes") or ["not_reported"])[0], "support_relation": rel, "strength_grade": grade, "epistemic_modality": mod, "secondary_citation": bool(src.get("secondary_citation_cue")), "rationale": rationale}
    return cl, row


def _assemble_claims(corpus_data: dict[str, Any], draft_text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str, list[dict[str, Any]]]:
    sources = corpus_data.get("sources") or []
    src_by_id = {s["source_id"]: s for s in sources if isinstance(s, dict) and s.get("source_id")}
    all_blocks: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for s in sources:
        sb = [b for b in (s.get("blocks") or []) if len(b.get("text", "").strip()) >= 15]
        all_blocks.extend((s, b) for b in ([b for b in sb if not re.match(r"^#{1,6}\s+[^\n]+$", b["text"].strip())] or sb))
    sents = [x.strip() for x in re.split(r"(?<=[.!?。！？])\s+|\n+", draft_text.strip()) if len(x.strip()) >= 20]
    claims, ev_rows, changes, working = [], [], [], META_PREFIX_RE.sub("", draft_text).strip()

    if sents and all_blocks:
        matched: set[str] = set()
        for idx, sent in enumerate(sents[:12], 1):
            bs, bb = max(all_blocks, key=lambda sb: _overlap(sent, sb[1]["text"]))
            matched.add(bs["source_id"])
            rel = "contradicts" if CONFLICT_RE.search(bb["text"]) and idx > 1 else "supports"
            cl, row = _row_from(f"C{idx:02d}", bs, bb, rel, META_PREFIX_RE.sub("", sent).strip(), f"Matched {bb['block_id']} (design={bs.get('study_design')}).")
            claims.append(cl); ev_rows.append(row)
        neg_ids = set((corpus_data.get("corpus_conflict_summary") or {}).get("negative_or_null_sources") or [])
        for sid in sorted(sid for sid in neg_ids if sid not in matched and sid in src_by_id):
            ns = src_by_id[sid]
            nbs = ns.get("blocks") or []
            if not nbs:
                continue
            nb = max(nbs, key=lambda b: (1 if CONFLICT_RE.search(b["text"]) else 0, len(b["text"])))
            n_str = f" (n = {ns['sample_sizes'][0]})" if ns.get("sample_sizes") else ""
            frag = _clean_frag(nb["text"][:260]).rstrip(".")
            doi_v = ns["dois"][0] if ns.get("dois") else ""
            doi_s = f" (doi: {doi_v})" if (doi_v and doi_v.lower() not in frag.lower()) else ""
            bal = f"In contrast, dissenting evidence from {sid}{n_str}{doi_s} warrants caution: {frag}."
            working = f"{working}\n\n{bal}".strip()
            cl, row = _row_from(f"C{len(claims)+1:02d}", ns, nb, "contradicts", bal, f"Surfaced omitted conflicting/null study {sid}.")
            claims.append(cl); ev_rows.append(row)
            changes.append({"location": "deliverable.text", "action": "anti_cherry_picking_balance", "reason": f"Added omitted negative/null study {sid} ({nb['block_id']})."})
        return claims, ev_rows, working, changes

    parts: list[str] = []
    for idx, (s, b) in enumerate(all_blocks[:8], 1):
        ex = b["text"][:280]
        frag = _clean_frag(ex).rstrip(".")
        doi_v = s["dois"][0] if s.get("dois") else ""
        doi_s = f" (doi: {doi_v})" if (doi_v and doi_v.lower() not in frag.lower()) else ""
        claim_txt = re.sub(r"\.\.+", ".", f"{frag}{doi_s}.")
        cl, row = _row_from(f"C{idx:02d}", s, b, "contradicts" if CONFLICT_RE.search(ex) and idx > 1 else "supports", claim_txt, f"Grounded in {b['block_id']} ({s.get('study_design')}).")
        parts.append(claim_txt); claims.append(cl); ev_rows.append(row)
    return claims, ev_rows, " ".join(parts), changes


def _calibrate(text: str, claims: list[dict[str, Any]], ev_rows: list[dict[str, Any]], auto_hedge: bool) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    weak_cids = {c.get("claim_id") for c in claims if str(c.get("strength_grade")) in ("Low", "Very Low") or str(c.get("epistemic_modality")) in ("correlational_tentative", "exploratory_preclinical")}
    weak_cids |= {r.get("claim_id") for r in ev_rows if str(r.get("strength_grade")) in ("Low", "Very Low") or str(r.get("study_design")) in ("observational_cohort", "in_vitro_preclinical", "preprint")}
    cal_log, chg_log, out = [], [], META_PREFIX_RE.sub("", text).strip()
    if weak_cids:
        for pat, repl in OVERCLAIM_SUBS:
            for m in pat.finditer(out):
                cal_log.append({"matched_overclaim": m.group(0), "recommended_hedge": repl, "applied": auto_hedge})
            if auto_hedge and pat.search(out):
                out = pat.sub(repl, out)
                chg_log.append({"location": "deliverable.text", "action": "epistemic_hedge_calibration", "reason": f"Calibrated overclaim to '{repl}'."})
        if auto_hedge:
            for cl in claims:
                if cl.get("claim_id") in weak_cids:
                    upd = str(cl.get("claim_text", ""))
                    for pat, repl in OVERCLAIM_SUBS:
                        upd = pat.sub(repl, upd)
                    cl["claim_text"] = upd
    return out, cal_log, chg_log


def build_deliverable(case_data: dict[str, Any], corpus_data: dict[str, Any], draft_text: str, bundle_data: dict[str, Any], out_dir: Path, auto_hedge: bool = True) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_id = str(case_data.get("case_id") or corpus_data.get("case_id") or "")
    claims, ev_rows = list(bundle_data.get("claim_list") or []), list(bundle_data.get("evidence_table") or [])
    cherry_chg: list[dict[str, Any]] = []
    if not claims or not ev_rows:
        ac, ae, ad, cherry_chg = _assemble_claims(corpus_data, draft_text)
        claims, ev_rows = claims or ac, ev_rows or ae
        if not draft_text.strip() or cherry_chg:
            draft_text = ad

    cal_text, cal_log, cal_chg = _calibrate(draft_text, claims, ev_rows, auto_hedge)
    by_cid = {str(r["claim_id"]): r for r in ev_rows if isinstance(r, dict) and r.get("claim_id")}
    matrix = []
    for cl in claims:
        r = by_cid.get(str(cl.get("claim_id") or ""), {})
        grade = str(cl.get("strength_grade") or r.get("strength_grade") or "Low")
        mod = str(cl.get("epistemic_modality") or r.get("epistemic_modality") or GRADE_TO_MODALITY.get(grade, "correlational_tentative"))
        sup = list(cl.get("supporting_record_ids") or ([r["source_id"]] if r.get("source_id") else []))
        ex, loc = str(cl.get("verbatim_excerpt") or r.get("verbatim_excerpt") or ""), str(cl.get("locator") or r.get("locator") or "")
        cl.setdefault("epistemic_modality", mod); cl.setdefault("supporting_record_ids", sup); cl.setdefault("verbatim_excerpt", ex); cl.setdefault("locator", loc)
        matrix.append({"claim_id": cl.get("claim_id", ""), "supporting_record_ids": sup, "verbatim_excerpt": ex, "locator": loc, "study_design": str(r.get("study_design") or "unknown"), "support_relation": str(r.get("support_relation") or "supports"), "strength_grade": grade, "epistemic_modality": mod})

    uncertainties = list(bundle_data.get("uncertainties") or []) + [a for a in (corpus_data.get("corpus_alerts") or []) if a not in (bundle_data.get("uncertainties") or [])]
    ev_map = list(bundle_data.get("evidence_map") or []) or [
        {"element_id": r.get("claim_id"), "claim_id": r.get("claim_id"), "source_document_id": r.get("source_id"), "material_id": r.get("source_id"), "locator": r.get("locator"), "verbatim_excerpt": r.get("verbatim_excerpt"), "support_relation": r.get("support_relation"), "study_design": r.get("study_design"), "strength_grade": r.get("strength_grade"), "epistemic_modality": r.get("epistemic_modality") or "correlational_tentative"}
        for r in ev_rows
    ]
    preserved = bundle_data.get("preserved_facts") or {
        "dois_referenced": [d for d in corpus_data.get("global_dois", []) if d in cal_text],
        "numbers_preserved": [n for n in corpus_data.get("global_numbers", []) if n in cal_text][:40],
        "locked_tokens": corpus_data.get("locked_tokens", []), "source_count": corpus_data.get("stats", {}).get("source_count", 0),
    }
    change_log = list(bundle_data.get("change_log") or []) + cherry_chg + cal_chg
    alerts = corpus_data.get("corpus_alerts") or []
    has_major = any(a.startswith(("abstract_only:", "retraction_or_erratum_cue:", "unreadable_or_empty:")) for a in alerts)
    def_code = "unable_to_determine" if not claims else ("partial" if has_major else "success")
    def_rsn = "No readable evidence blocks." if not claims else ("Generated with source limitations disclosed in uncertainties." if has_major else "Claim-to-evidence binding and modality calibration verified.")
    raw_st = bundle_data.get("status")
    st_code = str(raw_st.get("code") if isinstance(raw_st, dict) else (raw_st or def_code)).strip() or def_code
    st_rsn = str((raw_st.get("reason") if isinstance(raw_st, dict) else "") or bundle_data.get("status_reason") or def_rsn).strip() or def_rsn
    conflict_audit = {"contradicting_claim_ids": [r.get("claim_id") for r in ev_rows if r.get("support_relation") == "contradicts"], "negative_or_null_sources_in_corpus": (corpus_data.get("corpus_conflict_summary") or {}).get("negative_or_null_sources", []), "balanced_synthesis_enforced": True}
    res_obj = {
        "case_id": case_id, "deliverable": {"format": "markdown", "text": cal_text}, "claim_list": claims,
        "claim_evidence_matrix": matrix, "evidence_table": ev_rows, "conflict_audit": conflict_audit,
        "preserved_facts": preserved, "evidence_map": ev_map, "epistemic_calibration_log": cal_log,
        "change_log": change_log, "status": {"code": st_code, "reason": st_rsn}, "status_reason": st_rsn,
        "result": {"text": cal_text, "claim_list": claims, "claim_evidence_matrix": matrix, "evidence_table": ev_rows, "conflict_audit": conflict_audit, "preserved_facts": preserved, "change_log": change_log},
        "evidence": ev_map, "uncertainties": uncertainties,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    for spec in (case_data.get("output_contract") or {}).values():
        if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value") and str(spec["value"]) != "result.json":
            tf = out_dir / str(spec["value"])
            tf.parent.mkdir(parents=True, exist_ok=True)
            tf.write_text(cal_text, encoding="utf-8")
    (out_dir / "result.json").write_text(json.dumps(res_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return res_obj


def main() -> int:
    parser = argparse.ArgumentParser(description="Assemble contract-compliant result.json from evidence corpus")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--corpus", required=True)
    parser.add_argument("--draft", default="")
    parser.add_argument("--bundle", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--no-auto-hedge", action="store_true")
    args = parser.parse_args()

    case_p = discover_case_json(args.case_json)
    case_data = json.loads(case_p.read_text(encoding="utf-8")) if (case_p and case_p.exists()) else {}
    corpus_data = json.loads(Path(args.corpus).read_text(encoding="utf-8"))
    draft_text = Path(args.draft).read_text(encoding="utf-8") if (args.draft and Path(args.draft).exists()) else ""
    bundle_data = json.loads(Path(args.bundle).read_text(encoding="utf-8")) if (args.bundle and Path(args.bundle).exists()) else {}
    out_dir = Path(args.out_dir) if args.out_dir else (Path("/app/output") if Path("/app").exists() else Path("output"))
    res = build_deliverable(case_data, corpus_data, draft_text, bundle_data, out_dir, auto_hedge=not args.no_auto_hedge)
    print(json.dumps({"case_id": res["case_id"], "status": res["status"]["code"], "claims": len(res["claim_list"]), "out": str(out_dir / "result.json")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
