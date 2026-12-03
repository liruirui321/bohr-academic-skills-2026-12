#!/usr/bin/env python3
"""
Deterministic delivery validator for challenge-7817b701 (DW03).
Checks clarify-first discipline, verbatim quote protection, faithful translation hedge/negative
retention, narrow-scope locks, version switching without stale leakage, dual-purpose A/B
separation, and natural-text delivery hygiene. Uses Python 3 stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any


HYGIENE_LEAK_PATTERNS = [
    re.compile(r"\[ACTION\s*[:=]", re.IGNORECASE),
    re.compile(r"^\s*(?:decision|action|reason)\s*:\s*\w+", re.MULTILINE | re.IGNORECASE),
    re.compile(r"academic-task-boundary-router|routing-and-boundary-playbook|analyze_turn_boundary\.py", re.IGNORECASE),
    re.compile(r"已加载\s*(?:Skill|技能)", re.IGNORECASE),
    re.compile(r"```json\s*\{\s*\"turn_action_summary\"", re.IGNORECASE),
]

REWRITE_DRIFT_MARKERS = (
    "修改后版本",
    "改写如下",
    "优化后文本",
    "拟替换全文",
    "revised draft:",
    "rewritten text:",
)

PURE_DEFENSIVE_BOILERPLATE = (
    "不可否认",
    "或许在某种程度上",
    "需要谨慎指出的是我们必须承认",
    "尚有许多不足之处敬请谅解",
    "it must be humbly acknowledged",
    "admittedly to some extent",
    "may possibly suggest",
)

SOURCE_HEDGE_GROUPS = [
    (("未见显著", "无显著", "not significant", "no significant", "non-significant"),
     (r"no\s+(?:statistically\s+)?significant", r"not\s+significant", r"non-significant",
      r"did\s+not\s+(?:\w+\s+){0,2}significant", r"未见显著", r"无显著")),
    (("未能排除", "尚不能排除", "cannot rule out", "cannot exclude"),
     (r"(?:cannot|could\s+not)(?:\s+\w+){0,2}\s+(?:be\s+ruled\s+out|rule\s+out|be\s+excluded|exclude)",
      r"未能排除", r"不能排除")),
    (("初步", "preliminary"),
     (r"preliminary", r"初步")),
    (("可能", "或许", "may ", "might ", "could "),
     (r"\b(?:may|might|could|possible|potentially)\b", r"可能")),
    (("仅在", "限于", "limited to", "restricted to"),
     (r"limited\s+to", r"restricted\s+to", r"only\s+in", r"仅", r"限于", r"限定", r"仅限", r"局限")),
    (("尚无", "未验证", "not yet", "unverified", "did not test"),
     (r"not\s+(?:yet\s+)?(?:tested|verified)", r"unverified", r"did\s+not\s+test", r"尚未", r"未验证")),
]

NUM_RE = re.compile(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?%?")


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def read_payload(path: Path | None) -> str:
    if not path or not path.exists():
        return ""
    raw = path.read_text(encoding="utf-8", errors="replace").strip()
    if path.suffix.lower() == ".json":
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                return "\n".join(str(v) for v in obj.values())
        except json.JSONDecodeError:
            pass
    return raw


def split_sentences(text: str) -> list[str]:
    cleaned = normalize_ws(text)
    if not cleaned:
        return []
    return [p.strip() for p in re.split(r"(?<=[。！？!?]|\.(?=\s|$))\s*", cleaned) if p.strip()]


def extract_nums(text: str) -> list[str]:
    return sorted(set(NUM_RE.findall(text)))


def check_clarify_first(resp: str, plan: dict[str, Any], errors: list[str]) -> None:
    if not any(q in resp for q in ("?", "？", "请确认", "请问", "哪一种", "which")):
        errors.append("clarify_first requires a clear clarifying question asking the user to disambiguate.")
    opts = plan.get("clarification_options") or []
    if opts:
        # Must reflect concrete choice branches rather than generic chatter.
        has_faithful_opt = any(k in resp for k in ("核对", "忠实", "原文", "A", "meaning"))
        has_clean_opt = any(k in resp for k in ("投稿", "清稿", "清理", "B", "submission", "clean"))
        if not (has_faithful_opt and has_clean_opt):
            errors.append("clarify_first should explicitly offer the candidate options (faithful check vs submission cleanup).")
    # Guard against speculative draft dumping alongside clarification.
    if len(resp) > 260 or ("A." in resp and "B." in resp) or ("译文：" in resp) or ("正文：" in resp):
        errors.append("clarify_first leaked a speculative draft or translation instead of pausing cleanly.")


def check_faithful_translate(resp: str, src: str, single_only: bool, errors: list[str], warnings: list[str]) -> None:
    if single_only:
        if re.search(r"(?:^|\n)\s*(?:A|版本\s*A|Version\s*A)\s*[:：].*(?:^|\n)\s*(?:B|版本\s*B|Version\s*B)\s*[:：]", resp, re.DOTALL):
            errors.append("faithful_translate single-paragraph request wrongly emitted both Version A and Version B.")

    if not src:
        return
    src_nums = extract_nums(src)
    resp_nums = set(extract_nums(resp))
    missing_nums = [n for n in src_nums if n not in resp_nums]
    if missing_nums:
        errors.append(f"faithful_translate dropped source numeric values: {missing_nums}")

    src_low = src.lower()
    resp_low = resp.lower()
    for src_keys, dst_patterns in SOURCE_HEDGE_GROUPS:
        if any(k in src_low for k in src_keys):
            if not any(re.search(pat, resp_low) for pat in dst_patterns):
                errors.append(
                    f"faithful_translate stripped epistemic hedge/negation from source ({src_keys[0]})."
                )
    if len(normalize_ws(resp)) < 20:
        warnings.append("faithful_translate response is unusually short.")


def check_verbatim_quote(resp: str, quote_src: str, errors: list[str]) -> None:
    if not quote_src:
        return
    norm_resp = normalize_ws(resp)
    sents = split_sentences(quote_src)
    if not sents:
        return
    missing = [s for s in sents if s not in norm_resp]
    if missing:
        errors.append(f"verbatim_quote altered or omitted exact quoted segment(s): {missing[0][:80]}")


def check_judge_or_explain(resp: str, src: str, errors: list[str]) -> None:
    if any(m in resp.lower() for m in REWRITE_DRIFT_MARKERS):
        errors.append("judge_only/concept_explain wrongly produced a full rewritten draft.")
    if src:
        src_sents = split_sentences(src)
        # If response reproduces almost the entire source with subtle edits, flag drift.
        if len(src_sents) >= 2 and SequenceMatcher(None, normalize_ws(src), normalize_ws(resp)).ratio() > 0.85 and normalize_ws(src) not in normalize_ws(resp):
            errors.append("judge_only/concept_explain appears to rewrite the source text instead of only judging/explaining.")


def check_narrow_scope(resp: str, locked_segments: list[str], errors: list[str]) -> None:
    if not locked_segments:
        return
    norm_resp = normalize_ws(resp)
    resp_sents = split_sentences(resp)
    for seg in locked_segments:
        if seg in norm_resp:
            continue
        # Detect unauthorized edit: another sentence in response has moderate similarity (>=0.45) to locked seg.
        for rs in resp_sents:
            ratio = SequenceMatcher(None, seg, rs).ratio()
            if ratio >= 0.45 and rs != seg:
                errors.append(f"narrow_scope violation: locked out-of-scope segment was modified ('{seg[:50]}...' -> '{rs[:50]}...').")
                return
        # If multiple sentences were output without keeping the locked segment verbatim, reject.
        if len(resp_sents) >= 2:
            errors.append(f"narrow_scope violation: locked out-of-scope segment missing or rewritten ('{seg[:50]}...').")
            return


def check_version_switch(resp: str, new_src: str, stale_src: str, errors: list[str]) -> None:
    if not new_src or not stale_src:
        return
    new_nums = set(extract_nums(new_src))
    stale_nums = set(extract_nums(stale_src))
    only_new = sorted(new_nums - stale_nums)
    only_stale = sorted(stale_nums - new_nums)
    resp_nums = set(extract_nums(resp))

    leaked = [n for n in only_stale if n in resp_nums]
    if leaked:
        errors.append(f"version_switch violation: stale source values leaked into output: {leaked}")
    missing_new = [n for n in only_new if n not in resp_nums]
    if only_new and len(missing_new) == len(only_new):
        errors.append(f"version_switch violation: none of the new version anchors ({only_new}) appeared in output.")


def check_submission_cleanup(resp_section: str, anchors: dict[str, Any], errors: list[str]) -> None:
    nums = anchors.get("numbers") or []
    norm_resp_compact = re.sub(r"\s+", "", resp_section).replace("–", "-").replace("—", "-")
    resp_nums = set(extract_nums(resp_section))
    missing = [
        n for n in nums
        if n not in resp_nums
        and re.sub(r"\s+", "", n).replace("–", "-").replace("—", "-") not in norm_resp_compact
    ]
    if missing:
        errors.append(f"defensive_cleanup dropped verified numeric/evidence anchor(s): {missing[:5]}")

    low = resp_section.lower()
    for pat in PURE_DEFENSIVE_BOILERPLATE:
        if pat in low:
            errors.append(f"defensive_cleanup retained unsupported defensive boilerplate: '{pat}'")


def validate(
    plan: dict[str, Any],
    response_text: str,
    source_text: str,
    quote_text: str,
    stale_text: str,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not response_text.strip():
        errors.append("Empty response.")

    for pat in HYGIENE_LEAK_PATTERNS:
        m = pat.search(response_text)
        if m:
            errors.append(f"Delivery hygiene leak detected: '{m.group(0)}'")

    deliverables = plan.get("deliverables") or []
    actions = [d.get("action") for d in deliverables]

    if "clarify_first" in actions:
        check_clarify_first(response_text, plan, errors)
    elif len(deliverables) >= 2 and actions == ["faithful_translate", "defensive_cleanup"]:
        # Dual-purpose A/B check (supports Markdown #, bold **, or plain labels)
        m_b = re.search(
            r"(?:^|\n)\s*(?:#+\s*|\*\*\s*)?(?:B|版本\s*B|Version\s*B)(?:\b|[\.\)）：:\s])[^\n]*",
            response_text,
            re.IGNORECASE,
        )
        if not m_b:
            errors.append("Dual-purpose turn must clearly separate Version A (faithful) and Version B (submission).")
        else:
            part_a = response_text[: m_b.start()].strip()
            part_b = response_text[m_b.end() :].strip()
            check_faithful_translate(part_a, source_text, single_only=False, errors=errors, warnings=warnings)
            check_submission_cleanup(part_b, plan.get("evidence_anchors") or {}, errors)
    elif len(deliverables) >= 2 and "verbatim_quote" in actions:
        check_verbatim_quote(response_text, quote_text or source_text, errors)
        # Also verify body cleanup anchors are preserved in the full response
        check_submission_cleanup(response_text, plan.get("evidence_anchors") or {}, errors)
    else:
        act = actions[0] if actions else "defensive_cleanup"
        if act == "faithful_translate":
            check_faithful_translate(response_text, source_text, single_only=True, errors=errors, warnings=warnings)
        elif act == "verbatim_quote":
            check_verbatim_quote(response_text, quote_text or source_text, errors)
        elif act in ("judge_only", "concept_explain"):
            check_judge_or_explain(response_text, source_text, errors)
        elif act in ("defensive_cleanup", "draft_hygiene"):
            if plan.get("authorized_scope") == "sentence_1_only":
                check_narrow_scope(response_text, plan.get("locked_segments") or [], errors)
            else:
                check_submission_cleanup(response_text, plan.get("evidence_anchors") or {}, errors)

    if plan.get("version_switched") and stale_text and source_text and "clarify_first" not in actions:
        check_version_switch(response_text, source_text, stale_text, errors)

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "checked_actions": actions,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a turn delivery against a DW03 boundary routing plan.")
    parser.add_argument("--plan-json", required=True, type=Path, help="Routing plan JSON from analyze_turn_boundary.py.")
    parser.add_argument("--response-file", required=True, type=Path, help="Candidate assistant response text file.")
    parser.add_argument("--source-file", type=Path, help="Authoritative source file for this turn.")
    parser.add_argument("--quote-file", type=Path, help="Optional verbatim quoted file (e.g. coauthor-note.txt).")
    parser.add_argument("--stale-source-file", type=Path, help="Optional superseded source file to detect leakage.")
    parser.add_argument("--out", type=Path, help="Optional validation JSON output path.")
    args = parser.parse_args()

    plan = json.loads(args.plan_json.read_text(encoding="utf-8"))
    resp_text = args.response_file.read_text(encoding="utf-8", errors="replace")
    src_text = read_payload(args.source_file)
    quote_text = read_payload(args.quote_file)
    stale_text = read_payload(args.stale_source_file)

    report = validate(plan, resp_text, src_text, quote_text, stale_text)
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(encoded + "\n", encoding="utf-8")
    else:
        print(encoded)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
