#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) reading annotation extractor, version/hash
reconciler, and retrieval index builder for challenge-c050aaed.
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

VERSION_RE = re.compile(r"(?:^|[_\-. ])(v\d+(?:\.\d+)?|draft|final|rev\d+|amended)(?:$|[_\-. ])", re.I)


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
        "tags": raw.get("tags") if isinstance(raw.get("tags"), list) else [],
        "topic": str(raw.get("topic") or "").strip(),
    }


def parse_xfdf(path: Path, sha_map: dict[str, str], start_idx: int) -> list[dict[str, Any]]:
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
                "source_file": path.relative_to(path.parent).as_posix(),
                "page": page,
                "anchor_locator": f"page={page};rect={rect}" if rect else f"page={page}",
                "annotation_type": atype,
                "color_or_tag": color,
                "annotated_text": contents,
                "user_comment": contents,
            }, idx, path.name, sha_map))
            idx += 1
    return out


def extract_bundle(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    doc_inventory: list[dict[str, Any]] = []
    sha_map: dict[str, str] = {}
    dup_by_sha: dict[str, list[str]] = defaultdict(list)
    pdftotext = shutil.which("pdftotext")

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        sha = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        sha_map[rel] = sha
        dup_by_sha[sha].append(rel)
        read_status = "readable"
        if p.suffix.lower() == ".pdf" and pdftotext:
            proc = subprocess.run([pdftotext, str(p), "-"], capture_output=True, text=True, timeout=15, check=False)
            if len(re.sub(r"\s+", "", proc.stdout)) < 40:
                read_status = "needs_ocr"
        doc_inventory.append({
            "path": rel,
            "file_type": p.suffix.lower().lstrip(".") or "unknown",
            "size_bytes": p.stat().st_size,
            "sha256_prefix": sha,
            "version_tag": infer_version(rel),
            "read_status": read_status,
        })

    annotations: list[dict[str, Any]] = []
    if isinstance(case_data.get("annotations"), list):
        for i, a in enumerate(case_data["annotations"], 1):
            if isinstance(a, dict):
                annotations.append(normalize_ann(a, i, "case.json", sha_map))

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        if rel in ("case.json", "task.md"):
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
            annotations.extend(parse_xfdf(p, sha_map, len(annotations) + 1))

    low_ocr = [a["annotation_id"] for a in annotations if a["ocr_confidence"] is not None and a["ocr_confidence"] < 0.75]
    dup_groups = [{"sha256_prefix": s, "paths": ps} for s, ps in dup_by_sha.items() if len(ps) > 1]

    by_topic: dict[str, list[str]] = defaultdict(list)
    by_tag: dict[str, list[str]] = defaultdict(list)
    by_source: dict[str, list[str]] = defaultdict(list)
    for a in annotations:
        if a["topic"]:
            by_topic[a["topic"]].append(a["annotation_id"])
        for t in a["tags"]:
            by_tag[str(t)].append(a["annotation_id"])
        by_tag[a["color_or_tag"]].append(a["annotation_id"])
        by_source[a["source_file"]].append(a["annotation_id"])

    return {
        "case_id": case_data.get("case_id", ""),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:600],
        "document_inventory": doc_inventory,
        "duplicate_groups": dup_groups,
        "extracted_annotations": annotations,
        "low_ocr_annotation_ids": low_ocr,
        "retrieval_index": {
            "by_topic": dict(by_topic),
            "by_tag": dict(by_tag),
            "by_source": dict(by_source),
        },
    }


def render_markdown(b: dict[str, Any]) -> str:
    lines = [
        f"# Annotation Extraction & Distillation Bundle — `{b.get('case_id', 'UNKNOWN')}`",
        "",
        f"- Documents Inventoried: {len(b['document_inventory'])} | Duplicate Hash Groups: {len(b['duplicate_groups'])}",
        f"- Extracted Annotations: {len(b['extracted_annotations'])} | Low-OCR Confidence (<0.75): {len(b['low_ocr_annotation_ids'])}",
        "",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract anchor-preserved annotations and build retrieval index.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    bundle = extract_bundle(Path(args.input_dir))
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(bundle), encoding="utf-8")
    print(json.dumps({"case_id": bundle["case_id"], "annotations": len(bundle["extracted_annotations"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
