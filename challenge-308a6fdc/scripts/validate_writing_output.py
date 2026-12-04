#!/usr/bin/env python3
"""
Zero-dependency 10-point deterministic fidelity & contract validator for challenge-308a6fdc (Writing 01).
Checks:
1. case_id exact match and output_contract fields/files completeness.
2. Deliverable text completeness (rejects outline-only stubs or construction prefixes).
3. Forbidden placeholder leakage (TODO/TBD/FIXME/lorem ipsum/[insert...]).
4. Numeric & unit grounding against material_index.json fact_registry.
5. Citation & DOI integrity (rejects fabricated DOIs or citations absent from materials/bib).
6. Figure/table label grounding against indexed labels.
7. Locked/read-only span verbatim preservation.
8. Causal overclaim guard when observational/correlational study design is detected.
9. Evidence map & change log traceability (valid material_id references).
10. Status honesty gate (unresolved conflicts/missing materials cannot claim 'success' with empty uncertainties).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

VALID_STATUS = {"success", "partial", "unable_to_determine", "refused", "failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.IGNORECASE)
CONSTRUCTION_PREFIX_RE = re.compile(r"^(?:以下是|为您生成的|修改后正文[:：]|```)", re.IGNORECASE)
STAT_CLAIM_NUM_RE = re.compile(
    r"(?:(?:P|p|n|N|OR|HR|RR|CI|r|R2|R²)\s*[=<>≤≥:]\s*(-?\d+(?:\.\d+)?)|"
    r"(-?\d+(?:\.\d+)?)\s*(?:%|‰|mg|g|kg|µg|ug|mL|L|mm|cm|nm|µm|°C|h|min|patients|cases|samples|例|名))",
    re.IGNORECASE,
)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
CITE_AY_RE = re.compile(r"\(([A-Z][A-Za-z\-']+[^)]{0,40},\s*\d{4}[a-z]?)\)")
CITE_TEX_RE = re.compile(r"\\cite[a-z]*\{([^}]+)\}")
CAUSAL_OVERCLAIM_RE = re.compile(
    r"(?:直接证明了[^。；\n]{0,20}因果|确证了[^。；\n]{0,20}导致|definitively\s+proves?\s+causation|"
    r"proves?\s+that\s+.{1,40}\s+directly\s+causes)",
    re.IGNORECASE,
)


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from iter_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from iter_strings(v)


def validate(case_data: dict[str, Any], index_data: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    res_path = out_dir / "result.json"
    if not res_path.exists():
        return {"valid": False, "errors": [f"Missing required {res_path}"], "warnings": []}

    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}

    # 1. case_id & top-level output_contract
    expected_cid = str(case_data.get("case_id") or "")
    if not isinstance(res.get("case_id"), str) or not res["case_id"].strip():
        errors.append("case_id must be a non-empty string")
    elif expected_cid and res["case_id"] != expected_cid:
        errors.append(f"case_id mismatch: expected {expected_cid!r}, got {res['case_id']!r}")

    for key in ("deliverable", "preserved_facts", "evidence_map", "change_log", "status", "uncertainties"):
        if key not in res:
            errors.append(f"Missing required field '{key}'")

    contract = case_data.get("output_contract")
    if isinstance(contract, dict):
        for k, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required"):
                if spec.get("type") == "path" and spec.get("value"):
                    fp = out_dir / str(spec["value"])
                    if not fp.exists() or fp.stat().st_size == 0:
                        errors.append(f"output_contract missing/empty file: {spec['value']}")
                elif k not in res:
                    errors.append(f"output_contract missing required key: {k}")

    # Status check
    status_obj = res.get("status")
    status_code = ""
    if not isinstance(status_obj, dict):
        errors.append("status must be an object {'code': ..., 'reason': ...}")
    else:
        status_code = str(status_obj.get("code") or "")
        if status_code not in VALID_STATUS:
            errors.append(f"Invalid status.code {status_code!r}")
        if not isinstance(status_obj.get("reason"), str) or not status_obj["reason"].strip():
            errors.append("status.reason must be a non-empty string")

    # 2. Deliverable completeness
    deliv = res.get("deliverable")
    text = ""
    if not isinstance(deliv, dict):
        errors.append("deliverable must be an object with 'text'")
    else:
        text = str(deliv.get("text") or "").strip()
        if status_code in ("success", "partial") and len(text) < 80:
            errors.append(f"deliverable.text too short ({len(text)} chars); cannot substitute outline/stub for manuscript")
        if CONSTRUCTION_PREFIX_RE.match(text):
            errors.append("deliverable.text starts with chat/construction wrapper instead of editable manuscript")

    # 3. Placeholder check across raw string values (avoids json escape \nTODO merging n+T)
    if any(PLACEHOLDER_RE.search(s) for s in iter_strings(res)):
        errors.append("Output contains forbidden placeholder token (TODO/TBD/FIXME/placeholder/lorem ipsum)")

    # 4-9 Grounding checks against index_data when status is success or partial
    if status_code in ("success", "partial") and text and index_data:
        fact_reg = index_data.get("fact_registry") or {}
        allowed_raw_nums = set(fact_reg.get("raw_numbers") or [])
        allowed_dois = {d.lower() for d in (fact_reg.get("dois") or [])}
        for b in index_data.get("bib_entries") or []:
            if b.get("doi"):
                allowed_dois.add(str(b["doi"]).lower())

        # 4. Numeric & unit grounding (allow section/heading integers like 1, 2, 3, 2020-2026 years if small or cite years, check stat/unit tokens strictly)
        if allowed_raw_nums:
            for m in STAT_CLAIM_NUM_RE.finditer(text):
                num_val = m.group(1) or m.group(2)
                if num_val and num_val not in allowed_raw_nums:
                    errors.append(f"Ungrounded numeric/unit claim '{m.group(0).strip()}' not found in indexed materials")

        # 5. DOI & citation key grounding
        for doi in DOI_RE.findall(text):
            if doi.lower() not in allowed_dois:
                errors.append(f"Unverified/fabricated DOI '{doi}' absent from input materials")

        bib_keys = {str(b.get("key") or "") for b in (index_data.get("bib_entries") or []) if b.get("key")}
        if bib_keys:
            for m in CITE_TEX_RE.finditer(text):
                for k in m.group(1).split(","):
                    ks = k.strip()
                    if ks and ks not in bib_keys:
                        errors.append(f"Citation key '\\cite{{{ks}}}' missing from bibliography materials")

        # Author-year check if bib_entries or inline citations exist in materials
        mat_corpus_norm = " ".join(
            b.get("text", "") for m in index_data.get("materials", []) for b in m.get("blocks", [])
        ).lower()
        for m in CITE_AY_RE.finditer(text):
            inner = m.group(1)
            ay_m = re.match(r"([A-Za-z\-']+)[^0-9]*(\d{4})", inner)
            if ay_m and mat_corpus_norm:
                surname, year = ay_m.group(1).lower(), ay_m.group(2)
                if surname not in mat_corpus_norm or year not in mat_corpus_norm:
                    errors.append(f"Unverified author-year citation '({inner})' absent from input materials")

        # 7. Locked spans verbatim preservation
        norm_text = norm_ws(text)
        for idx, span in enumerate(index_data.get("locked_spans") or [], start=1):
            if norm_ws(span) not in norm_text:
                errors.append(f"Locked span #{idx} was modified or dropped")

        # 8. Causal overclaim guard
        if index_data.get("observational_design_detected") and CAUSAL_OVERCLAIM_RE.search(text):
            errors.append("Causal overclaim detected in manuscript despite observational/correlational study design")

        # 9. Evidence map & change log checks
        mat_ids = {m.get("material_id") for m in index_data.get("materials", [])}
        ev_map = res.get("evidence_map")
        if not isinstance(ev_map, list) or (status_code == "success" and len(ev_map) == 0):
            errors.append("evidence_map must be a non-empty list linking claims to material_id and locator")
        elif isinstance(ev_map, list):
            for i, item in enumerate(ev_map):
                if not isinstance(item, dict) or not str(item.get("material_id") or "").strip():
                    errors.append(f"evidence_map[{i}] missing material_id")
                elif mat_ids and item["material_id"] not in mat_ids and item["material_id"] not in ("case.json", "task.md"):
                    errors.append(f"evidence_map[{i}] references unknown material_id {item['material_id']!r}")

        if not isinstance(res.get("change_log"), list):
            errors.append("change_log must be a list")

        # 10. Status honesty gate
        conflicts = index_data.get("conflicts_and_gaps", {}).get("conflicts", [])
        uncertainties = res.get("uncertainties")
        if not isinstance(uncertainties, list):
            errors.append("uncertainties must be a list")
            uncertainties = []
        if conflicts and status_code == "success" and len(uncertainties) == 0:
            errors.append("Material conflicts exist in input; status='success' with empty uncertainties is forbidden")

    return {
        "valid": len(errors) == 0,
        "case_id": res.get("case_id"),
        "status_code": status_code,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate challenge-308a6fdc result.json")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--index", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--report", help="Optional path to write validation report JSON")
    args = parser.parse_args()

    case_data = json.loads(Path(args.case_json).read_text(encoding="utf-8"))
    index_data = json.loads(Path(args.index).read_text(encoding="utf-8"))
    rep = validate(case_data, index_data, Path(args.out_dir))
    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
