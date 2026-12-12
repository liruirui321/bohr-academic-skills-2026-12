#!/usr/bin/env python3
"""
Zero-dependency multi-doc reading annotation extractor, verbatim quote anchor matcher,
concept canonicalizer, contradiction tracker, and query-ranked retrieval builder
for challenge-c050aaed.
"""

from __future__ import annotations
import argparse, csv, hashlib, json, re, shutil, subprocess, xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any
from annotation_common import discover_input_dir, iter_visible_files, load_json_safe, norm_cmp, write_json

VERSION_RE = re.compile(r"(?:^|[_\-. ])(v\d+(?:\.\d+)?|draft|final|rev\d+|amended)(?:$|[_\-. ])", re.I)
MD_HIGHLIGHT_RE = re.compile(r"==([^=\n]{4,280})==")
MD_NOTE_RE = re.compile(r"^\s*(?:>|[-*]\s*\[(?:NOTE|COMMENT|Q|TODO)\])\s*(.+)$", re.I)
PAREN_ALIAS_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9\- ]{3,64}?)\s*\(([A-Z][A-Z0-9\-]{1,9})\)")
BIB_ENTRY_RE = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,([^@]*)\}", re.DOTALL)
BIB_FIELD_RE = re.compile(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d+))")
LEAD_STOPWORDS = {"our", "the", "this", "that", "these", "those", "such", "an", "a", "in", "for", "with", "by", "from", "to", "of", "on", "at", "as", "and", "or"}
NEG_CONTRAST_RE = re.compile(r"\b(?:however|contrary|contradict\w*|refut\w*|fail(?:s|ed)?|degrad\w*|no significant|no improvement|unstable|challeng\w*|caveat|limitation|drift|conflict\w*|overestimat\w*|unable to replicate|unlike)\b|(?:相反|矛盾|未能复现|下降|失效|质疑|推翻|退化|局限)", re.I)
POS_POLARITY_RE = re.compile(r"\b(?:increas\w*|improv\w*|doubl\w*|gain\w*|outperform\w*|stable|higher|effective|converg\w*|achiev\w*)\b|(?:提升|翻倍|增强|稳定|有效|提高)", re.I)
NEG_POLARITY_RE = re.compile(r"\b(?:decreas\w*|degrad\w*|drop\w*|lower|unstable|ineffective|fail\w*|diverg\w*|worse)\b|(?:下降|退化|降低|不稳定|无效|失败)", re.I)
NUM_METRIC_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s*(%|k|ms|s|x|gb|mb|mv|ma|ev)?", re.I)
NUM_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?")
BUILTIN_ALIASES = {"rag": "retrieval_augmented_generation", "retrieval augmented generation": "retrieval_augmented_generation", "knowledge grounded prompting": "retrieval_augmented_generation", "cot": "chain_of_thought", "chain of thought": "chain_of_thought", "dpo": "direct_preference_optimization", "direct preference optimization": "direct_preference_optimization", "lr": "learning_rate", "learning rate": "learning_rate"}


def norm_punct_cmp(text: str) -> str:
    return re.sub(r"[\s\-_.,;:!?\"'`()\[\]{}]+", " ", norm_cmp(text)).strip()


def tokenize_for_anchor(text: str) -> set[str]:
    normed = norm_cmp(text)
    toks = set(re.findall(r"[a-z]{3,}", normed)) | set(NUM_TOKEN_RE.findall(normed)) | set(re.findall(r"\d+(?:\.\d+)?%", normed))
    for run in re.findall(r"[\u4e00-\u9fff]+", normed):
        toks.update([run] if len(run) == 1 else [run[i : i + 2] for i in range(len(run) - 1)])
    return toks


def infer_version(path: str) -> str:
    return m[-1].lower() if (m := VERSION_RE.findall(Path(path).stem)) else "unversioned"


def infer_doc_family(path: str) -> str:
    cleaned = re.sub(r"(?:_copy|_backup|_dup\d*)$", "", VERSION_RE.sub("_", Path(path).stem), flags=re.I)
    return re.sub(r"[_\-. ]+", "_", cleaned).strip("_").lower() or Path(path).stem.lower()


