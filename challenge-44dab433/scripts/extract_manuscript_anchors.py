#!/usr/bin/env python3
"""
Zero-dependency extractor for challenge-44dab433 (DW02: Defensive Hedging Cleanup, v1.0.0).
Parses case.json and attached materials (.txt, .md, .json, .docx) into paragraph units,
locked/read-only spans, study-record evidence anchors, and candidate defensive hedges.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

EXTRACTOR_VERSION = "2.0.0"

NUM_UNIT_RE = re.compile(
    r"(?:(?:HR|OR|RR|SES|SD|SEM|CI|n|N|r|R2|R²|P|p)\s*[=<>≤≥]\s*-?\d+(?:\.\d+)?(?:\s*[-–~]\s*\d+(?:\.\d+)?)?|"
    r"[+-]?\d+(?:\.\d+)?\s*(?:%|‰|例|名|人|组|个|项|岁|天|周|月|年|mg|kg|mL|mm|cm|m|s|ms|μm|nm|dB|Hz|°C|h|patients|cases|centers|months|years|variables|factors))",
    re.IGNORECASE,
)
CITE_RE = re.compile(
    r"(?:\[\s*\d+(?:\s*[-–,，]\s*\d+)*\s*\]|"
    r"\([A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.|&|and)\s+[A-Z][A-Za-z\-]+)?,\s*\d{4}[a-z]?\))"
)
LOCKED_CUE_RE = re.compile(r"(?:【\s*锁定\s*】|\[LOCKED\]|\[READ-ONLY\]|只读段|锁定段|不得修改)", re.IGNORECASE)
SCOPE_CONSTRAINT_RE = re.compile(
    r"(?:仅修改[^。；\n]{1,40}|第\s*\d+\s*段(?:保持原样|不得修改|只读)|不(?:得)?修改[^。；\n]{1,40}|"
    r"only\s+revise[^.\n]{1,50}|keep\s+paragraph\s*\d+[^.\n]{0,40}|do\s+not\s+modify[^.\n]{1,50})",
    re.IGNORECASE,
)
WORD_TARGET_RE = re.compile(
    r"(?:(?:字数|篇幅)[^0-9]{0,12}(\d{2,4})\s*(?:[-–~至到]\s*(\d{2,4}))?\s*字|"
    r"(\d{2,4})\s*(?:[-–~to]\s*(\d{2,4}))?\s*words)",
    re.IGNORECASE,
)

DEFENSIVE_PATTERNS = [
    (
        "strawman_overclaim_denial",
        re.compile(
            r"(?:适用于所有|在任何情况下都|普遍适用|放之四海|universally\s+applicable|in\s+all\s+conceivable\s+cases)"
            r"[^。；\n]{0,80}(?:并非绝对|不能一概而论|并非如此|not\s+absolute|far\s+from\s+universal)",
            re.IGNORECASE,
        ),
    ),
    (
        "ungrounded_confounder_list",
        re.compile(
            r"(?:无法排除[^。；\n]{0,60}(?:潜在|未知|隐性)?(?:混杂|干扰|偏差|因素)|"
            r"读者应对(?:此|结果)保持(?:高度)?(?:警惕|怀疑)|"
            r"(?:cannot|unable\s+to)\s+(?:rule\s+out|exclude)\s+(?:all|numerous|countless)\s+(?:unmeasured|unknown|potential)\s+(?:confounders|factors))",
            re.IGNORECASE,
        ),
    ),
    (
        "stacked_self_undermining",
        re.compile(
            r"(?:虽存在(?:明显|诸多)?不足[^。；\n]{0,50}(?:微薄|有限|粗浅)|"
            r"勉强(?:提供|算作)|(?:纯属|完全可能只是)偶然|"
            r"尚无任何(?:确定|可靠)(?:推论|结论)可言|"
            r"purely\s+coincidental|no\s+firm\s+(?:statement|conclusion)\s+can\s+be\s+made\s+at\s+all|"
            r"modest\s+preliminary\s+work\s+may\s+tentatively)",
            re.IGNORECASE,
        ),
    ),
    (
        "stacked_hedges",
        re.compile(
            r"(?:或许可能|可能略微|在极其有限的程度上|或许在一定程度上可能|可能在一定程度上或许|"
            r"may\s+tentatively\s+possibly|might\s+somewhat\s+arguably|could\s+perhaps\s+marginally)",
            re.IGNORECASE,
        ),
    ),
    (
        "generic_boilerplate_caveats",
        re.compile(
            r"(?:未来还需(?:更多)?大样本多中心研究(?:加以验证)?|仍需更多研究进一步证实|"
            r"future\s+large-scale\s+multi-?center\s+studies\s+are\s+needed\s+to\s+validate)",
            re.IGNORECASE,
        ),
    ),
]

NEGATIVE_CUES = (
    "无显著差异",
    "无显著变化",
    "无统计学意义",
    "未达统计学意义",
    "未达显著",
    "未见显著",
    "未观察到",
    "阴性结果",
    "未显示获益",
    "无明显改善",
    "no significant difference",
    "did not significantly",
    "did not reach statistical significance",
    "not statistically significant",
    "null finding",
    "no benefit",
)

LIMITATION_CUES = (
    ("非随机", ("非随机", "非随机对照", "未随机")),
    ("回顾性", ("回顾性",)),
    ("观察性", ("观察性", "横断面")),
    ("横断面", ("横断面",)),
    ("单中心", ("单中心",)),
    ("非盲", ("非盲", "未设盲", "开放标签")),
    ("样本量", ("样本量", "例数有限", "小样本")),
    ("失访", ("失访", "脱落", "缺失数据")),
    ("混杂", ("混杂", "残余混杂")),
    ("non-randomized", ("non-randomized", "nonrandomized")),
    ("observational", ("observational", "cross-sectional")),
    ("retrospective", ("retrospective",)),
    ("single-center", ("single-center", "single center")),
    ("small sample", ("small sample", "limited sample")),
    ("unblinded", ("unblinded", "open-label")),
)

FOLLOWUP_CUES = (
    "下一步",
    "后续",
    "拟在",
    "有待",
    "需进一步",
    "前瞻性",
    "多中心",
    "future study",
    "future studies",
    "prospective",
    "warrants further",
    "remains to be tested",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_docx_text(path: Path) -> str:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    parts: list[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        if "word/document.xml" not in zf.namelist():
            return ""
        root = ET.fromstring(zf.read("word/document.xml"))
        for p in root.findall(f".//{w_ns}p"):
            txt = "".join((t.text or "") for t in p.findall(f".//{w_ns}t")).strip()
            if txt:
                parts.append(txt)
    return "\n\n".join(parts)


def read_material_text(path: Path) -> str:
    suf = path.suffix.lower()
    if suf == ".docx":
        return read_docx_text(path)
    raw = path.read_text(encoding="utf-8", errors="replace")
    if suf == ".json":
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                for k in ("text", "content", "draft", "manuscript", "discussion", "evidence"):
                    if isinstance(obj.get(k), str) and obj[k].strip():
                        return obj[k]
            return json.dumps(obj, ensure_ascii=False, indent=2)
        except json.JSONDecodeError:
            return raw
    return raw


def split_sentences(text: str) -> list[str]:
    chunks = re.split(r"(?<=[。！？!?\.])\s+|\n+", text)
    return [c.strip() for c in chunks if c and c.strip()]


def detect_language(text: str) -> str:
    if not text:
        return "zh"
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return "en" if latin > cjk * 3 and cjk < 30 else "zh"


def classify_materials(base_dir: Path, case_data: dict[str, Any]) -> tuple[list[Path], list[Path], list[Path]]:
    listed = case_data.get("materials") or []
    seen: set[Path] = set()
    all_paths: list[Path] = []
    for rel in listed:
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

    drafts: list[Path] = []
    evidences: list[Path] = []
    others: list[Path] = []
    for p in all_paths:
        name_l = p.name.lower()
        if any(k in name_l for k in ("original", "draft", "manuscript", "discussion")):
            drafts.append(p)
        elif any(k in name_l for k in ("evidence", "record", "study", "data", "notes")):
            evidences.append(p)
        else:
            others.append(p)
    return drafts, evidences, others


def extract_anchors_from_text(text: str) -> dict[str, Any]:
    sents = split_sentences(text)
    nums: list[str] = []
    seen_num: set[str] = set()
    for m in NUM_UNIT_RE.finditer(text):
        tok = m.group(0).strip()
        if tok not in seen_num:
            seen_num.add(tok)
            nums.append(tok)

    cites: list[str] = []
    seen_c: set[str] = set()
    for m in CITE_RE.finditer(text):
        tok = m.group(0).strip()
        if tok not in seen_c:
            seen_c.add(tok)
            cites.append(tok)

    negatives = [s for s in sents if any(c.lower() in s.lower() for c in NEGATIVE_CUES)]
    limitations: list[dict[str, str]] = []
    seen_lim_key: set[str] = set()
    for s in sents:
        sl = s.lower()
        for key, variants in LIMITATION_CUES:
            if any(v.lower() in sl for v in variants):
                if key not in seen_lim_key:
                    seen_lim_key.add(key)
                    limitations.append({"cue": key, "sentence": s})

    followups = [s for s in sents if any(c.lower() in s.lower() for c in FOLLOWUP_CUES)]
    return {
        "numbers_and_units": nums,
        "citations": cites,
        "negative_or_null_findings": negatives,
        "design_limitations": limitations,
        "follow_up_plans": followups,
    }


def extract(input_json_path: Path, explicit_original: Path | None = None, explicit_evidence: Path | None = None) -> dict[str, Any]:
    case_data = json.loads(input_json_path.read_text(encoding="utf-8"))
    base_dir = input_json_path.parent
    drafts, evidences, others = classify_materials(base_dir, case_data)

    if explicit_original and explicit_original.exists():
        drafts = [explicit_original.resolve()]
    if explicit_evidence and explicit_evidence.exists():
        evidences = [explicit_evidence.resolve()] + [p for p in evidences if p != explicit_evidence.resolve()]

    if not drafts:
        return {
            "extractor_version": EXTRACTOR_VERSION,
            "case_id": case_data.get("case_id"),
            "status": "failed",
            "error": "No draft/original manuscript file found under case.json materials.",
        }

    original_path = drafts[0]
    original_text = read_material_text(original_path)
    lang = detect_language(original_text)

    paragraphs: list[dict[str, Any]] = []
    locked_spans: list[str] = []
    raw_paras = [p.strip() for p in re.split(r"\n\s*\n+", original_text.strip()) if p.strip()]
    if len(raw_paras) <= 1 and "\n" in original_text.strip():
        raw_paras = [p.strip() for p in original_text.splitlines() if p.strip()]

    for idx, para in enumerate(raw_paras, start=1):
        is_locked = bool(LOCKED_CUE_RE.search(para))
        if is_locked:
            locked_spans.append(para)
        flags: list[dict[str, str]] = []
        for label, pat in DEFENSIVE_PATTERNS:
            for m in pat.finditer(para):
                flags.append({"category": label, "excerpt": m.group(0)})
        paragraphs.append(
            {
                "pid": f"P{idx:02d}",
                "locked": is_locked,
                "text": para,
                "candidate_defensive_hedges": flags,
            }
        )

    evidence_materials: list[dict[str, Any]] = []
    combined_evidence_text_parts: list[str] = []
    for p in evidences + others:
        txt = read_material_text(p)
        combined_evidence_text_parts.append(txt)
        try:
            rel = str(p.relative_to(base_dir.resolve()))
        except ValueError:
            rel = p.name
        evidence_materials.append(
            {
                "material_id": rel,
                "sha256": sha256_file(p),
                "bytes": p.stat().st_size,
                "text": txt,
            }
        )

    try:
        orig_rel = str(original_path.relative_to(base_dir.resolve()))
    except ValueError:
        orig_rel = original_path.name

    combined_ev_text = "\n\n".join(combined_evidence_text_parts)
    ev_anchors = extract_anchors_from_text(combined_ev_text)
    orig_anchors = extract_anchors_from_text(original_text)

    # Partition numbers into verified_evidence_numbers vs original_only_numbers
    ev_num_cores = {
        m.group(0)
        for tok in ev_anchors.get("numbers_and_units", [])
        if (m := re.search(r"-?\d+(?:\.\d+)?", tok))
    }
    verified_nums: list[str] = []
    orig_only_nums: list[str] = []
    for tok in orig_anchors.get("numbers_and_units", []):
        m = re.search(r"-?\d+(?:\.\d+)?", tok)
        if not m:
            continue
        core = m.group(0)
        if core in ev_num_cores or not combined_ev_text.strip():
            verified_nums.append(tok)
        else:
            orig_only_nums.append(tok)

    # Detect cross-paragraph limitation echoes on non-locked paragraphs
    lim_cue_pids: dict[str, list[str]] = {}
    for p in paragraphs:
        if p["locked"]:
            continue
        pl = p["text"].lower()
        for key, variants in LIMITATION_CUES:
            if key in {"混杂"}:
                continue
            if any(v.lower() in pl for v in variants):
                lim_cue_pids.setdefault(key, []).append(p["pid"])
    limitation_echoes = [
        {"cue": k, "pids": pids, "count": len(pids)}
        for k, pids in lim_cue_pids.items()
        if len(pids) >= 2
    ]

    # Detect scope constraints and word-count targets across task & materials
    instruction_corpus = "\n".join(
        [str(case_data.get("task") or ""), combined_ev_text]
    )
    scope_constraints = [m.group(0).strip() for m in SCOPE_CONSTRAINT_RE.finditer(instruction_corpus)]
    word_count_target: dict[str, Any] | None = None
    wm = WORD_TARGET_RE.search(instruction_corpus)
    if wm:
        nums = [int(x) for x in wm.groups() if x]
        if nums:
            word_count_target = {
                "raw": wm.group(0).strip(),
                "min": min(nums) if len(nums) > 1 else int(nums[0] * 0.8),
                "max": max(nums) if len(nums) > 1 else int(nums[0] * 1.2),
            }

    material_manifest = [
        {
            "material_id": orig_rel,
            "role": "manuscript_draft",
            "sha256": sha256_file(original_path),
            "bytes": original_path.stat().st_size,
        }
    ] + [
        {
            "material_id": em["material_id"],
            "role": "study_record_or_context",
            "sha256": em["sha256"],
            "bytes": em["bytes"],
        }
        for em in evidence_materials
    ]

    return {
        "extractor_version": EXTRACTOR_VERSION,
        "case_id": case_data.get("case_id"),
        "question_id": case_data.get("question_id"),
        "task": case_data.get("task"),
        "language": lang,
        "status": "success",
        "material_manifest": material_manifest,
        "original_material": {
            "material_id": orig_rel,
            "sha256": sha256_file(original_path),
            "bytes": original_path.stat().st_size,
            "char_count": len(original_text),
            "text": original_text,
        },
        "evidence_materials": evidence_materials,
        "paragraphs": paragraphs,
        "locked_spans": locked_spans,
        "scope_constraints": scope_constraints,
        "word_count_target": word_count_target,
        "evidence_anchors": ev_anchors,
        "original_anchors": orig_anchors,
        "verified_evidence_numbers": verified_nums,
        "original_only_numbers": orig_only_nums,
        "limitation_echoes": limitation_echoes,
        "stats": {
            "paragraph_count": len(paragraphs),
            "locked_count": len(locked_spans),
            "evidence_file_count": len(evidence_materials),
            "flagged_hedge_count": sum(len(p["candidate_defensive_hedges"]) for p in paragraphs),
            "limitation_echo_count": len(limitation_echoes),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract manuscript & study-record anchors for challenge-44dab433")
    parser.add_argument("--input-json", required=True, help="Path to case.json")
    parser.add_argument("--original", help="Optional override path to original draft")
    parser.add_argument("--evidence", help="Optional override path to evidence.md")
    parser.add_argument("--out", required=True, help="Output JSON path")
    args = parser.parse_args()

    res = extract(
        Path(args.input_json),
        Path(args.original) if args.original else None,
        Path(args.evidence) if args.evidence else None,
    )
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] Extracted {res.get('stats')} -> {out_p}")
    return 0 if res.get("status") == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
