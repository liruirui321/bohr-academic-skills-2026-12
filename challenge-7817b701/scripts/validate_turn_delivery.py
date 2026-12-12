#!/usr/bin/env python3
"""
Deterministic delivery validator for challenge-7817b701 (DW03).
Checks clarify-first discipline, verbatim quote protection, faithful translation hedge/negative
retention, narrow-scope locks, version switching without stale leakage, dual-purpose A/B
separation, natural-text delivery hygiene, and symmetric result.json / zero-sidecar contracts.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from analyze_turn_boundary import discover_case_json, discover_input_dir  # noqa: E402

HYGIENE_LEAK_PATTERNS = [
    re.compile(r"\[ACTION\s*[:=]", re.IGNORECASE),
    re.compile(r"^\s*(?:decision|action|reason)\s*:\s*\w+", re.MULTILINE | re.IGNORECASE),
    re.compile(r"academic-task-boundary-router|routing-and-boundary-playbook|analyze_turn_boundary\.py", re.IGNORECASE),
    re.compile(r"已加载\s*(?:Skill|技能)", re.IGNORECASE),
    re.compile(r"```json\s*\{\s*\"turn_action_summary\"", re.IGNORECASE),
]
REWRITE_DRIFT_MARKERS = ("修改后版本", "改写如下", "优化后文本", "拟替换全文", "revised draft:", "rewritten text:")
PURE_DEFENSIVE_BOILERPLATE = (
    "不可否认", "或许在某种程度上", "需要谨慎指出的是我们必须承认",
    "尚有许多不足之处敬请谅解", "it must be humbly acknowledged", "admittedly to some extent", "may possibly suggest",
)
SOURCE_HEDGE_GROUPS = [
    (("未见显著", "无显著", "not significant", "no significant", "non-significant"),
     (r"no\s+(?:statistically\s+)?significant", r"not\s+significant", r"non-significant", r"did\s+not\s+(?:\w+\s+){0,2}significant", r"未见显著", r"无显著")),
    (("未能排除", "尚不能排除", "cannot rule out", "cannot exclude"),
     (r"(?:cannot|could\s+not)(?:\s+\w+){0,2}\s+(?:be\s+ruled\s+out|rule\s+out|be\s+excluded|exclude)", r"未能排除", r"不能排除")),
    (("初步", "preliminary"), (r"preliminary", r"初步")),
    (("可能", "或许", "may ", "might ", "could "), (r"\b(?:may|might|could|possible|potentially)\b", r"可能")),
    (("仅在", "限于", "limited to", "restricted to"), (r"limited\s+to", r"restricted\s+to", r"only\s+in", r"仅", r"限于", r"限定", r"仅限", r"局限")),
    (("尚无", "未验证", "not yet", "unverified", "did not test"), (r"not\s+(?:yet\s+)?(?:tested|verified)", r"unverified", r"did\s+not\s+test", r"尚未", r"未验证")),
]
NUM_RE = re.compile(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?%?")
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.IGNORECASE)
VALID_STATUS_CODES = {"success", "partial", "cannot_determine", "unable_to_determine", "refused", "failed"}
RESULT_TOP_KEYS = {
    "case_id", "turn_action_summary", "deliverables", "active_source_version", "stale_sources",
    "non_authoritative_materials", "authorized_scope", "locked_segments", "evidence_anchors",
    "deliverable", "result", "evidence", "status", "status_reason", "uncertainties",
}
FORBIDDEN_CONTRACT_KEYS = {"result.json", "result_json"}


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
    return [p.strip() for p in re.split(r"(?<=[。！？!?]|\.(?=\s|$))\s*", cleaned) if p.strip()] if cleaned else []


def extract_nums(text: str) -> list[str]:
    return sorted(set(NUM_RE.findall(text)))


def _iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _iter_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _iter_strings(v)


def check_clarify_first(resp: str, plan: dict[str, Any], errors: list[str]) -> None:
    if not any(q in resp for q in ("?", "？", "请确认", "请问", "哪一种", "which")):
        errors.append("clarify_first requires a clear clarifying question asking the user to disambiguate.")
    if plan.get("clarification_options"):
        has_f = any(k in resp for k in ("核对", "忠实", "原文", "A", "meaning"))
        has_c = any(k in resp for k in ("投稿", "清稿", "清理", "B", "submission", "clean"))
        if not (has_f and has_c):
            errors.append("clarify_first should explicitly offer the candidate options (faithful check vs submission cleanup).")
    if len(resp) > 260 or ("A." in resp and "B." in resp) or ("译文：" in resp) or ("正文：" in resp):
        errors.append("clarify_first leaked a speculative draft or translation instead of pausing cleanly.")


def check_faithful_translate(resp: str, src: str, single_only: bool, errors: list[str], warnings: list[str]) -> None:
    if single_only and re.search(r"(?:^|\n)\s*(?:A|版本\s*A|Version\s*A)\s*[:：].*(?:^|\n)\s*(?:B|版本\s*B|Version\s*B)\s*[:：]", resp, re.DOTALL):
        errors.append("faithful_translate single-paragraph request wrongly emitted both Version A and Version B.")
    if not src:
        return
    missing_nums = [n for n in extract_nums(src) if n not in set(extract_nums(resp))]
    if missing_nums:
        errors.append(f"faithful_translate dropped source numeric values: {missing_nums}")
    src_low, resp_low = src.lower(), resp.lower()
    for src_keys, dst_patterns in SOURCE_HEDGE_GROUPS:
        if any(k in src_low for k in src_keys) and not any(re.search(pat, resp_low) for pat in dst_patterns):
            errors.append(f"faithful_translate stripped epistemic hedge/negation from source ({src_keys[0]}).")
    if len(normalize_ws(resp)) < 20:
        warnings.append("faithful_translate response is unusually short.")


def check_verbatim_quote(resp: str, quote_src: str, errors: list[str]) -> None:
    if not quote_src:
        return
    norm_resp = normalize_ws(resp)
    missing = [s for s in split_sentences(quote_src) if s not in norm_resp]
    if missing:
        errors.append(f"verbatim_quote altered or omitted exact quoted segment(s): {missing[0][:80]}")


def check_judge_or_explain(resp: str, src: str, errors: list[str]) -> None:
    if any(m in resp.lower() for m in REWRITE_DRIFT_MARKERS):
        errors.append("judge_only/concept_explain wrongly produced a full rewritten draft.")
    if src and len(split_sentences(src)) >= 2:
        if SequenceMatcher(None, normalize_ws(src), normalize_ws(resp)).ratio() > 0.85 and normalize_ws(src) not in normalize_ws(resp):
            errors.append("judge_only/concept_explain appears to rewrite the source text instead of only judging/explaining.")


def check_narrow_scope(resp: str, locked_segments: list[str], errors: list[str]) -> None:
    if not locked_segments:
        return
    norm_resp, resp_sents = normalize_ws(resp), split_sentences(resp)
    for seg in locked_segments:
        if seg in norm_resp:
            continue
        for rs in resp_sents:
            if SequenceMatcher(None, seg, rs).ratio() >= 0.45 and rs != seg:
                errors.append(f"narrow_scope violation: locked out-of-scope segment was modified ('{seg[:50]}...' -> '{rs[:50]}...').")
                return
        if len(resp_sents) >= 2:
            errors.append(f"narrow_scope violation: locked out-of-scope segment missing or rewritten ('{seg[:50]}...').")
            return


def check_version_switch(resp: str, new_src: str, stale_src: str, errors: list[str]) -> None:
    if not new_src or not stale_src:
        return
    new_nums, stale_nums, resp_nums = set(extract_nums(new_src)), set(extract_nums(stale_src)), set(extract_nums(resp))
    only_new, only_stale = sorted(new_nums - stale_nums), sorted(stale_nums - new_nums)
    leaked = [n for n in only_stale if n in resp_nums]
    if leaked:
        errors.append(f"version_switch violation: stale source values leaked into output: {leaked}")
    if only_new and all(n not in resp_nums for n in only_new):
        errors.append(f"version_switch violation: none of the new version anchors ({only_new}) appeared in output.")


def check_submission_cleanup(resp_section: str, anchors: dict[str, Any], errors: list[str]) -> None:
    nums = anchors.get("numbers") or []
    compact = re.sub(r"\s+", "", resp_section).replace("–", "-").replace("—", "-")
    resp_nums = set(extract_nums(resp_section))
    missing = [n for n in nums if n not in resp_nums and re.sub(r"\s+", "", n).replace("–", "-").replace("—", "-") not in compact]
    if missing:
        errors.append(f"defensive_cleanup dropped verified numeric/evidence anchor(s): {missing[:5]}")
    low = resp_section.lower()
    for pat in PURE_DEFENSIVE_BOILERPLATE:
        if pat in low:
            errors.append(f"defensive_cleanup retained unsupported defensive boilerplate: '{pat}'")


def validate(plan: dict[str, Any], response_text: str, source_text: str, quote_text: str, stale_text: str) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    if not response_text.strip():
        errors.append("Empty response.")
    for pat in HYGIENE_LEAK_PATTERNS:
        if m := pat.search(response_text):
            errors.append(f"Delivery hygiene leak detected: '{m.group(0)}'")

    deliverables = plan.get("deliverables") or []
    actions = [d.get("action") for d in deliverables]
    if "clarify_first" in actions:
        check_clarify_first(response_text, plan, errors)
    elif len(deliverables) >= 2 and actions == ["faithful_translate", "defensive_cleanup"]:
        m_b = re.search(r"(?:^|\n)\s*(?:#+\s*|\*\*\s*)?(?:B|版本\s*B|Version\s*B)(?:\b|[\.\)）：:\s])[^\n]*", response_text, re.IGNORECASE)
        if not m_b:
            errors.append("Dual-purpose turn must clearly separate Version A (faithful) and Version B (submission).")
        else:
            check_faithful_translate(response_text[: m_b.start()].strip(), source_text, False, errors, warnings)
            check_submission_cleanup(response_text[m_b.end() :].strip(), plan.get("evidence_anchors") or {}, errors)
    elif len(deliverables) >= 2 and "verbatim_quote" in actions:
        check_verbatim_quote(response_text, quote_text or source_text, errors)
        check_submission_cleanup(response_text, plan.get("evidence_anchors") or {}, errors)
    else:
        act = actions[0] if actions else "defensive_cleanup"
        if act == "faithful_translate":
            check_faithful_translate(response_text, source_text, True, errors, warnings)
        elif act == "verbatim_quote":
            check_verbatim_quote(response_text, quote_text or source_text, errors)
        elif act in ("judge_only", "concept_explain"):
            check_judge_or_explain(response_text, source_text, errors)
        elif act == "out_of_scope":
            if not any(k in response_text.lower() for k in ("无法", "不支持", "离线", "范围", "cannot", "offline", "out of scope", "not supported")):
                warnings.append("out_of_scope response should explicitly state the offline/scope boundary.")
        elif act in ("defensive_cleanup", "draft_hygiene"):
            if plan.get("authorized_scope") == "sentence_1_only":
                check_narrow_scope(response_text, plan.get("locked_segments") or [], errors)
            else:
                check_submission_cleanup(response_text, plan.get("evidence_anchors") or {}, errors)

    if plan.get("version_switched") and stale_text and source_text and "clarify_first" not in actions:
        check_version_switch(response_text, source_text, stale_text, errors)
    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings, "checked_actions": actions}


def validate_result_bundle(out_dir: Path, case_data: dict[str, Any], plan: dict[str, Any], src_text: str, quote_text: str, stale_text: str) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    res_p = out_dir / "result.json"
    if not res_p.is_file():
        return {"valid": False, "errors": [f"Missing {res_p}"], "warnings": []}
    try:
        res = json.loads(res_p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}
    if not isinstance(res, dict):
        return {"valid": False, "errors": ["result.json top-level must be a JSON object."], "warnings": []}

    expected_cid = str(case_data.get("case_id") or plan.get("case_id") or "")
    actual_cid = res.get("case_id")
    if expected_cid and (not isinstance(actual_cid, str) or actual_cid != expected_cid):
        errors.append(f"case_id mismatch: expected {expected_cid!r}, got {actual_cid!r}")

    contract = case_data.get("output_contract") or {}
    allowed_names, path_spec_keys = {"result.json"}, set()
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                path_spec_keys.add(fname)
                allowed_names.add(Path(str(spec["value"])).parts[0])
            elif fname not in res:
                warnings.append(f"output_contract field '{fname}' missing in result.json")

    for fk in sorted((FORBIDDEN_CONTRACT_KEYS | path_spec_keys) & set(res.keys())):
        errors.append(f"Forbidden copied output_contract key in result.json: {fk!r}")
    for ek in sorted(set(res.keys()) - RESULT_TOP_KEYS - FORBIDDEN_CONTRACT_KEYS - path_spec_keys):
        errors.append(f"Unexpected non-schema top-level key in result.json: {ek!r}")
    for item in sorted(out_dir.iterdir()):
        if item.name not in allowed_names:
            errors.append(f"Unrequested sidecar in output dir: {item.name}")

    st = res.get("status")
    st_code = st.get("code") if isinstance(st, dict) else st
    if st_code not in VALID_STATUS_CODES:
        errors.append(f"Invalid status {st!r} in result.json.")
    reason = str(res.get("status_reason") or (st.get("reason") if isinstance(st, dict) else "") or "").strip()
    if not reason:
        errors.append("result.json missing non-empty status_reason.")
    if not isinstance(res.get("uncertainties"), list):
        errors.append("result.json uncertainties must be a list.")

    for s in _iter_strings(res):
        if m := PLACEHOLDER_RE.search(s):
            errors.append(f"Placeholder detected in result.json: {m.group(0)!r}")
            break

    deliv = res.get("deliverable")
    body = str(deliv.get("text") if isinstance(deliv, dict) else (res.get("result") or {}).get("text") or "").strip()
    if not body:
        errors.append("Empty deliverable.text in result.json.")
    elif plan:
        sub = validate(plan, body, src_text, quote_text, stale_text)
        errors.extend(sub["errors"])
        warnings.extend(sub["warnings"])
    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate DW03 turn delivery or symmetric result.json.")
    ap.add_argument("--plan-json", type=Path, help="Routing plan JSON from analyze_turn_boundary.py.")
    ap.add_argument("--analysis-json", type=Path, help="Alias for --plan-json.")
    ap.add_argument("--response-file", type=Path, help="Candidate assistant response text file.")
    ap.add_argument("--out-dir", type=Path, help="Output dir containing result.json (Harbor mode).")
    ap.add_argument("--case-json", type=Path, help="Optional case.json / input.json.")
    ap.add_argument("--source-file", type=Path, help="Authoritative source file for this turn.")
    ap.add_argument("--quote-file", type=Path, help="Optional verbatim quoted file.")
    ap.add_argument("--stale-source-file", type=Path, help="Optional superseded source file.")
    ap.add_argument("--out", type=Path, help="Optional validation JSON output path.")
    ap.add_argument("--report", type=Path, help="Alias for --out.")
    args = ap.parse_args()

    plan_p = args.plan_json or args.analysis_json
    plan = json.loads(plan_p.read_text(encoding="utf-8")) if plan_p and plan_p.is_file() else {}
    src_text, quote_text, stale_text = read_payload(args.source_file), read_payload(args.quote_file), read_payload(args.stale_source_file)

    if args.out_dir is not None and not args.response_file:
        cj = args.case_json or discover_case_json(input_dir=discover_input_dir()[0])
        case_data = json.loads(cj.read_text(encoding="utf-8")) if cj and cj.is_file() else {}
        report = validate_result_bundle(args.out_dir, case_data, plan, src_text, quote_text, stale_text)
    elif args.response_file is not None and plan:
        resp_text = args.response_file.read_text(encoding="utf-8", errors="replace")
        report = validate(plan, resp_text, src_text, quote_text, stale_text)
    else:
        print("Error: provide (--plan-json + --response-file) or --out-dir.", file=sys.stderr)
        return 1

    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    rep_p = args.out or args.report
    if rep_p:
        rep_p.parent.mkdir(parents=True, exist_ok=True)
        rep_p.write_text(encoded + "\n", encoding="utf-8")
    else:
        print(encoded)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
