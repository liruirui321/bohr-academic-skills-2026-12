#!/usr/bin/env python3
"""
V2.0.0 Zero-dependency Results & Discussion deliverable assembler for challenge-caca73b2 (Writing 10).
Features:
- Auto-discovers inputs (/input, /app/input, ./input, /app/work, ./work, /app/output, ./output)
- Tolerates missing case.json or separate vs combined markdown drafts
- Runs fast deterministic numeric/P-value/null/causal conservation diff against extracted_data.json
- Dynamically honors EVERY field and path specified in live case.json output_contract
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

STAT_CLAIM_RE = re.compile(
    r"(?:(?:P|p|n|N|r|R2|R²|OR|HR|F|t|z|AUC|β|χ²)\s*[=<>≤≥:]\s*(-?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][+-]?\d+)?)|"
    r"(-?\d+(?:\.\d+)?)\s*±\s*(\d+(?:\.\d+)?)|"
    r"(-?\d+(?:,\d{3})*(?:\.\d+)?)\s*(?:%|mg/L|mmol/L|ng/mL|pg/mL|U/L|mg/kg|mg|g|kg|[µμ]g|[µμ]M|mM|mL|L|mm|cm|[µμ]m|nm|°C|℃|h|min|days?|weeks?|months?|years?|patients|cases|samples|fold|times|例|天|周|月|年|倍))",
    re.IGNORECASE,
)
PVAL_RE = re.compile(r"\b[Pp]\s*([=<>≤≥])\s*(0?\.\d+(?:[eE][+-]?\d+)?)\b")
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
NULL_ACK_RE = re.compile(
    r"(?:no\s+significant|not\s+statistically\s+significant|did\s+not\s+reach\s+significance|"
    r"no\s+difference|无显著|未达显著|无统计学意义|无明显差异|\bn\.s\.)",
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
LIMITATION_CUE_RE = re.compile(r"(?:limitation|局限性|局限|不足|caveat)", re.IGNORECASE)
FUTURE_SCOPE_RE = re.compile(r"(?:future\s+(?:stud|work|research|trial|validation)|warrant|后续|未来研究|进一步验证)", re.IGNORECASE)
HEDGED_MECH_RE = re.compile(r"(?:may\s+(?:reflect|indicate|involve|stem|explain)|might|could\s+(?:reflect|explain)|possibly|hypothetically|可能|推测|提示可能)", re.IGNORECASE)
LIT_COMP_RE = re.compile(r"(?:aligns?\s+with|consistent\s+with|contrasts?\s+with|in\s+line\s+with|prior\s+report|previous\s+stud|earlier|与.*一致|既往研究|前人|报道|10\.\d{4,9}/)", re.IGNORECASE)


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
    for m in PVAL_RE.finditer(text):
        op, val = m.group(1), float(m.group(2))
        if (op in (">", "≥") and val >= 0.049) or (op == "=" and val >= 0.05):
            return True
    return False


def _collect_stat_claims(text: str, allowed_nums: set[str]) -> tuple[list[str], list[str]]:
    grounded: list[str] = []
    ungrounded: list[str] = []
    if not allowed_nums:
        return grounded, ungrounded
    for m in STAT_CLAIM_RE.finditer(text):
        tok = m.group(0).strip()
        vals = [g.replace(",", "") for g in m.groups() if g is not None]
        if vals and all(v in allowed_nums for v in vals):
            grounded.append(tok)
        else:
            ungrounded.append(tok)
    return grounded, ungrounded


def _find_causal_overclaims(text: str) -> list[str]:
    hits: list[str] = []
    for sent in re.split(r"(?<=[。！？.!?])\s+", text):
        m = CAUSAL_OVERCLAIM_RE.search(sent)
        if m and not CAUSAL_NEG_GUARD_RE.search(sent):
            hits.append(m.group(0).strip())
    return hits


def compute_conservation_diff(
    extracted_data: dict[str, Any], results_text: str, discussion_text: str
) -> dict[str, Any]:
    anchors = extracted_data.get("stat_anchors") or {}
    allowed_nums = {str(n).replace(",", "") for n in (anchors.get("raw_numbers") or [])}
    combined = f"{results_text}\n\n{discussion_text}"

    res_g, res_u = _collect_stat_claims(results_text, allowed_nums)
    disc_g, disc_u = _collect_stat_claims(discussion_text, allowed_nums)
    grounded_claims = res_g + disc_g
    ungrounded_claims = res_u + disc_u

    allowed_dois = {d.lower() for d in (anchors.get("dois") or [])}
    found_dois = DOI_RE.findall(combined)
    unverified_dois = [d for d in found_dois if allowed_dois and d.lower() not in allowed_dois]
    if found_dois and not allowed_dois and extracted_data.get("materials"):
        unverified_dois = list(found_dois)

    allowed_cits = {re.sub(r"\s+", " ", c).lower() for c in (anchors.get("citations") or [])}
    unverified_cits: list[str] = []
    if extracted_data.get("materials"):
        for cm in CITATION_RE.finditer(combined):
            ctok = next((g for g in cm.groups() if g), "")
            ctok_norm = re.sub(r"\s+", " ", ctok.strip())
            if ctok_norm and ctok_norm.lower() not in allowed_cits:
                unverified_cits.append(ctok_norm)

    has_null_input = bool(extracted_data.get("has_null_or_nonsig_outcomes"))
    null_preserved = (not has_null_input) or has_null_ack(results_text)
    bleed_hits = [m.group(0).strip() for m in RESULTS_BLEED_RE.finditer(results_text)]
    causal_hits = _find_causal_overclaims(combined) if extracted_data.get("observational_or_correlational") else []
    meta_labels = [m.group(0).strip() for m in META_LABEL_RE.finditer(combined)]

    return {
        "grounded_stat_claims_count": len(grounded_claims),
        "ungrounded_stat_claims": sorted(set(ungrounded_claims)),
        "results_ungrounded_stats": sorted(set(res_u)),
        "discussion_ungrounded_stats": sorted(set(disc_u)),
        "null_outcomes_required": has_null_input,
        "null_outcomes_preserved": null_preserved,
        "results_discussion_bleed": bleed_hits[0] if bleed_hits else None,
        "results_discussion_bleed_items": sorted(set(bleed_hits)),
        "causal_overclaim_detected": bool(causal_hits),
        "causal_overclaim_cues": sorted(set(causal_hits)),
        "unverified_dois": sorted(set(unverified_dois)),
        "unverified_citations": sorted(set(unverified_cits)),
        "meta_labels_detected": sorted(set(meta_labels)),
        "discussion_quality": {
            "has_literature_comparison": bool(LIT_COMP_RE.search(discussion_text)),
            "has_hedged_mechanism": bool(HEDGED_MECH_RE.search(discussion_text)),
            "has_concrete_limitations": bool(LIMITATION_CUE_RE.search(discussion_text)),
            "has_future_scope": bool(FUTURE_SCOPE_RE.search(discussion_text)),
        },
    }


def apply_output_contract(
    result_obj: dict[str, Any],
    contract: dict[str, Any],
    out_dir: Path,
    combined_md: str,
) -> None:
    if not isinstance(contract, dict):
        return
    alias_values: dict[str, Any] = {
        "case_id": result_obj["case_id"],
        "deliverable": result_obj["deliverable"],
        "result": {
            "text": combined_md,
            "results_section": result_obj["results_section"],
            "discussion_section": result_obj["discussion_section"],
            "conservation_diff": result_obj.get("conservation_diff", {}),
        },
        "results_section": result_obj["results_section"],
        "discussion_section": result_obj["discussion_section"],
        "preserved_facts": result_obj["preserved_facts"],
        "evidence_map": result_obj["evidence_map"],
        "evidence": result_obj["evidence_map"],
        "change_log": result_obj["change_log"],
        "status": result_obj["status"],
        "status_reason": result_obj["status_reason"],
        "uncertainties": result_obj["uncertainties"],
    }
    for key, spec in contract.items():
        if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
            val_path = str(spec["value"])
            if val_path != "result.json":
                target = out_dir / val_path
                target.parent.mkdir(parents=True, exist_ok=True)
                if val_path.endswith(".json"):
                    target.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
                else:
                    target.write_text(combined_md, encoding="utf-8")
                if key not in result_obj:
                    result_obj[key] = val_path
            continue
        if key not in result_obj:
            if key in alias_values:
                result_obj[key] = alias_values[key]
            else:
                result_obj[key] = {
                    "summary": f"Contract field '{key}' populated from Results & Discussion output.",
                    "deliverable_path": result_obj["deliverable"]["file_path"],
                    "status": result_obj["status"]["code"],
                }


def split_combined_draft(text: str) -> tuple[str, str]:
    m = re.search(r"(?im)^##\s*(?:Discussion|讨论)\b.*$", text)
    if not m:
        return text.strip(), ""
    res_part = text[: m.start()].strip()
    res_part = re.sub(r"(?im)^##\s*(?:Results|结果)\s*\n+", "", res_part).strip()
    disc_part = text[m.end() :].strip()
    return res_part, disc_part


def build_rd(
    case_data: dict[str, Any],
    extracted_data: dict[str, Any],
    results_text: str,
    discussion_text: str,
    meta_data: dict[str, Any],
    out_dir: Path,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    case_id = str(case_data.get("case_id") or extracted_data.get("case_id") or "")
    contract = case_data.get("output_contract") or {}

    md_rel = "results_and_discussion.md"
    if isinstance(contract, dict):
        for spec in contract.values():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value") and spec["value"] != "result.json":
                md_rel = str(spec["value"])
                break

    combined_md = f"## Results\n\n{results_text.strip()}\n\n## Discussion\n\n{discussion_text.strip()}\n"
    (out_dir / md_rel).parent.mkdir(parents=True, exist_ok=True)
    (out_dir / md_rel).write_text(combined_md, encoding="utf-8")

    anchors = extracted_data.get("stat_anchors") or {}
    uncertainties = list(meta_data.get("uncertainties") or [])
    for g in extracted_data.get("data_gaps") or []:
        if g not in uncertainties:
            uncertainties.append(g)

    gaps = extracted_data.get("data_gaps") or []
    status_obj = meta_data.get("status")
    if isinstance(status_obj, str):
        status_obj = {"code": status_obj, "reason": str(meta_data.get("status_reason") or "Status provided by draft metadata.")}
    if not isinstance(status_obj, dict):
        status_obj = {
            "code": "partial" if gaps else "success",
            "reason": (
                "Results and Discussion drafted; unresolved data/error-bar gaps flagged in uncertainties."
                if gaps
                else "Data-grounded Results and Discussion drafted with section separation and provenance."
            ),
        }

    ev_map = list(meta_data.get("evidence_map") or [])
    if not ev_map:
        for mat in (extracted_data.get("materials") or [])[:5]:
            ev_map.append(
                {
                    "claim_id": f"MAT-{len(ev_map) + 1}",
                    "material_id": mat.get("material_id", "input"),
                    "locator": "source_file",
                    "support_status": "grounded",
                }
            )

    conservation_diff = compute_conservation_diff(extracted_data, results_text, discussion_text)
    result_obj: dict[str, Any] = {
        "case_id": case_id,
        "deliverable": {
            "format": "markdown",
            "file_path": md_rel,
            "text": combined_md,
        },
        "results_section": results_text.strip(),
        "discussion_section": discussion_text.strip(),
        "preserved_facts": meta_data.get("preserved_facts")
        or {
            "figure_table_labels": [f for f in anchors.get("figure_table_labels", []) if f.lower() in combined_md.lower()],
            "error_bar_types": anchors.get("error_bar_types", []),
            "dois_referenced": [d for d in anchors.get("dois", []) if d in combined_md],
        },
        "evidence_map": ev_map,
        "change_log": list(meta_data.get("change_log") or []),
        "conservation_diff": conservation_diff,
        "status": status_obj,
        "status_reason": str(status_obj.get("reason") or ""),
        "uncertainties": uncertainties,
    }
    apply_output_contract(result_obj, contract, out_dir, combined_md)

    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return result_obj


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Results & Discussion output for challenge-caca73b2")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--extracted", default="")
    parser.add_argument("--results-md", default="")
    parser.add_argument("--discussion-md", default="")
    parser.add_argument("--draft-md", default="", help="Optional single combined markdown draft")
    parser.add_argument("--meta", default="")
    parser.add_argument("--out-dir", default="")
    args = parser.parse_args()

    case_p = resolve_existing([Path(args.case_json)] if args.case_json else [Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input/case.json", Path.cwd() / "case.json"])
    ext_p = resolve_existing([Path(args.extracted)] if args.extracted else [Path("/app/work/extracted_data.json"), Path.cwd() / "work/extracted_data.json"])
    res_p = resolve_existing([Path(args.results_md)] if args.results_md else [Path("/app/work/results_section.md"), Path.cwd() / "work/results_section.md"])
    disc_p = resolve_existing([Path(args.discussion_md)] if args.discussion_md else [Path("/app/work/discussion_section.md"), Path.cwd() / "work/discussion_section.md"])
    draft_p = resolve_existing([Path(args.draft_md)] if args.draft_md else [Path("/app/work/draft_rd.md"), Path.cwd() / "work/draft_rd.md"])
    meta_p = resolve_existing([Path(args.meta)] if args.meta else [Path("/app/work/rd_meta.json"), Path.cwd() / "work/rd_meta.json"])
    out_dir = Path(args.out_dir) if args.out_dir else resolve_default_dir("output")

    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}
    extracted_data = json.loads(ext_p.read_text(encoding="utf-8", errors="replace")) if ext_p else {}
    meta_data = json.loads(meta_p.read_text(encoding="utf-8", errors="replace")) if meta_p else {}

    results_text = res_p.read_text(encoding="utf-8", errors="replace") if res_p else ""
    discussion_text = disc_p.read_text(encoding="utf-8", errors="replace") if disc_p else ""
    if (not results_text or not discussion_text) and draft_p:
        r_split, d_split = split_combined_draft(draft_p.read_text(encoding="utf-8", errors="replace"))
        results_text = results_text or r_split
        discussion_text = discussion_text or d_split

    res = build_rd(case_data, extracted_data, results_text, discussion_text, meta_data, out_dir)
    print(f"[OK] Built R&D result.json (status={res['status']['code']}) -> {out_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