def _normalize_concept_key(raw: str) -> str:
    s = re.sub(r"_+", "_", re.sub(r"[^a-z0-9_\u4e00-\u9fff]", "", re.sub(r"[-/\s]+", "_", (raw or "").strip().lower()))).strip("_")
    parts = s.split("_")
    while len(parts) > 1 and parts[0] in LEAD_STOPWORDS:
        parts.pop(0)
    s = "_".join(parts)
    if len(s) > 6 and s.endswith("es") and not s.endswith(("ses", "xes", "zes", "ches", "shes")) and s[:-1] in BUILTIN_ALIASES.values():
        return s[:-1]
    if len(s) > 5 and s.endswith("s") and not s.endswith(("ss", "us", "is")) and s[:-1] in BUILTIN_ALIASES.values():
        return s[:-1]
    return s


def build_alias_map(case_data: dict[str, Any], doc_lines: dict[str, list[str]], annotations: list[dict[str, Any]], meta_files: set[str]) -> dict[str, str]:
    alias_map = {_normalize_concept_key(k): _normalize_concept_key(v) for k, v in BUILTIN_ALIASES.items()}
    raw_aliases = case_data.get("concept_aliases") or case_data.get("synonym_map") or {}
    if isinstance(raw_aliases, dict):
        for k, val in raw_aliases.items():
            if isinstance(val, list):
                canon = _normalize_concept_key(str(k))
                alias_map[canon] = canon
                for al in val:
                    alias_map[_normalize_concept_key(str(al))] = canon
            elif isinstance(val, str):
                alias_map[_normalize_concept_key(str(k))] = _normalize_concept_key(val)

    pool = ["\n".join(lines) for fname, lines in doc_lines.items() if fname not in meta_files] + [f"{a.get('annotated_text', '')} {a.get('user_comment', '')}" for a in annotations]
    for chunk in pool:
        for raw_long, abbr in PAREN_ALIAS_RE.findall(chunk):
            words = raw_long.strip().split()
            while len(words) > 1 and words[0].lower() in LEAD_STOPWORDS:
                words.pop(0)
            cleaned = " ".join(words)
            if not any(w[:1].isupper() for w in cleaned.split()):
                continue
            lk, ak = _normalize_concept_key(cleaned), _normalize_concept_key(abbr)
            if lk and ak and len(ak) >= 2 and lk != ak:
                canon = alias_map.get(lk, lk)
                alias_map[ak] = alias_map[lk] = canon
    return alias_map


def resolve_canonical_concept(raw: str, alias_map: dict[str, str]) -> str:
    k = _normalize_concept_key(raw)
    if not k: return "general"
    if k in alias_map: return alias_map[k]
    if len(k) > 5 and k.endswith("es") and k[:-2] in alias_map: return alias_map[k[:-2]]
    if len(k) > 4 and k.endswith("s") and not k.endswith(("ss", "us", "is")) and k[:-1] in alias_map: return alias_map[k[:-1]]
    return k


def classify_card_category(ann: dict[str, Any]) -> str:
    explicit = str(ann.get("card_category") or ann.get("note_category") or "").strip().lower()
    if explicit in ("method", "claim", "empirical_finding", "limitation"):
        return explicit
    color, atype, tags_str = str(ann.get("color_or_tag") or "").lower(), str(ann.get("annotation_type") or "").lower(), " ".join(str(t).lower() for t in ann.get("tags", []))
    comb = f"{color} {atype} {tags_str} {ann.get('user_comment', '')} {ann.get('annotated_text', '')}".lower()
    if (ann.get("ocr_confidence") is not None and float(ann["ocr_confidence"]) < 0.75) or any(w in color or w in tags_str for w in ("doubt", "limitation", "caveat", "risk", "red_")) or any(w in comb for w in ("limitation", "caveat", "bias", "drift", "fail", "degrad", "cannot", "unstable", "risk", "error", "局限", "偏差", "风险", "失效", "不足")):
        return "limitation"
    if any(w in color or w in tags_str for w in ("method", "protocol", "blue_")) or any(w in comb for w in ("method", "algorithm", "protocol", "hyperparameter", "architecture", "ablation", "setup", "pipeline", "方法", "算法", "流程", "参数", "架构")):
        return "method"
    if any(w in color or w in tags_str for w in ("finding", "empirical", "result", "yellow_")) or re.search(r"\b(?:observ\w*|measur\w*|experiment\w*|evaluat\w*|accuracy|f1|rmse|loss|turnover|doubled|improved|table|figure)\b", comb) or re.search(r"\d+(?:\.\d+)?\s*(?:%|k\b|ms\b|x\b)", comb) or any(w in comb for w in ("实测", "实验", "结果", "指标", "数据表明", "翻倍")):
        return "empirical_finding"
    return "claim"


