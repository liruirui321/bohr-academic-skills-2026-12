#!/usr/bin/env python3
"""
V2.0.0 Non-deadlocking Results & Discussion diagnostic validator for challenge-caca73b2 (Writing 10).
- Auto-discovers --case-json, --extracted, and --out-dir (/app/output or ./output).
- Tolerates missing case.json or extracted_data.json cleanly.
- Separates critical_errors (missing/invalid result.json, empty deliverable, case_id mismatch,
  unreplaced placeholders, missing required contract path files) from advisory warnings
  (style/section-bleed/numeric-diff/null-survival/causal-boundary/limitation diagnostics).
- Exits 0 whenever critical_errors is empty so agents never deadlock on heuristic style checks.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

VALID_STATUS = {"success", "partial", "unable_to_determine", "cannot_determine", "refused", "failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.IGNORECASE)
RESULTS_BLEED_RE = re.compile(
    r"(?:consistent\s+with\s+(?:previous|prior|earlier)|in\s+line\s+with\s+(?:prior|previous|earlier)|"
    r"aligns?\s+with\s+(?:prior|previous|earlier)|contrasts?\s+with\s+(?:prior|previous|earlier)|"
    r"previous\s+stud(?:y|ies)|prior\s+reports?|earlier\s+findings|"
    r"we\s+speculate\s+that|underlying\s+mechanism|suggests?\s+a\s+potential\s+mechanism|"
    r"likely\s+(?:mediated|driven|explained)\s+by|may\s+be\s+(?:mediated|explained|attributed)|"
    r"could\s+be\s+attributed\s+to|we\s+hypothesize|"
    r"(?:a\s+key|one|another|main|primary|major)\s+limitation(?:\s+of\s+(?:the|this|our)\s+(?:study|cohort|analysis|work|trial))?\s+(?:is|was)|"
    r"limitations?\s+of\s+(?:this|our)\s+(?:study|cohort|analysis|work)|future\s+studies|"
    r"与既往研究一致|与前人报道相符|与先前研究|既往报道|推测其?潜在?机制|可能由[^。；\n]{0,16}介导|可能归因于|提示其机制|本研究的局限|未来研究)",
    re.IGNORECASE,
)
STAT_CLAIM_RE = re.compile(
    r"(?:(?:P|p|n|N|r|R2|R²|OR|HR|F|t|z|AUC|β|χ²)\s*[=<>≤≥:]\s*(-?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][+-]?\d+)?)|"
    r"(-?\d+(?:\.\d+)?)\s*±\s*(\d+(?:\.\d+)?)|"
    r"(-?\d+(?:,\d{3})*(?:\.\d+)?)\s*(?:%|mg/L|mmol/L|ng/mL|pg/mL|U/L|mg/kg|mg|g|kg|[µμ]g|[µμ]M|mM|mL|L|mm|cm|[µμ]m|nm|°C|℃|h|min|days?|weeks?|months?|years?|patients|cases|samples|fold|times|例|天|周|月|年|倍))",
    re.IGNORECASE,
)
PVAL_RE = re.compile(r"\b[Pp]\s*=\s*(0?\.\d+)\b")
NULL_ACK_RE = re.compile(
    r"(?:no\s+significant|not\s+statistically\s+significant|did\s+not\s+reach\s+significance|"
    r"no\s+difference|无显著|未达显著|无统计学意义|无明显差异|\bn\.s\.)",
    re.IGNORECASE,
)
CAUSAL_OVERCLAIM_RE = re.compile(
    r"(?:establish(?:es|ed)?\s+causality|establish(?:es|ed)?\s+a\s+causal|demonstrate(?:s|d)?\s+a\s+causal|"
    r"definitively\s+prove(?:s|d)?\s+causation|prove(?:s|d)?\s+causation|prove(?:s|d)?\s+that\s+.{1,40}\s+(?:causes?|drives?|induces?)|"
    r"(?:our|this)\s+(?:treatment|intervention|method|approach|study|therapy|drug|exposure)\s+(?:caused|drives|produces)|"
    r"\b(?:caused|causes)\s+(?:this|the|a)\s+(?:improvement|increase|reduction|effect|response|elevation|change)|"
    r"is\s+the\s+direct\s+cause\s+of|directly\s+caused\b|"
    r"证明了[^。；\n]{0,20}因果|证实了[^。；\n]{0,20}因果|直接导致了|确证[^。；\n]{0,20}引起)",
    re.IGNORECASE,
)
CAUSAL_NEG_GUARD_RE = re.compile(
    r"(?:cannot\s+establish|does\s+not\s+prove|do\s+not\s+prove|did\s+not\s+prove|unable\s+to\s+prove|"
    r"did\s+not\s+cause|does\s+not\s+cause|not\s+establish\s+caus|cannot\s+infer\s+caus|"
    r"无法证明|不能证明|不能确立因果|不能推断因果)",
    re.IGNORECASE,
)
LIMITATION_CUE_RE = re.compile(r"(?:limitation|局限性|局限|不足|caveat)", re.IGNORECASE)
CONCRETE_LIM_DETAIL_RE = re.compile(
    r"(?:single[- ]center|retrospective|observational|cross[- ]sectional|unblinded|attrition|missing|assay|"
    r"sample\s+size|power|confound|selection\s+bias|generalizabilit|24\s*h|follow[- ]up|n\s*=|"
    r"单中心|回顾性|观察性|横断面|非盲|失访|缺失|检测限|随访|混杂|偏倚|外推性|样本量.*例)",
    re.IGNORECASE,
)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
CITATION_RE = re.compile(
    r"\\cite(?:p|t|author)?\{([^}]+)\}"
    r"|\[(\d+(?:\s*[-–,]\s*\d+)*)\]"
    r"|([A-Z][A-Za-z-]+(?:\s+(?:et\s+al\.|&\s+[A-Z][A-Za-z-]+|and\s+[A-Z][A-Za-z-]+))?,\s*\d{4}[a-z]?)"
    r"|([A-Z][A-Za-z-]+\s+et\s+al\.\s*\(\d{4}[a-z]?\))"
)
META_LABEL_RE = re.compile(r"(?:\[\s*(?:Results|Discussion|Draft|Note|Author\s*Note)\s*[:\]]|Draft\s+Note:|Note\s+to\s+author:|【(?:结果|讨论|备注|待补充)】)", re.IGNORECASE)


def resolve_existing(candidates: list[Path]) -> Path | None:
    for c in candidates:
        if c and c.exists():
            return c
    return None


def resolve_default_dir(subpath: str) -> Path:
    if Path("/app").exists():
        return Path("/app") / subpath
    return Path.cwd() / subpath


def has_null_ack(text: str) -> bool:
    if NULL_ACK_RE.search(text):
        return True
    for m in re.finditer(r"\b[Pp]\s*([=<>≥])\s*(0?\.\d+)\b", text):
        op, val = m.group(1), float(m.group(2))
        if (op in (">", "≥") and val >= 0.049) or (op == "=" and val >= 0.05):
            return True
    return False


def iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from iter_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from iter_strings(v)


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

    # Critical 1: case_id check when expected_cid is present
    expected_cid = str(case_data.get("case_id") or "")
    actual_cid = res.get("case_id")
    if expected_cid:
        if not isinstance(actual_cid, str) or actual_cid != expected_cid:
            critical_errors.append(f"case_id mismatch: expected {expected_cid!r}, got {actual_cid!r}")

    # Critical 2: output_contract path files
    contract = case_data.get("output_contract") or {}
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    critical_errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif fname not in res:
                warnings.append(f"output_contract field '{fname}' missing at top level of result.json")

    # Critical 3: Non-empty deliverable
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
    deliv = res.get("deliverable")
    deliv_text = str(deliv.get("text") if isinstance(deliv, dict) else (deliv or "")).strip()
    combined = f"{results_sec}\n\n{discussion_sec}".strip() or deliv_text

    if status_code in ("", "success", "partial"):
        if not combined:
            critical_errors.append("Empty deliverable: both deliverable.text and results/discussion sections are empty")
        elif len(results_sec) < 30 and not deliv_text:
            critical_errors.append("Deliverable content is too short or missing")
        elif len(results_sec) < 30 or len(discussion_sec) < 30:
            warnings.append("Either results_section or discussion_section is < 30 chars; verify full two-section output")

    # Critical 4: Unreplaced placeholders
    if any(PLACEHOLDER_RE.search(s) for s in iter_strings(res)):
        critical_errors.append("Output contains forbidden placeholder token (TODO/TBD/FIXME/lorem ipsum/[insert)")

    # Advisory diagnostics (non-blocking warnings)
    for k in ("deliverable", "preserved_facts", "evidence_map", "change_log", "status", "uncertainties"):
        if k not in res:
            warnings.append(f"Recommended field '{k}' missing from result.json")

    if status_code in ("", "success", "partial") and extracted_data and combined:
        if results_sec and RESULTS_BLEED_RE.search(results_sec):
            warnings.append("Results section may contain Discussion bleed (literature comparison or mechanistic speculation)")

        anchors = extracted_data.get("stat_anchors") or {}
        allowed_nums = {str(n).replace(",", "") for n in (anchors.get("raw_numbers") or [])}
        if allowed_nums:
            for sec_name, sec_txt in (("Results", results_sec), ("Discussion", discussion_sec)):
                target_txt = sec_txt if (results_sec or discussion_sec) else (combined if sec_name == "Results" else "")
                if not target_txt:
                    continue
                for m in STAT_CLAIM_RE.finditer(target_txt):
                    vals = [g.replace(",", "") for g in m.groups() if g is not None]
                    if any(v not in allowed_nums for v in vals):
                        warnings.append(f"[{sec_name}] Stat/number '{m.group(0).strip()}' not found verbatim in extracted data")

        if extracted_data.get("has_null_or_nonsig_outcomes"):
            check_target = results_sec or combined
            if not has_null_ack(check_target):
                warnings.append("Input contains non-significant/null outcomes, but Results omits explicit null-finding reporting")
            for sent in re.split(r"(?<=[。！？.!?])\s+", check_target):
                pm = PVAL_RE.search(sent)
                if pm and float(pm.group(1)) >= 0.05:
                    if re.search(r"(?:significantly\s+(?:increased|decreased|improved|reduced)|显著(?:提高|升高|降低|改善))", sent, re.IGNORECASE) and not re.search(r"(?:not\s+significantly|no\s+significant|未|无显著)", sent, re.IGNORECASE):
                        warnings.append(f"Non-significant P={pm.group(1)} phrased as statistically significant: {sent[:80]}")

        gaps = extracted_data.get("data_gaps") or []
        uncertainties = res.get("uncertainties") if isinstance(res.get("uncertainties"), list) else []
        if any("unspecified_error_bar" in str(g) for g in gaps):
            if re.search(r"\b(?:SD|SEM)\b|标准差|标准误", results_sec or combined) and not uncertainties:
                warnings.append("Input error bars were unspecified, yet prose mentions SD/SEM without uncertainty note")

        if extracted_data.get("observational_or_correlational"):
            for sent in re.split(r"(?<=[。！？.!?])\s+", combined):
                if CAUSAL_OVERCLAIM_RE.search(sent) and not CAUSAL_NEG_GUARD_RE.search(sent):
                    warnings.append(f"Possible causal overclaim detected on observational/correlational data: {sent[:80]}")

        if META_LABEL_RE.search(combined):
            warnings.append("Meta-scaffolding label detected in prose; strip draft annotations before submission")

        if discussion_sec:
            if not LIMITATION_CUE_RE.search(discussion_sec):
                warnings.append("Discussion section missing explicit limitations discussion")
            elif not CONCRETE_LIM_DETAIL_RE.search(discussion_sec):
                warnings.append("Discussion limitations may be generic; add concrete method/sample/measurement details")

        allowed_dois = {d.lower() for d in (anchors.get("dois") or [])}
        if allowed_dois or extracted_data.get("materials"):
            for doi in DOI_RE.findall(combined):
                if doi.lower() not in allowed_dois:
                    warnings.append(f"DOI '{doi}' not observed in extracted input materials")

        allowed_cits = {re.sub(r"\s+", " ", c).lower() for c in (anchors.get("citations") or [])}
        if extracted_data.get("materials"):
            for cm in CITATION_RE.finditer(combined):
                ctok = re.sub(r"\s+", " ", next((g for g in cm.groups() if g), "").strip())
                if ctok and ctok.lower() not in allowed_cits:
                    warnings.append(f"Prior-work citation '{ctok}' not observed in extracted input materials")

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
    parser.add_argument("--case-json", default="")
    parser.add_argument("--extracted", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--report", default="")
    args = parser.parse_args()

    case_p = resolve_existing([Path(args.case_json)] if args.case_json else [Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input/case.json", Path.cwd() / "case.json"])
    ext_p = resolve_existing([Path(args.extracted)] if args.extracted else [Path("/app/work/extracted_data.json"), Path.cwd() / "work/extracted_data.json"])
    out_dir = Path(args.out_dir) if args.out_dir else resolve_default_dir("output")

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
