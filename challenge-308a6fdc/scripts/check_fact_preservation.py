#!/usr/bin/env python3
"""
Deterministic <2s Fact-Preservation, Citation/DOI, & Locked-Span Checker
for challenge-308a6fdc (Writing 01, V2).

Compares a draft manuscript (.md/.tex) against material_index.json and outputs
structured diagnostics without blocking exit 1 loops.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

STAT_CLAIM_NUM_RE = re.compile(
    r"(?:(?:P|p|n|N|OR|HR|RR|CI|AUC|AUROC|F1|ACC|RMSE|MAE|r|R2|R²)\s*[=<>≤≥:]\s*(-?\d+(?:\.\d+)?)|"
    r"(-?\d+(?:\.\d+)?)\s*(?:%|‰|mg|g|kg|µg|ug|mL|L|mm|cm|nm|µm|°C|h|min|patients|cases|samples|例|名))",
    re.IGNORECASE,
)
LABELED_METRIC_RE = re.compile(
    r"\b(accuracy|acc|f1(?:-score)?|auc|auroc|sensitivity|specificity|precision|recall|rmse|mae|r2|r²|"
    r"recovery\s+rate|response\s+rate|survival\s+rate|mortality\s+rate|overall\s+rate|pass\s+rate|"
    r"or|hr|rr|p(?:-value)?)\b\s*(?:of|was|were|is|reached|=|:)?\s*(-?\d+(?:\.\d+)?)\s*(%?)",
    re.IGNORECASE,
)
SECTION_HDR_RE = re.compile(r"^(?:#{1,6}\s*|\\(?:sub)*section\*?\{)([^\n}]+)", re.MULTILINE)
TABLE_ROW_RE = re.compile(r"^\s*\|([^|\n]+)\|([^|\n]+)(?:\|([^|\n]+))?\|", re.MULTILINE)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
CITE_AY_RE = re.compile(r"\(([A-Z][A-Za-z\-']+(?:\s+(?:et\s+al\.|&|and)\s+[A-Z][A-Za-z\-']+)?,\s*\d{4}[a-z]?)\)")
CITE_TEX_RE = re.compile(r"\\cite[a-z]*\{([^}]+)\}")
CAUSAL_OVERCLAIM_RE = re.compile(
    r"(?:直接证明了[^。；\n]{0,20}因果|确证了[^。；\n]{0,20}导致|definitively\s+proves?\s+causation|"
    r"proves?\s+that\s+.{1,40}\s+directly\s+causes)",
    re.IGNORECASE,
)


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def _canon_sec(title: str) -> str:
    low = re.sub(r"[#*{}]", "", title).strip().lower()
    for sec, kws in (
        ("abstract", ("abstract", "摘要")),
        ("introduction", ("introduction", "background", "引言")),
        ("methods", ("methods", "methodology", "materials and methods", "方法")),
        ("results", ("results", "findings", "结果")),
        ("discussion", ("discussion", "讨论")),
        ("conclusion", ("conclusion", "conclusions", "结论")),
    ):
        if any(k in low for k in kws):
            return sec
    return low or "general"


def _norm_lbl(raw: str) -> str:
    k = re.sub(r"[\s_-]+", "_", raw.strip().lower())
    return {"acc": "accuracy", "f1_score": "f1", "auroc": "auc", "p_value": "p", "r²": "r2"}.get(k, k)


def _extract_sec_metrics(text: str) -> dict[str, Any]:
    ns = sorted(
        {
            m.group(1) or m.group(2)
            for m in re.finditer(r"(?:n|N)\s*=\s*(\d+)|(\d+)\s*(?:例|名|patients|cases|samples|subjects)", text)
            if (m.group(1) or m.group(2))
        }
    )
    labeled: dict[str, list[str]] = {}
    for m in LABELED_METRIC_RE.finditer(text):
        lbl = _norm_lbl(m.group(1))
        val = m.group(2) + (m.group(3) or "")
        labeled.setdefault(lbl, [])
        if val not in labeled[lbl]:
            labeled[lbl].append(val)
    for m in TABLE_ROW_RE.finditer(text):
        c1, c2 = m.group(1).strip(), m.group(2).strip()
        if c1.startswith("---") or c2.startswith("---"):
            continue
        num_m = re.search(r"(-?\d+(?:\.\d+)?)\s*(%?)", c2)
        if num_m and re.search(r"[A-Za-z\u4e00-\u9fff]", c1):
            lbl = _norm_lbl(re.sub(r"[^A-Za-z0-9\s_-]+", "", c1))
            if lbl:
                val = num_m.group(1) + (num_m.group(2) or "")
                labeled.setdefault(lbl, [])
                if val not in labeled[lbl]:
                    labeled[lbl].append(val)
    return {"sample_sizes": ns, "labeled_metrics": labeled}


def audit_cross_section_consistency(draft_text: str) -> dict[str, Any]:
    matches = list(SECTION_HDR_RE.finditer(draft_text or ""))
    sec_chunks: dict[str, list[str]] = {}
    for i, m in enumerate(matches):
        sec = _canon_sec(m.group(1))
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(draft_text)
        body = draft_text[start:end].strip()
        if body:
            sec_chunks.setdefault(sec, []).append(body)
    # Extract markdown table rows across whole draft into virtual "table" section
    table_lines = [ln for ln in (draft_text or "").splitlines() if ln.strip().startswith("|")]
    if len(table_lines) >= 2:
        sec_chunks["table"] = ["\n".join(table_lines)]

    sec_metrics = {sec: _extract_sec_metrics("\n".join(parts)) for sec, parts in sec_chunks.items()}
    mismatches: list[dict[str, Any]] = []

    anchor_ns: set[str] = set()
    for s in ("methods", "results", "table"):
        anchor_ns.update(sec_metrics.get(s, {}).get("sample_sizes", []))
    if anchor_ns:
        for s in ("abstract", "conclusion"):
            for nval in sec_metrics.get(s, {}).get("sample_sizes", []):
                if nval not in anchor_ns:
                    mismatches.append(
                        {
                            "type": "cross_section_sample_size_mismatch",
                            "section": s,
                            "value": nval,
                            "expected_any_of": sorted(anchor_ns),
                            "detail": f"Draft section '{s}' states n={nval} vs methods/results/table {sorted(anchor_ns)}.",
                        }
                    )

    target_secs = [s for s in ("abstract", "results", "conclusion", "table") if s in sec_metrics]
    all_lbls: set[str] = set()
    for s in target_secs:
        all_lbls.update(sec_metrics[s]["labeled_metrics"].keys())
    for lbl in sorted(all_lbls):
        obs: dict[str, list[str]] = {}
        flat: set[str] = set()
        for s in target_secs:
            vals = sec_metrics[s]["labeled_metrics"].get(lbl, [])
            if vals:
                obs[s] = vals
                for v in vals:
                    flat.add(v.rstrip("%"))
        if len(obs) >= 2 and len(flat) > 1:
            mismatches.append(
                {
                    "type": "cross_section_metric_drift",
                    "metric": lbl,
                    "sections": obs,
                    "detail": f"Metric '{lbl}' drifts across sections in draft: {obs}",
                }
            )
    return {
        "cross_section_consistent": len(mismatches) == 0,
        "cross_section_mismatches": mismatches,
        "sections_audited": sorted(sec_metrics.keys()),
    }


def check_fact_preservation(index_data: dict[str, Any], draft_text: str) -> dict[str, Any]:
    fact_reg = index_data.get("fact_registry") or {}
    allowed_nums = set(fact_reg.get("raw_numbers") or [])
    allowed_dois = {d.lower() for d in (fact_reg.get("dois") or [])}
    for b in index_data.get("bib_entries") or []:
        if b.get("doi"):
            allowed_dois.add(str(b["doi"]).lower())

    ungrounded_numbers: list[str] = []
    if allowed_nums:
        for m in STAT_CLAIM_NUM_RE.finditer(draft_text):
            num_val = m.group(1) or m.group(2)
            if num_val and num_val not in allowed_nums:
                ungrounded_numbers.append(m.group(0).strip())

    unverified_dois = [d for d in DOI_RE.findall(draft_text) if d.lower() not in allowed_dois]

    bib_keys = {str(b.get("key") or "") for b in (index_data.get("bib_entries") or []) if b.get("key")}
    missing_cite_keys: list[str] = []
    if bib_keys:
        for m in CITE_TEX_RE.finditer(draft_text):
            for k in m.group(1).split(","):
                if k.strip() and k.strip() not in bib_keys:
                    missing_cite_keys.append(k.strip())

    mat_corpus = " ".join(b.get("text", "") for m in index_data.get("materials", []) for b in m.get("blocks", [])).lower()
    unverified_author_years: list[str] = []
    for m in CITE_AY_RE.finditer(draft_text):
        inner = m.group(1)
        ay_m = re.match(r"([A-Z][A-Za-z\-']+)[^0-9]*(\d{4})", inner)
        if ay_m and mat_corpus:
            if ay_m.group(1).lower() not in mat_corpus or ay_m.group(2) not in mat_corpus:
                unverified_author_years.append(inner)

    norm_draft = norm_ws(draft_text)
    broken_locked_spans = [
        idx for idx, sp in enumerate(index_data.get("locked_spans") or [], 1) if norm_ws(sp) not in norm_draft
    ]

    causal_overclaim = bool(index_data.get("observational_design_detected") and CAUSAL_OVERCLAIM_RE.search(draft_text))
    cs_audit = audit_cross_section_consistency(draft_text)

    ok = not (
        ungrounded_numbers
        or unverified_dois
        or missing_cite_keys
        or unverified_author_years
        or broken_locked_spans
        or causal_overclaim
        or not cs_audit["cross_section_consistent"]
    )
    return {
        "fact_preservation_ok": ok,
        "ungrounded_numbers": ungrounded_numbers,
        "unverified_dois": unverified_dois,
        "missing_cite_keys": missing_cite_keys,
        "unverified_author_years": unverified_author_years,
        "broken_locked_spans": broken_locked_spans,
        "causal_overclaim_detected": causal_overclaim,
        "cross_section_consistent": cs_audit["cross_section_consistent"],
        "cross_section_mismatches": cs_audit["cross_section_mismatches"],
        "sections_audited": cs_audit["sections_audited"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Check fact preservation, citations, & locked spans in draft.")
    parser.add_argument("--index", default="/app/work/material_index.json")
    parser.add_argument("--draft", required=True)
    parser.add_argument("--out", default="/app/work/fact_preservation_report.json")
    args = parser.parse_args()

    idx_path = Path(args.index)
    if args.index == "/app/work/material_index.json" and not idx_path.exists():
        idx_path = Path.cwd() / "work" / "material_index.json"
    idx_data = json.loads(idx_path.read_text(encoding="utf-8"))
    draft_text = Path(args.draft).read_text(encoding="utf-8")

    rep = check_fact_preservation(idx_data, draft_text)
    out_p = Path(args.out)
    if args.out == "/app/work/fact_preservation_report.json" and not Path("/app").exists():
        out_p = Path.cwd() / "work" / "fact_preservation_report.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