def normalize_ann(raw: dict[str, Any], idx: int, default_src: str, sha_map: dict[str, str]) -> dict[str, Any]:
    src = str(raw.get("source_file") or raw.get("document") or default_src)
    try: page = max(1, int(raw.get("page", 1)))
    except (TypeError, ValueError): page = 1
    atype = str(raw.get("annotation_type") or raw.get("type") or "highlight").lower()
    if atype not in ("highlight", "underline", "margin_note", "handwritten_ocr", "web_clip", "inline_comment"):
        atype = "highlight"
    tags = [t.strip() for t in re.split(r"[;,]", raw["tags"]) if t.strip()] if isinstance(raw.get("tags"), str) else (list(raw["tags"]) if isinstance(raw.get("tags"), list) else [])
    ocr_conf = raw.get("ocr_confidence")
    return {
        "annotation_id": str(raw.get("annotation_id") or raw.get("id") or f"ANN-{idx:03d}"),
        "source_file": src, "sha256_prefix": str(raw.get("sha256_prefix") or sha_map.get(src, "unknown")),
        "version_tag": str(raw.get("version_tag") or infer_version(src)), "doc_family": infer_doc_family(src),
        "page": page, "anchor_locator": str(raw.get("anchor_locator") or raw.get("locator") or raw.get("bbox") or f"page={page}").strip(),
        "annotation_type": atype, "color_or_tag": str(raw.get("color_or_tag") or raw.get("color") or raw.get("tag") or "unspecified").strip(),
        "annotated_text": str(raw.get("annotated_text") or raw.get("text") or raw.get("quote") or "").strip(),
        "user_comment": str(raw.get("user_comment") or raw.get("comment") or raw.get("note") or "").strip(),
        "ocr_confidence": float(ocr_conf) if isinstance(ocr_conf, (int, float)) else None,
        "tags": tags, "topic": str(raw.get("topic") or raw.get("concept") or "").strip(),
        "card_category": str(raw.get("card_category") or raw.get("note_category") or "").strip().lower(),
    }


def parse_xfdf(path: Path, rel: str, sha_map: dict[str, str], start_idx: int) -> tuple[list[dict[str, Any]], list[str]]:
    try:
        root = ET.fromstring(path.read_text(encoding="utf-8", errors="replace"))
    except ET.ParseError as exc:
        return [], [f"Malformed XFDF skipped ({rel}): {exc}"]
    out, warnings, idx = [], [], start_idx
    tmap = {"highlight": "highlight", "underline": "underline", "text": "margin_note", "freetext": "inline_comment", "ink": "handwritten_ocr"}
    for el in root.iter():
        if (tag := el.tag.split("}")[-1].lower()) in tmap:
            raw_pg = el.attrib.get("page", "0")
            try:
                page = max(1, int(raw_pg) + 1)
            except (ValueError, TypeError):
                page = 1
                warnings.append(f"Non-integer XFDF page in {rel}: {raw_pg!r}")
            rect = el.attrib.get("rect", "")
            contents = next((ch.text.strip() for ch in el if ch.tag.split("}")[-1].lower() == "contents" and ch.text), "")
            out.append(normalize_ann({"annotation_id": el.attrib.get("name") or f"XFDF-{idx:03d}", "source_file": rel, "page": page, "anchor_locator": f"page={page};rect={rect}" if rect else f"page={page}", "annotation_type": tmap[tag], "color_or_tag": el.attrib.get("color", "unspecified"), "annotated_text": contents, "user_comment": contents}, idx, rel, sha_map))
            idx += 1
    return out, warnings


