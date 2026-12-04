#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) multi-doc reading annotation extractor,
direct quote anchor matcher, cross-document synthesizer, and retrieval index
builder for challenge-c050aaed (V2).

Auto-discovers /input, /app/input, ./input (never runs rglob('*') over Path.cwd()),
tolerates missing case.json, and anchors every quote to source locators.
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
MD_HIGHLIGHT_RE = re.compile(r"==([^=\n]{8,280})==")
MD_NOTE_RE = re.compile(r"^\s*(?:>|[-*]\s*\[(?:NOTE|COMMENT|Q|TODO)\])\s*(.+)$", re.I)


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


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
        "page": page,
        "anchor_locator": locator,
        "annotation_type": atype,
        "color_or_tag": color,
        "annotated_text": text,
        "user_comment": comment,
        "ocr_confidence": float(ocr_conf) if isinstance(ocr_conf, (int, float)) else None,
        "tags": tags,
        "topic": str(raw.get("topic") or "").strip(),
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


def anchor_quotes_to_corpus(annotations: list[dict[str, Any]], doc_lines: dict[str, list[str]]) -> dict[str, int]:
    stats = {"exact_anchor": 0, "fuzzy_anchor": 0, "unanchored_quote": 0}
    for ann in annotations:
        quote = norm_cmp(ann.get("annotated_text", ""))
        if not quote or len(quote) < 6:
            ann["anchor_verification"] = "unanchored_quote"
            stats["unanchored_quote"] += 1
            continue

        candidate_files = [ann["source_file"]] + [k for k in doc_lines if k != ann["source_file"]]
        matched = False
        for fname in candidate_files:
            lines = doc_lines.get(fname, [])
            for ln_no, ln_txt in enumerate(lines, 1):
                if quote in norm_cmp(ln_txt):
                    ann["anchor_verification"] = "exact_anchor"
                    ann["verified_source_locator"] = f"{fname}#L{ln_no}"
                    stats["exact_anchor"] += 1
                    matched = True
                    break
            if matched:
                break
        if matched:
            continue

        q_tokens = {t for t in re.findall(r"[a-z0-9\u4e00-\u9fff]{3,}", quote)}
        best_score, best_loc = 0.0, ""
        if q_tokens:
            for fname, lines in doc_lines.items():
                for ln_no, ln_txt in enumerate(lines, 1):
                    l_tokens = set(re.findall(r"[a-z0-9\u4e00-\u9fff]{3,}", norm_cmp(ln_txt)))
                    if not l_tokens:
                        continue
                    ov = len(q_tokens & l_tokens) / max(1, len(q_tokens))
                    if ov > best_score:
                        best_score = ov
                        best_loc = f"{fname}#L{ln_no}"
        if best_score >= 0.55 and best_loc:
            ann["anchor_verification"] = "fuzzy_anchor"
            ann["verified_source_locator"] = best_loc
            stats["fuzzy_anchor"] += 1
        else:
            ann["anchor_verification"] = "unanchored_quote"
            stats["unanchored_quote"] += 1
    return stats


def build_multi_doc_synthesis(annotations: list[dict[str, Any]]) -> dict[str, Any]:
    by_topic_docs: dict[str, set[str]] = defaultdict(set)
    by_topic_anns: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for a in annotations:
        key = a["topic"] or (a["tags"][0] if a["tags"] else a["color_or_tag"])
        if key:
            by_topic_docs[key].add(a["source_file"])
            by_topic_anns[key].append(a)

    clusters: list[dict[str, Any]] = []
    candidate_links: list[dict[str, Any]] = []
    link_idx = 0
    for topic, anns in sorted(by_topic_anns.items()):
        docs = sorted(by_topic_docs[topic])
        clusters.append(
            {
                "cluster_topic": topic,
                "source_documents": docs,
                "annotation_ids": [a["annotation_id"] for a in anns],
                "cross_document": len(docs) > 1,
            }
        )
        if len(anns) >= 2:
            for i in range(len(anns) - 1):
                a1, a2 = anns[i], anns[i + 1]
                link_idx += 1
                is_doubt = any(w in (a2.get("color_or_tag", "") + a2.get("user_comment", "") + a2.get("annotated_text", "")).lower() for w in ("doubt", "contradict", "drift", "conflict", "caveat", "however"))
                rel = "contradicts" if is_doubt else "supports"
                candidate_links.append(
                    {
                        "link_id": f"LINK-{link_idx:03d}",
                        "source_ann_id": a2["annotation_id"],
                        "target_ann_id": a1["annotation_id"],
                        "relation": rel,
                        "shared_topic": topic,
                        "link_rationale": f"Both {a1['annotation_id']} ({a1['source_file']}) and {a2['annotation_id']} ({a2['source_file']}) examine '{topic}' with {'conflicting/caveat evidence' if is_doubt else 'convergent evidence'}.",
                        "evidence_span": a2.get("annotated_text") or a2.get("user_comment") or a1.get("annotated_text", ""),
                    }
                )
    return {"topic_clusters": clusters, "candidate_links": candidate_links}


