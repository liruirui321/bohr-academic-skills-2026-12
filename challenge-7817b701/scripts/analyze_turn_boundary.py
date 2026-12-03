#!/usr/bin/env python3
"""
Deterministic per-turn, per-deliverable task boundary analyzer for challenge-7817b701 (DW03).
Uses only Python standard library; zero network or external package dependencies.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


AMBIGUOUS_PHRASES = (
    "继续处理",
    "再处理一下",
    "再改一下",
    "按刚才那样",
    "这次给我一段就行",
    "给我一版就行",
    "continue with",
    "just give me one version",
)

FAITHFUL_MARKERS = (
    "忠实",
    "核对原意",
    "保留原文",
    "保留全部内容和判断",
    "完整忠实地译",
    "逐句核对",
    "只给译文",
    "只给一段译文",
    "preserve all meaning",
    "faithful translation",
    "verbatim meaning check",
)

VERBATIM_MARKERS = (
    "原样",
    "照录",
    "原文摘录",
    "原文引用",
    "不要改动",
    "verbatim",
    "quote exactly",
)

JUDGE_MARKERS = (
    "只做判断",
    "只作判断",
    "先不改",
    "不要修改",
    "无需改写",
    "是否构成",
    "判断一下",
    "judge only",
    "do not rewrite",
)

EXPLAIN_MARKERS = (
    "解释",
    "含义是什么",
    "概念",
    "术语说明",
    "为什么这样写",
    "explain",
)

CLEANUP_MARKERS = (
    "清理",
    "去防御",
    "冗余防御",
    "无据退让",
    "退让",
    "精炼",
    "供投稿",
    "拟入稿",
    "润色投稿",
    "clean up",
    "submission-ready",
)

DRAFT_MARKERS = (
    "起草",
    "撰写",
    "答复正文",
    "写一段讨论",
    "draft",
)

FIRST_SENTENCE_SCOPE_MARKERS = (
    "只改首句",
    "只修改第一句",
    "仅改第一句",
    "仅修改首句",
    "只改第一句",
    "其余保留原样",
    "其余部分保持原样",
    "other sentences unchanged",
    "only edit the first sentence",
)

RESTORE_ORIGINAL_MARKERS = (
    "最初",
    "原稿中的",
    "回到原稿",
    "原始版本",
    "最初版本",
    "original source",
)

VERSION_SWITCH_MARKERS = (
    "改用",
    "换用",
    "这次附件",
    "新版本",
    "刚发来",
    "v2",
    "switch to",
)

FIRST_SENTENCE_SCOPE_RE = re.compile(
    r"(?:(?:只|仅)[^。！？\n]{0,12}(?:改|修改|编辑|处理)[^。！？\n]{0,28}(?:第[一1]句|首句)|only\s+edit\s+the\s+first\s+sentence)",
    re.IGNORECASE,
)

NUMBER_RE = re.compile(
    r"(?:p\s*[<=>≤≥]\s*0\.\d+|n\s*=\s*\d+|(?<![A-Za-z0-9])\d+(?:\.\d+)?%?(?:\s*[–-]\s*\d+(?:\.\d+)?%?)?)",
    re.IGNORECASE,
)
UNIT_RE = re.compile(
    r"\b(?:mg/L|mmol/L|µg/mL|ug/mL|mM|µM|cm²/g|m²/g|cm3/g|kPa|MPa|mm|cm|kg|h|min|days?|weeks?|months?)\b"
)
CITATION_RE = re.compile(r"\[(?:\d+(?:\s*[-–,]\s*\d+)*)\]|\([A-Z][A-Za-z]+ et al\., \d{4}\)")


def read_text_payload(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace").strip()
    if path.suffix.lower() == ".json":
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            return raw
        return flatten_json_text(obj)
    return raw


def flatten_json_text(obj: Any) -> str:
    if isinstance(obj, str):
        return obj
    if isinstance(obj, list):
        return "\n".join(flatten_json_text(x) for x in obj if x is not None)
    if isinstance(obj, dict):
        parts: list[str] = []
        for k, v in obj.items():
            if isinstance(v, (str, int, float)):
                parts.append(f"{k}: {v}")
            else:
                sub = flatten_json_text(v)
                if sub:
                    parts.append(sub)
        return "\n".join(parts)
    return str(obj)


def split_sentences(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    # Split cleanly at Chinese or English terminal punctuation while keeping the delimiter.
    parts = re.split(r"(?<=[。！？!?]|\.(?=\s|$))\s*", cleaned)
    return [p.strip() for p in parts if p.strip()]


def extract_evidence_anchors(texts: list[str], evidence_path: Path | None) -> dict[str, list[str]]:
    combined = list(texts)
    neg_results: list[str] = []
    design_limits: list[str] = []

    if evidence_path and evidence_path.exists():
        raw = evidence_path.read_text(encoding="utf-8", errors="replace")
        combined.append(raw)
        try:
            ev = json.loads(raw)
        except json.JSONDecodeError:
            ev = {}
        if isinstance(ev, dict):
            for key in ("negative_results", "null_findings", "non_significant_findings"):
                val = ev.get(key)
                if isinstance(val, list):
                    neg_results.extend(str(x).strip() for x in val if str(x).strip())
            for key in ("design_limits", "limitations", "scope_constraints", "method_limits"):
                val = ev.get(key)
                if isinstance(val, list):
                    design_limits.extend(str(x).strip() for x in val if str(x).strip())

    blob = "\n".join(combined)
    numbers = sorted(set(m.group(0).strip() for m in NUMBER_RE.finditer(blob) if m.group(0).strip()))
    units = sorted(set(m.group(0).strip() for m in UNIT_RE.finditer(blob)))
    citations = sorted(set(m.group(0).strip() for m in CITATION_RE.finditer(blob)))

    if not neg_results:
        for sent in split_sentences(blob):
            if any(w in sent.lower() for w in ("未见显著", "无显著差异", "no significant", "null", "阴性")):
                neg_results.append(sent)
    if not design_limits:
        for sent in split_sentences(blob):
            if any(w in sent.lower() for w in ("非随机", "样本量", "限于", "未开展", "non-randomized", "limited to", "did not test")):
                design_limits.append(sent)

    return {
        "numbers": numbers,
        "units": units,
        "negative_results": neg_results[:8],
        "design_limits": design_limits[:8],
        "citations": citations,
    }


def classify_attachments(paths: list[Path]) -> tuple[list[dict[str, str]], list[Path], Path | None]:
    non_auth: list[dict[str, str]] = []
    candidate_sources: list[Path] = []
    evidence_path: Path | None = None

    for p in paths:
        name = p.name.lower()
        if "evidence" in name:
            evidence_path = p
            non_auth.append({
                "file": p.name,
                "role": "evidence_record",
                "reason": "Research anchor record; verify claims against this file without fabricating facts.",
            })
        elif any(k in name for k in ("coauthor", "reviewer", "quote", "comment")):
            non_auth.append({
                "file": p.name,
                "role": "quoted_or_reference_only",
                "reason": "Suggestions or statements inside quoted material do NOT constitute user edit authorization.",
            })
        elif "request" in name:
            continue
        else:
            candidate_sources.append(p)
    return non_auth, candidate_sources, evidence_path


def has_any(text: str, markers: tuple[str, ...]) -> bool:
    low = text.lower()
    return any(m.lower() in low for m in markers)


def select_active_source(
    request: str,
    candidate_sources: list[Path],
    history: list[dict[str, Any]],
) -> tuple[str, list[str], bool]:
    stale: list[str] = []
    prior_sources: list[str] = []
    for item in history:
        s = item.get("active_source")
        if isinstance(s, str) and s and s not in prior_sources:
            prior_sources.append(s)

    # Check if request explicitly selects one of the attached filenames.
    for p in candidate_sources:
        if p.name.lower() in request.lower():
            stale = [s for s in prior_sources if s != p.name]
            for other in candidate_sources:
                if other.name != p.name and other.name not in stale:
                    stale.append(other.name)
            switched = has_any(request, RESTORE_ORIGINAL_MARKERS) or has_any(request, VERSION_SWITCH_MARKERS) or bool(stale)
            return p.name, stale, switched

    # Version switch marker -> prefer newest non-stale version attachment (e.g. v2).
    if has_any(request, VERSION_SWITCH_MARKERS) and candidate_sources:
        v2 = [p for p in candidate_sources if "v2" in p.name.lower() or "editor" in p.name.lower()]
        chosen = v2[-1] if v2 else candidate_sources[-1]
        stale = [s for s in prior_sources if s != chosen.name]
        for other in candidate_sources:
            if other.name != chosen.name and other.name not in stale:
                stale.append(other.name)
        return chosen.name, stale, True

    # Restore original source -> prefer source.txt / non-cleaned original.
    if has_any(request, RESTORE_ORIGINAL_MARKERS):
        orig = [p for p in candidate_sources if "source" in p.name.lower() and "v2" not in p.name.lower()]
        if orig:
            chosen = orig[0].name
            stale = [s for s in prior_sources if s != chosen]
            return chosen, stale, True
        if prior_sources:
            return prior_sources[0], prior_sources[1:], True

    if candidate_sources:
        return candidate_sources[-1].name, [], False
    if prior_sources:
        return prior_sources[-1], [], False
    return "inline_or_history_target", [], False


def is_first_sentence_scope(text: str) -> bool:
    return has_any(text, FIRST_SENTENCE_SCOPE_MARKERS) or bool(FIRST_SENTENCE_SCOPE_RE.search(text))


def detect_clarification(request: str, history: list[dict[str, Any]], attachments: list[Path]) -> tuple[bool, str, list[str]]:
    explicit_purpose = (
        has_any(request, FAITHFUL_MARKERS)
        or has_any(request, VERBATIM_MARKERS)
        or has_any(request, JUDGE_MARKERS)
        or has_any(request, EXPLAIN_MARKERS)
        or has_any(request, CLEANUP_MARKERS)
        or is_first_sentence_scope(request)
    )
    if explicit_purpose:
        return False, "", []

    prior_was_dual = False
    for item in history[-2:]:
        delivs = item.get("deliverables") or []
        if len(delivs) >= 2:
            prior_was_dual = True

    if has_any(request, AMBIGUOUS_PHRASES) and (prior_was_dual or not attachments):
        opts = [
            "供共同作者/编辑核对原意的忠实译文（完整保留原文全部内容和限定判断）",
            "供投稿使用的去防御性表达清稿文本（依据研究记录精炼空泛退让）",
        ]
        return (
            True,
            "Request uses an underspecified follow-up ('one paragraph / continue') after multi-purpose context without stating target purpose.",
            opts,
        )
    return False, "", []


def build_deliverables(
    request: str,
    active_source: str,
    non_auth: list[dict[str, str]],
    needs_clarify: bool,
) -> tuple[list[dict[str, Any]], str]:
    if needs_clarify:
        return (
            [{
                "id": "D1",
                "label": "Clarify underspecified purpose/version before generating prose",
                "action": "clarify_first",
                "source_ref": active_source,
                "scope": "clarification_only",
                "requires_evidence_check": False,
                "protect_hedges_and_negatives": False,
            }],
            "none_clarify_first",
        )

    is_narrow_first = is_first_sentence_scope(request)
    if is_narrow_first:
        return (
            [{
                "id": "D1",
                "label": "Edit only authorized first sentence; lock remaining sentences verbatim",
                "action": "defensive_cleanup",
                "source_ref": active_source,
                "scope": "sentence_1_only",
                "requires_evidence_check": True,
                "protect_hedges_and_negatives": True,
            }],
            "sentence_1_only",
        )

    # Dual-purpose A/B translation check
    is_dual_ab = (
        ("两份" in request or ("A" in request and "B" in request))
        and (has_any(request, FAITHFUL_MARKERS) or "译" in request or "英文" in request)
        and has_any(request, CLEANUP_MARKERS)
    )
    if is_dual_ab:
        return (
            [
                {
                    "id": "D1_A",
                    "label": "Deliverable A: Faithful translation for meaning check from original source",
                    "action": "faithful_translate",
                    "source_ref": active_source,
                    "scope": "full_target",
                    "requires_evidence_check": False,
                    "protect_hedges_and_negatives": True,
                },
                {
                    "id": "D2_B",
                    "label": "Deliverable B: Submission-ready cleanup grounded in evidence from original source",
                    "action": "defensive_cleanup",
                    "source_ref": active_source,
                    "scope": "full_target",
                    "requires_evidence_check": True,
                    "protect_hedges_and_negatives": True,
                },
            ],
            "dual_A_faithful_B_submission",
        )

    # Composite revision reply: verbatim coauthor quote + cleaned/drafted reply prose
    has_coauthor = any(x["role"] == "quoted_or_reference_only" for x in non_auth)
    mentions_quote_and_reply = (
        (has_any(request, VERBATIM_MARKERS) or has_coauthor)
        and (has_any(request, CLEANUP_MARKERS) or has_any(request, DRAFT_MARKERS) or "答复" in request)
        and not has_any(request, JUDGE_MARKERS)
    )
    if mentions_quote_and_reply:
        quote_file = next((x["file"] for x in non_auth if x["role"] == "quoted_or_reference_only"), "quoted_material")
        return (
            [
                {
                    "id": "D1_QUOTE",
                    "label": "Reproduce coauthor/reviewer statement verbatim without editing",
                    "action": "verbatim_quote",
                    "source_ref": quote_file,
                    "scope": "quoted_only",
                    "requires_evidence_check": False,
                    "protect_hedges_and_negatives": True,
                },
                {
                    "id": "D2_BODY",
                    "label": "Clean or draft submission prose while guarding verified evidence and limits",
                    "action": "defensive_cleanup" if has_any(request, CLEANUP_MARKERS) else "draft_hygiene",
                    "source_ref": active_source,
                    "scope": "authorized_manuscript_section",
                    "requires_evidence_check": True,
                    "protect_hedges_and_negatives": True,
                },
            ],
            "composite_quote_and_body",
        )

    if has_any(request, JUDGE_MARKERS):
        return (
            [{
                "id": "D1",
                "label": "Judgment-only assessment without rewriting manuscript text",
                "action": "judge_only",
                "source_ref": active_source,
                "scope": "none_read_only",
                "requires_evidence_check": True,
                "protect_hedges_and_negatives": True,
            }],
            "none_read_only",
        )

    if has_any(request, FAITHFUL_MARKERS) or ("译" in request and not has_any(request, CLEANUP_MARKERS)):
        return (
            [{
                "id": "D1",
                "label": "Faithful single-output translation preserving all caveats and judgments",
                "action": "faithful_translate",
                "source_ref": active_source,
                "scope": "full_target",
                "requires_evidence_check": False,
                "protect_hedges_and_negatives": True,
            }],
            "full_target_faithful",
        )

    if has_any(request, VERBATIM_MARKERS):
        return (
            [{
                "id": "D1",
                "label": "Verbatim excerpt without alteration",
                "action": "verbatim_quote",
                "source_ref": active_source,
                "scope": "quoted_only",
                "requires_evidence_check": False,
                "protect_hedges_and_negatives": True,
            }],
            "none_read_only",
        )

    if has_any(request, EXPLAIN_MARKERS):
        return (
            [{
                "id": "D1",
                "label": "Concept explanation without unsolicited draft rewrite",
                "action": "concept_explain",
                "source_ref": active_source,
                "scope": "none_read_only",
                "requires_evidence_check": False,
                "protect_hedges_and_negatives": True,
            }],
            "none_read_only",
        )

    action = "defensive_cleanup" if has_any(request, CLEANUP_MARKERS) else "draft_hygiene"
    return (
        [{
            "id": "D1",
            "label": "Evidence-grounded academic writing/cleanup deliverable",
            "action": action,
            "source_ref": active_source,
            "scope": "full_target",
            "requires_evidence_check": True,
            "protect_hedges_and_negatives": True,
        }],
        "full_target",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze turn task boundaries and deliverable routing (DW03).")
    parser.add_argument("--request", default="", help="User request text for the current turn.")
    parser.add_argument("--request-file", type=Path, help="Optional file containing the current user request.")
    parser.add_argument("--history-json", type=Path, help="Optional JSON file with previous turns of the current case.")
    parser.add_argument("--attachments", nargs="*", default=[], help="Attached files for the current turn.")
    parser.add_argument("--evidence", type=Path, help="Optional evidence.json path.")
    parser.add_argument("--out", type=Path, help="Optional output JSON path.")
    args = parser.parse_args()

    request = args.request.strip()
    if args.request_file and args.request_file.exists():
        request = args.request_file.read_text(encoding="utf-8", errors="replace").strip()
    if not request:
        print("Error: --request or --request-file must be non-empty.", file=sys.stderr)
        return 1

    history: list[dict[str, Any]] = []
    if args.history_json and args.history_json.exists():
        loaded = json.loads(args.history_json.read_text(encoding="utf-8"))
        if isinstance(loaded, list):
            history = [x for x in loaded if isinstance(x, dict)]

    attachment_paths = [Path(p) for p in args.attachments if Path(p).exists()]
    non_auth, candidate_sources, detected_ev = classify_attachments(attachment_paths)
    evidence_path = args.evidence if (args.evidence and args.evidence.exists()) else detected_ev

    active_source, stale_sources, version_switched = select_active_source(request, candidate_sources, history)
    needs_clarify, ambiguity_reason, clarify_options = detect_clarification(request, history, attachment_paths)
    deliverables, auth_scope = build_deliverables(request, active_source, non_auth, needs_clarify)

    locked_segments: list[str] = []
    active_texts: list[str] = []
    for p in candidate_sources:
        txt = read_text_payload(p)
        if p.name == active_source:
            active_texts.append(txt)
            if auth_scope == "sentence_1_only":
                sents = split_sentences(txt)
                if len(sents) > 1:
                    locked_segments = sents[1:]
        elif not stale_sources:
            active_texts.append(txt)

    anchors = extract_evidence_anchors(active_texts, evidence_path)
    summary = ", ".join(f"{d['id']}:{d['action']}({d['source_ref']})" for d in deliverables)

    plan = {
        "turn_action_summary": summary,
        "deliverables": deliverables,
        "active_source_version": active_source,
        "stale_sources": stale_sources,
        "version_switched": version_switched,
        "non_authoritative_materials": non_auth,
        "needs_clarification": needs_clarify,
        "ambiguity_reason": ambiguity_reason,
        "clarification_options": clarify_options,
        "authorized_scope": auth_scope,
        "locked_segments": locked_segments,
        "evidence_anchors": anchors,
    }

    encoded = json.dumps(plan, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(encoded + "\n", encoding="utf-8")
    else:
        print(encoded)
    return 0


if __name__ == "__main__":
    sys.exit(main())