def parse_bibtex(path: Path, rel: str, sha_map: dict[str, str], start_idx: int) -> list[dict[str, Any]]:
    txt, out, idx = path.read_text(encoding="utf-8", errors="replace"), [], start_idx
    for m in BIB_ENTRY_RE.finditer(txt):
        fields = {fm.group(1).lower(): (fm.group(2) or fm.group(3) or fm.group(4) or "").strip() for fm in BIB_FIELD_RE.finditer(m.group(3))}
        body = fields.get("note") or fields.get("abstract") or fields.get("title") or ""
        if body:
            out.append(normalize_ann({"annotation_id": m.group(2), "source_file": rel, "page": 1, "anchor_locator": f"{rel}#{m.group(2)}", "annotation_type": "web_clip", "color_or_tag": "bibtex_entry", "annotated_text": body, "user_comment": fields.get("title", ""), "topic": fields.get("keywords", "").split(",")[0].strip()}, idx, rel, sha_map))
            idx += 1
    return out


def _find_exact_in_lines(q_cmp: str, q_punct: str, lines: list[str], fname: str) -> str | None:
    for ln_no, ln_txt in enumerate(lines, 1):
        if q_cmp in norm_cmp(ln_txt) or (q_punct and q_punct in norm_punct_cmp(ln_txt)):
            return f"{fname}#L{ln_no}"
    for win in (2, 3, 4):
        for i in range(len(lines) - win + 1):
            joined = " ".join(lines[i : i + win])
            if q_cmp in norm_cmp(joined) or (q_punct and q_punct in norm_punct_cmp(joined)):
                return f"{fname}#L{i + 1}-L{i + win}"
    return None


def anchor_quotes_to_corpus(annotations: list[dict[str, Any]], doc_lines: dict[str, list[str]], sha_map: dict[str, str], read_status_map: dict[str, str], meta_files: set[str]) -> dict[str, int]:
    stats = {"exact_anchor": 0, "fuzzy_anchor": 0, "unanchored_quote": 0}
    for ann in annotations:
        q_raw = ann.get("annotated_text", "")
        q_cmp, q_punct, src = norm_cmp(q_raw), norm_punct_cmp(q_raw), ann["source_file"]
        src_status = read_status_map.get(src, "missing")
        if len(q_cmp) < 4:
            ann.update({"anchor_verification": "unanchored_quote", "anchor_similarity": 0.0, "anchor_issue": "empty_or_short_quote"})
            stats["unanchored_quote"] += 1; continue
        if src in doc_lines and (loc := _find_exact_in_lines(q_cmp, q_punct, doc_lines[src], src)):
            ann.update({"anchor_verification": "exact_anchor", "verified_source_locator": loc, "anchor_similarity": 1.0, "anchor_issue": None})
            stats["exact_anchor"] += 1; continue
        src_sha = sha_map.get(src)
        if src_sha and (dup_loc := next((_find_exact_in_lines(q_cmp, q_punct, lines, fn) for fn, lines in doc_lines.items() if fn != src and sha_map.get(fn) == src_sha and _find_exact_in_lines(q_cmp, q_punct, lines, fn)), None)):
            ann.update({"anchor_verification": "exact_anchor", "verified_source_locator": dup_loc, "anchor_similarity": 1.0, "anchor_issue": None})
            stats["exact_anchor"] += 1; continue
        if other_loc := next((_find_exact_in_lines(q_cmp, q_punct, lines, fn) for fn, lines in doc_lines.items() if fn != src and fn not in meta_files and not fn.lower().endswith(".bib") and _find_exact_in_lines(q_cmp, q_punct, lines, fn)), None):
            ann.update({"anchor_verification": "fuzzy_anchor", "verified_source_locator": other_loc, "anchor_similarity": 0.9, "anchor_issue": "source_version_or_file_mismatch"})
            stats["fuzzy_anchor"] += 1; continue

        q_toks, q_nums = tokenize_for_anchor(q_raw), set(NUM_TOKEN_RE.findall(q_cmp))
        best_score, best_loc, best_num_bad = 0.0, "", False
        search_files = [src] if src in doc_lines else [f for f in doc_lines if f not in meta_files and not f.lower().endswith(".bib")]
        if q_toks:
            for fname in search_files:
                lines = doc_lines.get(fname, [])
                for i in range(len(lines)):
                    for span in (1, 2):
                        if i + span > len(lines): continue
                        chunk = " ".join(lines[i : i + span])
                        if not (l_toks := tokenize_for_anchor(chunk)): continue
                        ov = len(q_toks & l_toks) / max(1, len(q_toks))
                        c_nums = set(NUM_TOKEN_RE.findall(norm_cmp(chunk)))
                        num_bad = bool(q_nums and not q_nums.issubset(c_nums))
                        if num_bad:
                            ov = min(0.75, ov * (0.55 + 0.45 * (len(q_nums & c_nums) / max(1, len(q_nums)))))
                        if ov > best_score:
                            best_score, best_loc, best_num_bad = ov, (f"{fname}#L{i + 1}" if span == 1 else f"{fname}#L{i + 1}-L{i + span}"), num_bad
        if best_score >= 0.55 and best_loc:
            ann.update({"anchor_verification": "fuzzy_anchor", "verified_source_locator": best_loc, "anchor_similarity": round(best_score, 3), "anchor_mismatch": best_num_bad, "anchor_issue": "numeric_discrepancy_in_quote" if best_num_bad else "paraphrased_or_fuzzy"})
            stats["fuzzy_anchor"] += 1
        else:
            issue = "numeric_discrepancy_in_quote" if best_num_bad else ("source_file_unreadable" if src_status in ("needs_ocr", "empty", "missing") else "ungrounded_quote")
            ann.update({"anchor_verification": "unanchored_quote", "anchor_similarity": round(best_score, 3), "anchor_mismatch": best_num_bad, "anchor_issue": issue})
            stats["unanchored_quote"] += 1
    return stats