def extract_bundle(input_dir: Path, allow_recursive: bool = False) -> dict[str, Any]:
    case_data, case_file = load_case_data(input_dir)
    task_path = input_dir / "task.md"
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    doc_inventory: list[dict[str, Any]] = []
    sha_map: dict[str, str] = {}
    dup_by_sha: dict[str, list[str]] = defaultdict(list)
    doc_lines: dict[str, list[str]] = {}
    pdftotext = shutil.which("pdftotext")

    files: list[Path] = []
    if input_dir.exists():
        it = sorted(input_dir.rglob("*")) if allow_recursive else sorted(input_dir.iterdir())
        files = [p for p in it if p.is_file() and not any(part in SKIP_DIRS for part in p.parts)]

    for p in files:
        rel = p.relative_to(input_dir).as_posix()
        sha = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        sha_map[rel] = sha
        dup_by_sha[sha].append(rel)
        read_status = "readable"
        suf = p.suffix.lower()
        if suf == ".pdf" and pdftotext:
            proc = subprocess.run([pdftotext, str(p), "-"], capture_output=True, text=True, timeout=15, check=False)
            if len(re.sub(r"\s+", "", proc.stdout)) < 40:
                read_status = "needs_ocr"
            else:
                doc_lines[rel] = proc.stdout.splitlines()
        elif suf in (".md", ".txt", ".json", ".csv", ".tsv"):
            doc_lines[rel] = p.read_text(encoding="utf-8", errors="replace").splitlines()
        doc_inventory.append({
            "path": rel,
            "file_type": suf.lstrip(".") or "unknown",
            "size_bytes": p.stat().st_size,
            "sha256_prefix": sha,
            "version_tag": infer_version(rel),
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

    anchor_stats = anchor_quotes_to_corpus(annotations, doc_lines)
    synthesis = build_multi_doc_synthesis(annotations)

    low_ocr = [a["annotation_id"] for a in annotations if a["ocr_confidence"] is not None and a["ocr_confidence"] < 0.75]
    dup_groups = [{"sha256_prefix": s, "paths": ps} for s, ps in dup_by_sha.items() if len(ps) > 1]

    by_topic: dict[str, list[str]] = defaultdict(list)
    by_tag: dict[str, list[str]] = defaultdict(list)
    by_source: dict[str, list[str]] = defaultdict(list)
    by_type: dict[str, list[str]] = defaultdict(list)
    for a in annotations:
        if a["topic"]:
            by_topic[a["topic"]].append(a["annotation_id"])
        for t in a["tags"]:
            by_tag[str(t)].append(a["annotation_id"])
        by_tag[a["color_or_tag"]].append(a["annotation_id"])
        by_source[a["source_file"]].append(a["annotation_id"])
        by_type[a["annotation_type"]].append(a["annotation_id"])

    return {
        "input_dir": str(input_dir),
        "case_file": case_file or None,
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:600],
        "document_inventory": doc_inventory,
        "duplicate_groups": dup_groups,
        "extracted_annotations": annotations,
        "anchor_stats": anchor_stats,
        "multi_doc_synthesis": synthesis,
        "low_ocr_annotation_ids": low_ocr,
        "retrieval_index": {
            "by_topic": dict(by_topic),
            "by_tag": dict(by_tag),
            "by_source": dict(by_source),
            "by_type": dict(by_type),
        },
    }


def render_markdown(b: dict[str, Any]) -> str:
    lines = [
        f"# Annotation Extraction & Multi-Doc Synthesis — `{b.get('case_id') or 'NO_CASE_ID'}`",
        "",
        f"- Documents Inventoried: {len(b['document_inventory'])} | Duplicate Hash Groups: {len(b['duplicate_groups'])}",
        f"- Extracted Annotations: {len(b['extracted_annotations'])} | Anchors: {b.get('anchor_stats')}",
        f"- Topic Clusters: {len(b.get('multi_doc_synthesis', {}).get('topic_clusters', []))} | Low-OCR (<0.75): {len(b['low_ocr_annotation_ids'])}",
        "",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract anchor-preserved annotations, synthesize multi-doc links, & index.")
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
    print(json.dumps({"case_id": bundle["case_id"], "annotations": len(bundle["extracted_annotations"]), "clusters": len(bundle["multi_doc_synthesis"]["topic_clusters"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
