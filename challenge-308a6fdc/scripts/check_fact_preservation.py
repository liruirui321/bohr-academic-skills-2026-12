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
    r"(?:(?:P|p|n|N|OR|HR|RR|CI|r|R2|R²)\s*[=<>≤≥:]\s*(-?\d+(?:\.\d+)?)|"
    r"(-?\d+(?:\.\d+)?)\s*(?:%|‰|mg|g|kg|µg|ug|mL|L|mm|cm|nm|µm|°C|h|min|patients|cases|samples|例|名))",
    re.IGNORECASE,
)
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

    ok = not (ungrounded_numbers or unverified_dois or missing_cite_keys or unverified_author_years or broken_locked_spans or causal_overclaim)
    return {
        "fact_preservation_ok": ok,
        "ungrounded_numbers": ungrounded_numbers,
        "unverified_dois": unverified_dois,
        "missing_cite_keys": missing_cite_keys,
        "unverified_author_years": unverified_author_years,
        "broken_locked_spans": broken_locked_spans,
        "causal_overclaim_detected": causal_overclaim,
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
