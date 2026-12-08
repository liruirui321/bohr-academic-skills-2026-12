#!/usr/bin/env python3
"""
V2.2.0 Non-deadlocking Results & Discussion validator for challenge-caca73b2 (Writing 10).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from extract_data_and_figures import (  # noqa: E402
    LIMITATION_CUE_RE,
    PVAL_RE,
    compute_conservation_diff,
    discover_case_json,
    discover_input_dir,
    resolve_default_path,
    resolve_existing,
)

VALID_STATUS = {"success", "partial", "unable_to_determine", "cannot_determine", "refused", "failed"}
TOP_LEVEL_KEYS = {
    "case_id",
    "deliverable",
    "results_section",
    "discussion_section",
    "preserved_facts",
    "evidence_map",
    "evidence",
    "change_log",
    "conservation_diff",
    "status",
    "status_reason",
    "uncertainties",
    "result",
    "report_md",
}
FORBIDDEN_CONTRACT_KEYS = {"result.json", "result_json"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.IGNORECASE)
CONCRETE_LIM_DETAIL_RE = re.compile(
    r"(?:single[- ]center|retrospective|observational|cross[- ]sectional|unblinded|attrition|missing|assay|"
    r"sample\s+size|power|confound|selection\s+bias|generalizabilit|24\s*h|follow[- ]up|n\s*=|"
    r"单中心|回顾性|观察性|横断面|非盲|失访|缺失|检测限|随访|混杂|偏倚|外推性|样本量.*例)",
    re.IGNORECASE,
)


def _iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _iter_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _iter_strings(v)


def validate(case_data: dict[str, Any], extracted_data: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    res_path = out_dir / "result.json"
    if not res_path.exists():
        return {"valid": False, "strict_fidelity_passed": False, "critical_errors": [f"Missing {res_path}"], "errors": [f"Missing {res_path}"], "warnings": []}
    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        msg = f"Invalid JSON in result.json: {exc}"
        return {"valid": False, "strict_fidelity_passed": False, "critical_errors": [msg], "errors": [msg], "warnings": []}
    if not isinstance(res, dict):
        msg = "result.json top-level must be a JSON object"
        return {"valid": False, "strict_fidelity_passed": False, "critical_errors": [msg], "errors": [msg], "warnings": []}

    expected_cid = str(case_data.get("case_id") or "")
    actual_cid = res.get("case_id")
    if expected_cid and (not isinstance(actual_cid, str) or actual_cid != expected_cid):
        critical_errors.append(f"case_id mismatch: expected {expected_cid!r}, got {actual_cid!r}")

    contract = case_data.get("output_contract") or {}
    allowed_out_files = {"result.json", "results_and_discussion.md"}
    path_spec_keys: set[str] = set()
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                path_spec_keys.add(fname)
                rel_val = str(spec["value"])
                allowed_out_files.add(rel_val)
                tf = out_dir / rel_val
                if not tf.exists() or tf.stat().st_size == 0:
                    critical_errors.append(f"output_contract missing or empty file: {rel_val}")
            elif fname not in res:
                warnings.append(f"output_contract field '{fname}' missing at top level of result.json")

    deliv = res.get("deliverable")
    if isinstance(deliv, dict) and deliv.get("file_path"):
        allowed_out_files.add(str(deliv["file_path"]))

    for fk in sorted(FORBIDDEN_CONTRACT_KEYS & set(res.keys())):
        critical_errors.append(f"Forbidden copied output_contract path spec key in result.json: {fk!r}")
    for pk in sorted(path_spec_keys & set(res.keys())):
        if pk != "report_md" or not isinstance(res.get(pk), str):
            critical_errors.append(f"Forbidden copied output_contract path spec key in result.json: {pk!r}")
    for ek in sorted(set(res.keys()) - TOP_LEVEL_KEYS - FORBIDDEN_CONTRACT_KEYS):
        critical_errors.append(f"Unexpected non-schema top-level key in result.json: {ek!r}")

    if out_dir.is_dir():
        allowed_top = {Path(p).parts[0] for p in allowed_out_files if Path(p).parts}
        for item in sorted(out_dir.iterdir()):
            if item.name not in allowed_top:
                critical_errors.append(f"Unrequested sidecar in output dir: {item.name}")

    status_obj = res.get("status")
    status_code = ""
    if isinstance(status_obj, dict):
        status_code = str(status_obj.get("code") or "")
        if not str(status_obj.get("reason") or "").strip():
            warnings.append("status.reason is empty")
    elif isinstance(status_obj, str):
        status_code = status_obj
    else:
        warnings.append("status field missing or unexpected type")
    if status_code and status_code not in VALID_STATUS:
        warnings.append(f"Non-standard status code {status_code!r}")

    results_sec = str(res.get("results_section") or "").strip()
    discussion_sec = str(res.get("discussion_section") or "").strip()
    deliv_text = str(deliv.get("text") if isinstance(deliv, dict) else (deliv or "")).strip()
    combined = f"{results_sec}\n\n{discussion_sec}".strip() or deliv_text

    if status_code in ("", "success", "partial"):
        if not combined:
            critical_errors.append("Empty deliverable: both deliverable.text and results/discussion sections are empty")
        elif len(results_sec) < 30 and not deliv_text:
            critical_errors.append("Deliverable content is too short or missing")
        elif len(results_sec) < 30 or len(discussion_sec) < 30:
            warnings.append("Either results_section or discussion_section is < 30 chars; verify full two-section output")

    if any(PLACEHOLDER_RE.search(s) for s in _iter_strings(res)):
        critical_errors.append("Output contains forbidden placeholder token (TODO/TBD/FIXME/lorem ipsum/[insert)")

    for k in ("deliverable", "preserved_facts", "evidence_map", "change_log", "status", "uncertainties"):
        if k not in res:
            warnings.append(f"Recommended field '{k}' missing from result.json")

    if status_code in ("", "success", "partial") and extracted_data and combined:
        diff = compute_conservation_diff(extracted_data, results_sec or combined, discussion_sec)
        if results_sec and diff["results_discussion_bleed"]:
            warnings.append("Results section may contain Discussion bleed (literature comparison or mechanistic speculation)")
        for u in diff["results_ungrounded_stats"]:
            warnings.append(f"[Results] Stat/number '{u}' not found verbatim in extracted data")
        for u in diff["discussion_ungrounded_stats"]:
            warnings.append(f"[Discussion] Stat/number '{u}' not found verbatim in extracted data")
        if diff["null_outcomes_required"] and not diff["null_outcomes_preserved"]:
            warnings.append("Input contains non-significant/null outcomes, but Results omits explicit null-finding reporting")
        for sent in re.split(r"(?<=[。！？.!?])\s+", results_sec or combined):
            pm = PVAL_RE.search(sent)
            if pm and float(pm.group(2)) >= 0.05 and re.search(r"(?:significantly\s+(?:increased|decreased|improved|reduced)|显著(?:提高|升高|降低|改善))", sent, re.IGNORECASE) and not re.search(r"(?:not\s+significantly|no\s+significant|未|无显著)", sent, re.IGNORECASE):
                warnings.append(f"Non-significant P={pm.group(2)} phrased as statistically significant: {sent[:80]}")

        gaps = extracted_data.get("data_gaps") or []
        uncertainties = res.get("uncertainties") if isinstance(res.get("uncertainties"), list) else []
        if any("unspecified_error_bar" in str(g) for g in gaps) and re.search(r"\b(?:SD|SEM)\b|标准差|标准误", results_sec or combined) and not uncertainties:
            warnings.append("Input error bars were unspecified, yet prose mentions SD/SEM without uncertainty note")
        for cue in diff["causal_overclaim_cues"]:
            warnings.append(f"Possible causal overclaim detected on observational/correlational data: {cue[:80]}")
        if diff["meta_labels_detected"]:
            warnings.append("Meta-scaffolding label detected in prose; strip draft annotations before submission")

        if discussion_sec:
            if not LIMITATION_CUE_RE.search(discussion_sec):
                warnings.append("Discussion section missing explicit limitations discussion")
            elif not CONCRETE_LIM_DETAIL_RE.search(discussion_sec):
                warnings.append("Discussion limitations may be generic; add concrete method/sample/measurement details")

        for doi in diff["unverified_dois"]:
            warnings.append(f"DOI '{doi}' not observed in extracted input materials")
        for cit in diff["unverified_citations"]:
            warnings.append(f"Prior-work citation '{cit}' not observed in extracted input materials")

        mat_ids = {m.get("material_id") for m in (extracted_data.get("materials") or [])}
        ev_map = res.get("evidence_map")
        if not isinstance(ev_map, list) or (status_code == "success" and len(ev_map) == 0):
            warnings.append("evidence_map is empty or not a list")
        elif isinstance(ev_map, list):
            for i, row in enumerate(ev_map):
                if not isinstance(row, dict) or not str(row.get("material_id") or "").strip():
                    warnings.append(f"evidence_map[{i}] missing material_id")
                elif mat_ids and row["material_id"] not in mat_ids and row["material_id"] not in ("case.json", "task.md", "input"):
                    warnings.append(f"evidence_map[{i}] unknown material_id {row['material_id']!r}")

        if gaps and status_code == "success" and len(uncertainties) == 0:
            warnings.append("Data gaps detected in input; consider status='partial' or listing gaps in uncertainties")

    return {
        "valid": len(critical_errors) == 0,
        "strict_fidelity_passed": len(critical_errors) == 0 and len(warnings) == 0,
        "case_id": actual_cid,
        "status_code": status_code,
        "critical_errors": critical_errors,
        "errors": critical_errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Results & Discussion output for challenge-caca73b2")
    for flag in ("--case-json", "--extracted", "--out-dir", "--report"):
        parser.add_argument(flag, default="")
    args = parser.parse_args()

    in_dir = discover_input_dir("", args.case_json)
    case_p = discover_case_json(args.case_json, in_dir)
    ext_p = resolve_existing([Path(args.extracted)] if args.extracted else [Path("/app/work/extracted_data.json"), Path.cwd() / "work/extracted_data.json"])
    out_dir = Path(args.out_dir) if args.out_dir else resolve_default_path("output")

    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}
    extracted_data = json.loads(ext_p.read_text(encoding="utf-8", errors="replace")) if ext_p else {}

    rep = validate(case_data, extracted_data, out_dir)
    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
