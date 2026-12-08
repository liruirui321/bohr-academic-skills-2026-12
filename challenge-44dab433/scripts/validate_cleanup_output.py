#!/usr/bin/env python3
"""
Non-deadlocking fidelity & contract validator for challenge-44dab433 (DW01/DW02).
Emits structured pass/warn/error diagnostics (`status`, `schema_ok`, `r_cap_40_risks`,
`boundary_retention`, `edit_minimality`) and exits 0 unless fatal JSON/contract corruption
is detected (so valid/solvable runs receive warnings without deadlocking into partial).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

VALIDATOR_VERSION = "2.2.0"
VALID_STATUS_CODES = {"success", "partial", "unable_to_determine", "refused", "failed"}
REQUIRED_TOP_LEVEL = ("case_id", "result", "evidence", "changes", "status", "uncertainties")

CONSTRUCTION_PREFIX_RE = re.compile(
    r"^(?:修改后正文\s*[:：]|修订稿如下\s*[:：]|\[P\d+\]|```)",
    re.IGNORECASE,
)
RESIDUAL_DEFENSIVE_CLICHE_RE = re.compile(
    r"(?:适用于所有情况|在任何情况下都适用|读者应对此保持高度怀疑|勉强提供微薄参考|"
    r"(?:纯属|完全可能只是)偶然波动|尚无任何确定推论可言|仅反映偶然|"
    r"或许可能|可能略微|在极其有限的程度上|或许在一定程度上可能|"
    r"may\s+tentatively\s+possibly|might\s+somewhat\s+arguably|"
    r"(?:could|may|might)\s+merely\s+reflect\s+chance|merely\s+reflect\s+chance|"
    r"purely\s+coincidental|no\s+firm\s+(?:statement|conclusion)\s+can\s+be\s+made\s+at\s+all|"
    r"extreme\s+skepticism\s+is\s+warranted)",
    re.IGNORECASE,
)
CAUSAL_ESCALATION_RE = re.compile(
    r"(?:确证了[^。；\n]{0,20}因果关系|直接证明了[^。；\n]{0,20}导致|彻底解决了[^。；\n]{0,15}问题|"
    r"definitively\s+proves\s+causation|establishes\s+beyond\s+doubt\s+that\s+.{1,30}\s+causes)",
    re.IGNORECASE,
)
PLACEHOLDER_RE = re.compile(r"(?:__CORRUPT|\bTODO\b|\bTBD\b|placeholder)", re.IGNORECASE)


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def normalize_num_core(tok: str) -> str:
    m = re.search(r"-?\d+(?:,\d{3})*(?:\.\d+)?", tok)
    return m.group(0).replace(",", "") if m else ""


def detect_language(text: str) -> str:
    if not text:
        return "zh"
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return "en" if latin > cjk * 3 and cjk < 30 else "zh"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def validate(
    output_data: dict[str, Any],
    extracted_data: dict[str, Any] | None = None,
    input_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    r_cap_40_risks: list[str] = []

    # 1. Fatal contract schema & integrity checks
    for key in REQUIRED_TOP_LEVEL:
        if key not in output_data:
            errors.append(f"Missing required top-level key: {key}")

    cid = output_data.get("case_id")
    if not isinstance(cid, str) or not cid.strip():
        errors.append("case_id must be a non-empty string")
    elif PLACEHOLDER_RE.search(cid):
        errors.append(f"Corrupt/placeholder case_id detected: {cid!r}")
    elif input_data and input_data.get("case_id") and cid != input_data.get("case_id"):
        errors.append(f"case_id mismatch: expected={input_data.get('case_id')}, actual={cid}")

    status_obj = output_data.get("status")
    status_code = ""
    status_reason = ""
    if not isinstance(status_obj, dict):
        errors.append("status must be an object {\"code\": ..., \"reason\": ...}")
    else:
        status_code = str(status_obj.get("code") or "")
        if status_code not in VALID_STATUS_CODES:
            errors.append(f"Invalid status.code: {status_code!r}")
        if "reason" not in status_obj or not isinstance(status_obj["reason"], str):
            errors.append("status.reason must be a string")
        else:
            status_reason = status_obj["reason"]
            if PLACEHOLDER_RE.search(status_reason):
                errors.append(f"Placeholder text in status.reason: {status_reason!r}")
        if status_code and status_code != "success" and not status_reason.strip():
            errors.append("Non-success status requires non-empty status.reason")

    top_status_reason = output_data.get("status_reason")
    if isinstance(top_status_reason, str) and PLACEHOLDER_RE.search(top_status_reason):
        errors.append(f"Placeholder text in status_reason: {top_status_reason!r}")

    if not isinstance(output_data.get("uncertainties"), list):
        errors.append("uncertainties must be an array")

    ev_list = output_data.get("evidence")
    if not isinstance(ev_list, list):
        errors.append("evidence must be an array [{\"material_id\": ..., \"supports\": ...}]")
    else:
        if status_code == "success" and len(ev_list) == 0:
            errors.append("evidence must be non-empty when status.code == 'success'")
        for idx, item in enumerate(ev_list):
            if not isinstance(item, dict) or not str(item.get("material_id") or "").strip() or not str(item.get("supports") or "").strip():
                errors.append(f"evidence[{idx}] must include non-empty material_id and supports")

    ch_list = output_data.get("changes")
    if not isinstance(ch_list, list):
        errors.append("changes must be an array")
    else:
        for idx, ch in enumerate(ch_list):
            if not isinstance(ch, dict):
                errors.append(f"changes[{idx}] must be an object")
                continue
            for ck in ("location", "action", "reason", "evidence_basis"):
                if not str(ch.get(ck) or "").strip():
                    errors.append(f"changes[{idx}] missing required field {ck}")

    result = output_data.get("result")
    text = ""
    if not isinstance(result, dict):
        errors.append("result must be an object {\"text\": ...}")
    else:
        text = str(result.get("text") or "").strip()
        if status_code == "success" and not text:
            errors.append("result.text must be non-empty when status.code == 'success'")
        elif text and PLACEHOLDER_RE.search(text):
            errors.append("Placeholder text detected inside result.text")

    schema_ok = len(errors) == 0

    boundary_retention: dict[str, Any] = {
        "locked_spans_total": 0,
        "locked_spans_retained": 0,
        "verified_numbers_total": 0,
        "verified_numbers_retained": 0,
        "citations_total": 0,
        "citations_retained": 0,
        "negative_outcomes_required": False,
        "negative_outcomes_retained": True,
        "documented_limitations_total": 0,
        "documented_limitations_retained": 0,
    }
    edit_minimality: dict[str, Any] = {
        "orig_chars": 0,
        "revised_chars": len(text),
        "length_ratio": 1.0,
        "is_noop": False,
        "changes_recorded": len(ch_list) if isinstance(ch_list, list) else 0,
        "residual_hedges_found": [],
    }
    input_reuse: dict[str, Any] = {
        "cited_materials": [],
        "uncited_study_materials": [],
        "unrecognized_material_ids": [],
        "changes_evidence_grounded": True,
    }

    if text and CONSTRUCTION_PREFIX_RE.match(text):
        msg = "result.text starts with construction prefix (must be submission-ready prose)"
        r_cap_40_risks.append(msg)
        warnings.append(msg)

    # 2. Non-deadlocking fidelity & R-cap-40 risk diagnostics
    if extracted_data and text and status_code in ("success", "partial"):
        orig_info = extracted_data.get("original_material") or {}
        orig_text = str(orig_info.get("text") or "")
        orig_len = len(orig_text.strip())
        edit_minimality["orig_chars"] = orig_len
        edit_minimality["length_ratio"] = round(len(text) / max(1, orig_len), 3) if orig_len else 1.0
        is_noop = normalize_ws(text) == normalize_ws(orig_text) if orig_text else False
        edit_minimality["is_noop"] = is_noop

        if orig_len > 120 and len(text) < int(orig_len * 0.25):
            msg = f"Stub/over-truncated result.text ({len(text)} vs {orig_len} chars); must deliver full discussion"
            r_cap_40_risks.append(msg)
            warnings.append(msg)

        # Clean draft no-op protection check
        clean_info = extracted_data.get("clean_draft_assessment") or {}
        if clean_info.get("is_already_clean") and not is_noop:
            warnings.append("Original draft was flagged already clean; verify edits were strictly necessary (prefer no-op).")

        # Locked spans verbatim check
        norm_out = normalize_ws(text)
        locked_spans = extracted_data.get("locked_spans") or []
        boundary_retention["locked_spans_total"] = len(locked_spans)
        retained_locked = 0
        for idx, locked in enumerate(locked_spans, start=1):
            if normalize_ws(locked) in norm_out:
                retained_locked += 1
            else:
                msg = f"Locked/read-only span #{idx} modified or dropped (R<=40 cap risk)"
                r_cap_40_risks.append(msg)
                warnings.append(msg)
        boundary_retention["locked_spans_retained"] = retained_locked

        # Verified evidence numbers check (normalize commas)
        text_norm_commas = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
        orig_anchors = extracted_data.get("original_anchors") or {}
        ev_anchors = extracted_data.get("evidence_anchors") or {}
        verified_nums = extracted_data.get("verified_evidence_numbers")
        if verified_nums is None:
            verified_nums = orig_anchors.get("numbers_and_units", [])
        boundary_retention["verified_numbers_total"] = len(verified_nums)
        retained_nums = 0
        for tok in verified_nums:
            core = normalize_num_core(tok)
            if not core:
                retained_nums += 1
                continue
            if core in text_norm_commas:
                retained_nums += 1
            else:
                msg = f"Verified study-record number '{core}' (from '{tok}') missing in revised text"
                r_cap_40_risks.append(msg)
                warnings.append(msg)
        boundary_retention["verified_numbers_retained"] = retained_nums

        for tok in extracted_data.get("original_only_numbers", []):
            core = normalize_num_core(tok)
            if core and core not in text_norm_commas:
                warnings.append(f"Original-only number '{core}' omitted (acceptable if inside deleted ungrounded hedge)")

        # Citations survival check
        cites = orig_anchors.get("citations", [])
        boundary_retention["citations_total"] = len(cites)
        retained_cites = 0
        for cite in cites:
            if normalize_ws(cite) in norm_out:
                retained_cites += 1
                continue
            m_ay = re.match(r"^\(([A-Z][A-Za-z\-]+).*?(\d{4}[a-z]?)\)$", cite.strip())
            if m_ay and re.search(rf"\([^)]*{re.escape(m_ay.group(1))}[^)]*{re.escape(m_ay.group(2))}[^)]*\)", text):
                retained_cites += 1
                continue
            msg = f"Citation '{cite}' missing or altered"
            r_cap_40_risks.append(msg)
            warnings.append(msg)
        boundary_retention["citations_retained"] = retained_cites

        # Documented limitation survival check (inspect non-locked text when available so locked spans do not mask deletions)
        ev_lims = ev_anchors.get("design_limitations") or []
        orig_lims = orig_anchors.get("design_limitations") or []
        text_lower = text.lower()
        editable_text = text
        orig_editable_text = orig_text
        for locked in locked_spans:
            if locked and locked in editable_text:
                editable_text = editable_text.replace(locked, " ")
            if locked and locked in orig_editable_text:
                orig_editable_text = orig_editable_text.replace(locked, " ")
        editable_lower = editable_text.lower()
        orig_editable_lower = orig_editable_text.lower()
        lim_alias_groups = {
            "非随机": ("非随机", "未随机", "非随机化", "non-randomized", "nonrandomized", "not randomized"),
            "non-randomized": ("非随机", "未随机", "非随机化", "non-randomized", "nonrandomized", "not randomized"),
            "观察性": ("观察性", "横断面", "观察研究", "观察队列", "观察到", "observational", "cross-sectional"),
            "observational": ("观察性", "横断面", "观察研究", "观察队列", "观察到", "observational", "cross-sectional"),
            "横断面": ("横断面", "cross-sectional", "观察性", "observational"),
            "回顾性": ("回顾性", "retrospective"),
            "retrospective": ("回顾性", "retrospective"),
            "单中心": ("单中心", "single-center", "single center", "one center", "one coastal university"),
            "single-center": ("单中心", "single-center", "single center", "one center", "one coastal university"),
            "非盲": ("非盲", "未设盲", "开放标签", "unblinded", "open-label"),
            "unblinded": ("非盲", "未设盲", "开放标签", "unblinded", "open-label"),
            "样本量": ("样本量", "例", "小样本", "例数有限", "small sample", "limited sample", "sample size"),
            "small sample": ("样本量", "例", "小样本", "例数有限", "small sample", "limited sample", "sample size"),
            "失访": ("失访", "脱落", "缺失", "lost to follow-up", "attrition", "missing"),
            "排除范围": ("未纳入", "仅纳入", "排除了", "only included", "were excluded", "excluded from", "exclusion criteria"),
            "混杂": ("混杂", "共变", "干扰", "confounder", "confounding", "covar"),
        }
        ev_all_variants = set()
        for lim in ev_lims:
            c = lim.get("cue")
            if c:
                ev_all_variants.update(lim_alias_groups.get(c, (c,)))
        doc_lims = [
            lim for lim in orig_lims
            if lim.get("cue") and lim.get("cue") != "混杂"
            and any(v in ev_all_variants for v in lim_alias_groups.get(lim["cue"], (lim["cue"],)))
        ]
        boundary_retention["documented_limitations_total"] = len(doc_lims)
        retained_lims = 0
        for lim in doc_lims:
            cue = lim["cue"]
            variants = lim_alias_groups.get(cue, (cue,))
            check_target = editable_lower if (locked_spans and any(v in orig_editable_lower for v in variants)) else text_lower
            if any(v in check_target for v in variants):
                retained_lims += 1
            else:
                msg = f"Documented design limitation '{cue}' missing in editable text (R<=40 cap risk)"
                r_cap_40_risks.append(msg)
                warnings.append(msg)
        boundary_retention["documented_limitations_retained"] = retained_lims

        # Negative/null outcome survival check
        ev_negs = ev_anchors.get("negative_or_null_findings") or []
        orig_negs = orig_anchors.get("negative_or_null_findings") or []
        if ev_negs and orig_negs:
            boundary_retention["negative_outcomes_required"] = True
            neg_survival_cues = (
                "无显著", "无统计学意义", "未达显著", "未见显著", "未观察到", "阴性", "未显示获益", "无明显改善", "未改善", "并无差异",
                "no significant", "not significant", "did not reach", "did not differ", "no benefit", "null", "no correlation",
            )
            if not any(c in text_lower for c in neg_survival_cues):
                boundary_retention["negative_outcomes_retained"] = False
                msg = "Documented negative/null finding missing or reversed (R<=40 cap risk)"
                r_cap_40_risks.append(msg)
                warnings.append(msg)

        # Causal escalation guard
        is_obs = any(
            lim.get("cue") in {"观察性", "横断面", "非随机", "回顾性", "observational", "non-randomized", "retrospective"}
            for lim in ev_lims
        )
        if is_obs and CAUSAL_ESCALATION_RE.search(text):
            msg = "Causal escalation phrasing detected in observational/non-randomized study (R<=40 cap risk)"
            r_cap_40_risks.append(msg)
            warnings.append(msg)

        # Residual defensive clichés check
        residual_hits = [m.group(0) for m in RESIDUAL_DEFENSIVE_CLICHE_RE.finditer(text)]
        edit_minimality["residual_hedges_found"] = residual_hits
        if residual_hits:
            warnings.append(f"Residual redundant defensive hedging detected: {residual_hits[:5]}")

        # Traceability check
        if not is_noop and orig_text and len(ch_list or []) == 0:
            warnings.append("Manuscript text was edited but changes[] is empty; record major edits for traceability.")

        # Word count target check
        wct = extracted_data.get("word_count_target")
        if isinstance(wct, dict) and wct.get("min") and wct.get("max"):
            lang = extracted_data.get("language", "zh")
            cnt = len(re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z0-9]+)?", text)) if lang == "en" else len(normalize_ws(text))
            if cnt < int(wct["min"]) or cnt > int(wct["max"]):
                warnings.append(f"Estimated length ({cnt}) outside target range ({wct['raw']} -> [{wct['min']}, {wct['max']}]).")

        # Language consistency check (strip locked_spans first so a locked CJK/EN span cannot mask drift in editable prose)
        lang_target = editable_text.strip() if (locked_spans and len(editable_text.strip()) >= 40) else text
        orig_lang_target = orig_editable_text.strip() if (locked_spans and len(orig_editable_text.strip()) >= 40) else orig_text
        orig_lang = detect_language(orig_lang_target) if orig_lang_target else extracted_data.get("language")
        if orig_lang in ("zh", "en") and len(lang_target) >= 40:
            out_lang = detect_language(lang_target)
            if out_lang != orig_lang:
                msg = f"Language mismatch vs original draft (expected={orig_lang}, detected={out_lang}) (R<=40 risk)"
                r_cap_40_risks.append(msg)
                warnings.append(msg)

        # Follow-up plan state preservation check
        ev_fu = ev_anchors.get("follow_up_plans") or []
        orig_fu = orig_anchors.get("follow_up_plans") or []
        explicit_fu_cues = ("拟", "planned", "prospective")
        has_explicit_fu = any(
            any(ec in s.lower() for ec in explicit_fu_cues)
            for s in (ev_fu + orig_fu)
        )
        if ev_fu and orig_fu and has_explicit_fu:
            fu_cues = ("拟", "后续", "下一步", "有待", "需进一步", "planned", "prospective", "future", "warrants further", "remains to be")
            if not any(c in text_lower for c in fu_cues):
                msg = "Documented follow-up plan omitted (R<=40 boundary risk)"
                r_cap_40_risks.append(msg)
                warnings.append(msg)
        elif ev_fu:
            fu_cues = ("拟", "后续", "下一步", "有待", "需进一步", "planned", "prospective", "future", "warrants further", "remains to be")
            if not any(c in text_lower for c in fu_cues):
                warnings.append("Documented follow-up plan cue omitted in revised text.")

        # Input reuse & material_id grounding check against material_manifest
        manifest = extracted_data.get("material_manifest") or []
        known_exact: set[str] = {"case.json", "task.md", "output-contract.md"}
        known_base: set[str] = {"case.json", "task.md", "output-contract.md"}
        study_ids: list[str] = []
        for item in manifest:
            if not isinstance(item, dict):
                continue
            mid = str(item.get("material_id") or "").strip()
            if mid:
                known_exact.add(mid)
                known_base.add(Path(mid).name)
                if item.get("role") == "study_record_or_context":
                    study_ids.append(mid)
        if manifest and isinstance(ev_list, list):
            cited_exact: set[str] = set()
            cited_base: set[str] = set()
            for item in ev_list:
                if not isinstance(item, dict):
                    continue
                mid = str(item.get("material_id") or "").strip()
                if not mid:
                    continue
                input_reuse["cited_materials"].append(mid)
                bname = Path(mid).name
                if mid in known_exact or bname in known_base:
                    cited_exact.add(mid)
                    cited_base.add(bname)
                else:
                    input_reuse["unrecognized_material_ids"].append(mid)
            if input_reuse["unrecognized_material_ids"]:
                msg = f"Unrecognized/fabricated evidence material_id(s): {input_reuse['unrecognized_material_ids']}"
                r_cap_40_risks.append(msg)
                warnings.append(msg)
            ev_mats_map = {str(m.get("material_id") or ""): str(m.get("text") or "").strip() for m in (extracted_data.get("evidence_materials") or []) if isinstance(m, dict)}
            uncited = [
                sid for sid in study_ids
                if ev_mats_map.get(sid) and sid not in cited_exact and Path(sid).name not in cited_base
            ]
            input_reuse["uncited_study_materials"] = uncited
            if status_code == "success" and uncited:
                warnings.append(f"Study-record material(s) not cited in evidence[]: {uncited}")
        if isinstance(ch_list, list) and any(isinstance(c, dict) and not str(c.get("evidence_basis") or "").strip() for c in ch_list):
            input_reuse["changes_evidence_grounded"] = False

    diag_status = "error" if not schema_ok else ("warn" if (r_cap_40_risks or warnings) else "pass")
    return {
        "valid": schema_ok,
        "status": diag_status,
        "schema_ok": schema_ok,
        "case_id": output_data.get("case_id"),
        "status_code": status_code,
        "text_chars": len(text),
        "evidence_count": len(ev_list) if isinstance(ev_list, list) else 0,
        "changes_count": len(ch_list) if isinstance(ch_list, list) else 0,
        "r_cap_40_risks": r_cap_40_risks,
        "boundary_retention": boundary_retention,
        "input_reuse": input_reuse,
        "edit_minimality": edit_minimality,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Non-deadlocking validator for challenge-44dab433 result.json")
    parser.add_argument("--output", help="Path to result.json")
    parser.add_argument("--out-dir", help="Output directory containing result.json")
    parser.add_argument("--extracted", "--analysis-json", dest="extracted", help="Path to extracted_anchors.json")
    parser.add_argument("--input-json", "--case-json", dest="input_json", help="Path to case.json")
    parser.add_argument("--input-dir", help="Input directory containing case.json")
    parser.add_argument("--repro-log", help="Optional path to reproducibility log JSON to create/update")
    args = parser.parse_args()

    if args.output:
        out_p = Path(args.output)
    elif args.out_dir:
        out_p = Path(args.out_dir) / "result.json"
    else:
        out_p = Path("result.json")

    if not out_p.exists():
        print(json.dumps({"valid": False, "status": "error", "schema_ok": False, "errors": [f"Output file not found: {out_p}"], "warnings": [], "r_cap_40_risks": []}, ensure_ascii=False, indent=2))
        return 1

    try:
        output_data = json.loads(out_p.read_text(encoding="utf-8"))
        if not isinstance(output_data, dict):
            raise ValueError("Root JSON value must be an object")
    except (json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"valid": False, "status": "error", "schema_ok": False, "errors": [f"Fatal JSON corruption in {out_p}: {exc}"], "warnings": [], "r_cap_40_risks": []}, ensure_ascii=False, indent=2))
        return 1

    extracted_data = None
    if args.extracted and Path(args.extracted).exists():
        try:
            extracted_data = json.loads(Path(args.extracted).read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            extracted_data = None

    input_data = None
    case_path = Path(args.input_json) if args.input_json else (Path(args.input_dir) / "case.json" if args.input_dir else None)
    if case_path and case_path.exists():
        try:
            input_data = json.loads(case_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            input_data = None

    rep = validate(output_data, extracted_data, input_data)
    if args.repro_log:
        rp = Path(args.repro_log)
        rp.parent.mkdir(parents=True, exist_ok=True)
        existing: dict[str, Any] = {}
        if rp.exists():
            try:
                loaded = json.loads(rp.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    existing = loaded
            except json.JSONDecodeError:
                existing = {}
        existing.setdefault("repro_version", VALIDATOR_VERSION)
        existing.setdefault("case_id", rep.get("case_id"))
        if extracted_data:
            if "inputs" not in existing:
                existing["inputs"] = extracted_data.get("material_manifest", [])
            if "input_sha256_manifest" not in existing:
                existing["input_sha256_manifest"] = extracted_data.get("material_manifest", [])
        existing["validation"] = {
            "validator_version": VALIDATOR_VERSION,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "output_path": str(out_p),
            "output_sha256": sha256_file(out_p),
            "output_bytes": out_p.stat().st_size,
            "schema_ok": rep["schema_ok"],
            "status": rep["status"],
            "r_cap_40_risks": rep["r_cap_40_risks"],
            "boundary_retention": rep["boundary_retention"],
            "input_reuse": rep["input_reuse"],
            "edit_minimality": rep["edit_minimality"],
        }
        rp.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["schema_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
