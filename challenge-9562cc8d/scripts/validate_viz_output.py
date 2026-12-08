#!/usr/bin/env python3
"""
10-point deterministic output & parity validator for challenge-9562cc8d
(Scientific Data Visualization).

Validates:
1. case_id exact match & output_contract path/field compliance
2. Top-level contract fields & allowed status enum
3. Chart selection rationale & rejected alternatives completeness
4. Baseline-zero integrity for bar/area charts (rejects undisclosed truncation)
5. Explicit error bar metric (SD/SEM/95% CI) & sample size n disclosure
6. Rendered figure artifact existence + >=300 dpi raster check
7. Reproducible plotting script existence under out_dir
8. Numerical parity between plotted_statistics and viz_profile.json
9. Verbatim source-grounded evidence excerpts
10. Anti-placeholder & anti-fabrication checks
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

from render_and_audit_figure import audit_directory

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_ERROR_TYPES = {"SD", "SEM", "95% CI", "IQR", "none", "not_applicable"}
FORBIDDEN_PALETTES = {"jet", "rainbow", "hsv", "gist_rainbow", "nipy_spectral"}
ERROR_STAT_KEY = {"SD": "sd", "SEM": "sem", "95% CI": "ci95_half", "IQR": "iqr"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_strings(input_dir: Path | None, profile_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if profile_data:
        chunks.append(json.dumps(profile_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file():
                continue
            suf = p.suffix.lower()
            if suf in (".json", ".txt", ".md", ".csv", ".tsv"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
            elif suf in (".db", ".sqlite", ".sqlite3"):
                try:
                    conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
                    try:
                        cur = conn.cursor()
                        for (tname,) in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
                            chunks.append(str(tname))
                            cur.execute(f'SELECT * FROM "{tname}"')
                            chunks.extend(str(d[0]) for d in (cur.description or []))
                            for row in cur.fetchall():
                                chunks.extend(str(v) for v in row if v is not None)
                    finally:
                        conn.close()
                except sqlite3.Error:
                    pass
    return norm_cmp(" ".join(chunks))


def build_profile_stat_lookup(profile_data: dict[str, Any] | None) -> dict[tuple[str, str], dict[str, Any]]:
    lookup: dict[tuple[str, str], dict[str, Any]] = {}
    if not profile_data:
        return lookup
    for tbl in profile_data.get("tables", []):
        for gkey, grp_map in tbl.get("grouped_stats", {}).items():
            for grp_name, stats in grp_map.items():
                lookup[(gkey, grp_name)] = stats
                lookup[("*", grp_name)] = stats
    return lookup


def validate(
    case_json_path: Path,
    profile_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not case_json_path.exists():
        return {"valid": False, "errors": [f"Missing case.json at {case_json_path}"], "warnings": []}

    case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
    expected_case_id = case_data.get("case_id", "")
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": []}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}

    # 1. case_id
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. output_contract
    if isinstance(contract, dict):
        for field_name, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required", False):
                if spec.get("type") == "path" and spec.get("value"):
                    tf = out_dir / str(spec["value"])
                    if not tf.exists() or tf.stat().st_size == 0:
                        errors.append(f"output_contract missing/empty file: {spec['value']}")
                elif field_name not in res and field_name not in res.get("result", {}):
                    errors.append(f"output_contract missing required field: {field_name}")

    # 3. Top-level keys & status
    for k in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if k not in res:
            errors.append(f"Missing top-level field '{k}'")
    if res.get("status") not in ALLOWED_STATUS:
        errors.append(f"Invalid status {res.get('status')!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")

    # 4. Placeholder ban
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains forbidden placeholder text")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        return {"valid": False, "errors": errors, "warnings": warnings}

    # 5. Chart selection & baseline rule
    csel = body.get("chart_selection", {})
    if not isinstance(csel, dict) or not csel.get("recommended_chart") or not csel.get("rationale"):
        errors.append("chart_selection must specify recommended_chart and rationale")
    if not csel.get("rejected_alternatives"):
        errors.append("chart_selection.rejected_alternatives must list rejected chart types and reasons")

    venc = body.get("visual_encoding", {})
    rec_chart = str(csel.get("recommended_chart", "")).lower()
    if any(tok in rec_chart for tok in ("bar", "area")) and venc.get("baseline_zero_respected") is not True:
        errors.append("Bar/area charts must respect baseline_zero_respected=true")
    if not venc.get("cvd_safe"):
        errors.append("visual_encoding.cvd_safe must be true (colorblind-safe encoding)")
    pal_name = str(venc.get("palette_name", "")).strip().lower()
    if pal_name in FORBIDDEN_PALETTES:
        errors.append(f"Forbidden non-CVD/perceptually distorted palette_name: {pal_name!r}")

    # 6. Plotted statistics & error bar metric check + numeric parity
    profile_data = json.loads(profile_json_path.read_text(encoding="utf-8")) if profile_json_path and profile_json_path.exists() else None
    stat_lookup = build_profile_stat_lookup(profile_data)
    plotted = body.get("plotted_statistics", [])
    if res.get("status") == "success" and (not isinstance(plotted, list) or not plotted):
        errors.append("plotted_statistics must be non-empty when status=='success'")
    for idx, ps in enumerate(plotted if isinstance(plotted, list) else []):
        if not isinstance(ps, dict):
            errors.append(f"plotted_statistics[{idx}] must be an object")
            continue
        eb = ps.get("error_bar_type")
        if eb not in ALLOWED_ERROR_TYPES:
            errors.append(f"plotted_statistics[{idx}] invalid/ambiguous error_bar_type {eb!r}")
        n_val = ps.get("n")
        if not isinstance(n_val, int) or n_val < 0:
            errors.append(f"plotted_statistics[{idx}] invalid n={n_val!r}")
        grp = str(ps.get("group_or_series", ""))
        gkey = str(ps.get("group_key", "*"))
        ref_stats = stat_lookup.get((gkey, grp)) or stat_lookup.get(("*", grp))
        if ref_stats:
            if n_val != ref_stats.get("n"):
                errors.append(f"Numeric parity error for {grp}: plotted n={n_val} != source n={ref_stats.get('n')}")
            metric = str(ps.get("summary_metric", "")).lower()
            sval = ps.get("summary_value")
            if metric in ("mean", "median") and isinstance(sval, (int, float)):
                if not math.isfinite(float(sval)):
                    errors.append(f"Non-finite summary_value for {grp}: {sval!r}")
                else:
                    expected_v = ref_stats.get(metric)
                    if expected_v is not None and not math.isclose(float(sval), float(expected_v), rel_tol=0.01, abs_tol=1e-4):
                        errors.append(f"Numeric parity error for {grp} ({metric}): plotted={sval} != source={expected_v}")
            eval_num = ps.get("error_value")
            ekey = ERROR_STAT_KEY.get(str(eb))
            if ekey and isinstance(eval_num, (int, float)) and ref_stats.get(ekey) is not None:
                if not math.isclose(float(eval_num), float(ref_stats[ekey]), rel_tol=0.05, abs_tol=1e-3):
                    errors.append(f"Error bar parity error for {grp} ({eb}): plotted={eval_num} != source={ref_stats[ekey]}")

    # 7. Caption, error-bar disclosure & units
    cap = body.get("annotations_and_caption", {})
    if not isinstance(cap, dict) or not cap.get("figure_caption") or not cap.get("units"):
        errors.append("annotations_and_caption must include figure_caption and units")
    elif res.get("status") == "success":
        cap_txt = str(cap.get("figure_caption", "")) + " " + str(cap.get("sample_size_note", ""))
        used_ebs = {str(ps.get("error_bar_type")) for ps in (plotted if isinstance(plotted, list) else []) if isinstance(ps, dict) and ps.get("error_bar_type") not in ("none", "not_applicable", None)}
        missing_ebs = [eb for eb in sorted(used_ebs) if eb.lower() not in cap_txt.lower()]
        if missing_ebs:
            errors.append(f"Caption/sample_size_note must disclose every error bar metric: missing {missing_ebs}")
        if plotted and not re.search(r"\bn\s*[=:]\s*\d+|\bsample size\b", cap_txt, re.I):
            errors.append("Caption/sample_size_note must disclose sample size n")
        known_units = list((profile_data or {}).get("axis_units", {}).values())
        if known_units and str(cap.get("units", "")).strip().lower() in ("", "unknown", "unspecified", "none", "n/a"):
            errors.append("annotations_and_caption.units must not be unknown when dataset unit is specified")

    # 8. Rendered figures & reproducible script existence + DPI check
    artifacts = body.get("figure_artifacts", [])
    if res.get("status") == "success" and (not isinstance(artifacts, list) or not artifacts):
        errors.append("figure_artifacts must list exported figure files when status=='success'")
    for art in artifacts if isinstance(artifacts, list) else []:
        if isinstance(art, dict) and art.get("path"):
            p = Path(art["path"])
            if not p.is_absolute():
                p = out_dir / p
            if not p.exists() or p.stat().st_size == 0:
                errors.append(f"Missing or empty figure artifact: {art['path']}")
    if res.get("status") == "success":
        audit_rep = audit_directory(out_dir, min_dpi=300)
        if not audit_rep["valid"]:
            errors.extend(f"Figure audit failed: {e}" for e in audit_rep["errors"])

    repro = body.get("reproducibility", {})
    spath = repro.get("script_path") if isinstance(repro, dict) else None
    if res.get("status") == "success":
        if not spath:
            errors.append("reproducibility.script_path is required")
        else:
            sp = Path(spath) if Path(spath).is_absolute() else (out_dir / str(spath))
            if not sp.exists() or sp.stat().st_size == 0:
                errors.append(f"Missing reproducible plotting script: {spath}")

    # 9. Evidence provenance check
    corpus = collect_corpus_strings(input_dir, profile_data)
    ev_list = res.get("evidence", [])
    if res.get("status") in ("success", "partial") and (not isinstance(ev_list, list) or not ev_list):
        errors.append("evidence must be non-empty for success/partial status")
    for idx, ev in enumerate(ev_list if isinstance(ev_list, list) else []):
        if not isinstance(ev, dict) or not ev.get("source_document_id") or not ev.get("locator"):
            errors.append(f"evidence[{idx}] missing source_document_id or locator")
            continue
        ex = str(ev.get("verbatim_excerpt", ""))
        if not ex.strip():
            errors.append(f"evidence[{idx}] empty verbatim_excerpt")
        elif corpus and norm_cmp(ex) not in corpus:
            errors.append(f"evidence[{idx}] verbatim_excerpt not grounded in input corpus: {ex[:80]!r}")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate visualization outputs for challenge-9562cc8d.")
    ap.add_argument("--case-json", required=True, type=Path)
    ap.add_argument("--profile-json", required=False, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--input-dir", required=False, type=Path)
    ap.add_argument("--out", required=False, type=Path)
    args = ap.parse_args()

    in_dir = args.input_dir or args.case_json.parent
    report = validate(args.case_json, args.profile_json, args.out_dir, in_dir)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
