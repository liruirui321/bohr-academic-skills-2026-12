#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) multi-doc reading annotation extractor,
direct quote anchor matcher, concept canonicalizer, contradiction tracker,
and retrieval index builder for challenge-c050aaed (V3.1).

Auto-discovers /input, /app/input, ./input (never runs rglob('*') over Path.cwd()),
tolerates missing case.json, and anchors every quote to exact source locators.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}
VERSION_RE = re.compile(r"(?:^|[_\-. ])(v\d+(?:\.\d+)?|draft|final|rev\d+|amended)(?:$|[_\-. ])", re.I)
MD_HIGHLIGHT_RE = re.compile(r"==([^=\n]{4,280})==")
MD_NOTE_RE = re.compile(r"^\s*(?:>|[-*]\s*\[(?:NOTE|COMMENT|Q|TODO)\])\s*(.+)$", re.I)
PAREN_ALIAS_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9\- ]{3,64}?)\s*\(([A-Z][A-Z0-9\-]{1,9})\)")
LEAD_STOPWORDS = {
    "our", "the", "this", "that", "these", "those", "such", "an", "a",
    "in", "for", "with", "by", "from", "to", "of", "on", "at", "as", "and", "or",
}
NEG_CONTRAST_RE = re.compile(
    r"\b(?:however|contrary|contradict\w*|refut\w*|fail(?:s|ed)?|degrad\w*|no significant|no improvement|"
    r"unstable|challeng\w*|caveat|limitation|drift|conflict\w*|overestimat\w*|unable to replicate|unlike)\b|"
    r"(?:相反|矛盾|未能复现|下降|失效|质疑|推翻|退化|局限)",
    re.I,
)
POS_POLARITY_RE = re.compile(
    r"\b(?:increas\w*|improv\w*|doubl\w*|gain\w*|outperform\w*|stable|higher|effective|converg\w*|achiev\w*)\b|"
    r"(?:提升|翻倍|增强|稳定|有效|提高)",
    re.I,
)
NEG_POLARITY_RE = re.compile(
    r"\b(?:decreas\w*|degrad\w*|drop\w*|lower|unstable|ineffective|fail\w*|diverg\w*|worse)\b|"
    r"(?:下降|退化|降低|不稳定|无效|失败)",
    re.I,
)
NUM_METRIC_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s*(%|k|ms|s|x|gb|mb|mv|ma|ev)?", re.I)
NUM_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?")

BUILTIN_CONCEPT_ALIASES = {
    "rag": "retrieval_augmented_generation",
    "retrieval augmented generation": "retrieval_augmented_generation",
    "knowledge grounded prompting": "retrieval_augmented_generation",
    "cot": "chain_of_thought",
    "chain of thought": "chain_of_thought",
    "dpo": "direct_preference_optimization",
    "direct preference optimization": "direct_preference_optimization",
    "lr": "learning_rate",
    "learning rate": "learning_rate",
}


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def norm_cmp(text: str) -> str:
    t = re.sub(r"-\s+", "", text or "")
    return re.sub(r"\s+", " ", t).strip().lower()


def norm_punct_cmp(text: str) -> str:
    t = norm_cmp(text)
    return re.sub(r"[\s\-_.,;:!?\"'`()\[\]{}]+", " ", t).strip()


