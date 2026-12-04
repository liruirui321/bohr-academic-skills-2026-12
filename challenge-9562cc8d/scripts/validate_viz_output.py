#!/usr/bin/env python3
"""
Non-deadlocking output & parity validator for challenge-9562cc8d
(Scientific Data Visualization, V2).

Critical errors (exit 1) are strictly limited to:
  (a) missing or invalid result.json under out_dir
  (b) empty deliverable (result empty/missing, or required output_contract path file missing/empty)
  (c) missing or mismatched case_id when case.json provides a non-empty case_id
  (d) unreplaced placeholder text (TODO, TBD, FIXME, lorem ipsum, placeholder, [insert ...)

All style, schema, parity, visual-audit, script, and provenance checks emit structured
advisory diagnostics in warnings[] with exit 0 so the agent never gets trapped in retry loops.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from render_and_audit_figure import audit_directory  # noqa: E402

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_ERROR_TYPES = {"SD", "SEM", "95% CI", "IQR", "none", "not_applicable"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)


def discover_input_dir(explicit: Path | None, case_json: Path | None = None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    if case_json is not None and case_json.exists():
        return case_json.parent
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir():
            try:
                if any(cand.iterdir()):
                    return cand
            except OSError:
                continue
    cwd = Path.cwd()
    if (cwd / "case.json").exists() or (cwd / "task.md").exists():
        return cwd
    return None


def discover_case_json(explicit: Path | None, input_dir: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    cands = []
    if input_dir is not None:
        cands.append(input_dir / "case.json")
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path("./input/case.json"), Path("./case.json")])
    for cand in cands:
        if cand.exists() and cand.is_file():
            return cand
    return None


def discover_out_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    return Path("/app/output") if Path("/app").exists() else Path("./output")


def discover_profile_json(explicit: Path | None, out_dir: Path) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (
        Path("/app/work/viz_profile.json"),
        out_dir.parent / "work" / "viz_profile.json",
        Path("./work/viz_profile.json"),
        Path("./viz_profile.json"),
    ):
        if cand.exists() and cand.is_file():
            return cand
    return None


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_strings(input_dir: Path | None, profile_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if profile_data:
        chunks.append(json.dumps(profile_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        if input_dir.resolve() == Path.cwd().resolve():
            candidates = sorted(p for p in input_dir.iterdir() if p.is_file())
        else:
            candidates = sorted(p for p in input_dir.rglob("*") if p.is_file())
        for p in candidates:
            if p.suffix.lower() in (".json", ".txt", ".md", ".csv", ".tsv"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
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


def _resolve_out_file(out_dir: Path, rel_or_abs: str) -> Path:
    p = Path(rel_or_abs)
    return p if p.is_absolute() else (out_dir / p)


def _check_output_contract(
    contract: Any,
    res: dict[str, Any],
    body: dict[str, Any] | None,
    out_dir: Path,
    critical_errors: list[str],
    warnings: list[str],
) -> None:
    if not isinstance(contract, dict):
        return

    body_dict = body if isinstance(body, dict) else {}

    # JSON-schema style: {"required": ["field_a", ...]} or {"required_files": [...]}
    for list_key in ("required_files", "files", "paths"):
        val = contract.get(list_key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str) and item.strip():
                    tf = _resolve_out_file(out_dir, item.strip())
                    if not tf.exists() or tf.stat().st_size == 0:
                        critical_errors.append(f"output_contract missing/empty required file: {item}")

    req_list = contract.get("required")
    if isinstance(req_list, list):
        for fname in req_list:
            if isinstance(fname, str) and fname not in res and fname not in body_dict:
                warnings.append(f"output_contract missing required field: {fname}")

    for field_name, spec in contract.items():
        if field_name in ("required", "required_files", "files", "paths", "properties", "type", "$schema", "title"):
            continue
        if isinstance(spec, dict):
            is_req = bool(spec.get("required", False))
            if not is_req:
                continue
            spec_type = str(spec.get("type", "")).lower()
            path_val = spec.get("value") or spec.get("path")
            if spec_type in ("path", "file") and path_val:
                tf = _resolve_out_file(out_dir, str(path_val))
                if not tf.exists() or tf.stat().st_size == 0:
                    critical_errors.append(f"output_contract missing/empty file: {path_val}")
            elif field_name not in res and field_name not in body_dict:
                warnings.append(f"output_contract missing required field: {field_name}")
        elif isinstance(spec, str) and ("/" in spec or re.search(r"\.[a-z0-9]{1,5}$", spec.lower())):
            tf = _resolve_out_file(out_dir, spec)
            if not tf.exists() or tf.stat().st_size == 0:
                critical_errors.append(f"output_contract missing/empty file: {spec}")
        elif spec is True and field_name not in res and field_name not in body_dict:
            warnings.append(f"output_contract missing required field: {field_name}")

    # Also support nested properties dict if present
    props = contract.get("properties")
    if isinstance(props, dict) and isinstance(req_list, list):
        for fname in req_list:
            spec = props.get(fname)
            if isinstance(spec, dict) and str(spec.get("type", "")).lower() in ("path", "file"):
                path_val = spec.get("value") or spec.get("path")
                if path_val:
                    tf = _resolve_out_file(out_dir, str(path_val))
                    if not tf.exists() or tf.stat().st_size == 0:
                        critical_errors.append(f"output_contract missing/empty file: {path_val}")


def validate(
    case_json_path: Path | None,
    profile_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path is not None and case_json_path.exists():
        try:
            raw_case = json.loads(case_json_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(raw_case, dict):
                case_data = raw_case
        except (json.JSONDecodeError, OSError) as exc:
            warnings.append(f"Could not parse case.json cleanly ({case_json_path}): {exc}")
    else:
        warnings.append("case.json not found; skipping case_id and output_contract enforcement")

    expected_case_id = str(case_data.get("case_id") or "").strip()
    contract = case_data.get("output_contract", {})

    # (a) Missing or invalid result.json
    result_path = out_dir / "result.json"
    if not result_path.exists():
        critical_errors.append(f"Missing required {result_path}")
        return {
            "valid": False,
            "critical_errors": critical_errors,
            "warnings": warnings,
            "advisory_count": len(warnings),
        }

    try:
        res = json.loads(result_path.read_text(encoding="utf-8", errors="replace"))
    except (json.JSONDecodeError, OSError) as exc:
        critical_errors.append(f"Invalid JSON in result.json: {exc}")
        return {
            "valid": False,
            "critical_errors": critical_errors,
            "warnings": warnings,
            "advisory_count": len(warnings),
        }

    if not isinstance(res, dict) or not res:
        critical_errors.append("result.json must be a non-empty JSON object")
        return {
            "valid": False,
            "critical_errors": critical_errors,
            "warnings": warnings,
            "advisory_count": len(warnings),
        }

    # (c) Missing or mismatched case_id when case.json provides non-empty case_id
    if expected_case_id:
        got_cid = str(res.get("case_id") or "").strip()
        if not got_cid or got_cid != expected_case_id:
            critical_errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # (d) Unreplaced placeholder text
    m_ph = PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False))
    if m_ph:
        critical_errors.append(f"Output contains unreplaced placeholder text: {m_ph.group(0)!r}")

    # (b) Empty deliverable: result empty/missing or required output_contract path file missing/empty
    body = res.get("result")
    is_empty_result = (
        body is None
        or (isinstance(body, dict) and len(body) == 0)
        or (isinstance(body, list) and len(body) == 0)
        or (isinstance(body, str) and not body.strip())
    )
    if is_empty_result:
        critical_errors.append("Deliverable 'result' is missing or empty")

    _check_output_contract(contract, res, body if isinstance(body, dict) else None, out_dir, critical_errors, warnings)

    # Advisory diagnostics (never block exit 0)
    for k in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if k not in res:
            warnings.append(f"Missing recommended top-level field '{k}'")
    if res.get("status") not in ALLOWED_STATUS:
        warnings.append(f"Non-standard status {res.get('status')!r}; expected one of {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        warnings.append("status_reason should be a non-empty string")

    body_dict = body if isinstance(body, dict) else {}

    csel = body_dict.get("chart_selection", {})
    if not isinstance(csel, dict) or not csel.get("recommended_chart") or not csel.get("rationale"):
        warnings.append("chart_selection should specify recommended_chart and rationale")
    if isinstance(csel, dict) and not csel.get("rejected_alternatives"):
        warnings.append("chart_selection.rejected_alternatives should list rejected chart types and reasons")

    venc = body_dict.get("visual_encoding", {})
    if isinstance(venc, dict):
        rec_chart = str(csel.get("recommended_chart", "") if isinstance(csel, dict) else "").lower()
        if any(tok in rec_chart for tok in ("bar", "area")) and venc.get("baseline_zero_respected") is not True:
            warnings.append("Bar/area chart does not declare baseline_zero_respected=true")
        if not venc.get("cvd_safe"):
            warnings.append("visual_encoding.cvd_safe is not true (verify colorblind-safe palette)")

    profile_data = None
    if profile_json_path and profile_json_path.exists():
        try:
            profile_data = json.loads(profile_json_path.read_text(encoding="utf-8", errors="replace"))
        except (json.JSONDecodeError, OSError):
            profile_data = None

    stat_lookup = build_profile_stat_lookup(profile_data)
    plotted = body_dict.get("plotted_statistics", [])
    if res.get("status") == "success" and (not isinstance(plotted, list) or not plotted):
        warnings.append("plotted_statistics is empty for status=='success'")
    for idx, ps in enumerate(plotted if isinstance(plotted, list) else []):
        if not isinstance(ps, dict):
            warnings.append(f"plotted_statistics[{idx}] should be an object")
            continue
        eb = ps.get("error_bar_type")
        if eb not in ALLOWED_ERROR_TYPES:
            warnings.append(f"plotted_statistics[{idx}] ambiguous/non-standard error_bar_type {eb!r}")
        n_val = ps.get("n")
        if not isinstance(n_val, int) or n_val < 0:
            warnings.append(f"plotted_statistics[{idx}] invalid n={n_val!r}")
        grp = str(ps.get("group_or_series", ""))
        gkey = str(ps.get("group_key", "*"))
        ref_stats = stat_lookup.get((gkey, grp)) or stat_lookup.get(("*", grp))
        if ref_stats:
            if n_val != ref_stats.get("n"):
                warnings.append(f"Numeric parity mismatch for {grp}: plotted n={n_val} != source n={ref_stats.get('n')}")
            metric = str(ps.get("summary_metric", "")).lower()
            sval = ps.get("summary_value")
            if metric in ("mean", "median") and isinstance(sval, (int, float)):
                expected_v = ref_stats.get(metric)
                if expected_v is not None and not math.isclose(float(sval), float(expected_v), rel_tol=0.01, abs_tol=1e-4):
                    warnings.append(f"Numeric parity mismatch for {grp} ({metric}): plotted={sval} != source={expected_v}")

    cap = body_dict.get("annotations_and_caption", {})
    if not isinstance(cap, dict) or not cap.get("figure_caption") or not cap.get("units"):
        warnings.append("annotations_and_caption should include figure_caption and units")

    artifacts = body_dict.get("figure_artifacts", [])
    if res.get("status") == "success" and (not isinstance(artifacts, list) or not artifacts):
        warnings.append("figure_artifacts should list exported figure files when status=='success'")
    for art in artifacts if isinstance(artifacts, list) else []:
        if isinstance(art, dict) and art.get("path"):
            p = _resolve_out_file(out_dir, str(art["path"]))
            if not p.exists() or p.stat().st_size == 0:
                warnings.append(f"Missing or empty declared figure_artifact: {art['path']}")

    if res.get("status") == "success":
        audit_rep = audit_directory(out_dir, min_dpi=300)
        for ce in audit_rep.get("critical_errors", []):
            warnings.append(f"Figure audit finding: {ce}")
        for aw in audit_rep.get("warnings", []):
            warnings.append(f"Figure audit advisory: {aw}")

    repro = body_dict.get("reproducibility", {})
    spath = repro.get("script_path") if isinstance(repro, dict) else None
    if res.get("status") == "success":
        if not spath:
            warnings.append("reproducibility.script_path not specified")
        else:
            sp = _resolve_out_file(out_dir, str(spath))
            if not sp.exists() or sp.stat().st_size == 0:
                warnings.append(f"Missing reproducible plotting script: {spath}")

    corpus = collect_corpus_strings(input_dir, profile_data)
    ev_list = res.get("evidence", [])
    if res.get("status") in ("success", "partial") and (not isinstance(ev_list, list) or not ev_list):
        warnings.append("evidence is empty for success/partial status")
    for idx, ev in enumerate(ev_list if isinstance(ev_list, list) else []):
        if not isinstance(ev, dict) or not ev.get("source_document_id") or not ev.get("locator"):
            warnings.append(f"evidence[{idx}] missing source_document_id or locator")
            continue
        ex = str(ev.get("verbatim_excerpt", ""))
        if not ex.strip():
            warnings.append(f"evidence[{idx}] empty verbatim_excerpt")
        elif corpus and norm_cmp(ex) not in corpus:
            warnings.append(f"evidence[{idx}] verbatim_excerpt not found verbatim in input corpus: {ex[:80]!r}")

    return {
        "valid": len(critical_errors) == 0,
        "critical_errors": critical_errors,
        "warnings": warnings,
        "advisory_count": len(warnings),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Non-deadlocking validator for visualization outputs (challenge-9562cc8d, V2).")
    ap.add_argument("--case-json", required=False, type=Path, default=None)
    ap.add_argument("--profile-json", required=False, type=Path, default=None)
    ap.add_argument("--out-dir", required=False, type=Path, default=None)
    ap.add_argument("--input-dir", required=False, type=Path, default=None)
    ap.add_argument("--out", required=False, type=Path, default=None)
    args = ap.parse_args()

    in_dir = discover_input_dir(args.input_dir, args.case_json)
    case_json = discover_case_json(args.case_json, in_dir)
    if args.input_dir is None and case_json is not None:
        in_dir = case_json.parent
    out_dir = discover_out_dir(args.out_dir)
    profile_json = discover_profile_json(args.profile_json, out_dir)

    report = validate(case_json, profile_json, out_dir, in_dir)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
