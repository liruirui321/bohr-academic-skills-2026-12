#!/usr/bin/env python3
"""
10-point deterministic translation fidelity, terminology consistency, and
contract validator for product-arena-01-5a9928c1 (Reading 03).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "unreadable", "cannot_determine", "failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
CITATION_NUM_RE = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")
FIG_TAB_IDX_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|Table|Tab\.?|Eq\.?)\s*\(?(S?\d+[A-Za-z]?)\)?|(?:图|表|式)\s*[（(]?(S?\d+[A-Za-z]?)[)）]?", re.I)
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)")
EN_NEG_RE = re.compile(
    r"\b(?:not|never|no\s+significant|without|neither|nor|failed\s+to|unable\s+to|non-significant|only\s+if|unless)\b",
    re.I,
)
ZH_NEG_CUES = ("不", "未", "无", "非", "没", "仅", "除非", "免", "缺")
EN_NEG_CUES = ("not", "never", "no ", "without", "neither", "nor", "fail", "unable", "non-", "only if", "unless", "lack")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LATIN_RE = re.compile(r"[A-Za-z]")


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def term_present(term: str, text: str) -> bool:
    if not term:
        return False
    if CJK_RE.search(term):
        return term in text
    pat = re.compile(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", re.IGNORECASE)
    return bool(pat.search(text))


def validate(case_json_path: Path, workorder_path: Path, out_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not case_json_path.exists():
        return {"valid": False, "errors": [f"Missing case.json at {case_json_path}"], "warnings": []}
    if not workorder_path.exists():
        return {"valid": False, "errors": [f"Missing translation_workorder.json at {workorder_path}"], "warnings": []}

    case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
    work = json.loads(workorder_path.read_text(encoding="utf-8"))
    expected_cid = case_data.get("case_id", "")
    contract = case_data.get("output_contract", {})

    res_path = out_dir / "result.json"
    if not res_path.exists():
        return {"valid": False, "errors": [f"Missing {res_path}"], "warnings": []}

    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}

    # 1. case_id & top-level keys
    if res.get("case_id") != expected_cid:
        errors.append(f"case_id mismatch: expected {expected_cid!r}, got {res.get('case_id')!r}")

    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required") and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")

    for k in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if k not in res:
            errors.append(f"Missing required top-level key '{k}'")

    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be non-empty string")

    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains forbidden placeholder text (TODO/TBD/placeholder/lorem ipsum)")

    result_obj = res.get("result", {})
    if not isinstance(result_obj, dict):
        return {"valid": False, "errors": errors + ["result must be an object"], "warnings": warnings}

    direction = result_obj.get("direction") or work.get("direction", "en->zh")

    # 2. Terminology table consistency & lock enforcement
    term_table = result_obj.get("terminology_table", [])
    locked_terms: list[dict[str, Any]] = []
    seen_term_map: dict[str, str] = {}
    if isinstance(term_table, list):
        for t in term_table:
            if not isinstance(t, dict):
                continue
            src = norm_ws(str(t.get("source_term", "")))
            tgt = norm_ws(str(t.get("target_term", "")))
            if not src or not tgt:
                errors.append(f"Empty source_term or target_term in terminology_table: {t}")
                continue
            key = src.lower()
            if key in seen_term_map and seen_term_map[key] != tgt:
                errors.append(f"Conflicting translations in terminology_table for {src!r}: {seen_term_map[key]!r} vs {tgt!r}")
            seen_term_map[key] = tgt
            if t.get("locked", False):
                locked_terms.append(t)

    # Ensure workorder mandatory glossary terms are present and uncontradicted
    for wg in work.get("glossary", []):
        wsrc = norm_ws(str(wg.get("source_term", "")))
        wtgt = norm_ws(str(wg.get("target_term", "")))
        if wsrc.lower() not in seen_term_map:
            errors.append(f"Mandatory workorder glossary term missing from terminology_table: {wsrc!r} -> {wtgt!r}")
        elif seen_term_map[wsrc.lower()] != wtgt:
            errors.append(f"Mandatory glossary override detected for {wsrc!r}: expected {wtgt!r}, got {seen_term_map[wsrc.lower()]!r}")

    # 3. 1-to-1 Segment completeness & source preservation
    expected_segs = {s["segment_id"]: s for s in work.get("segments", [])}
    out_segs = result_obj.get("bilingual_segments", [])
    if not isinstance(out_segs, list):
        errors.append("result.bilingual_segments must be a list")
        out_segs = []

    seen_sids: set[str] = set()
    for seg in out_segs:
        if not isinstance(seg, dict):
            errors.append("Each bilingual_segments item must be an object")
            continue
        sid = str(seg.get("segment_id", ""))
        if not sid:
            errors.append("Segment missing segment_id")
            continue
        if sid in seen_sids:
            errors.append(f"Duplicate segment_id in bilingual_segments: {sid}")
            continue
        seen_sids.add(sid)

        if sid not in expected_segs:
            errors.append(f"Unknown segment_id not in workorder: {sid}")
            continue

        exp = expected_segs[sid]
        src_out = norm_ws(str(seg.get("source_text", "")))
        src_exp = norm_ws(str(exp.get("source_text", "")))
        if src_out != src_exp:
            errors.append(f"Segment {sid} altered source_text (expected verbatim match)")

        seg_status = seg.get("segment_status", "translated")
        trans = norm_ws(str(seg.get("translated_text", "")))
        if seg_status == "translated" and not trans:
            errors.append(f"Segment {sid} has empty translated_text while segment_status='translated'")
            continue
        if seg_status in ("untranslatable", "skipped"):
            continue

        # 4. Target script check
        if direction == "en->zh" and len(LATIN_RE.findall(src_exp)) > 8 and not CJK_RE.search(trans):
            errors.append(f"Segment {sid} (en->zh) contains no Chinese characters in translated_text")
        elif direction == "zh->en" and len(CJK_RE.findall(src_exp)) > 4 and not LATIN_RE.search(trans):
            errors.append(f"Segment {sid} (zh->en) contains no English characters in translated_text")

        # 5. Locked terminology enforcement per segment
        for lt in locked_terms:
            st = str(lt.get("source_term", ""))
            tt = str(lt.get("target_term", ""))
            aliases = [str(a) for a in (lt.get("aliases") or []) if a]
            if term_present(st, src_exp):
                if not any(cand in trans or cand.lower() in trans.lower() for cand in [tt, *aliases]):
                    errors.append(
                        f"Terminology lock violation in {sid}: source contains {st!r} but translated_text lacks locked {tt!r}"
                    )

        # 6. Numeric preservation (strip citation brackets before checking numbers)
        src_no_cit = re.sub(r"\[[^\]]+\]", " ", src_exp)
        trans_no_cit = re.sub(r"\[[^\]]+\]", " ", trans)
        src_nums = NUMBER_RE.findall(src_no_cit)
        trans_nums = set(NUMBER_RE.findall(trans_no_cit))
        for num in src_nums:
            if num not in trans_nums:
                # Allow trailing .0 equivalence only if exact float equal
                try:
                    nval = float(num)
                    if not any(abs(float(tn) - nval) < 1e-9 for tn in trans_nums):
                        errors.append(f"Numeric fidelity error in {sid}: number {num!r} missing from translated_text")
                except ValueError:
                    errors.append(f"Numeric fidelity error in {sid}: number {num!r} missing from translated_text")

        # 7. Citation & Figure/Table index preservation
        for cit in CITATION_NUM_RE.findall(src_exp):
            if cit not in trans:
                errors.append(f"Citation [{cit}] dropped in segment {sid}")
        for m in FIG_TAB_IDX_RE.finditer(src_exp):
            idx_val = m.group(1) or m.group(2)
            if idx_val and idx_val not in trans:
                errors.append(f"Figure/Table/Eq reference index {idx_val!r} dropped in segment {sid}")

        # 8. Negation polarity guard
        if direction == "en->zh" and EN_NEG_RE.search(src_exp):
            if not any(cue in trans for cue in ZH_NEG_CUES):
                errors.append(f"Negation/restriction polarity loss in {sid}: source has negation/qualifier cue but translated_text lacks Chinese negation/qualifier marker")
        elif direction == "zh->en" and any(cue in src_exp for cue in ("未", "不显著", "没有", "并非", "仅当", "除非")):
            t_low = trans.lower()
            if not any(cue in t_low for cue in EN_NEG_CUES):
                errors.append(f"Negation/restriction polarity loss in {sid}: source has Chinese negation/qualifier cue but translated_text lacks English marker")

    missing_sids = sorted(set(expected_segs) - seen_sids)
    if missing_sids and status in ("success", "partial"):
        errors.append(f"Missing segments from bilingual_segments: {missing_sids}")

    # 9. Unreadable pages honesty check
    uncertainties = res.get("uncertainties", [])
    if work.get("unreadable_pages") and status == "success" and not uncertainties:
        errors.append("Workorder flagged unreadable_pages but status='success' with empty uncertainties")

    # 10. Evidence non-empty on translated cases
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Reading 03 literature translation bundle.")
    parser.add_argument("--case-json", type=Path, required=True)
    parser.add_argument("--workorder-json", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    report = validate(args.case_json, args.workorder_json, args.out_dir)
    out_txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(out_txt, encoding="utf-8")
    print(out_txt)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
