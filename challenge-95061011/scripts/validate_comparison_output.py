#!/usr/bin/env python3
"""Deterministic provenance, comparability-gate, and anti-pooling validator for challenge-95061011."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from inspect_corpus_workorder import MANDATORY_AXES, POOLING_GUARDS, discover_input_dir, norm_cmp  # noqa: E402

ALLOWED_STATUS = {"success", "partial", "unreadable", "cannot_determine", "failed"}
ALLOWED_REL_TYPES = {"corroborated_agreement", "complementary_scope", "version_time_evolution", "direct_contradiction"}
NOT_REPORTED_VALS = {"not_reported", "not_reported_in_doc"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
NUMERIC_VAL_RE = re.compile(r"^[-+]?\d+(?:\.\d+)?$")


def validate(case_json_path: Path, corpus_index_path: Path, out_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    if not case_json_path.exists() or not corpus_index_path.exists():
        return {"valid": False, "errors": [f"Missing case.json or corpus_index.json ({case_json_path}, {corpus_index_path})"], "warnings": []}
    case_data = json.loads(case_json_path.read_text(encoding="utf-8-sig"))
    cindex = json.loads(corpus_index_path.read_text(encoding="utf-8"))
    expected_cid, contract = case_data.get("case_id") or cindex.get("case_id") or "", case_data.get("output_contract", {})
    res_path = out_dir / "result.json"
    if not res_path.exists():
        return {"valid": False, "errors": [f"Missing {res_path}"], "warnings": []}
    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}

    if res.get("case_id") != expected_cid:
        errors.append(f"case_id mismatch: expected {expected_cid!r}, got {res.get('case_id')!r}")
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path":
                if fname in res:
                    errors.append(f"output_contract path spec '{fname}' copied as top-level key in result.json")
                if spec.get("required") and spec.get("value"):
                    tf = out_dir / str(spec["value"])
                    if not tf.exists() or tf.stat().st_size == 0:
                        errors.append(f"output_contract missing or empty file: {spec['value']}")
    for bad_top in ("result.json", "result_json"):
        if bad_top in res:
            errors.append(f"Forbidden path spec key '{bad_top}' at top level of result.json")
    allowed_top = {"case_id", "result", "evidence", "status", "status_reason", "uncertainties"} | ({k for k, v in contract.items() if not (isinstance(v, dict) and v.get("type") == "path")} if isinstance(contract, dict) else set())
    if extra_top := sorted(k for k in res if k not in allowed_top):
        errors.append(f"Unexpected top-level key(s) in result.json: {extra_top}")
    allowed_files = {"result.json"} | ({str(v.get("value")) for v in contract.values() if isinstance(v, dict) and v.get("type") == "path" and v.get("value")} if isinstance(contract, dict) else set())
    if sidecars := sorted(p.name for p in out_dir.iterdir() if p.is_file() and not p.name.startswith(".") and p.name not in allowed_files):
        errors.append(f"Unrequested sidecar file(s) in output dir: {sidecars}")
    for k in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if k not in res:
            errors.append(f"Missing required top-level key '{k}'")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be non-empty string")
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains forbidden placeholder text")
    result_obj = res.get("result", {})
    if not isinstance(result_obj, dict):
        return {"valid": False, "errors": errors + ["result must be an object"], "warnings": []}

    doc_para_map = {str(d.get("source_document_id", "")): {str(p.get("paragraph_id", "")): str(p.get("text", "")) for p in d.get("paragraphs", [])} for d in cindex.get("documents", [])}
    doc_full_norm = {did: norm_cmp(" ".join(pmap.values())) for did, pmap in doc_para_map.items()}
    all_known_ids = set(doc_para_map) | {str(x.get("source_document_id", "")) for x in cindex.get("excluded_or_unreadable_documents", []) if isinstance(x, dict)}

    docs_covered = result_obj.get("documents_covered", [])
    matrix = result_obj.get("comparison_matrix", [])
    excluded_ids = {str(x.get("source_document_id", "")) for x in result_obj.get("excluded_or_unreadable_documents", []) if isinstance(x, dict)}
    covered_set = {str(x) for x in docs_covered} if isinstance(docs_covered, list) else set()
    partial_unreadable_ok = len(excluded_ids) >= 1 and len(covered_set | excluded_ids) >= 2 and status in ("partial", "cannot_determine", "unreadable")
    if not partial_unreadable_ok:
        if not isinstance(docs_covered, list) or len(covered_set) < 2:
            errors.append("Single-paper summary rejected: documents_covered must include >= 2 distinct corpus documents")
        if not isinstance(matrix, list) or len(matrix) < 2:
            errors.append("Single-paper summary rejected: comparison_matrix must cover >= 2 corpus documents")
    if len(all_known_ids) >= 2 and (unaccounted := sorted(all_known_ids - covered_set - excluded_ids)):
        errors.append(f"Corpus documents omitted from comparison without exclusion record: {unaccounted}")

    matrix_doc_fields: dict[str, dict[str, dict[str, Any]]] = {}
    unreported_cells_found: list[tuple[str, str]] = []
    for row in matrix if isinstance(matrix, list) else []:
        if not isinstance(row, dict):
            errors.append("comparison_matrix entries must be objects")
            continue
        did = str(row.get("source_document_id", ""))
        if did not in doc_para_map:
            errors.append(f"comparison_matrix references unknown source_document_id {did!r}")
            continue
        fields = row.get("fields", {})
        if not isinstance(fields, dict) or not fields:
            errors.append(f"comparison_matrix row for {did!r} has empty fields")
            continue
        matrix_doc_fields[did] = fields
        for fname, cell in fields.items():
            if not isinstance(cell, dict):
                errors.append(f"Cell {did}.{fname} must be a provenance object")
                continue
            if str(cell.get("source_document_id", "")) != did:
                errors.append(f"Cell {did}.{fname} source_document_id mismatch")
            val, cstatus = cell.get("value"), cell.get("cell_status", "")
            if str(val).lower() in NOT_REPORTED_VALS or cstatus == "not_reported":
                unreported_cells_found.append((did, fname))
                continue
            pid = cell.get("paragraph_id")
            if not isinstance(pid, str) or not pid.strip():
                errors.append(f"Populated cell {did}.{fname} missing paragraph_id")
            elif pid not in doc_para_map[did]:
                errors.append(f"Cell {did}.{fname} references non-existent paragraph_id {pid!r} in {did!r}")
            elif (ex := str(cell.get("verbatim_excerpt", "")).strip()):
                ex_norm = norm_cmp(ex)
                if len(ex_norm) >= 6 and ex_norm not in norm_cmp(doc_para_map[did][pid]) and ex_norm not in doc_full_norm[did]:
                    errors.append(f"Cross-paper attribution swap or fabricated excerpt in {did}.{fname} ({pid}): {ex[:60]!r}")
            if (isinstance(val, (int, float)) or (isinstance(val, str) and NUMERIC_VAL_RE.match(val.strip()))) and not str(cell.get("unit", "")).strip():
                errors.append(f"Numeric cell {did}.{fname}={val!r} missing 'unit' field")

        m_cell, pm_cell, pv_cell = fields.get("metric", {}), fields.get("primary_metric", {}), fields.get("performance_value", {})
        metric_nr = any(isinstance(c, dict) and (c.get("cell_status") == "not_reported" or str(c.get("value", "")).lower() in NOT_REPORTED_VALS) for c in (m_cell, pm_cell))
        pv_pop = isinstance(pv_cell, dict) and pv_cell.get("cell_status") != "not_reported" and pv_cell.get("value") is not None and str(pv_cell.get("value", "")).lower() not in NOT_REPORTED_VALS
        if metric_nr and pv_pop:
            errors.append(f"Contradictory unreported metric alongside populated performance_value in {did}")

    comp = result_obj.get("comparability_assessment", {})
    if not isinstance(comp, dict):
        errors.append("comparability_assessment must be an object")
        comp = {}
    axes_tested = [str(a).lower() for a in (comp.get("axes_tested") or [])]
    if missing_axes := [ax for ax in MANDATORY_AXES if ax not in axes_tested]:
        errors.append(f"comparability_assessment missing mandatory axes: {missing_axes}")

    checks = comp.get("pairwise_or_group_checks", [])
    if (not isinstance(checks, list) or not checks) and len(covered_set) >= 2:
        errors.append("comparability_assessment.pairwise_or_group_checks must be non-empty")
        checks = []

    noncomp_pairs: set[frozenset[str]] = set()
    any_noncomp = False
    for chk in checks if isinstance(checks, list) else []:
        if not isinstance(chk, dict) or not isinstance((astat := chk.get("axis_status")), dict):
            errors.append("Each comparability check must include axis_status object")
            continue
        for ax in MANDATORY_AXES:
            if ax not in astat:
                errors.append(f"Comparability check for {chk.get('group')} missing axis '{ax}'")
        grp = [str(d) for d in (chk.get("group") or [])]
        if any(str(astat.get(ax, "")).lower() == "noncomparable" for ax in MANDATORY_AXES):
            any_noncomp = True
        if (chk.get("overall_comparable") is False) or any(str(astat.get(ax, "")).lower() in ("noncomparable", "unreported") for ax in MANDATORY_AXES):
            for i in range(len(grp)):
                for j in range(i + 1, len(grp)):
                    noncomp_pairs.add(frozenset((grp[i], grp[j])))

    subsets = result_obj.get("comparable_subsets", [])
    if not isinstance(subsets, list):
        errors.append("comparable_subsets must be a list")
        subsets = []
    for sub in subsets:
        if not isinstance(sub, dict) or len(sub_docs := [str(d) for d in (sub.get("documents") or [])]) < 2:
            continue
        for i in range(len(sub_docs)):
            for j in range(i + 1, len(sub_docs)):
                if frozenset((sub_docs[i], sub_docs[j])) in noncomp_pairs:
                    errors.append(f"ILLEGAL_POOLING: subset {sub.get('subset_id')} pools noncomparable documents {sub_docs[i]} and {sub_docs[j]}")
        for ax in POOLING_GUARDS:
            vals_in_sub, units_in_sub = set(), set()
            for sd in sub_docs:
                cell = matrix_doc_fields.get(sd, {}).get(ax)
                if isinstance(cell, dict):
                    v = norm_cmp(str(cell.get("value", "")))
                    if v and v not in NOT_REPORTED_VALS:
                        vals_in_sub.add(v)
                    if ax == "metric" and (u := norm_cmp(str(cell.get("unit", "")))) not in ("", "none", "unit_not_reported", "not_reported", "not_reported_in_doc"):
                        units_in_sub.add(u)
            if len(vals_in_sub) > 1:
                errors.append(f"ILLEGAL_POOLING: subset {sub.get('subset_id')} pools mismatched '{ax}' values: {sorted(vals_in_sub)}")
            if len(units_in_sub) > 1:
                errors.append(f"ILLEGAL_POOLING: subset {sub.get('subset_id')} pools mismatched 'units': {sorted(units_in_sub)}")

    if any_noncomp and not (isinstance(result_obj.get("noncomparable_conditions"), list) and result_obj["noncomparable_conditions"]):
        errors.append("Noncomparable conditions detected in comparability_assessment but noncomparable_conditions list is empty")
    if unreported_cells_found and not (isinstance(result_obj.get("unreported_conditions"), list) and result_obj["unreported_conditions"]):
        errors.append(f"Matrix contains not_reported cells {unreported_cells_found} but unreported_conditions list is empty")

    def _valid_prov(did: str, pid: str) -> bool:
        return did in doc_para_map and pid in doc_para_map[did]

    for conf in result_obj.get("conflict_attributions", []) or []:
        if isinstance(conf, dict):
            prov = conf.get("provenance", [])
            if not isinstance(prov, list) or not prov:
                errors.append(f"Conflict {conf.get('conflict_id')} missing provenance entries")
            for p in (prov if isinstance(prov, list) else []):
                if not _valid_prov(str(p.get("source_document_id", "")), str(p.get("paragraph_id", ""))):
                    errors.append(f"Conflict {conf.get('conflict_id')} cites invalid provenance")

    for rel in result_obj.get("synthesis_relations", []) or []:
        if isinstance(rel, dict):
            if str(rel.get("relation_type", "")) not in ALLOWED_REL_TYPES:
                errors.append(f"Synthesis relation {rel.get('relation_id')} has invalid relation_type {rel.get('relation_type')!r}")
            for side in rel.get("sides", []) or []:
                if not _valid_prov(str(side.get("source_document_id", "")), str(side.get("paragraph_id", ""))):
                    errors.append(f"Synthesis relation {rel.get('relation_id')} cites invalid provenance")

    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    for idx, ev in enumerate(evidence if isinstance(evidence, list) else []):
        if isinstance(ev, dict):
            edid, epid, ex = str(ev.get("source_document_id", "")), str(ev.get("paragraph_id", "")), str(ev.get("verbatim_excerpt", ""))
            if not _valid_prov(edid, epid):
                errors.append(f"evidence[{idx}] cites invalid ({edid!r}, {epid!r})")
            elif ex and len(norm_cmp(ex)) >= 6 and norm_cmp(ex) not in doc_full_norm[edid]:
                errors.append(f"evidence[{idx}] verbatim_excerpt not found in {edid!r}: {ex[:60]!r}")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": []}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate challenge-95061011 multi-document comparison result.")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--corpus-index", type=Path, required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    case_p = args.case_json or (discover_input_dir(args.input_dir or None) / "case.json")
    report = validate(case_p, args.corpus_index, args.out_dir)
    out_txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(out_txt, encoding="utf-8")
    print(out_txt)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