def _detect_pair_relation(a1: dict[str, Any], a2: dict[str, Any]) -> tuple[str, str]:
    t1 = f"{a1.get('color_or_tag', '')} {a1.get('user_comment', '')} {a1.get('annotated_text', '')}"
    t2 = f"{a2.get('color_or_tag', '')} {a2.get('user_comment', '')} {a2.get('annotated_text', '')}"
    def _pol(t: str) -> int:
        p, n = len(POS_POLARITY_RE.findall(t)), len(NEG_POLARITY_RE.findall(t))
        return -1 if n > p else (1 if p > n else 0)
    p1, p2 = _pol(t1), _pol(t2)
    if NEG_CONTRAST_RE.search(t2) or NEG_CONTRAST_RE.search(t1) or (p1 != 0 and p2 != 0 and p1 != p2):
        return "contradicts", "conflicting findings, polarity inversion, or caveat evidence"
    for v1, u1 in NUM_METRIC_RE.findall(a1.get("annotated_text", "")):
        for v2, u2 in NUM_METRIC_RE.findall(a2.get("annotated_text", "")):
            if u1 and u1.lower() == u2.lower() and v1 != v2:
                if a1.get("doc_family") == a2.get("doc_family") and a1.get("version_tag") != a2.get("version_tag"):
                    return "refines", f"version evolution revised reported value ({v1}{u1} -> {v2}{u2})"
                return "contradicts", f"conflicting reported measurements ({v1}{u1} vs {v2}{u2})"
    if a1.get("doc_family") == a2.get("doc_family") and a1.get("version_tag") != a2.get("version_tag"):
        return "refines", f"version evolution ({a1.get('version_tag')} -> {a2.get('version_tag')})"
    if a1.get("card_category") == "method" and a2.get("card_category") == "empirical_finding":
        return "extends", "empirical evaluation extends documented method"
    return "supports", "convergent cross-document evidence"


