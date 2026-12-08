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
LATEX_CITE_RE = re.compile(r"\\cite(?:p|t|author)?(?:\[[^\]]*\])?\{([^}]+)\}")
AUTHOR_YEAR_CITE_RE = re.compile(
    r"[（(]([A-Z][A-Za-z-]+)(?:\s+(?:et\s+al\.|&\s+[A-Z][A-Za-z-]+|and\s+[A-Z][A-Za-z-]+))?[,，]\s*(\d{4}[a-z]?)[)）]"
    r"|([A-Z][A-Za-z-]+)\s+et\s+al\.\s*[（(](\d{4}[a-z]?)[)）]"
)
FIG_TAB_IDX_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|Table|Tab\.?|Eq\.?)\s*\(?(S?\d+[A-Za-z]?)\)?|(?:图|表|式)\s*[（(]?(S?\d+[A-Za-z]?)[)）]?", re.I)
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)")
PERCENT_PAIR_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
PLUS_MINUS_SYM_RE = re.compile(r"(?:±|\+/-)")
PVAL_EXACT_RE = re.compile(r"\b[Pp]\s*([=<>≤≥])\s*(0?\.\d+(?:[eE][+-]?\d+)?)\b")
CHEM_FORMULA_RE = re.compile(r"\b(?:[A-Z][a-z]?(?:\d+|[₀-₉]+)){2,}\b|\b(?:CO2|CO₂|H2O|H₂O|O2|O₂|N2|N₂|CH4|NH3|SO2|NO2)\b")
SUBSCRIPT_TRANS = str.maketrans("₀₁₂₃₄₅₆₇₈₉⁺⁻", "0123456789+-")
UNIT_GROUPS = [
    ("celsius", ("°c", "℃")),
    ("micrometer", ("μm", "µm", "um")),
    ("mg_per_g", ("mg/g",)),
    ("f_per_g", ("f/g",)),
    ("mah_per_g", ("mah/g",)),
    ("s_per_cm", ("s/cm", "s·cm⁻¹")),
    ("mg_per_l", ("mg/l", "mg·l⁻¹")),
    ("percent", ("%", "percent", "百分比")),
    ("mv", ("mv",)),
    ("nm", ("nm",)),
    ("kpa", ("kpa",)),
    ("mpa", ("mpa",)),
]
EN_NEG_RE = re.compile(
    r"\b(?:not(?:\s+statistically\s+significant)?|never|no(?!\.)\s+\w+|without|neither|nor|"
    r"fails?\s+to|failed\s+to|unable\s+to|non-significant|non-randomized|non-blinded|"
    r"absence\s+of|lack\s+of|insufficient|cannot|did\s+not|does\s+not|only\s+if|unless)\b",
    re.I,
)
ZH_NEG_CUES_RE = re.compile(r"(?:不|未|无|非(?!常|凡)|没|仅|除非|免|缺)")
EN_NEG_CUES = (
    "not", "never", "no ", "without", "neither", "nor",
    "fails to reach significance", "failed to reach statistical significance", "fail", "unable",
    "non-", "only if", "unless", "lack", "cannot", "did not", "does not", "absence",
)

EN_HEDGE_RE = re.compile(
    r"\b(?:preliminary|tentative|exploratory|may|might|could|suggests?|appears?\s+to|potentially|correlational)\b",
    re.I,
)
ZH_HEDGE_CUES = ("初步", "暂定", "探索", "可能", "提示", "倾向", "或许", "尚待", "相关性", "推测")
ZH_CERTAINTY_OVERCLAIM = ("证实", "证明", "确证", "必然", "毫无疑问", "决定性")
EN_CERTAINTY_OVERCLAIM = re.compile(r"\b(?:proves?|definitively|undoubtedly|confirms?|establishes?\s+causality)\b", re.I)

