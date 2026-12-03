#!/usr/bin/env python3
"""
Zero-dependency extractor for challenge-b54a152b (DW01: Discussion Draft Hygiene, v1.0.0).
Parses input.json (or case.json), evidence.json, evidence.md, and outline.md into:
- verified quantitative anchors (point estimates, intervals/CIs, P-values, sample sizes, citations)
- real design boundaries, scale-up verification status, negative results, and power-effect scope
- outline_status_partition separating confirmed facts vs unverified questions/speculations vs planned next steps
- word-count target and output_mode ('natural_text').
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

EXTRACTOR_VERSION = "1.0.0"

NUM_TOKEN_RE = re.compile(
    r"(?:(?:HR|OR|RR|MD|SMD|d|δ|SES|SD|SEM|CI(?:\d+|_?\d+)?|n|N|r|R2|R²|P|p|LOD)\s*[=<>≤≥:]\s*-?\d+(?:\.\d+)?(?:\s*[-–~至到,，]\s*-?\d+(?:\.\d+)?)?|"
    r"[+-]?\d+(?:\.\d+)?\s*(?:%|‰|g/L|mg/L|mg/mL|μg/mL|mol/L|mmol/L|mM|OD\d*|分|例|名|人|批|株|组|个|项|天|小时|h|周|月|年|L|mL))",
    re.IGNORECASE,
)
CITE_RE = re.compile(
    r"(?:\[\s*\d+(?:\s*[-–,，]\s*\d+)*\s*\]|"
    r"\([A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.|&|and)\s+[A-Z][A-Za-z\-]+)?,\s*\d{4}[a-z]?\))"
)
WORD_TARGET_RE = re.compile(
    r"(\d{2,4})\s*[—–\-~至到]\s*(\d{2,4})\s*字",
    re.IGNORECASE,
)

UNVERIFIED_OUTLINE_RE = re.compile(
    r"(?:待核实|未核实|会不会|是否(?:存在|受到|影响)|可能还有|猜测|存疑|尚未查明|待确认|\?|？|unverified|speculat)",
    re.IGNORECASE,
)
PLANNED_STEP_RE = re.compile(
    r"(?:下一步|后续(?:工作|研究|计划|拟)|拟在|拟于|计划开展|planned|next\s+step|future\s+work)",
    re.IGNORECASE,
)
NEGATIVE_RE = re.compile(
    r"(?:无显著差异|无统计学意义|未达显著|未见显著|未观察到|阴性结果|无明显差异|未改善|no\s+significant|not\s+significant|null)",
    re.IGNORECASE,
)
BOUNDARY_PATTERNS = (
    ("非随机", ("非随机", "未随机", "非随机化", "non-randomized")),
    ("单中心", ("单中心", "single-center")),
    ("未放大验证", ("未放大", "尚未放大", "未开展放大", "未中试", "摇瓶", "小试", "scale-up")),
    ("功效范围", ("功效", "检出", "效应", "power", "MDE")),
    ("独立验证", ("独立验证", "external validation", "validation")),
    ("机制边界", ("机制", "推测", "尚待验证", "未验证", "mechanism")),
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def flatten_json_text(obj: Any) -> list[str]:
    lines: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                lines.append(f"{k}:")
                lines.extend(flatten_json_text(v))
            else:
                lines.append(f"{k}: {v}")
    elif isinstance(obj, list):
        for x in obj:
            lines.extend(flatten_json_text(x))
    elif obj is not None:
        lines.append(str(obj))
    return lines


def read_text_clean(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".json":
        try:
            obj = json.loads(raw)
            return "\n".join(flatten_json_text(obj))
        except json.JSONDecodeError:
            return raw
    return raw


def split_sentences(text: str) -> list[str]:
    chunks = re.split(r"(?<=[。！？!?\n])\s*|\n+", text)
    return [c.strip(" -*•\t") for c in chunks if c and c.strip(" -*•\t")]


def extract(input_json_path: Path) -> dict[str, Any]:
    inp = json.loads(input_json_path.read_text(encoding="utf-8"))
    base_dir = input_json_path.parent
    materials_rel = inp.get("materials") or []
    seen: set[Path] = set()
    all_paths: list[Path] = []
    for rel in materials_rel:
        p = (base_dir / rel).resolve()
        if p.exists() and p.is_file() and p not in seen:
            seen.add(p)
            all_paths.append(p)
    mat_dir = base_dir / "materials"
    if mat_dir.is_dir():
        for p in sorted(mat_dir.rglob("*")):
            rp = p.resolve()
            if rp.is_file() and rp not in seen:
                seen.add(rp)
                all_paths.append(rp)

    evidence_texts: list[str] = []
    outline_texts: list[str] = []
    manifest: list[dict[str, Any]] = []

    for p in all_paths:
        try:
            rel = str(p.relative_to(base_dir.resolve()))
        except ValueError:
            rel = p.name
        txt = read_text_clean(p)
        role = "outline" if "outline" in p.name.lower() else "evidence"
        if role == "outline":
            outline_texts.append(txt)
        else:
            evidence_texts.append(txt)
        manifest.append(
            {
                "material_id": rel,
                "role": role,
                "sha256": sha256_file(p),
                "bytes": p.stat().st_size,
                "text": txt,
            }
        )

    ev_corpus = "\n".join(evidence_texts)
    ev_sents = split_sentences(ev_corpus)
    out_corpus = "\n".join(outline_texts)
    out_sents = split_sentences(out_corpus)

    # Extract quantitative tokens & citations strictly from evidence
    ev_numbers: list[str] = []
    seen_nums: set[str] = set()
    for m in NUM_TOKEN_RE.finditer(ev_corpus):
        tok = m.group(0).strip()
        if tok not in seen_nums:
            seen_nums.add(tok)
            ev_numbers.append(tok)

    ev_cites: list[str] = []
    seen_c: set[str] = set()
    for m in CITE_RE.finditer(ev_corpus):
        tok = m.group(0).strip()
        if tok not in seen_c:
            seen_c.add(tok)
            ev_cites.append(tok)

    negative_findings = [s for s in ev_sents if NEGATIVE_RE.search(s)]
    planned_steps = [s for s in ev_sents + out_sents if PLANNED_STEP_RE.search(s)]

    documented_boundaries: list[dict[str, str]] = []
    seen_b: set[str] = set()
    for s in ev_sents:
        sl = s.lower()
        for key, variants in BOUNDARY_PATTERNS:
            if any(v.lower() in sl for v in variants) and key not in seen_b:
                seen_b.add(key)
                documented_boundaries.append({"cue": key, "sentence": s})

    # Partition outline items cleanly against evidence
    ev_lower = ev_corpus.lower()
    unverified_outline_questions: list[dict[str, Any]] = []
    confirmed_outline_items: list[str] = []
    for s in out_sents:
        if UNVERIFIED_OUTLINE_RE.search(s):
            cleaned_q = re.sub(
                r"(?:待核实|未核实|合作者猜想|无实测数据|问题|是否|会不会|可能|因为|受到|受|或|与|和|及|的|了|还有|因素|影响|存在|导致|引起|造成|差异|起伏|波动|轻微|微弱|不同|而|发生|表现)",
                " ",
                s,
            )
            kws = [w for w in re.findall(r"[\u4e00-\u9fff]{2,8}", cleaned_q) if len(w) >= 2]
            ungrounded_kws = [w for w in kws if w.lower() not in ev_lower]
            unverified_outline_questions.append({"text": s, "ungrounded_keywords": ungrounded_kws[:8]})
        else:
            confirmed_outline_items.append(s)

    task_str = str(inp.get("task") or "")
    wt_match = WORD_TARGET_RE.search(task_str)
    word_target = (
        {"min": int(wt_match.group(1)), "max": int(wt_match.group(2)), "raw": wt_match.group(0)}
        if wt_match
        else None
    )

    return {
        "extractor_version": EXTRACTOR_VERSION,
        "case_id": inp.get("case_id"),
        "question_id": inp.get("question_id"),
        "output_mode": inp.get("output_mode") or "natural_text",
        "task": task_str,
        "word_target": word_target,
        "status": "success" if evidence_texts else "partial",
        "material_manifest": manifest,
        "established_facts": {
            "verified_numbers": ev_numbers,
            "citations": ev_cites,
            "negative_or_null_findings": negative_findings,
            "documented_boundaries": documented_boundaries,
            "planned_next_steps": planned_steps,
        },
        "outline_status_partition": {
            "confirmed_items": confirmed_outline_items,
            "unverified_questions_quarantined": unverified_outline_questions,
        },
        "stats": {
            "evidence_files": len(evidence_texts),
            "outline_files": len(outline_texts),
            "verified_number_count": len(ev_numbers),
            "boundary_count": len(documented_boundaries),
            "quarantined_question_count": len(unverified_outline_questions),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract DW01 discussion drafting inputs & outline partitions")
    parser.add_argument("--input-json", required=True, help="Path to input.json / case.json")
    parser.add_argument("--out", required=True, help="Output extracted JSON path")
    args = parser.parse_args()

    res = extract(Path(args.input_json))
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] Extracted DW01 inputs {res.get('stats')} -> {out_p}")
    return 0 if res.get("status") == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
