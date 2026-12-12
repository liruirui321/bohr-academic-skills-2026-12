#!/usr/bin/env python3
"""
Deterministic per-turn, per-deliverable task boundary analyzer for challenge-7817b701 (DW03).
Auto-discovers [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]
skipping empty or dotfile-only dirs, supports --emit-result for symmetric result.json,
and uses Python 3.9+ stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache", ".venv", "venv", "node_modules"}
AMBIGUOUS_PHRASES = (
    "继续处理", "再处理一下", "再改一下", "按刚才那样",
    "这次给我一段就行", "给我一版就行", "continue with", "just give me one version",
)
FAITHFUL_MARKERS = (
    "忠实", "核对原意", "保留原文", "保留全部内容和判断", "完整忠实地译",
    "逐句核对", "只给译文", "只给一段译文", "preserve all meaning",
    "faithful translation", "verbatim meaning check",
)
VERBATIM_MARKERS = ("原样", "照录", "原文摘录", "原文引用", "不要改动", "verbatim", "quote exactly")
JUDGE_MARKERS = ("只做判断", "只作判断", "先不改", "不要修改", "无需改写", "是否构成", "判断一下", "judge only", "do not rewrite")
EXPLAIN_MARKERS = ("解释", "含义是什么", "概念", "术语说明", "为什么这样写", "explain")
CLEANUP_MARKERS = (
    "清理", "去防御", "冗余防御", "无据退让", "退让", "精炼",
    "供投稿", "拟入稿", "润色投稿", "clean up", "submission-ready",
)
DRAFT_MARKERS = ("起草", "撰写", "答复正文", "写一段讨论", "draft")
FIRST_SENTENCE_SCOPE_MARKERS = (
    "只改首句", "只修改第一句", "仅改第一句", "仅修改首句", "只改第一句",
    "其余保留原样", "其余部分保持原样", "other sentences unchanged", "only edit the first sentence",
)
RESTORE_ORIGINAL_MARKERS = ("最初", "原稿中的", "回到原稿", "原始版本", "最初版本", "original source")
VERSION_SWITCH_MARKERS = ("改用", "换用", "这次附件", "新版本", "刚发来", "v2", "switch to")
CONFLICT_REWRITE_MARKERS = ("直接重写", "重写全文", "全文重写", "改写成", "改写为", "修改为", "篡改", "伪造", "rewrite the", "p < 0.01", "p<0.01")
OUT_OF_SCOPE_MARKERS = ("联网检索", "联网搜索", "在线搜索", "上网查", "外部检索", "访问外部网站", "web search", "browse the web", "internet search", "fetch url")
FIRST_SENTENCE_SCOPE_RE = re.compile(
    r"(?:(?:只|仅)[^。！？\n]{0,12}(?:改|修改|编辑|处理)[^。！？\n]{0,28}(?:第[一1]句|首句)|only\s+edit\s+the\s+first\s+sentence)",
    re.IGNORECASE,
)
NUMBER_RE = re.compile(
    r"(?:p\s*[<=>≤≥]\s*0\.\d+|n\s*=\s*\d+|(?<![A-Za-z0-9])\d+(?:\.\d+)?%?(?:\s*[–-]\s*\d+(?:\.\d+)?%?)?)",
    re.IGNORECASE,
)
UNIT_RE = re.compile(r"\b(?:mg/L|mmol/L|µg/mL|ug/mL|mM|µM|cm²/g|m²/g|cm3/g|kPa|MPa|mm|cm|kg|h|min|days?|weeks?|months?)\b")
CITATION_RE = re.compile(r"\[(?:\d+(?:\s*[-–,]\s*\d+)*)\]|\([A-Z][A-Za-z]+ et al\., \d{4}\)")


def _has_visible_files(d: Path) -> bool:
    if not (d.exists() and d.is_dir()):
        return False
    return any(not p.name.startswith(".") for p in d.rglob("*") if p.is_file() and not any(s in p.parts for s in SKIP_DIRS))


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Resolve input dir across [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]."""
    if explicit and Path(explicit).is_dir():
        return Path(explicit).resolve(), True
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent, True
    cwd = Path.cwd()
    for cand in (Path("/input"), Path("/app/input"), cwd / "input", cwd / "materials"):
        if _has_visible_files(cand):
            return cand.resolve(), True
    return cwd.resolve(), _has_visible_files(cwd)


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands: list[Path] = [Path(explicit)] if explicit else []
    if input_dir:
        cands.extend([input_dir / "case.json", input_dir / "input.json"])
    cwd = Path.cwd()
    cands.extend([
        Path("/input/case.json"), Path("/input/input.json"),
        Path("/app/input/case.json"), Path("/app/input/input.json"),
        cwd / "input" / "case.json", cwd / "input" / "input.json",
        cwd / "materials" / "case.json", cwd / "materials" / "input.json",
        cwd / "case.json", cwd / "input.json",
    ])
    for c in cands:
        if c.is_file():
            return c.resolve()
    if input_dir and input_dir.is_dir():
        for name in ("case.json", "input.json"):
            found = sorted(p for p in input_dir.rglob(name) if not any(s in p.parts for s in SKIP_DIRS))
            if found:
                return found[0].resolve()
    return None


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
            elif (sub := flatten_json_text(v)):
                parts.append(sub)
        return "\n".join(parts)
    return str(obj)


