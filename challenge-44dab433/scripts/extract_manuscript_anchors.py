#!/usr/bin/env python3
"""
Zero-dependency extractor for challenge-44dab433 (DW01/DW02: Defensive Hedging Cleanup).
Parses case.json and attached materials (.txt, .md, .json, .docx, .pdf) into paragraphs,
locked/read-only spans, study-record evidence anchors, comparators, negative outcomes,
clean-draft no-op signals, and candidate defensive hedges without crashing on missing/corrupt inputs.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import platform
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

EXTRACTOR_VERSION = "2.2.0"

NUM_UNIT_RE = re.compile(
    r"(?:95%\s*CI\s*[:：]?\s*\[?\s*-?\d+(?:\.\d+)?\s*(?:[-–~,，]|to)\s*-?\d+(?:\.\d+)?\s*\]?|"
    r"(?:HR|OR|RR|SES|SD|SEM|CI|n|N|r|R2|R²|P|p|kappa|κ)\s*[=<>≤≥:]\s*-?\d+(?:,\d{3})*(?:\.\d+)?(?:\s*[-–~]\s*\d+(?:,\d{3})*(?:\.\d+)?)?|"
    r"[+-]?\d+(?:,\d{3})*(?:\.\d+)?\s*(?:[-–~]\s*\d+(?:,\d{3})*(?:\.\d+)?\s*)?(?:%|‰|例|名|人|组|个|项|岁|天|周|月|年|种|份|mg|kg|mL|mm|cm|m|s|ms|μm|nm|dB|Hz|°C|h|patients|cases|centers|sites|months|years|seminars|departments|variables|factors|species))",
    re.IGNORECASE,
)
CITE_RE = re.compile(
    r"(?:\[\s*\d+(?:\s*[-–,，]\s*\d+)*\s*\]|"
    r"\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.|\s+(?:&|and)\s+[A-Z][A-Za-z\-]+)?,\s*\d{4}[a-z]?\))"
)
COMPARATOR_RE = re.compile(
    r"(?:[^\s。；，,;()（）]{1,24}\s+vs\.?\s+[^\s。；，,;()（）]{1,24}|"
    r"compared\s+with\s+[^,.;\n]{2,40}|relative\s+to\s+[^,.;\n]{2,40}|"
    r"与[^，。；\n]{2,20}相比|较[^，。；\n]{2,20}(?:显著)?(?:提高|降低|缩短|延长|增加|减少)|"
    r"(?:对照|干预|常规|传统|实验)组|control\s+group|intervention\s+group)",
    re.IGNORECASE,
)
LOCKED_CUE_RE = re.compile(
    r"(?:【\s*锁定\s*】|\[LOCKED\]|\[READ-ONLY\]|只读段|锁定段|不得修改)",
    re.IGNORECASE,
)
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
            r"(?:适用于所有|在任何情况下都|普遍适用|放之四海|universally\s+applicable|in\s+all\s+conceivable\s+(?:cases|systems|populations))"
            r"[^。；\n]{0,100}(?:并非绝对|不能一概而论|并非如此|not\s+absolute|far\s+from\s+universal|no\s+firm)",
            re.IGNORECASE,
        ),
    ),
    (
        "ungrounded_confounder_list",
        re.compile(
            r"(?:(?:无法|不能)排除[^。；\n]{0,80}(?:潜在|未知|隐性|未测)?(?:混杂|干扰|偏差|因素|变量)|"
            r"读者应对(?:此|结果)保持(?:高度)?(?:警惕|怀疑)|"
            r"(?:cannot|unable\s+to)\s+(?:rule\s+out|exclude)\s+(?:all|numerous|countless|various)\s+(?:unmeasured|unknown|potential)?\s*(?:confounders|factors|variables)|"
            r"extreme\s+skepticism\s+is\s+warranted)",
            re.IGNORECASE,
        ),
    ),
    (
        "stacked_self_undermining",
        re.compile(
            r"(?:虽存在(?:明显|诸多)?不足[^。；\n]{0,50}(?:微薄|有限|粗浅)|"
            r"设计粗糙|价值十分有限|深度极其浅薄|难堪大用|勉强(?:提供|算作)|(?:纯属|完全可能只是)偶然|仅反映偶然|"
            r"尚无任何(?:确定|可靠)(?:推论|结论)可言|"
            r"(?:could|may|might)\s+merely\s+reflect\s+chance|merely\s+reflect\s+chance|"
            r"purely\s+coincidental|no\s+firm\s+(?:statement|conclusion)\s+can\s+be\s+made\s+at\s+all|"
            r"(?:serious\s+shortcomings|crude\s+coding|minimal\s+scholarly\s+value|modest\s+preliminary\s+work\s+may\s+tentatively))",
            re.IGNORECASE,
        ),
    ),
    (
        "stacked_hedges",
        re.compile(
            r"(?:或许可能|可能略微|在极其有限的程度上|或许在一定程度上可能|可能在一定程度上或许|"
            r"may\s+tentatively\s+possibly|might\s+somewhat\s+arguably|could\s+perhaps\s+marginally|tentatively\s+possibly)",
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
    "并无差异",
    "no significant difference",
    "no significant correlation",
    "did not significantly",
    "did not reach statistical significance",
    "not statistically significant",
    "did not differ",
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
    ("排除范围", ("未纳入", "仅纳入", "排除了", "only included", "were excluded", "excluded from", "exclusion criteria")),
    ("混杂", ("混杂", "残余混杂", "共变")),
    ("non-randomized", ("non-randomized", "nonrandomized", "not randomized")),
    ("observational", ("observational", "cross-sectional")),
    ("retrospective", ("retrospective",)),
    ("single-center", ("single-center", "single center", "one coastal university", "one center")),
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
    "planned",
    "warrants further",
    "remains to be tested",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_num_core(tok: str) -> str:
    m = re.search(r"-?\d+(?:,\d{3})*(?:\.\d+)?", tok)
    return m.group(0).replace(",", "") if m else ""


def read_docx_text(path: Path, warnings: list[str]) -> str:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    parts: list[str] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                warnings.append(f"DOCX missing word/document.xml: {path.name}")
                return ""
            root = ET.fromstring(zf.read("word/document.xml"))
            for p in root.findall(f".//{w_ns}p"):
                txt = "".join((t.text or "") for t in p.findall(f".//{w_ns}t")).strip()
                if txt:
                    parts.append(txt)
    except (zipfile.BadZipFile, ET.ParseError, OSError) as exc:
        warnings.append(f"Corrupt or unreadable DOCX {path.name}: {exc}")
        return ""
    return "\n\n".join(parts)


def read_material_text(path: Path, warnings: list[str]) -> str:
    suf = path.suffix.lower()
    if suf == ".docx":
        return read_docx_text(path, warnings)
    if suf == ".pdf":
        raw_bytes = path.read_bytes()
        # Lightweight pure-stdlib text check without treating binary streams as prose
        if b"/Font" not in raw_bytes and b"BT" not in raw_bytes:
            warnings.append(f"Scanned/empty PDF without extractable text layer: {path.name}")
            return ""
        text_chunks = re.findall(rb"\(([^()]{4,200})\)", raw_bytes)
        decoded = " ".join(c.decode("utf-8", errors="ignore") for c in text_chunks).strip()
        if not decoded:
            warnings.append(f"PDF contains no decodable text stream: {path.name}")
        return decoded
    raw = path.read_text(encoding="utf-8", errors="replace")
    if suf == ".json":
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                for k in ("text", "content", "draft", "manuscript", "discussion", "evidence"):
                    if isinstance(obj.get(k), str) and obj[k].strip():
                        return obj[k]
            return json.dumps(obj, ensure_ascii=False, indent=2)
        except json.JSONDecodeError as exc:
            warnings.append(f"Malformed JSON in {path.name}: {exc}")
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


def classify_materials(base_dir: Path, case_data: dict[str, Any]) -> tuple[list[Path], list[Path], list[Path], list[Path]]:
    listed = case_data.get("materials") or []
    seen: set[Path] = set()
    all_paths: list[Path] = []
    if isinstance(listed, list):
        for rel in listed:
            if not isinstance(rel, str):
                continue
            p = (base_dir / rel).resolve()
            if p.exists() and p.is_file() and p not in seen:
                seen.add(p)
                all_paths.append(p)
    for scan_root in (base_dir / "materials", base_dir):
        if scan_root.is_dir():
            iter_fn = scan_root.rglob("*") if scan_root.name == "materials" else scan_root.iterdir()
            for p in sorted(iter_fn):
                rp = p.resolve()
                if rp.is_file() and rp not in seen:
                    if rp.name in ("case.json", ".DS_Store") or rp.suffix.lower() in (".pyc", ".log"):
                        continue
                    seen.add(rp)
                    all_paths.append(rp)

    drafts: list[Path] = []
    evidences: list[Path] = []
    instructions: list[Path] = []
    others: list[Path] = []
    for p in all_paths:
        name_l = p.name.lower()
        if name_l in ("task.md", "output-contract.md", "instructions.md", "readme.md"):
            instructions.append(p)
        elif any(k in name_l for k in ("original", "draft", "manuscript", "discussion", "原稿", "初稿", "讨论")):
            drafts.append(p)
        elif any(k in name_l for k in ("evidence", "record", "study", "data", "notes", "protocol", "记录", "证据")):
            evidences.append(p)
        else:
            others.append(p)
    return drafts, evidences, instructions, others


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

    comparators: list[str] = []
    seen_cmp: set[str] = set()
    for m in COMPARATOR_RE.finditer(text):
        tok = m.group(0).strip()
        if tok not in seen_cmp:
            seen_cmp.add(tok)
            comparators.append(tok)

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
        "comparators": comparators,
        "negative_or_null_findings": negatives,
        "design_limitations": limitations,
        "follow_up_plans": followups,
    }


def extract(
    input_json_path: Path | None = None,
    explicit_original: Path | None = None,
    explicit_evidence: Path | None = None,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    warnings: list[str] = []
    case_data: dict[str, Any] = {}

    if input_dir is not None and input_json_path is None:
        cand = input_dir / "case.json"
        if cand.exists():
            input_json_path = cand

    base_dir = input_dir if input_dir is not None else (input_json_path.parent if input_json_path else Path("."))

    if input_json_path is not None and input_json_path.exists():
        try:
            loaded = json.loads(input_json_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                case_data = loaded
            else:
                warnings.append(f"case.json root is not a JSON object: {input_json_path.name}")
        except json.JSONDecodeError as exc:
            warnings.append(f"Malformed case.json ({input_json_path.name}): {exc}")
    else:
        warnings.append("case.json missing; falling back to directory material scan.")

    drafts, evidences, instructions, others = classify_materials(base_dir, case_data)

    if explicit_original and explicit_original.exists():
        drafts = [explicit_original.resolve()]
    if explicit_evidence and explicit_evidence.exists():
        evidences = [explicit_evidence.resolve()] + [p for p in evidences if p != explicit_evidence.resolve()]

    # Fallback: if no explicit draft filename matched, look among remaining non-instruction text files
    if not drafts and others:
        text_others = [p for p in others if p.suffix.lower() in (".txt", ".md", ".docx")]
        if text_others:
            drafts = [text_others[0]]
            others = [p for p in others if p != text_others[0]]

    if not drafts:
        return {
            "extractor_version": EXTRACTOR_VERSION,
            "case_id": case_data.get("case_id") or base_dir.name,
            "question_id": case_data.get("question_id"),
            "task": case_data.get("task"),
            "status": "unable_to_determine",
            "status_reason": "No draft/original manuscript file found in input materials.",
            "uncertainties": warnings + ["No draft/original manuscript file found."],
            "material_manifest": [],
            "paragraphs": [],
            "locked_spans": [],
            "stats": {"paragraph_count": 0, "locked_count": 0, "evidence_file_count": len(evidences), "flagged_hedge_count": 0},
        }

    original_path = drafts[0]
    original_text = read_material_text(original_path, warnings)
    if not original_text.strip():
        return {
            "extractor_version": EXTRACTOR_VERSION,
            "case_id": case_data.get("case_id") or base_dir.name,
            "question_id": case_data.get("question_id"),
            "task": case_data.get("task"),
            "status": "unable_to_determine",
            "status_reason": f"Draft file {original_path.name} is empty or unreadable.",
            "uncertainties": warnings + [f"Empty or unreadable manuscript draft: {original_path.name}"],
            "material_manifest": [],
            "paragraphs": [],
            "locked_spans": [],
            "stats": {"paragraph_count": 0, "locked_count": 0, "evidence_file_count": len(evidences), "flagged_hedge_count": 0},
        }

    lang = detect_language(original_text)
    paragraphs: list[dict[str, Any]] = []
    locked_spans: list[str] = []
    extra_locked = case_data.get("locked_spans") or []
    if isinstance(extra_locked, list):
        for s in extra_locked:
            if isinstance(s, str) and s.strip():
                locked_spans.append(s.strip())

    raw_paras = [p.strip() for p in re.split(r"\n\s*\n+", original_text.strip()) if p.strip()]
    if len(raw_paras) <= 1 and "\n" in original_text.strip():
        raw_paras = [p.strip() for p in original_text.splitlines() if p.strip()]

    for idx, para in enumerate(raw_paras, start=1):
        is_locked = bool(LOCKED_CUE_RE.search(para)) or any(
            re.sub(r"\s+", "", ls) in re.sub(r"\s+", "", para) for ls in locked_spans
        )
        if is_locked and para not in locked_spans:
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
        txt = read_material_text(p, warnings)
        if txt.strip():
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

    instruction_texts = [str(case_data.get("task") or "")]
    for ip in instructions:
        instruction_texts.append(read_material_text(ip, warnings))

    try:
        orig_rel = str(original_path.relative_to(base_dir.resolve()))
    except ValueError:
        orig_rel = original_path.name

    combined_ev_text = "\n\n".join(combined_evidence_text_parts)
    ev_anchors = extract_anchors_from_text(combined_ev_text)
    orig_anchors = extract_anchors_from_text(original_text)

    # Partition numbers into verified_evidence_numbers vs original_only_numbers
    ev_num_cores = {normalize_num_core(tok) for tok in ev_anchors.get("numbers_and_units", []) if normalize_num_core(tok)}
    verified_nums: list[str] = []
    orig_only_nums: list[str] = []
    for tok in orig_anchors.get("numbers_and_units", []):
        core = normalize_num_core(tok)
        if not core:
            continue
        if core in ev_num_cores:
            verified_nums.append(tok)
        else:
            orig_only_nums.append(tok)

    # Partition design limitations into verified vs ungrounded
    ev_lim_cues = {lim["cue"] for lim in ev_anchors.get("design_limitations", [])}
    verified_lims: list[dict[str, str]] = []
    ungrounded_lims: list[dict[str, str]] = []
    for lim in orig_anchors.get("design_limitations", []):
        if lim["cue"] in ev_lim_cues:
            verified_lims.append(lim)
        else:
            ungrounded_lims.append(lim)

    # Detect cross-paragraph limitation echoes on non-locked paragraphs
    # Avoid false positives when P1 merely states study design once and P2 states causal boundary ("these observational findings do not establish causality")
    caveat_intro_re = re.compile(
        r"(?:given\s+(?:our|the|this)|because\s+(?:this|our|the)\s+(?:study|design|cohort)|due\s+to\s+(?:our|the)|despite\s+|although\s+|"
        r"鉴于|由于(?:本|该)?研究|受限于|受制于|考虑到(?:本|该)?)",
        re.IGNORECASE,
    )
    lim_cue_pids: dict[str, list[str]] = {}
    lim_cue_caveat_pids: dict[str, list[str]] = {}
    for p in paragraphs:
        if p["locked"]:
            continue
        pl = p["text"].lower()
        is_caveat_para = bool(caveat_intro_re.search(pl)) or bool(p["candidate_defensive_hedges"])
        for key, variants in LIMITATION_CUES:
            if key in {"混杂", "排除范围"}:
                continue
            if any(v.lower() in pl for v in variants):
                lim_cue_pids.setdefault(key, []).append(p["pid"])
                if is_caveat_para:
                    lim_cue_caveat_pids.setdefault(key, []).append(p["pid"])
    limitation_echoes = [
        {"cue": k, "pids": pids, "count": len(pids)}
        for k, pids in lim_cue_pids.items()
        if len(pids) >= 3 or len(lim_cue_caveat_pids.get(k, [])) >= 2
    ]

    # Detect missing/contradictory study record signals
    missing_study_record = not combined_ev_text.strip()
    if missing_study_record:
        warnings.append("Study record / evidence file is missing or contains no extractable text.")

    # Detect explicit p-value or sample-size numeric mismatch between evidence and draft
    ev_pvals = {m.group(1) for m in re.finditer(r"\bP\s*[=<]\s*(0?\.\d+)", combined_ev_text, re.IGNORECASE)}
    orig_pvals = {m.group(1) for m in re.finditer(r"\bP\s*[=<]\s*(0?\.\d+)", original_text, re.IGNORECASE)}
    if ev_pvals and orig_pvals and not (ev_pvals & orig_pvals) and len(ev_pvals) == len(orig_pvals):
        warnings.append(f"Potential p-value mismatch between draft ({sorted(orig_pvals)}) and study record ({sorted(ev_pvals)}).")

    instruction_corpus = "\n".join(instruction_texts + [combined_ev_text])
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

    flagged_count = sum(len(p["candidate_defensive_hedges"]) for p in paragraphs)
    is_already_clean = (
        not missing_study_record
        and flagged_count == 0
        and len(limitation_echoes) == 0
        and len(warnings) == 0
    )

    if warnings:
        status = "partial"
        status_reason = "; ".join(warnings)
        rec_action = "partial_grounded_cleanup"
    elif is_already_clean:
        status = "success"
        status_reason = "Draft is already accurate and free of redundant defensive hedging; preserve verbatim."
        rec_action = "preserve_verbatim"
    else:
        status = "success"
        status_reason = "Extracted manuscript anchors and study-record boundaries."
        rec_action = "targeted_cleanup"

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

    timestamp_utc = datetime.now(timezone.utc).isoformat()
    return {
        "extractor_version": EXTRACTOR_VERSION,
        "case_id": case_data.get("case_id") or base_dir.name,
        "question_id": case_data.get("question_id"),
        "task": case_data.get("task"),
        "language": lang,
        "status": status,
        "status_reason": status_reason,
        "uncertainties": warnings,
        "reproducibility": {
            "timestamp_utc": timestamp_utc,
            "python_version": platform.python_version(),
            "extractor_version": EXTRACTOR_VERSION,
            "input_sha256_manifest": material_manifest,
        },
        "clean_draft_assessment": {
            "is_already_clean": is_already_clean,
            "recommended_action": rec_action,
            "flagged_hedge_count": flagged_count,
            "limitation_echo_count": len(limitation_echoes),
        },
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
        "verified_evidence_limitations": verified_lims,
        "ungrounded_original_limitations": ungrounded_lims,
        "limitation_echoes": limitation_echoes,
        "stats": {
            "paragraph_count": len(paragraphs),
            "locked_count": len(locked_spans),
            "evidence_file_count": len(evidence_materials),
            "flagged_hedge_count": flagged_count,
            "limitation_echo_count": len(limitation_echoes),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract manuscript & study-record anchors for challenge-44dab433")
    parser.add_argument("--input-json", "--case-json", dest="input_json", help="Path to case.json")
    parser.add_argument("--input-dir", help="Path to input directory containing case.json and materials/")
    parser.add_argument("--work-dir", help="Optional working directory")
    parser.add_argument("--out-dir", help="Optional output directory")
    parser.add_argument("--original", help="Optional override path to original draft")
    parser.add_argument("--evidence", help="Optional override path to evidence.md")
    parser.add_argument("--out", help="Output JSON path")
    parser.add_argument("--md-out", help="Optional Markdown summary path")
    parser.add_argument("--repro-log", help="Optional reproducibility log JSON path (defaults to <work-dir>/repro_log.json when --work-dir is set)")
    args = parser.parse_args()

    res = extract(
        input_json_path=Path(args.input_json) if args.input_json else None,
        explicit_original=Path(args.original) if args.original else None,
        explicit_evidence=Path(args.evidence) if args.evidence else None,
        input_dir=Path(args.input_dir) if args.input_dir else None,
    )

    if args.out:
        out_p = Path(args.out)
    elif args.work_dir:
        out_p = Path(args.work_dir) / "extracted_anchors.json"
    elif args.out_dir:
        out_p = Path(args.out_dir) / "extracted_anchors.json"
    else:
        out_p = Path("extracted_anchors.json")

    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    repro_p: Path | None = None
    if args.repro_log:
        repro_p = Path(args.repro_log)
    elif args.work_dir:
        repro_p = Path(args.work_dir) / "repro_log.json"
    if repro_p is not None:
        repro_p.parent.mkdir(parents=True, exist_ok=True)
        repro_payload = {
            "repro_version": EXTRACTOR_VERSION,
            "case_id": res.get("case_id"),
            "question_id": res.get("question_id"),
            "timestamp_utc": (res.get("reproducibility") or {}).get("timestamp_utc") or datetime.now(timezone.utc).isoformat(),
            "python_version": platform.python_version(),
            "extractor_version": EXTRACTOR_VERSION,
            "inputs": res.get("material_manifest", []),
            "input_sha256_manifest": res.get("material_manifest", []),
            "extraction": {
                "status": res.get("status"),
                "status_reason": res.get("status_reason"),
                "stats": res.get("stats", {}),
                "scope_constraints": res.get("scope_constraints", []),
                "word_count_target": res.get("word_count_target"),
                "uncertainties": res.get("uncertainties", []),
            },
        }
        repro_p.write_text(json.dumps(repro_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_lines = [
            f"# Anchor Extraction Summary (`{res.get('case_id')}`)",
            f"- Status: `{res.get('status')}` ({res.get('status_reason')})",
            f"- Stats: `{res.get('stats')}`",
            f"- Clean draft assessment: `{res.get('clean_draft_assessment')}`",
            f"- Uncertainties: `{res.get('uncertainties')}`",
        ]
        md_p.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print(f"[OK] Extracted {res.get('stats')} -> {out_p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