def build_multi_doc_synthesis(annotations: list[dict[str, Any]], alias_map: dict[str, str]) -> dict[str, Any]:
    by_topic_docs, by_topic_anns, by_topic_aliases = defaultdict(set), defaultdict(list), defaultdict(set)
    for a in annotations:
        raw_key = a["topic"] or (a["tags"][0] if a["tags"] else a["color_or_tag"])
        canon = resolve_canonical_concept(raw_key, alias_map)
        a["canonical_concept"] = canon
        if raw_key: by_topic_aliases[canon].add(raw_key)
        by_topic_docs[canon].add(a["source_file"])
        by_topic_anns[canon].append(a)

    clusters, canonical_concepts, candidate_links, contradictions, link_idx, conflict_idx = [], [], [], [], 0, 0
    for canon, anns in sorted(by_topic_anns.items()):
        docs, aliases, aids = sorted(by_topic_docs[canon]), sorted(by_topic_aliases[canon]), [a["annotation_id"] for a in anns]
        clusters.append({"cluster_topic": canon, "aliases": aliases, "source_documents": docs, "annotation_ids": aids, "cross_document": len(docs) > 1})
        canonical_concepts.append({"canonical_concept": canon, "aliases": aliases, "annotation_ids": aids, "source_documents": docs, "cross_document": len(docs) > 1})
        grounded = [a for a in anns if a.get("anchor_verification") != "unanchored_quote" and not a.get("anchor_mismatch")]
        for i in range(len(grounded)):
            for j in range(i + 1, len(grounded)):
                a1, a2 = grounded[i], grounded[j]
                if a1["annotation_id"] == a2["annotation_id"]: continue
                rel, reason_tag = _detect_pair_relation(a1, a2)
                if j != i + 1 and a1["source_file"] == a2["source_file"] and rel not in ("contradicts", "refines"): continue
                link_idx += 1
                candidate_links.append({"link_id": f"LINK-{link_idx:03d}", "source_ann_id": a2["annotation_id"], "target_ann_id": a1["annotation_id"], "relation": rel, "shared_topic": canon, "link_rationale": f"Both {a1['annotation_id']} ({a1['source_file']}) and {a2['annotation_id']} ({a2['source_file']}) address '{canon}': {reason_tag}.", "evidence_span": a2.get("annotated_text") or a2.get("user_comment") or a1.get("annotated_text", "")})
                if rel in ("contradicts", "refines"):
                    conflict_idx += 1
                    is_ver = a1.get("doc_family") == a2.get("doc_family") and a1.get("version_tag") != a2.get("version_tag")
                    contradictions.append({"conflict_id": f"CE-{conflict_idx:03d}", "kind": "version_evolution" if is_ver else "cross_paper_contradiction", "canonical_concept": canon, "annotation_ids": [a1["annotation_id"], a2["annotation_id"]], "source_documents": sorted({a1["source_file"], a2["source_file"]}), "relation": rel, "summary": reason_tag, "resolution_status": "superseded_revision_tracked" if is_ver else "unresolved_conflict"})
    return {"topic_clusters": clusters, "canonical_concepts": canonical_concepts, "candidate_links": candidate_links, "contradictions_and_evolutions": contradictions}