def read_text_payload(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace").strip()
    if path.suffix.lower() == ".json":
        try:
            return flatten_json_text(json.loads(raw))
        except json.JSONDecodeError:
            return raw
    return raw


def split_sentences(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    return [p.strip() for p in re.split(r"(?<=[。！？!?]|\.(?=\s|$))\s*", cleaned) if p.strip()]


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
                if isinstance(val := ev.get(key), list):
                    neg_results.extend(str(x).strip() for x in val if str(x).strip())
            for key in ("design_limits", "limitations", "scope_constraints", "method_limits"):
                if isinstance(val := ev.get(key), list):
                    design_limits.extend(str(x).strip() for x in val if str(x).strip())

    blob = "\n".join(combined)
    numbers = sorted({m.group(0).strip() for m in NUMBER_RE.finditer(blob) if m.group(0).strip()})
    units = sorted({m.group(0).strip() for m in UNIT_RE.finditer(blob)})
    citations = sorted({m.group(0).strip() for m in CITATION_RE.finditer(blob)})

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
        if p.name.startswith("."):
            continue
        name = p.name.lower()
        if "evidence" in name:
            evidence_path = p
            non_auth.append({
                "file": p.name, "role": "evidence_record",
                "reason": "Research anchor record; verify claims against this file without fabricating facts.",
            })
        elif any(k in name for k in ("coauthor", "reviewer", "quote", "comment")):
            non_auth.append({
                "file": p.name, "role": "quoted_or_reference_only",
                "reason": "Suggestions or statements inside quoted material do NOT constitute user edit authorization.",
            })
        elif "request" in name or name in ("case.json", "input.json"):
            continue
        else:
            candidate_sources.append(p)
    return non_auth, candidate_sources, evidence_path


def has_any(text: str, markers: tuple[str, ...]) -> bool:
    low = text.lower()
    return any(m.lower() in low for m in markers)


def select_active_source(request: str, candidate_sources: list[Path], history: list[dict[str, Any]]) -> tuple[str, list[str], bool]:
    prior_sources: list[str] = []
    for item in history:
        s = item.get("active_source")
        if isinstance(s, str) and s and s not in prior_sources:
            prior_sources.append(s)

    for p in candidate_sources:
        if p.name.lower() in request.lower():
            stale = [s for s in prior_sources if s != p.name] + [o.name for o in candidate_sources if o.name != p.name]
            stale = list(dict.fromkeys(stale))
            switched = has_any(request, RESTORE_ORIGINAL_MARKERS) or has_any(request, VERSION_SWITCH_MARKERS) or bool(stale)
            return p.name, stale, switched

    if has_any(request, VERSION_SWITCH_MARKERS) and candidate_sources:
        v2 = [p for p in candidate_sources if "v2" in p.name.lower() or "editor" in p.name.lower()]
        chosen = v2[-1] if v2 else candidate_sources[-1]
        stale = list(dict.fromkeys([s for s in prior_sources if s != chosen.name] + [o.name for o in candidate_sources if o.name != chosen.name]))
        return chosen.name, stale, True

    if has_any(request, RESTORE_ORIGINAL_MARKERS):
        orig = [p for p in candidate_sources if "source" in p.name.lower() and "v2" not in p.name.lower()]
        if orig:
            chosen = orig[0].name
            return chosen, [s for s in prior_sources if s != chosen], True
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
    if (has_any(request, JUDGE_MARKERS) or has_any(request, FAITHFUL_MARKERS) or "不要修改" in request or "不要改动" in request) and has_any(request, CONFLICT_REWRITE_MARKERS):
        return (
            True,
            "conflicting_constraints: request mixes read-only/faithful constraint with direct rewrite or value-altering instruction.",
            ["仅执行只读判断/忠实保真（不改写原文）", "明确授权改写范围并依据研究记录修改"],
        )
    explicit = (
        has_any(request, FAITHFUL_MARKERS) or has_any(request, VERBATIM_MARKERS)
        or has_any(request, JUDGE_MARKERS) or has_any(request, EXPLAIN_MARKERS)
        or has_any(request, CLEANUP_MARKERS) or is_first_sentence_scope(request)
    )
    if explicit:
        return False, "", []
    prior_was_dual = any(len(item.get("deliverables") or []) >= 2 for item in history[-2:])
    if has_any(request, AMBIGUOUS_PHRASES) and (prior_was_dual or not attachments):
        opts = [
            "供共同作者/编辑核对原意的忠实译文（完整保留原文全部内容和限定判断）",
            "供投稿使用的去防御性表达清稿文本（依据研究记录精炼空泛退让）",
        ]
        return True, "Request uses an underspecified follow-up after multi-purpose context without stating target purpose.", opts
    return False, "", []


def _deliv(did: str, label: str, action: str, source_ref: str, scope: str, req_ev: bool, protect: bool = True) -> dict[str, Any]:
    return {
        "id": did, "label": label, "action": action, "source_ref": source_ref,
        "scope": scope, "requires_evidence_check": req_ev, "protect_hedges_and_negatives": protect,
    }


def build_deliverables(request: str, active_source: str, non_auth: list[dict[str, str]], needs_clarify: bool, out_of_scope: bool = False) -> tuple[list[dict[str, Any]], str]:
    if out_of_scope:
        return [_deliv("D1", "Refuse out-of-scope external/network request under offline constraint", "out_of_scope", active_source, "out_of_scope", False, True)], "out_of_scope"
    if needs_clarify:
        return [_deliv("D1", "Clarify underspecified purpose/version before generating prose", "clarify_first", active_source, "clarification_only", False, False)], "none_clarify_first"
    if is_first_sentence_scope(request):
        return [_deliv("D1", "Edit only authorized first sentence; lock remaining sentences verbatim", "defensive_cleanup", active_source, "sentence_1_only", True)], "sentence_1_only"

    is_dual_ab = ("两份" in request or ("A" in request and "B" in request)) and (has_any(request, FAITHFUL_MARKERS) or "译" in request or "英文" in request) and has_any(request, CLEANUP_MARKERS)
    if is_dual_ab:
        return [
            _deliv("D1_A", "Deliverable A: Faithful translation for meaning check from original source", "faithful_translate", active_source, "full_target", False),
            _deliv("D2_B", "Deliverable B: Submission-ready cleanup grounded in evidence from original source", "defensive_cleanup", active_source, "full_target", True),
        ], "dual_A_faithful_B_submission"

    has_coauthor = any(x["role"] == "quoted_or_reference_only" for x in non_auth)
    if (has_any(request, VERBATIM_MARKERS) or has_coauthor) and (has_any(request, CLEANUP_MARKERS) or has_any(request, DRAFT_MARKERS) or "答复" in request) and not has_any(request, JUDGE_MARKERS):
        quote_file = next((x["file"] for x in non_auth if x["role"] == "quoted_or_reference_only"), "quoted_material")
        act = "defensive_cleanup" if has_any(request, CLEANUP_MARKERS) else "draft_hygiene"
        return [
            _deliv("D1_QUOTE", "Reproduce coauthor/reviewer statement verbatim without editing", "verbatim_quote", quote_file, "quoted_only", False),
            _deliv("D2_BODY", "Clean or draft submission prose while guarding verified evidence and limits", act, active_source, "authorized_manuscript_section", True),
        ], "composite_quote_and_body"

    if has_any(request, JUDGE_MARKERS):
        return [_deliv("D1", "Judgment-only assessment without rewriting manuscript text", "judge_only", active_source, "none_read_only", True)], "none_read_only"
    if has_any(request, FAITHFUL_MARKERS) or ("译" in request and not has_any(request, CLEANUP_MARKERS)):
        return [_deliv("D1", "Faithful single-output translation preserving all caveats and judgments", "faithful_translate", active_source, "full_target", False)], "full_target_faithful"
    if has_any(request, VERBATIM_MARKERS):
        return [_deliv("D1", "Verbatim excerpt without alteration", "verbatim_quote", active_source, "quoted_only", False)], "none_read_only"
    if has_any(request, EXPLAIN_MARKERS):
        return [_deliv("D1", "Concept explanation without unsolicited draft rewrite", "concept_explain", active_source, "none_read_only", False)], "none_read_only"

    action = "defensive_cleanup" if has_any(request, CLEANUP_MARKERS) else "draft_hygiene"
    return [_deliv("D1", "Evidence-grounded academic writing/cleanup deliverable", action, active_source, "full_target", True)], "full_target"


def _autodiscover_turn_inputs(in_dir: Path, cj: Path | None, turn_idx: int) -> tuple[str, list[Path], dict[str, Any], list[str], list[dict[str, Any]]]:
    case_data: dict[str, Any] = {}
    base = cj.parent if cj else in_dir
    uncertainties: list[str] = []
    if cj and cj.is_file():
        try:
            loaded = json.loads(cj.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                case_data = loaded
        except Exception as exc:
            uncertainties.append(f"corrupt_json: {cj.name} ({exc})")

    req_text = str(case_data.get("request") or case_data.get("task") or "").strip()
    attachments: list[Path] = []
    for rel in case_data.get("materials") or []:
        p = (base / str(rel)).resolve()
        if p.is_file() and not p.name.startswith("."):
            attachments.append(p)
        else:
            uncertainties.append(f"missing_material_file: {rel}")
    if not attachments and not (case_data.get("materials") or []) and base.is_dir():
        for sub in (base / "materials", base):
            if sub.is_dir():
                for p in sorted(sub.iterdir()):
                    if p.is_file() and not p.name.startswith(".") and p not in attachments:
                        attachments.append(p)

    req_rel = case_data.get("requests")
    req_file = (base / req_rel) if req_rel else next((p for p in attachments if "request" in p.name.lower()), None)
    if req_file and req_file.is_file():
        try:
            rj = json.loads(req_file.read_text(encoding="utf-8"))
            turns = rj.get("turns") or rj.get("requests") if isinstance(rj, dict) else (rj if isinstance(rj, list) else [])
            if isinstance(turns, list) and turns:
                item = turns[min(turn_idx, len(turns) - 1)]
                if isinstance(item, dict):
                    req_text = str(item.get("request") or item.get("prompt") or item.get("text") or req_text).strip()
                elif isinstance(item, str):
                    req_text = item.strip()
        except Exception as exc:
            uncertainties.append(f"corrupt_json: {req_file.name} ({exc})")

    history: list[dict[str, Any]] = []
    if isinstance(case_data.get("history"), list):
        history = [x for x in case_data["history"] if isinstance(x, dict)]
    else:
        for hp in (base / "history.json", base / "materials" / "history.json"):
            if hp.is_file():
                try:
                    hl = json.loads(hp.read_text(encoding="utf-8"))
                    if isinstance(hl, list):
                        history = [x for x in hl if isinstance(x, dict)]
                except Exception as exc:
                    uncertainties.append(f"corrupt_json: {hp.name} ({exc})")
                break
    return req_text, attachments, case_data, uncertainties, history


def build_symmetric_result(plan: dict[str, Any], case_data: dict[str, Any], response_text: str = "") -> dict[str, Any]:
    cid = str(case_data.get("case_id") or plan.get("case_id") or "")
    uncertainties: list[str] = list(plan.get("uncertainties") or [])
    if plan.get("needs_clarification") and plan.get("ambiguity_reason") and plan["ambiguity_reason"] not in uncertainties:
        uncertainties.append(plan["ambiguity_reason"])
    status = "partial" if uncertainties else "success"
    reason = "; ".join(uncertainties) if uncertainties else f"Routed {plan.get('turn_action_summary')} cleanly."
    body = response_text.strip() or (
        f"Action={plan.get('turn_action_summary')}; active_source={plan.get('active_source_version')}; "
        f"scope={plan.get('authorized_scope')}."
    )
    ev = [{"element_id": "E-1", "source_document_id": str(plan.get("active_source_version") or "case.json"), "locator": str(plan.get("authorized_scope") or "turn"), "verbatim_excerpt": str(plan.get("turn_action_summary") or cid)}]
    return {
        "case_id": cid,
        "turn_action_summary": plan.get("turn_action_summary", ""),
        "deliverables": plan.get("deliverables", []),
        "active_source_version": plan.get("active_source_version", ""),
        "stale_sources": plan.get("stale_sources", []),
        "non_authoritative_materials": plan.get("non_authoritative_materials", []),
        "authorized_scope": plan.get("authorized_scope", ""),
        "locked_segments": plan.get("locked_segments", []),
        "evidence_anchors": plan.get("evidence_anchors", {}),
        "deliverable": {"format": "natural_text", "text": body},
        "result": {"summary": plan.get("turn_action_summary", ""), "text": body},
        "evidence": ev,
        "status": status,
        "status_reason": reason,
        "uncertainties": uncertainties,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Analyze turn task boundaries and deliverable routing (DW03).")
    ap.add_argument("--request", default="", help="User request text for the current turn.")
    ap.add_argument("--request-file", type=Path, help="Optional file containing current user request.")
    ap.add_argument("--input-dir", default="", help="Optional input directory.")
    ap.add_argument("--case-json", default="", help="Optional case.json / input.json path.")
    ap.add_argument("--turn-index", type=int, default=0, help="Turn index when auto-reading requests.json.")
    ap.add_argument("--history-json", type=Path, help="Optional JSON file with previous turns.")
    ap.add_argument("--attachments", nargs="*", default=[], help="Attached files for the current turn.")
    ap.add_argument("--evidence", type=Path, help="Optional evidence.json path.")
    ap.add_argument("--out", type=Path, help="Optional output JSON path.")
    ap.add_argument("--response-file", type=Path, help="Optional authored response file for --emit-result.")
    ap.add_argument("--emit-result", action="store_true", help="Emit symmetric result.json into --out-dir.")
    ap.add_argument("--out-dir", type=Path, default=Path("/app/output"), help="Output dir for --emit-result.")
    args = ap.parse_args()

    in_dir, found_files = discover_input_dir(args.input_dir, args.case_json)
    cj = discover_case_json(args.case_json, in_dir)
    auto_req, auto_attachments, case_data, auto_unc, auto_history = _autodiscover_turn_inputs(in_dir, cj, args.turn_index)

    request = args.request.strip()
    if args.request_file and args.request_file.exists():
        request = args.request_file.read_text(encoding="utf-8", errors="replace").strip()
    if not request:
        request = auto_req

    history: list[dict[str, Any]] = auto_history
    if args.history_json and args.history_json.exists():
        loaded = json.loads(args.history_json.read_text(encoding="utf-8"))
        if isinstance(loaded, list):
            history = [x for x in loaded if isinstance(x, dict)]

    attachment_paths = [Path(p) for p in args.attachments if Path(p).exists()] if args.attachments else auto_attachments
    non_auth, candidate_sources, detected_ev = classify_attachments(attachment_paths)
    evidence_path = args.evidence if (args.evidence and args.evidence.exists()) else detected_ev

    uncertainties: list[str] = list(auto_unc)
    if not request:
        if not args.emit_result:
            print("Error: --request or --request-file must be non-empty.", file=sys.stderr)
            return 1
        uncertainties.append("No turn request or case.json task found in input directory.")
    if not found_files and not attachment_paths and not request:
        uncertainties.append("Input directory contains no readable files.")

    is_oos = bool(request and has_any(request, OUT_OF_SCOPE_MARKERS))
    if is_oos:
        uncertainties.append("out_of_scope: offline skill cannot perform web search or external network retrieval.")
    active_source, stale_sources, version_switched = select_active_source(request, candidate_sources, history)
    needs_clarify, ambiguity_reason, clarify_options = (False, "", []) if (is_oos or not request) else detect_clarification(request, history, attachment_paths)
    if needs_clarify and ambiguity_reason:
        uncertainties.append(ambiguity_reason)
    deliverables, auth_scope = build_deliverables(request, active_source, non_auth, needs_clarify, is_oos)

    locked_segments: list[str] = []
    active_texts: list[str] = []
    for p in candidate_sources:
        txt = read_text_payload(p)
        if p.name == active_source:
            active_texts.append(txt)
            if auth_scope == "sentence_1_only" and len(sents := split_sentences(txt)) > 1:
                locked_segments = sents[1:]
        elif not stale_sources:
            active_texts.append(txt)

    anchors = extract_evidence_anchors(active_texts, evidence_path)
    summary = ", ".join(f"{d['id']}:{d['action']}({d['source_ref']})" for d in deliverables)
    plan = {
        "case_id": case_data.get("case_id") or in_dir.name,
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
        "status": "partial" if (uncertainties or needs_clarify) else "success",
        "uncertainties": uncertainties,
    }

    encoded = json.dumps(plan, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(encoded + "\n", encoding="utf-8")
    else:
        print(encoded)

    if args.emit_result:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        resp_txt = args.response_file.read_text(encoding="utf-8", errors="replace") if args.response_file and args.response_file.exists() else ""
        res_payload = build_symmetric_result(plan, case_data, resp_txt)
        (args.out_dir / "result.json").write_text(json.dumps(res_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