def tokenize_for_anchor(text: str) -> set[str]:
    normed = norm_cmp(text)
    en_tokens = set(re.findall(r"[a-z]{3,}", normed))
    # Preserve ALL numeric tokens (including 1-2 digit integers/decimals/percentages)
    num_tokens = set(NUM_TOKEN_RE.findall(normed))
    pct_tokens = set(re.findall(r"\d+(?:\.\d+)?%", normed))
    cjk_runs = re.findall(r"[\u4e00-\u9fff]+", normed)
    cjk_bigrams: set[str] = set()
    for run in cjk_runs:
        if len(run) == 1:
            cjk_bigrams.add(run)
        else:
            for i in range(len(run) - 1):
                cjk_bigrams.add(run[i : i + 2])
    return en_tokens | num_tokens | pct_tokens | cjk_bigrams


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Return (input_dir, allow_recursive). Never rglob('*') over Path.cwd()."""
    if explicit and Path(explicit).exists() and Path(explicit).is_dir():
        return Path(explicit), True
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent, True
    for c in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if c.exists() and c.is_dir():
            return c, True
    return Path.cwd(), False


def load_case_data(input_dir: Path) -> tuple[dict[str, Any], str]:
    for name in ("case.json", "input.json"):
        p = input_dir / name
        if p.exists() and p.is_file():
            try:
                d = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(d, dict):
                    return d, p.relative_to(input_dir).as_posix()
            except json.JSONDecodeError:
                pass
    return {}, ""


def infer_version(path: str) -> str:
    m = VERSION_RE.findall(Path(path).stem)
    return m[-1].lower() if m else "unversioned"


def infer_doc_family(path: str) -> str:
    stem = Path(path).stem
    cleaned = VERSION_RE.sub("_", stem)
    cleaned = re.sub(r"(?:_copy|_backup|_dup\d*)$", "", cleaned, flags=re.I)
    cleaned = re.sub(r"[_\-. ]+", "_", cleaned).strip("_").lower()
    return cleaned or stem.lower()


def _strip_lead_stopwords(phrase: str) -> str:
    words = phrase.strip().split()
    while len(words) > 1 and words[0].lower() in LEAD_STOPWORDS:
        words.pop(0)
    return " ".join(words)


def _normalize_concept_key(raw: str) -> str:
    s = re.sub(r"[-/\s]+", "_", (raw or "").strip().lower())
    s = re.sub(r"[^a-z0-9_\u4e00-\u9fff]", "", s)
    s = re.sub(r"_+", "_", s).strip("_")
    # Remove leading stopword prefix if present
    parts = s.split("_")
    while len(parts) > 1 and parts[0] in LEAD_STOPWORDS:
        parts.pop(0)
    s = "_".join(parts)
    if len(s) > 6 and s.endswith("es") and not s.endswith(("ses", "xes", "zes", "ches", "shes")):
        cand = s[:-1]
        if cand in BUILTIN_CONCEPT_ALIASES.values():
            return cand
    if len(s) > 5 and s.endswith("s") and not s.endswith(("ss", "us", "is")):
        s_sing = s[:-1]
        if s_sing in BUILTIN_CONCEPT_ALIASES.values():
            return s_sing
    return s


def build_alias_map(
    case_data: dict[str, Any],
    doc_lines: dict[str, list[str]],
    annotations: list[dict[str, Any]],
    meta_files: set[str] | None = None,
) -> dict[str, str]:
    alias_map: dict[str, str] = {}
    for k, v in BUILTIN_CONCEPT_ALIASES.items():
        alias_map[_normalize_concept_key(k)] = _normalize_concept_key(v)

    raw_aliases = case_data.get("concept_aliases") or case_data.get("synonym_map") or {}
    if isinstance(raw_aliases, dict):
        for canon_or_alias, val in raw_aliases.items():
            if isinstance(val, list):
                canon = _normalize_concept_key(str(canon_or_alias))
                alias_map[canon] = canon
                for al in val:
                    alias_map[_normalize_concept_key(str(al))] = canon
            elif isinstance(val, str):
                alias_map[_normalize_concept_key(str(canon_or_alias))] = _normalize_concept_key(val)

    meta = meta_files or {"case.json", "input.json", "task.md"}
    text_pool = ["\n".join(lines) for fname, lines in doc_lines.items() if fname not in meta]
    text_pool.extend(a.get("annotated_text", "") + " " + a.get("user_comment", "") for a in annotations)
    for chunk in text_pool:
        for raw_long, abbr in PAREN_ALIAS_RE.findall(chunk):
            cleaned_long = _strip_lead_stopwords(raw_long)
            # Require at least one capitalized word in cleaned phrase to avoid accidental prose matches
            if not any(w[:1].isupper() for w in cleaned_long.split()):
                continue
            lk = _normalize_concept_key(cleaned_long)
            ak = _normalize_concept_key(abbr)
            if lk and ak and len(ak) >= 2 and lk != ak:
                canon = alias_map.get(lk, lk)
                alias_map[ak] = canon
                alias_map[lk] = canon
    return alias_map


def resolve_canonical_concept(raw: str, alias_map: dict[str, str]) -> str:
    k = _normalize_concept_key(raw)
    if not k:
        return "general"
    if k in alias_map:
        return alias_map[k]
    if len(k) > 5 and k.endswith("es") and k[:-2] in alias_map:
        return alias_map[k[:-2]]
    if len(k) > 4 and k.endswith("s") and not k.endswith(("ss", "us", "is")) and k[:-1] in alias_map:
        return alias_map[k[:-1]]
    return k


def classify_card_category(ann: dict[str, Any]) -> str:
    explicit = str(ann.get("card_category") or ann.get("note_category") or "").strip().lower()
    if explicit in ("method", "claim", "empirical_finding", "limitation"):
        return explicit

    color = str(ann.get("color_or_tag") or "").lower()
    atype = str(ann.get("annotation_type") or "").lower()
    tags_str = " ".join(str(t).lower() for t in ann.get("tags", []))
    combined = f"{color} {atype} {tags_str} {ann.get('user_comment', '')} {ann.get('annotated_text', '')}".lower()

    if ann.get("ocr_confidence") is not None and float(ann["ocr_confidence"]) < 0.75:
        return "limitation"
    if any(w in color or w in tags_str for w in ("doubt", "limitation", "caveat", "risk", "red_")):
        return "limitation"
    if any(w in combined for w in ("limitation", "caveat", "bias", "drift", "fail", "degrad", "cannot", "unstable", "risk", "error", "局限", "偏差", "风险", "失效", "不足")):
        return "limitation"
    if any(w in color or w in tags_str for w in ("method", "protocol", "blue_")):
        return "method"
    if any(w in combined for w in ("method", "algorithm", "protocol", "hyperparameter", "architecture", "ablation", "setup", "pipeline", "方法", "算法", "流程", "参数", "架构")):
        return "method"
    if any(w in color or w in tags_str for w in ("finding", "empirical", "result", "yellow_")):
        return "empirical_finding"
    if re.search(r"\b(?:observ\w*|measur\w*|experiment\w*|evaluat\w*|accuracy|f1|rmse|loss|turnover|doubled|improved|table|figure)\b", combined) or re.search(r"\d+(?:\.\d+)?\s*(?:%|k\b|ms\b|x\b)", combined) or any(w in combined for w in ("实测", "实验", "结果", "指标", "数据表明", "翻倍")):
        return "empirical_finding"
    return "claim"


def normalize_ann(raw: dict[str, Any], idx: int, default_source: str, sha_map: dict[str, str]) -> dict[str, Any]:
    aid = str(raw.get("annotation_id") or raw.get("id") or f"ANN-{idx:03d}")
    src = str(raw.get("source_file") or raw.get("document") or default_source)
    page_raw = raw.get("page", 1)
    try:
        page = max(1, int(page_raw))
    except (TypeError, ValueError):
        page = 1
    atype = str(raw.get("annotation_type") or raw.get("type") or "highlight").lower()
    if atype not in ("highlight", "underline", "margin_note", "handwritten_ocr", "web_clip", "inline_comment"):
        atype = "highlight"
    color = str(raw.get("color_or_tag") or raw.get("color") or raw.get("tag") or "unspecified").strip()
    locator = str(raw.get("anchor_locator") or raw.get("locator") or raw.get("bbox") or f"page={page}").strip()
    text = str(raw.get("annotated_text") or raw.get("text") or raw.get("quote") or "").strip()
    comment = str(raw.get("user_comment") or raw.get("comment") or raw.get("note") or "").strip()
    ocr_conf = raw.get("ocr_confidence")
    tags = raw.get("tags") if isinstance(raw.get("tags"), list) else []
    if isinstance(raw.get("tags"), str):
        tags = [t.strip() for t in re.split(r"[;,]", raw["tags"]) if t.strip()]
    return {
        "annotation_id": aid,
        "source_file": src,
        "sha256_prefix": str(raw.get("sha256_prefix") or sha_map.get(src, "unknown")),
        "version_tag": str(raw.get("version_tag") or infer_version(src)),
        "doc_family": infer_doc_family(src),
        "page": page,
        "anchor_locator": locator,
        "annotation_type": atype,
        "color_or_tag": color,
        "annotated_text": text,
        "user_comment": comment,
        "ocr_confidence": float(ocr_conf) if isinstance(ocr_conf, (int, float)) else None,
        "tags": tags,
        "topic": str(raw.get("topic") or raw.get("concept") or "").strip(),
        "card_category": str(raw.get("card_category") or raw.get("note_category") or "").strip().lower(),
    }


def parse_xfdf(path: Path, rel_path: str, sha_map: dict[str, str], start_idx: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(path.read_text(encoding="utf-8", errors="replace"))
    except ET.ParseError:
        return out
    idx = start_idx
    for annots in root.iter():
        tag = annots.tag.split("}")[-1].lower()
        if tag in ("highlight", "underline", "text", "freetext", "ink"):
            atype = {"highlight": "highlight", "underline": "underline", "text": "margin_note", "freetext": "inline_comment", "ink": "handwritten_ocr"}[tag]
            page = int(annots.attrib.get("page", "0")) + 1
            color = annots.attrib.get("color", "unspecified")
            rect = annots.attrib.get("rect", "")
            contents = ""
            for ch in annots:
                if ch.tag.split("}")[-1].lower() == "contents" and ch.text:
                    contents = ch.text.strip()
            out.append(normalize_ann({
                "annotation_id": annots.attrib.get("name") or f"XFDF-{idx:03d}",
                "source_file": rel_path,
                "page": page,
                "anchor_locator": f"page={page};rect={rect}" if rect else f"page={page}",
                "annotation_type": atype,
                "color_or_tag": color,
                "annotated_text": contents,
                "user_comment": contents,
            }, idx, rel_path, sha_map))
            idx += 1
    return out


def _find_exact_in_lines(quote_cmp: str, quote_punct: str, lines: list[str], fname: str) -> str | None:
    for ln_no, ln_txt in enumerate(lines, 1):
        if quote_cmp in norm_cmp(ln_txt) or (quote_punct and quote_punct in norm_punct_cmp(ln_txt)):
            return f"{fname}#L{ln_no}"
    for win in (2, 3, 4):
        for i in range(len(lines) - win + 1):
            joined = " ".join(lines[i : i + win])
            if quote_cmp in norm_cmp(joined) or (quote_punct and quote_punct in norm_punct_cmp(joined)):
                return f"{fname}#L{i + 1}-L{i + win}"
    return None


def anchor_quotes_to_corpus(
    annotations: list[dict[str, Any]],
    doc_lines: dict[str, list[str]],
    sha_map: dict[str, str],
    read_status_map: dict[str, str],
    meta_files: set[str] | None = None,
) -> dict[str, int]:
    stats = {"exact_anchor": 0, "fuzzy_anchor": 0, "unanchored_quote": 0}
    meta = meta_files or {"case.json", "input.json", "task.md"}
    for ann in annotations:
        quote_raw = ann.get("annotated_text", "")
        quote_cmp = norm_cmp(quote_raw)
        quote_punct = norm_punct_cmp(quote_raw)
        src = ann["source_file"]
        src_status = read_status_map.get(src, "missing")

        if not quote_cmp or len(quote_cmp) < 4:
            ann["anchor_verification"] = "unanchored_quote"
            ann["anchor_similarity"] = 0.0
            ann["anchor_issue"] = "empty_or_short_quote"
            stats["unanchored_quote"] += 1
            continue

        # 1. Exact check in declared source_file (single-line or multi-line window)
        if src in doc_lines:
            loc = _find_exact_in_lines(quote_cmp, quote_punct, doc_lines[src], src)
            if loc:
                ann["anchor_verification"] = "exact_anchor"
                ann["verified_source_locator"] = loc
                ann["anchor_similarity"] = 1.0
                ann["anchor_issue"] = None
                stats["exact_anchor"] += 1
                continue

        # 2. Exact check in SHA-256 identical duplicate files (same content, alias path)
        src_sha = sha_map.get(src)
        dup_matched = False
        if src_sha:
            for fname, lines in doc_lines.items():
                if fname != src and sha_map.get(fname) == src_sha:
                    loc = _find_exact_in_lines(quote_cmp, quote_punct, lines, fname)
                    if loc:
                        ann["anchor_verification"] = "exact_anchor"
                        ann["verified_source_locator"] = loc
                        ann["anchor_similarity"] = 1.0
                        ann["anchor_issue"] = None
                        stats["exact_anchor"] += 1
                        dup_matched = True
                        break
        if dup_matched:
            continue

        # 3. Check if quote exists verbatim only in a DIFFERENT source doc (never match metadata case.json)
        other_loc = None
        for fname, lines in doc_lines.items():
            if fname != src and fname not in meta:
                loc = _find_exact_in_lines(quote_cmp, quote_punct, lines, fname)
                if loc:
                    other_loc = loc
                    break
        if other_loc:
            ann["anchor_verification"] = "fuzzy_anchor"
            ann["verified_source_locator"] = other_loc
            ann["anchor_similarity"] = 0.9
            ann["anchor_issue"] = "source_version_or_file_mismatch"
            stats["fuzzy_anchor"] += 1
            continue

        # 4. Fuzzy token + numeric + CJK bigram similarity in declared source_file first, then non-meta corpus
        q_tokens = tokenize_for_anchor(quote_raw)
        q_nums = set(NUM_TOKEN_RE.findall(quote_cmp))
        best_score, best_loc, best_num_mismatch = 0.0, "", False
        search_files = [src] if src in doc_lines else [f for f in doc_lines if f not in meta]
        if q_tokens:
            for fname in search_files:
                lines = doc_lines.get(fname, [])
                for i in range(len(lines)):
                    for span in (1, 2):
                        if i + span > len(lines):
                            continue
                        chunk = " ".join(lines[i : i + span])
                        l_tokens = tokenize_for_anchor(chunk)
                        if not l_tokens:
                            continue
                        ov = len(q_tokens & l_tokens) / max(1, len(q_tokens))
                        c_nums = set(NUM_TOKEN_RE.findall(norm_cmp(chunk)))
                        num_mismatch = bool(q_nums and not q_nums.issubset(c_nums))
                        if num_mismatch:
                            num_ratio = len(q_nums & c_nums) / max(1, len(q_nums))
                            ov = min(0.75, ov * (0.55 + 0.45 * num_ratio))
                        if ov > best_score:
                            best_score = ov
                            best_loc = f"{fname}#L{i + 1}" if span == 1 else f"{fname}#L{i + 1}-L{i + span}"
                            best_num_mismatch = num_mismatch

        if best_score >= 0.55 and best_loc:
            ann["anchor_verification"] = "fuzzy_anchor"
            ann["verified_source_locator"] = best_loc
            ann["anchor_similarity"] = round(best_score, 3)
            ann["anchor_mismatch"] = best_num_mismatch
            ann["anchor_issue"] = "numeric_discrepancy_in_quote" if best_num_mismatch else "paraphrased_or_fuzzy"
            stats["fuzzy_anchor"] += 1
        else:
            ann["anchor_verification"] = "unanchored_quote"
            ann["anchor_similarity"] = round(best_score, 3)
            ann["anchor_mismatch"] = best_num_mismatch
            if best_num_mismatch:
                ann["anchor_issue"] = "numeric_discrepancy_in_quote"
            else:
                ann["anchor_issue"] = "source_file_unreadable" if src_status in ("needs_ocr", "empty", "missing") else "ungrounded_quote"
            stats["unanchored_quote"] += 1
    return stats


def _polarity_signal(text: str) -> int:
    pos = len(POS_POLARITY_RE.findall(text))
    neg = len(NEG_POLARITY_RE.findall(text))
    if neg > pos:
        return -1
    if pos > neg:
        return 1
    return 0


def _detect_pair_relation(a1: dict[str, Any], a2: dict[str, Any]) -> tuple[str, str]:
    t1 = f"{a1.get('color_or_tag', '')} {a1.get('user_comment', '')} {a1.get('annotated_text', '')}"
    t2 = f"{a2.get('color_or_tag', '')} {a2.get('user_comment', '')} {a2.get('annotated_text', '')}"
    p1, p2 = _polarity_signal(t1), _polarity_signal(t2)
    has_neg_cue = bool(NEG_CONTRAST_RE.search(t2) or NEG_CONTRAST_RE.search(t1))

    if has_neg_cue or (p1 != 0 and p2 != 0 and p1 != p2):
        return "contradicts", "conflicting findings, polarity inversion, or caveat evidence"

    nums1 = NUM_METRIC_RE.findall(a1.get("annotated_text", ""))
    nums2 = NUM_METRIC_RE.findall(a2.get("annotated_text", ""))
    if nums1 and nums2:
        for v1, u1 in nums1:
            for v2, u2 in nums2:
                if u1.lower() == u2.lower() and u1 and v1 != v2:
                    if a1.get("doc_family") == a2.get("doc_family") and a1.get("version_tag") != a2.get("version_tag"):
                        return "refines", f"version evolution revised reported value ({v1}{u1} -> {v2}{u2})"
                    return "contradicts", f"conflicting reported measurements ({v1}{u1} vs {v2}{u2})"

    if a1.get("doc_family") == a2.get("doc_family") and a1.get("version_tag") != a2.get("version_tag"):
        return "refines", f"version evolution ({a1.get('version_tag')} -> {a2.get('version_tag')})"

    if a1.get("card_category") == "method" and a2.get("card_category") == "empirical_finding":
        return "extends", "empirical evaluation extends documented method"
    return "supports", "convergent cross-document evidence"


def build_multi_doc_synthesis(annotations: list[dict[str, Any]], alias_map: dict[str, str]) -> dict[str, Any]:
    by_topic_docs: dict[str, set[str]] = defaultdict(set)
    by_topic_anns: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_topic_raw_aliases: dict[str, set[str]] = defaultdict(set)

    for a in annotations:
        raw_key = a["topic"] or (a["tags"][0] if a["tags"] else a["color_or_tag"])
        canon = resolve_canonical_concept(raw_key, alias_map)
        a["canonical_concept"] = canon
        if raw_key:
            by_topic_raw_aliases[canon].add(raw_key)
        by_topic_docs[canon].add(a["source_file"])
        by_topic_anns[canon].append(a)

    clusters: list[dict[str, Any]] = []
    canonical_concepts: list[dict[str, Any]] = []
    candidate_links: list[dict[str, Any]] = []
    contradictions_and_evolutions: list[dict[str, Any]] = []
    link_idx = 0
    conflict_idx = 0

    for canon, anns in sorted(by_topic_anns.items()):
        docs = sorted(by_topic_docs[canon])
        aliases = sorted(by_topic_raw_aliases[canon])
        clusters.append(
            {
                "cluster_topic": canon,
                "aliases": aliases,
                "source_documents": docs,
                "annotation_ids": [a["annotation_id"] for a in anns],
                "cross_document": len(docs) > 1,
            }
        )
        canonical_concepts.append(
            {
                "canonical_concept": canon,
                "aliases": aliases,
                "annotation_ids": [a["annotation_id"] for a in anns],
                "source_documents": docs,
                "cross_document": len(docs) > 1,
            }
        )
        # Only link grounded/anchored annotations; exclude unanchored_quote & numeric-mismatch quotes from false contradiction links
        grounded = [
            a for a in anns
            if a.get("anchor_verification") != "unanchored_quote" and not a.get("anchor_mismatch")
        ]
        if len(grounded) >= 2:
            for i in range(len(grounded)):
                for j in range(i + 1, len(grounded)):
                    a1, a2 = grounded[i], grounded[j]
                    if a1["annotation_id"] == a2["annotation_id"]:
                        continue
                    rel, reason_tag = _detect_pair_relation(a1, a2)
                    # Always compare all cross-doc pairs and contradiction/evolution pairs; plus adjacent intra-doc pairs
                    if j != i + 1 and a1["source_file"] == a2["source_file"] and rel not in ("contradicts", "refines"):
                        continue
                    link_idx += 1
                    candidate_links.append(
                        {
                            "link_id": f"LINK-{link_idx:03d}",
                            "source_ann_id": a2["annotation_id"],
                            "target_ann_id": a1["annotation_id"],
                            "relation": rel,
                            "shared_topic": canon,
                            "link_rationale": f"Both {a1['annotation_id']} ({a1['source_file']}) and {a2['annotation_id']} ({a2['source_file']}) address '{canon}': {reason_tag}.",
                            "evidence_span": a2.get("annotated_text") or a2.get("user_comment") or a1.get("annotated_text", ""),
                        }
                    )
                    if rel in ("contradicts", "refines"):
                        conflict_idx += 1
                        is_ver_evo = a1.get("doc_family") == a2.get("doc_family") and a1.get("version_tag") != a2.get("version_tag")
                        contradictions_and_evolutions.append(
                            {
                                "conflict_id": f"CE-{conflict_idx:03d}",
                                "kind": "version_evolution" if is_ver_evo else "cross_paper_contradiction",
                                "canonical_concept": canon,
                                "annotation_ids": [a1["annotation_id"], a2["annotation_id"]],
                                "source_documents": sorted({a1["source_file"], a2["source_file"]}),
                                "relation": rel,
                                "summary": reason_tag,
                                "resolution_status": "superseded_revision_tracked" if is_ver_evo else "unresolved_conflict",
                            }
                        )

    return {
        "topic_clusters": clusters,
        "canonical_concepts": canonical_concepts,
        "candidate_links": candidate_links,
        "contradictions_and_evolutions": contradictions_and_evolutions,
    }


def extract_bundle(input_dir: Path, allow_recursive: bool = False) -> dict[str, Any]:
    case_data, case_file = load_case_data(input_dir)
    task_path = input_dir / "task.md"
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    doc_inventory: list[dict[str, Any]] = []
    sha_map: dict[str, str] = {}
    read_status_map: dict[str, str] = {}
    dup_by_sha: dict[str, list[str]] = defaultdict(list)
    doc_lines: dict[str, list[str]] = {}
    pdftotext = shutil.which("pdftotext")

    files: list[Path] = []
    if input_dir.exists():
        it = sorted(input_dir.rglob("*")) if allow_recursive else sorted(input_dir.iterdir())
        files = [p for p in it if p.is_file() and not any(part in SKIP_DIRS for part in p.parts)]

    for p in files:
        rel = p.relative_to(input_dir).as_posix()
        raw_bytes = p.read_bytes()
        sha = hashlib.sha256(raw_bytes).hexdigest()[:16]
        sha_map[rel] = sha
        dup_by_sha[sha].append(rel)
        read_status = "readable"
        suf = p.suffix.lower()
        if len(raw_bytes) == 0:
            read_status = "empty"
        elif suf == ".pdf":
            if pdftotext:
                proc = subprocess.run([pdftotext, str(p), "-"], capture_output=True, text=True, timeout=15, check=False)
                if proc.returncode != 0 or len(re.sub(r"\s+", "", proc.stdout)) < 40:
                    read_status = "needs_ocr"
                else:
                    doc_lines[rel] = proc.stdout.splitlines()
            else:
                read_status = "needs_ocr"
        elif suf in (".md", ".txt", ".json", ".csv", ".tsv", ".xfdf"):
            doc_lines[rel] = p.read_text(encoding="utf-8", errors="replace").splitlines()
        read_status_map[rel] = read_status
        doc_inventory.append({
            "path": rel,
            "file_type": suf.lstrip(".") or "unknown",
            "size_bytes": p.stat().st_size,
            "sha256_prefix": sha,
            "version_tag": infer_version(rel),
            "doc_family": infer_doc_family(rel),
            "read_status": read_status,
        })

    annotations: list[dict[str, Any]] = []
    if isinstance(case_data.get("annotations"), list):
        for i, a in enumerate(case_data["annotations"], 1):
            if isinstance(a, dict):
                annotations.append(normalize_ann(a, i, case_file or "case.json", sha_map))

    for p in files:
        rel = p.relative_to(input_dir).as_posix()
        if rel in (case_file, "task.md"):
            continue
        suf = p.suffix.lower()
        if suf == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                arr = obj.get("annotations") if isinstance(obj, dict) else (obj if isinstance(obj, list) else [])
                if isinstance(arr, list):
                    for a in arr:
                        if isinstance(a, dict):
                            annotations.append(normalize_ann(a, len(annotations) + 1, rel, sha_map))
            except json.JSONDecodeError:
                pass
        elif suf in (".csv", ".tsv"):
            delim = "\t" if suf == ".tsv" else ","
            with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                for row in csv.DictReader(fh, delimiter=delim):
                    annotations.append(normalize_ann(dict(row), len(annotations) + 1, rel, sha_map))
        elif suf == ".xfdf":
            annotations.extend(parse_xfdf(p, rel, sha_map, len(annotations) + 1))
        elif suf in (".md", ".txt"):
            for ln_no, ln in enumerate(doc_lines.get(rel, []), 1):
                for hm in MD_HIGHLIGHT_RE.finditer(ln):
                    annotations.append(normalize_ann({
                        "source_file": rel,
                        "page": 1,
                        "anchor_locator": f"{rel}#L{ln_no}",
                        "annotation_type": "highlight",
                        "annotated_text": hm.group(1).strip(),
                    }, len(annotations) + 1, rel, sha_map))
                nm = MD_NOTE_RE.match(ln)
                if nm:
                    annotations.append(normalize_ann({
                        "source_file": rel,
                        "page": 1,
                        "anchor_locator": f"{rel}#L{ln_no}",
                        "annotation_type": "margin_note",
                        "annotated_text": nm.group(1).strip(),
                        "user_comment": nm.group(1).strip(),
                    }, len(annotations) + 1, rel, sha_map))

    meta_files = {f for f in (case_file, "case.json", "input.json", "task.md") if f}
    alias_map = build_alias_map(case_data, doc_lines, annotations, meta_files=meta_files)
    anchor_stats = anchor_quotes_to_corpus(annotations, doc_lines, sha_map, read_status_map, meta_files=meta_files)
    for a in annotations:
        a["card_category"] = classify_card_category(a)

    synthesis = build_multi_doc_synthesis(annotations, alias_map)

    low_ocr = [a["annotation_id"] for a in annotations if a["ocr_confidence"] is not None and a["ocr_confidence"] < 0.75]
    unanchored = [a["annotation_id"] for a in annotations if a.get("anchor_verification") == "unanchored_quote"]
    fuzzy_anchored = [a["annotation_id"] for a in annotations if a.get("anchor_verification") == "fuzzy_anchor"]
    needs_ocr_files = [d["path"] for d in doc_inventory if d["read_status"] in ("needs_ocr", "unreadable", "empty")]

    dup_groups = []
    for sha, ps in dup_by_sha.items():
        if len(ps) > 1:
            sorted_ps = sorted(ps, key=lambda x: ("copy" in x.lower() or "backup" in x.lower(), len(x), x))
            dup_groups.append({"sha256_prefix": sha, "canonical_source": sorted_ps[0], "aliases": sorted_ps[1:], "paths": sorted_ps})

    by_topic: dict[str, list[str]] = defaultdict(list)
    by_category: dict[str, list[str]] = defaultdict(list)
    by_tag: dict[str, list[str]] = defaultdict(list)
    by_source: dict[str, list[str]] = defaultdict(list)
    by_type: dict[str, list[str]] = defaultdict(list)
    for a in annotations:
        by_topic[a["canonical_concept"]].append(a["annotation_id"])
        by_category[a["card_category"]].append(a["annotation_id"])
        for t in a["tags"]:
            by_tag[str(t)].append(a["annotation_id"])
        by_tag[a["color_or_tag"]].append(a["annotation_id"])
        by_source[a["source_file"]].append(a["annotation_id"])
        by_type[a["annotation_type"]].append(a["annotation_id"])

    if not annotations and not doc_inventory:
        status = "cannot_determine"
    elif low_ocr or unanchored or fuzzy_anchored or needs_ocr_files:
        status = "partial"
    elif annotations:
        status = "success"
    else:
        status = "cannot_determine"

    return {
        "input_dir": str(input_dir),
        "case_file": case_file or None,
        "case_id": str(case_data.get("case_id", "")),
        "status": status,
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:600],
        "document_inventory": doc_inventory,
        "duplicate_groups": dup_groups,
        "needs_ocr_files": needs_ocr_files,
        "extracted_annotations": annotations,
        "anchor_stats": anchor_stats,
        "multi_doc_synthesis": synthesis,
        "low_ocr_annotation_ids": low_ocr,
        "unanchored_annotation_ids": unanchored,
        "fuzzy_annotation_ids": fuzzy_anchored,
        "alias_map": alias_map,
        "retrieval_index": {
            "by_topic": dict(by_topic),
            "by_category": dict(by_category),
            "by_tag": dict(by_tag),
            "by_source": dict(by_source),
            "by_type": dict(by_type),
        },
    }


def render_markdown(b: dict[str, Any]) -> str:
    lines = [
        f"# Annotation Extraction & Multi-Doc Synthesis — `{b.get('case_id') or 'NO_CASE_ID'}`",
        "",
        f"- Status: `{b.get('status')}` | Documents: {len(b['document_inventory'])} | Duplicate Groups: {len(b['duplicate_groups'])}",
        f"- Annotations: {len(b['extracted_annotations'])} | Anchors: {b.get('anchor_stats')}",
        f"- Canonical Concepts: {len(b.get('multi_doc_synthesis', {}).get('canonical_concepts', []))} | Contradictions/Evolutions: {len(b.get('multi_doc_synthesis', {}).get('contradictions_and_evolutions', []))}",
        "",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract anchor-preserved annotations, canonicalize concepts, & track contradictions.")
    parser.add_argument("--input-dir", default="", help="Auto-discovers /input, /app/input, ./input if omitted.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--out", default="/app/work/annotation_bundle.json")
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    bundle = extract_bundle(in_dir, allow_recursive=allow_rec)
    out_path = Path(args.out)
    if args.out == "/app/work/annotation_bundle.json" and not Path("/app").exists():
        out_path = Path.cwd() / "work" / "annotation_bundle.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(bundle), encoding="utf-8")
    print(json.dumps({"case_id": bundle["case_id"], "status": bundle["status"], "annotations": len(bundle["extracted_annotations"]), "clusters": len(bundle["multi_doc_synthesis"]["topic_clusters"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