def rank_queries(queries: list[Any], annotations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ranked = []
    for qi, q in enumerate(queries, 1):
        q_txt = q.get("query") or q.get("question") or "" if isinstance(q, dict) else str(q)
        q_toks = tokenize_for_anchor(q_txt)
        hits = []
        for a in annotations:
            body_toks = tokenize_for_anchor(f"{a.get('canonical_concept', '')} {a.get('annotated_text', '')} {a.get('user_comment', '')} {' '.join(a.get('tags', []))}")
            if ov := len(q_toks & body_toks):
                score = round(ov / max(1, len(q_toks)), 3)
                hits.append({"annotation_id": a["annotation_id"], "source_file": a["source_file"], "locator": a.get("verified_source_locator") or a.get("anchor_locator"), "score": score})
        hits.sort(key=lambda h: (-h["score"], h["annotation_id"]))
        ranked.append({"query_id": q.get("id", f"Q{qi}") if isinstance(q, dict) else f"Q{qi}", "query": q_txt, "top_hits": hits[:5]})
    return ranked


def extract_bundle(input_dir: Path, allow_recursive: bool = False) -> dict[str, Any]:
    case_path = next((input_dir / n for n in ("case.json", "input.json") if (input_dir / n).is_file()), None)
    raw_case, case_err = load_json_safe(case_path) if case_path else ({}, None)
    case_data = raw_case if isinstance(raw_case, dict) else {}
    case_file = case_path.relative_to(input_dir).as_posix() if case_path else ""
    parse_warnings: list[str] = [case_err] if (case_path and case_err) else ([] if isinstance(raw_case, dict) else ["case.json root must be a JSON object"])
    task_text = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").is_file() else ""

    files = iter_visible_files(input_dir, recursive=allow_recursive)
    doc_inventory, sha_map, read_status_map, dup_by_sha, doc_lines = [], {}, {}, defaultdict(list), {}
    pdftotext = shutil.which("pdftotext")
    for p in files:
        rel, raw_bytes, suf = p.relative_to(input_dir).as_posix(), p.read_bytes(), p.suffix.lower()
        sha = hashlib.sha256(raw_bytes).hexdigest()[:16]
        sha_map[rel] = sha; dup_by_sha[sha].append(rel); read_status = "readable"
        if not raw_bytes:
            read_status = "empty"
        elif suf == ".pdf":
            if pdftotext:
                pr = subprocess.run([pdftotext, str(p), "-"], capture_output=True, text=True, timeout=15, check=False)
                if pr.returncode != 0 or len(re.sub(r"\s+", "", pr.stdout)) < 40: read_status = "needs_ocr"
                else: doc_lines[rel] = pr.stdout.splitlines()
            else: read_status = "needs_ocr"
        elif suf in (".md", ".txt", ".bib"):
            doc_lines[rel] = p.read_text(encoding="utf-8", errors="replace").splitlines()
        read_status_map[rel] = read_status
        doc_inventory.append({"path": rel, "file_type": suf.lstrip(".") or "unknown", "size_bytes": p.stat().st_size, "sha256_prefix": sha, "version_tag": infer_version(rel), "doc_family": infer_doc_family(rel), "read_status": read_status})

    annotations = [normalize_ann(a, i, case_file or "case.json", sha_map) for i, a in enumerate(case_data.get("annotations") if isinstance(case_data.get("annotations"), list) else [], 1) if isinstance(a, dict)]
    for p in files:
        rel, suf = p.relative_to(input_dir).as_posix(), p.suffix.lower()
        if rel in (case_file, "task.md"): continue
        if suf == ".json":
            obj, err = load_json_safe(p)
            if err: parse_warnings.append(err)
            else:
                arr = obj.get("annotations") if isinstance(obj, dict) else (obj if isinstance(obj, list) else [])
                if isinstance(arr, list):
                    annotations.extend(normalize_ann(a, len(annotations) + 1, rel, sha_map) for a in arr if isinstance(a, dict))
        elif suf == ".jsonl":
            for ln_no, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if ln.strip():
                    try:
                        if isinstance(obj := json.loads(ln), dict):
                            annotations.append(normalize_ann(obj, len(annotations) + 1, rel, sha_map))
                    except json.JSONDecodeError as exc:
                        parse_warnings.append(f"{rel}#L{ln_no}: {exc}")
        elif suf in (".csv", ".tsv"):
            try:
                with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                    for row in csv.DictReader(fh, delimiter="\t" if suf == ".tsv" else ","):
                        annotations.append(normalize_ann(dict(row), len(annotations) + 1, rel, sha_map))
            except (csv.Error, OSError) as exc:
                parse_warnings.append(f"Malformed CSV/TSV ({rel}): {exc}")
        elif suf == ".xfdf":
            x_anns, x_warns = parse_xfdf(p, rel, sha_map, len(annotations) + 1)
            annotations.extend(x_anns); parse_warnings.extend(x_warns)
        elif suf == ".bib": annotations.extend(parse_bibtex(p, rel, sha_map, len(annotations) + 1))
        elif suf in (".md", ".txt"):
            for ln_no, ln in enumerate(doc_lines.get(rel, []), 1):
                for hm in MD_HIGHLIGHT_RE.finditer(ln):
                    annotations.append(normalize_ann({"source_file": rel, "page": 1, "anchor_locator": f"{rel}#L{ln_no}", "annotation_type": "highlight", "annotated_text": hm.group(1).strip()}, len(annotations) + 1, rel, sha_map))
                if nm := MD_NOTE_RE.match(ln):
                    annotations.append(normalize_ann({"source_file": rel, "page": 1, "anchor_locator": f"{rel}#L{ln_no}", "annotation_type": "margin_note", "annotated_text": nm.group(1).strip(), "user_comment": nm.group(1).strip()}, len(annotations) + 1, rel, sha_map))

    meta_files = {f for f in (case_file, "case.json", "input.json", "task.md") if f}
    alias_map = build_alias_map(case_data, doc_lines, annotations, meta_files)
    anchor_stats = anchor_quotes_to_corpus(annotations, doc_lines, sha_map, read_status_map, meta_files)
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
            sps = sorted(ps, key=lambda x: ("copy" in x.lower() or "backup" in x.lower(), len(x), x))
            dup_groups.append({"sha256_prefix": sha, "canonical_source": sps[0], "aliases": sps[1:], "paths": sps})

    by_topic, by_category, by_tag, by_source, by_type = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    for a in annotations:
        aid = a["annotation_id"]
        by_topic[a["canonical_concept"]].append(aid); by_category[a["card_category"]].append(aid)
        for t in a["tags"]: by_tag[str(t)].append(aid)
        by_tag[a["color_or_tag"]].append(aid); by_source[a["source_file"]].append(aid); by_type[a["annotation_type"]].append(aid)
    queries = case_data.get("queries") or case_data.get("questions") or case_data.get("search_queries") or []
    query_rankings = rank_queries(queries, annotations) if isinstance(queries, list) and queries else []

    status = "cannot_determine" if (not annotations and not doc_inventory) else ("partial" if (low_ocr or unanchored or fuzzy_anchored or needs_ocr_files or parse_warnings) else ("success" if annotations else "cannot_determine"))
    return {
        "input_dir": str(input_dir), "case_file": case_file or None, "case_id": str(case_data.get("case_id", "")),
        "status": status, "output_contract": case_data.get("output_contract", {}), "task_excerpt": task_text[:600],
        "document_inventory": doc_inventory, "duplicate_groups": dup_groups, "needs_ocr_files": needs_ocr_files,
        "parse_warnings": parse_warnings, "extracted_annotations": annotations, "anchor_stats": anchor_stats,
        "multi_doc_synthesis": synthesis, "low_ocr_annotation_ids": low_ocr, "unanchored_annotation_ids": unanchored,
        "fuzzy_annotation_ids": fuzzy_anchored, "alias_map": alias_map,
        "retrieval_index": {"by_topic": dict(by_topic), "by_category": dict(by_category), "by_tag": dict(by_tag), "by_source": dict(by_source), "by_type": dict(by_type), **({"query_rankings": query_rankings} if query_rankings else {})},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract anchor-preserved annotations, canonicalize concepts, & track contradictions.")
    ap.add_argument("--input-dir", default=""); ap.add_argument("--case-json", default="")
    ap.add_argument("--out", default="/app/work/annotation_bundle.json"); ap.add_argument("--md-out", default="")
    args = ap.parse_args()
    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    bundle = extract_bundle(in_dir, allow_recursive=allow_rec)
    out_path = Path.cwd() / "work" / "annotation_bundle.json" if (args.out == "/app/work/annotation_bundle.json" and not Path("/app").exists()) else Path(args.out)
    write_json(out_path, bundle)
    if args.md_out:
        md_lines = [f"# Annotation Synthesis — `{bundle.get('case_id') or 'NO_CASE_ID'}`", f"- Status: `{bundle['status']}` | Docs: {len(bundle['document_inventory'])} | Dups: {len(bundle['duplicate_groups'])} | Anchors: {bundle['anchor_stats']}", f"- Concepts: {len(bundle['multi_doc_synthesis']['canonical_concepts'])} | Conflicts/Evolutions: {len(bundle['multi_doc_synthesis']['contradictions_and_evolutions'])}"]
        Path(args.md_out).parent.mkdir(parents=True, exist_ok=True); Path(args.md_out).write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(json.dumps({"case_id": bundle["case_id"], "status": bundle["status"], "annotations": len(bundle["extracted_annotations"]), "clusters": len(bundle["multi_doc_synthesis"]["topic_clusters"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
