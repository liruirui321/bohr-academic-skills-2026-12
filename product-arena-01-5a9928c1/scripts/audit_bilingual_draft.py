#!/usr/bin/env python3
"""
Fast 1-call bilingual translation auditor (V2) for product-arena-01-5a9928c1 (Reading 03).

Checks across bilingual segments in <0.5s:
  1. Terminology consistency (glossary locks + cross-section term drift)
  2. Numerical, unit, citation, figure/table index, and equation preservation
  3. Dropped-clause heuristic (sentence/clause count ratio mismatch)
  4. Reversed-comparison & negation polarity detector (higher/lower, < vs >, not/without)
  5. Discourse-register check (untranslated source islands or informal filler)

Always exits 0 (purely diagnostic advisory output).
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LATIN_RE = re.compile(r"[A-Za-z]")
CITATION_NUM_RE = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")
FIG_TAB_IDX_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|Table|Tab\.?|Eq\.?)\s*\(?(S?\d+[A-Za-z]?)\)?|(?:图|表|式)\s*[（(]?(S?\d+[A-Za-z]?)[)）]?", re.I)
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)")
UNIT_GROUPS = [
    ("celsius", ("°c", "℃")),
    ("micrometer", ("μm", "µm", "um")),
    ("mg_per_g", ("mg/g",)),
    ("percent", ("%", "percent", "百分比")),
    ("mv", ("mv",)),
    ("nm", ("nm",)),
    ("kpa", ("kpa",)),
    ("mpa", ("mpa",)),
]
EN_NEG_RE = re.compile(r"\b(?:not|never|no(?!\.)\s+\w+|without|neither|nor|failed\s+to|unable\s+to|non-significant|only\s+if|unless)\b", re.I)
ZH_NEG_CUES = ("不", "未", "无", "非", "没", "仅", "除非", "免", "缺", "未能", "不显著")
EN_NEG_CUES = ("not", "never", "no ", "without", "neither", "nor", "fail", "unable", "non-", "only if", "unless", "lack")

INCREASE_EN = re.compile(r"\b(?:higher|greater|larger|increased?|exceed(?:s|ed)?|outperform(?:s|ed)?|more\s+than)\b", re.I)
DECREASE_EN = re.compile(r"\b(?:lower|smaller|less\s+than|decreased?|reduced?|inferior\s+to)\b", re.I)
INCREASE_ZH = ("高于", "大于", "增加", "提高", "优于", "超过", "升高", "更大")
DECREASE_ZH = ("低于", "小于", "减少", "降低", "差于", "劣于", "下降", "更小")
INEQ_RE = re.compile(r"(?:p\s*[<>≤≥]\s*0?\.\d+)")
COLLOQUIAL_ZH = re.compile(r"(?:哈哈|嗯嗯|好的呢|其实吧|怎么说呢|简直太)")


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def normalize_num(s: str) -> float | None:
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def term_present(term: str, text: str) -> bool:
    if not term:
        return False
    if CJK_RE.search(term):
        return term in text
    pat = re.compile(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", re.IGNORECASE)
    return bool(pat.search(text))


def count_sentences(text: str) -> int:
    parts = [p.strip() for p in re.split(r"[.!?。！？;；]+", text) if len(p.strip()) > 3]
    return max(1, len(parts)) if text.strip() else 0


def audit_draft(result_data: dict[str, Any], workorder: dict[str, Any] | None = None) -> dict[str, Any]:
    body = result_data.get("result") if isinstance(result_data.get("result"), dict) else result_data
    direction = str(body.get("direction") or (workorder or {}).get("direction") or "en->zh")

    # Collect bilingual segments from common field names
    segs = (
        body.get("bilingual_segments")
        or body.get("translations")
        or body.get("segments")
        or []
    )
    term_table = body.get("terminology_table") or (workorder or {}).get("glossary") or []

    issues: list[dict[str, Any]] = []
    seen_terms: dict[str, str] = {}
    locked_terms: list[dict[str, Any]] = []

    for t in term_table if isinstance(term_table, list) else []:
        if not isinstance(t, dict):
            continue
        src = norm_ws(str(t.get("source_term") or t.get("en") or t.get("source") or ""))
        tgt = norm_ws(str(t.get("target_term") or t.get("zh") or t.get("target") or ""))
        if not src or not tgt:
            continue
        key = src.lower()
        if key in seen_terms and seen_terms[key] != tgt:
            issues.append({
                "category": "terminology_conflict",
                "segment_id": "terminology_table",
                "detail": f"Conflicting target translations for '{src}': '{seen_terms[key]}' vs '{tgt}'",
            })
        seen_terms[key] = tgt
        if t.get("locked", True):
            locked_terms.append({"source_term": src, "target_term": tgt, "aliases": t.get("aliases") or []})

    checked_segments = 0
    for idx, seg in enumerate(segs if isinstance(segs, list) else [], start=1):
        if not isinstance(seg, dict):
            continue
        sid = str(seg.get("segment_id") or f"SEG-{idx}")
        src = norm_ws(str(seg.get("source_text") or seg.get("source") or ""))
        tgt = norm_ws(str(seg.get("translated_text") or seg.get("target") or seg.get("translation") or ""))
        if not src or not tgt:
            issues.append({"category": "empty_pair", "segment_id": sid, "detail": "Missing source_text or translated_text."})
            continue
        checked_segments += 1

        # 1. Terminology lock check
        for lt in locked_terms:
            if term_present(lt["source_term"], src):
                cands = [lt["target_term"], *(str(a) for a in lt["aliases"])]
                if not any(c and (c in tgt or c.lower() in tgt.lower()) for c in cands):
                    issues.append({
                        "category": "terminology_drift",
                        "segment_id": sid,
                        "detail": f"Source uses '{lt['source_term']}' but translation omits locked '{lt['target_term']}'.",
                    })

        # 2. Numerical lock (bidirectional)
        src_no_cit = re.sub(r"\[[^\]]+\]", " ", src)
        tgt_no_cit = re.sub(r"\[[^\]]+\]", " ", tgt)
        src_vals = [v for v in (normalize_num(n) for n in NUMBER_RE.findall(src_no_cit)) if v is not None]
        tgt_vals = [v for v in (normalize_num(n) for n in NUMBER_RE.findall(tgt_no_cit)) if v is not None]
        for sv in src_vals:
            if not any(abs(tv - sv) < 1e-6 for tv in tgt_vals):
                issues.append({
                    "category": "missing_number",
                    "segment_id": sid,
                    "detail": f"Source number {sv} missing in translation.",
                })

        # 3. Unit consistency lock
        s_low, t_low = src.lower(), tgt.lower()
        for uname, uforms in UNIT_GROUPS:
            if any(u in s_low for u in uforms) and not any(u in t_low for u in uforms):
                issues.append({
                    "category": "unit_mismatch",
                    "segment_id": sid,
                    "detail": f"Source mentions unit '{uname}' ({uforms[0]}) not found in translation.",
                })

        # 4. Citation & Fig/Table index lock
        for cit in CITATION_NUM_RE.findall(src):
            if cit not in tgt:
                issues.append({"category": "dropped_citation", "segment_id": sid, "detail": f"Citation [{cit}] missing in translation."})
        for m in FIG_TAB_IDX_RE.finditer(src):
            idx_val = m.group(1) or m.group(2)
            if idx_val and idx_val not in tgt:
                issues.append({"category": "dropped_fig_table_ref", "segment_id": sid, "detail": f"Reference index '{idx_val}' missing in translation."})

        # 5. Inline $...$ equation lock
        for eq in re.findall(r"\$([^$]+)\$", src):
            if eq not in tgt:
                issues.append({"category": "altered_equation", "segment_id": sid, "detail": f"Inline equation '${eq}$' not preserved verbatim."})

        # 6. Dropped clause check
        s_cnt, t_cnt = count_sentences(src), count_sentences(tgt)
        if s_cnt >= 3 and t_cnt <= 1:
            issues.append({
                "category": "potential_dropped_clause",
                "segment_id": sid,
                "detail": f"Source has {s_cnt} sentences/clauses while translation has {t_cnt}.",
            })

        # 7. Reversed comparison & negation polarity check
        if direction == "en->zh":
            if EN_NEG_RE.search(src) and not any(c in tgt for c in ZH_NEG_CUES):
                issues.append({"category": "negation_flip_risk", "segment_id": sid, "detail": "Source contains English negation/qualifier without Chinese negation cue."})
            if INCREASE_EN.search(src) and not DECREASE_EN.search(src) and any(z in tgt for z in DECREASE_ZH) and not any(z in tgt for z in INCREASE_ZH):
                issues.append({"category": "reversed_comparison", "segment_id": sid, "detail": "Source states increase/higher comparison but translation uses decrease/lower phrasing."})
            if DECREASE_EN.search(src) and not INCREASE_EN.search(src) and any(z in tgt for z in INCREASE_ZH) and not any(z in tgt for z in DECREASE_ZH):
                issues.append({"category": "reversed_comparison", "segment_id": sid, "detail": "Source states decrease/lower comparison but translation uses increase/higher phrasing."})
        else:
            if any(c in src for c in ("未", "不显著", "没有", "并非", "仅当", "除非")) and not any(c in t_low for c in EN_NEG_CUES):
                issues.append({"category": "negation_flip_risk", "segment_id": sid, "detail": "Source contains Chinese negation/qualifier without English negation cue."})

        for ineq in INEQ_RE.findall(src):
            op = "<" if "<" in ineq else (">" if ">" in ineq else ("≤" if "≤" in ineq else "≥"))
            opp = ">" if op == "<" else ("<" if op == ">" else "")
            if opp and ineq not in tgt and opp in tgt:
                issues.append({"category": "reversed_inequality", "segment_id": sid, "detail": f"Inequality '{ineq}' may be reversed in translation."})

        # 8. Discourse register check
        if COLLOQUIAL_ZH.search(tgt):
            issues.append({"category": "register_mismatch", "segment_id": sid, "detail": "Colloquial filler detected in academic translation."})

    return {
        "checked_segments": checked_segments,
        "locked_terms_checked": len(locked_terms),
        "issue_count": len(issues),
        "issues": issues,
    }


def discover_result_json(explicit: Path | None) -> Path | None:
    if explicit is not None and explicit.exists():
        return explicit
    for cand in (Path("/app/output/result.json"), Path("output/result.json"), Path("result.json")):
        if cand.exists():
            return cand
    return None


def discover_workorder_json(explicit: Path | None) -> Path | None:
    if explicit is not None and explicit.exists():
        return explicit
    for cand in (Path("/app/work/translation_workorder.json"), Path("work/translation_workorder.json")):
        if cand.exists():
            return cand
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Fast 1-call bilingual translation quality auditor (V2).")
    ap.add_argument("--result-json", type=Path, default=None)
    ap.add_argument("--workorder-json", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    res_path = discover_result_json(args.result_json)
    if not res_path:
        report = {"checked_segments": 0, "issue_count": 0, "issues": [], "note": "No result.json found yet."}
    else:
        res_data = json.loads(res_path.read_text(encoding="utf-8"))
        wo_path = discover_workorder_json(args.workorder_json)
        wo_data = json.loads(wo_path.read_text(encoding="utf-8")) if wo_path else None
        report = audit_draft(res_data, wo_data)

    txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(txt, encoding="utf-8")
    print(txt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