INCREASE_EN = re.compile(r"\b(?:higher|greater|larger|increased?|exceed(?:s|ed)?|outperform(?:s|ed)?|more\s+than)\b", re.I)
DECREASE_EN = re.compile(r"\b(?:lower|smaller|less\s+than|decreased?|reduced?|inferior\s+to)\b", re.I)
INCREASE_ZH = ("高于", "大于", "增加", "提高", "优于", "超过", "升高", "更大")
DECREASE_ZH = ("低于", "小于", "减少", "降低", "差于", "劣于", "下降", "更小")
INEQ_RE = re.compile(r"(?:[Pp]\s*[<>≤≥]\s*0?\.\d+)")
COLLOQUIAL_ZH = re.compile(r"(?:哈哈|嗯嗯|好的呢|其实吧|怎么说呢|简直太)")
TRANSLATIONESE_ZH = re.compile(r"(?:它被发现|被观察到是|做了一个[^，。]{1,8}分析|在[^，。]{1,8}的方面来说)")
COLLOQUIAL_EN = re.compile(r"\b(?:a lot of|pretty much|kind of|super good|awesome)\b", re.I)

INCOMPATIBLE_ZH_PAIRS = [
    ("固态电解质", "固体电解质"),
    ("离子电导率", "离子传导率"),
    ("电荷转移电阻", "荷移电阻"),
    ("随机对照", "随机对比"),
    ("横断面", "交叉断面"),
    ("荟萃分析", "元分析"),
    ("置信区间", "信任区间"),
    ("标准误", "标准误差"),
]
RECURRING_TERM_ZH_SWAP_PAIRS = [
    ("吸附容量", "吸附能力"),
    ("容量", "能力"),
    ("生物炭", "生物碳"),
    ("固态电解质", "固体电解质"),
    ("离子电导率", "离子传导率"),
    ("电化学阻抗", "电化学阻力"),
    ("阻抗", "阻力"),
    ("纳米颗粒", "纳米粒子"),
    ("催化剂", "催化物"),
    ("对照组", "对比组"),
    ("显著性", "明显性"),
]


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
    acronyms_to_check: list[str] = []
    for cand in (workorder or {}).get("candidate_acronyms") or []:
        m_acr = re.search(r"\(([A-Z][A-Z0-9-]{1,12})\)$", str(cand))
        if m_acr:
            acronyms_to_check.append(m_acr.group(1))
    recurring_terms = [str(r) for r in ((workorder or {}).get("recurring_terms") or [])]
    if not recurring_terms and isinstance(segs, list) and len(segs) >= 2:
        # Auto-discover recurring 2+ word / hyphenated technical phrases across segments when workorder omitted
        phrase_segs: dict[str, set[str]] = {}
        phrase_raw: dict[str, str] = {}
        stop_w = {
            "with", "from", "that", "this", "these", "those", "were", "been", "have", "has",
            "showed", "exhibited", "remained", "compared", "between", "among", "under", "into",
            "while", "whereas", "using", "based", "results", "abstract", "higher", "lower",
        }
        for i_s, sg in enumerate(segs):
            if not isinstance(sg, dict):
                continue
            s_id = str(sg.get("segment_id") or f"SEG-{i_s + 1}")
            st = norm_ws(str(sg.get("source_text") or sg.get("source") or ""))
            for pm in re.findall(r"\b([a-z][a-z0-9]+(?:-[a-z0-9]+)+|[a-z]{3,}(?:-[a-z]+)?\s+[a-z]{3,}(?:-[a-z]+)?)\b", st, re.I):
                pn = pm.lower()
                if len(pn) >= 5 and not any(w in stop_w for w in pn.split()):
                    phrase_segs.setdefault(pn, set()).add(s_id)
                    phrase_raw.setdefault(pn, pm)
        recurring_terms = [phrase_raw[k] for k, v in sorted(phrase_segs.items()) if len(v) >= 2]

    # Track segment translations for cross-paragraph term drift checks
    seen_pair_variants: dict[tuple[str, str], dict[str, set[str]]] = {}
    clean_pairs: list[tuple[str, str, str]] = []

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
        clean_pairs.append((sid, src, tgt))

        # 1. Terminology lock check (canonical target_term required; alias substitution flagged)
        for lt in locked_terms:
            if term_present(lt["source_term"], src):
                canonical = lt["target_term"]
                if not (canonical in tgt or canonical.lower() in tgt.lower()):
                    used_alias = next((str(a) for a in lt["aliases"] if a and (str(a) in tgt or str(a).lower() in tgt.lower())), None)
                    detail = (
                        f"Source uses '{lt['source_term']}'; translation used alias '{used_alias}' instead of locked '{canonical}'."
                        if used_alias
                        else f"Source uses '{lt['source_term']}' but translation omits locked '{canonical}'."
                    )
                    issues.append({"category": "terminology_drift", "segment_id": sid, "detail": detail})

        # 1b. Candidate acronym preservation check
        for acr in acronyms_to_check:
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(acr)}(?![A-Za-z0-9])", src) and not re.search(rf"(?<![A-Za-z0-9]){re.escape(acr)}(?![A-Za-z0-9])", tgt):
                issues.append({"category": "terminology_drift", "segment_id": sid, "detail": f"Acronym '{acr}' missing in translation."})

        # Track incompatible ZH term variants across paragraphs (mask longest match first to avoid self-drift e.g. 标准误 inside 标准误差)
        for v_a, v_b in INCOMPATIBLE_ZH_PAIRS:
            bucket = seen_pair_variants.setdefault((v_a, v_b), {v_a: set(), v_b: set()})
            masked_tgt = tgt
            for term_cand in sorted((v_a, v_b), key=len, reverse=True):
                if term_cand in masked_tgt:
                    bucket[term_cand].add(sid)
                    masked_tgt = masked_tgt.replace(term_cand, " ")

        # 2. Numerical lock (src -> tgt + multi-digit/decimal tgt -> src hallucination guard)
        # Strip [N], \cite{...}, and (Author, YYYY) citations before numeric parity check
        src_no_cit = AUTHOR_YEAR_CITE_RE.sub(" ", LATEX_CITE_RE.sub(" ", re.sub(r"\[[^\]]+\]", " ", src)))
        tgt_no_cit = AUTHOR_YEAR_CITE_RE.sub(" ", LATEX_CITE_RE.sub(" ", re.sub(r"\[[^\]]+\]", " ", tgt)))
        src_vals = [v for v in (normalize_num(n) for n in NUMBER_RE.findall(src_no_cit)) if v is not None]
        tgt_vals = [v for v in (normalize_num(n) for n in NUMBER_RE.findall(tgt_no_cit)) if v is not None]
        for sv in src_vals:
            if not any(abs(tv - sv) < 1e-6 for tv in tgt_vals):
                issues.append({
                    "category": "missing_number",
                    "segment_id": sid,
                    "detail": f"Source number {sv} missing in translation.",
                })
        for tv_raw in NUMBER_RE.findall(tgt_no_cit):
            tv = normalize_num(tv_raw)
            if tv is not None and ("." in tv_raw or tv >= 11) and not any(abs(tv - sv) < 1e-6 for sv in src_vals):
                issues.append({
                    "category": "extra_number",
                    "segment_id": sid,
                    "detail": f"Translation contains ungrounded number {tv_raw} absent from source.",
                })

        # 2b. Exact % and ± parity
        src_pcts = PERCENT_PAIR_RE.findall(src)
        tgt_pct_vals = PERCENT_PAIR_RE.findall(tgt) + re.findall(r"百分之\s*(\d+(?:\.\d+)?)", tgt)
        for pv in src_pcts:
            if pv not in tgt_pct_vals:
                issues.append({"category": "percent_mismatch", "segment_id": sid, "detail": f"Percentage '{pv}%' not preserved in translation."})
        if len(PLUS_MINUS_SYM_RE.findall(src)) > len(PLUS_MINUS_SYM_RE.findall(tgt)):
            issues.append({"category": "plus_minus_mismatch", "segment_id": sid, "detail": "Source '±' uncertainty operator missing in translation."})

        # 2c. Exact P-value parity (case-insensitive operator + value)
        tgt_pvals = [(op, float(val)) for op, val in PVAL_EXACT_RE.findall(tgt)]
        for sop, sval_s in PVAL_EXACT_RE.findall(src):
            sval = float(sval_s)
            if not any(top == sop and abs(tval - sval) < 1e-9 for top, tval in tgt_pvals):
                issues.append({"category": "pval_mismatch", "segment_id": sid, "detail": f"P-value 'P {sop} {sval_s}' altered or missing in translation."})

        # 2d. Chemical formula parity (normalizing Unicode subscripts)
        tgt_chem_norm = tgt.translate(SUBSCRIPT_TRANS)
        for cf in CHEM_FORMULA_RE.findall(src):
            cf_norm = cf.translate(SUBSCRIPT_TRANS)
            if cf_norm not in tgt_chem_norm:
                issues.append({"category": "formula_mismatch", "segment_id": sid, "detail": f"Chemical formula '{cf}' altered or missing in translation."})

        # 3. Unit consistency lock (word-boundary safe for alphabetic units to avoid e.g. 'compared' -> 'mpa')
        s_low, t_low = src.lower(), tgt.lower()

        def _unit_in(u: str, txt_low: str) -> bool:
            if u in ("%", "°c", "℃", "百分比"):
                return u in txt_low
            return bool(re.search(rf"(?<![a-z0-9]){re.escape(u)}(?![a-z0-9])", txt_low))

        for uname, uforms in UNIT_GROUPS:
            if any(_unit_in(u, s_low) for u in uforms) and not any(_unit_in(u, t_low) for u in uforms):
                issues.append({
                    "category": "unit_mismatch",
                    "segment_id": sid,
                    "detail": f"Source mentions unit '{uname}' ({uforms[0]}) not found in translation.",
                })

        # 4. Citation ([N], \cite{key}, (Author, Year)) & Fig/Table index lock
        for cit in CITATION_NUM_RE.findall(src):
            if cit not in tgt:
                issues.append({"category": "dropped_citation", "segment_id": sid, "detail": f"Citation [{cit}] missing in translation."})
        for lkey in LATEX_CITE_RE.findall(src):
            if lkey not in tgt:
                issues.append({"category": "dropped_citation", "segment_id": sid, "detail": f"LaTeX citation '\\cite{{{lkey}}}' missing in translation."})
        for cm in AUTHOR_YEAR_CITE_RE.finditer(src):
            surname = cm.group(1) or cm.group(3) or ""
            yr = cm.group(2) or cm.group(4) or ""
            if (surname and surname not in tgt) or (yr and yr not in tgt):
                issues.append({"category": "dropped_citation", "segment_id": sid, "detail": f"Citation ({surname}, {yr}) missing in translation."})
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

        # 7. Reversed comparison, negation polarity & epistemic hedge preservation
        if direction == "en->zh":
            if EN_NEG_RE.search(src) and not ZH_NEG_CUES_RE.search(tgt):
                issues.append({"category": "negation_flip_risk", "segment_id": sid, "detail": "Source contains English negation/qualifier without Chinese negation cue."})
            if re.search(r"\b(?:not\s+statistically\s+significant|non-significant|fails?\s+to\s+reach\s+(?:statistical\s+)?significance)\b", src, re.I) and not any(k in tgt for k in ("不显著", "无显著", "无统计学", "未达显著", "未能显著")):
                issues.append({"category": "negation_flip_risk", "segment_id": sid, "detail": "Non-significant finding must retain explicit non-significance cue."})
            if re.search(r"\bnon-randomized\b", src, re.I) and "非随机" not in tgt:
                issues.append({"category": "epistemic_strengthening", "segment_id": sid, "detail": "'non-randomized' must be translated as '非随机' without dropping qualifier."})
            if re.search(r"\b(?:preliminary|tentative|exploratory)\b", src, re.I) and not any(k in tgt for k in ("初步", "暂定", "探索", "试探")):
                issues.append({"category": "dropped_hedge_qualifier", "segment_id": sid, "detail": "Epistemic hedge ('preliminary'/'tentative'/'exploratory') dropped in translation."})
            if EN_HEDGE_RE.search(src) and any(c in tgt for c in ZH_CERTAINTY_OVERCLAIM) and not any(h in tgt for h in ZH_HEDGE_CUES):
                issues.append({"category": "epistemic_strengthening", "segment_id": sid, "detail": "Hedged source claim over-strengthened into certainty/proof in translation."})
            if INCREASE_EN.search(src) and not DECREASE_EN.search(src) and any(z in tgt for z in DECREASE_ZH) and not any(z in tgt for z in INCREASE_ZH):
                issues.append({"category": "reversed_comparison", "segment_id": sid, "detail": "Source states increase/higher comparison but translation uses decrease/lower phrasing."})
            if DECREASE_EN.search(src) and not INCREASE_EN.search(src) and any(z in tgt for z in INCREASE_ZH) and not any(z in tgt for z in DECREASE_ZH):
                issues.append({"category": "reversed_comparison", "segment_id": sid, "detail": "Source states decrease/lower comparison but translation uses increase/higher phrasing."})
        else:
            if any(c in src for c in ("未", "不显著", "没有", "并非", "仅当", "除非", "非随机", "未达显著")) and not any(c in t_low for c in EN_NEG_CUES):
                issues.append({"category": "negation_flip_risk", "segment_id": sid, "detail": "Source contains Chinese negation/qualifier without English negation cue."})
            if ("初步" in src or "可能" in src or "提示" in src) and EN_CERTAINTY_OVERCLAIM.search(tgt) and not EN_HEDGE_RE.search(tgt):
                issues.append({"category": "epistemic_strengthening", "segment_id": sid, "detail": "Hedged Chinese claim over-strengthened into certainty/proof in English."})
            if any(z in src for z in INCREASE_ZH) and not any(z in src for z in DECREASE_ZH) and DECREASE_EN.search(tgt) and not INCREASE_EN.search(tgt):
                issues.append({"category": "reversed_comparison", "segment_id": sid, "detail": "Chinese source states increase/higher comparison but English uses decrease/lower."})
            if any(z in src for z in DECREASE_ZH) and not any(z in src for z in INCREASE_ZH) and INCREASE_EN.search(tgt) and not DECREASE_EN.search(tgt):
                issues.append({"category": "reversed_comparison", "segment_id": sid, "detail": "Chinese source states decrease/lower comparison but English uses increase/higher."})

        t_compact = re.sub(r"\s+", "", t_low)
        for ineq in INEQ_RE.findall(src):
            ineq_compact = re.sub(r"\s+", "", ineq.lower())
            op = "<" if "<" in ineq else (">" if ">" in ineq else ("≤" if "≤" in ineq else "≥"))
            opp = ">" if op == "<" else ("<" if op == ">" else "")
            if opp and ineq_compact not in t_compact and opp in tgt:
                issues.append({"category": "reversed_inequality", "segment_id": sid, "detail": f"Inequality '{ineq}' may be reversed in translation."})

        # 8. Discourse register & anti-translationese check
        if COLLOQUIAL_ZH.search(tgt) or TRANSLATIONESE_ZH.search(tgt) or (direction == "zh->en" and COLLOQUIAL_EN.search(tgt)):
            issues.append({"category": "register_mismatch", "segment_id": sid, "detail": "Colloquial filler or literal translationese detected in academic translation."})

    # Cross-paragraph incompatible translation variants check
    reported_drift_pairs: set[tuple[str, str]] = set()
    for (v_a, v_b), seg_map in seen_pair_variants.items():
        if seg_map[v_a] and seg_map[v_b]:
            reported_drift_pairs.add((v_a, v_b))
            issues.append({
                "category": "cross_paragraph_term_drift",
                "segment_id": ",".join(sorted(seg_map[v_b])),
                "detail": f"Inconsistent term rendering across paragraphs: '{v_a}' ({sorted(seg_map[v_a])}) vs '{v_b}' ({sorted(seg_map[v_b])}).",
            })

    # Recurring-term consistency audit across >= 2 source segments
    for rt in recurring_terms:
        rt_segs = [(sid, tgt) for sid, src, tgt in clean_pairs if term_present(rt, src)]
        if len(rt_segs) < 2:
            continue
        for v_a, v_b in RECURRING_TERM_ZH_SWAP_PAIRS:
            if (v_a, v_b) in reported_drift_pairs:
                continue
            hits_a: set[str] = set()
            hits_b: set[str] = set()
            for sid, tgt in rt_segs:
                masked = tgt
                for tc in sorted((v_a, v_b), key=len, reverse=True):
                    if tc in masked:
                        if tc == v_a:
                            hits_a.add(sid)
                        else:
                            hits_b.add(sid)
                        masked = masked.replace(tc, " ")
            if hits_a and hits_b and hits_a != hits_b:
                reported_drift_pairs.add((v_a, v_b))
                issues.append({
                    "category": "cross_paragraph_term_drift",
                    "segment_id": ",".join(sorted(hits_b)),
                    "detail": f"Recurring term '{rt}' rendered inconsistently across paragraphs: '{v_a}' ({sorted(hits_a)}) vs '{v_b}' ({sorted(hits_b)}).",
                })

    return {
        "checked_segments": checked_segments,
        "locked_terms_checked": len(locked_terms),
        "recurring_terms_tracked": len(recurring_terms),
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
