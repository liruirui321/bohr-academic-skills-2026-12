#!/usr/bin/env python3
"""
Deterministic inventory & audit tool for product-arena-04-4b82ad21
(Introduction & Related Work Writing).

Zero third-party Python dependencies (Python 3.9+ stdlib).
Extracts supplied references, candidate method/experiment anchors (Sections,
Tables, Figures, metrics), existing draft clichés, and citation coverage gaps.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

BIB_KEY_RE = re.compile(r"@(?!string\b|preamble\b|comment\b)[A-Za-z]+\s*\{\s*([^,\s]+)\s*,", re.I)
ANCHOR_RE = re.compile(r"\b(?:Fig(?:ure)?\.?\s*\d+|Table\s*\d+|Section\s*\d+(?:\.\d+)*|Eq\.?\s*\(\d+\)|图\s*\d+|表\s*\d+|第[一二三四五六七八九十\d]+节)\b")
CLICHE_PATTERNS = [
    re.compile(r"近年来[^。]{0,20}(?:受到|引起|获得)了?广泛关注"),
    re.compile(r"随着[^。]{0,25}的快速发展"),
    re.compile(r"in recent years,?\s+[^\.]{0,60}has attracted (?:widespread|extensive|increasing|much) attention", re.I),
    re.compile(r"with the rapid development of", re.I),
    re.compile(r"plays an increasingly important role in", re.I),
]
TEX_CITE_RE = re.compile(r"\\cite[pt]?\*?(?:\[[^\]]*\])?\{([^}]+)\}")


def parse_bib_entries(text: str, source_file: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    pos = 0
    while True:
        m = BIB_KEY_RE.search(text, pos)
        if not m:
            break
        key = m.group(1).strip()
        depth = 1
        i = m.end()
        while i < len(text) and depth > 0:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        body = text[m.end() : i - 1] if depth == 0 else text[m.end() :]
        pos = i
        fields: dict[str, str] = {}
        for fm in re.finditer(r"([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|[^,\n]+)", body):
            fk = fm.group(1).lower()
            fv = fm.group(2).strip()
            if (fv.startswith("{") and fv.endswith("}")) or (fv.startswith('"') and fv.endswith('"')):
                fv = fv[1:-1]
            fields[fk] = re.sub(r"\s+", " ", fv).strip()
        entries.append(
            {
                "ref_id": key,
                "title": fields.get("title", ""),
                "authors": fields.get("author", ""),
                "year": fields.get("year", ""),
                "venue": fields.get("journal") or fields.get("booktitle") or "",
                "doi": fields.get("doi", ""),
                "source_file": source_file,
            }
        )
    return entries


def audit_materials(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    case_data: dict[str, Any] = {}
    if case_path.exists():
        try:
            case_data = json.loads(case_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            case_data = {}

    refs: list[dict[str, Any]] = []
    for ref in case_data.get("references", []) or case_data.get("literature", []):
        if isinstance(ref, dict):
            refs.append(
                {
                    "ref_id": str(ref.get("ref_id") or ref.get("id") or ref.get("key") or f"REF-{len(refs)+1}"),
                    "title": str(ref.get("title", "")),
                    "authors": ", ".join(ref["authors"]) if isinstance(ref.get("authors"), list) else str(ref.get("authors", "")),
                    "year": str(ref.get("year", "")),
                    "venue": str(ref.get("venue") or ref.get("journal") or ""),
                    "key_finding": str(ref.get("key_finding") or ref.get("summary") or ""),
                    "limitation": str(ref.get("limitation") or ""),
                    "source_file": "case.json",
                }
            )

    anchors: list[dict[str, str]] = []
    cliches_in_draft: list[dict[str, Any]] = []
    draft_cited_keys: list[str] = []
    files_inventoried: list[str] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        files_inventoried.append(rel)
        ext = p.suffix.lower()
        if ext == ".bib":
            refs.extend(parse_bib_entries(p.read_text(encoding="utf-8", errors="replace"), rel))
        elif ext in (".md", ".tex", ".txt", ".json") and rel != "case.json":
            txt = p.read_text(encoding="utf-8", errors="replace")
            for lineno, line in enumerate(txt.splitlines(), start=1):
                for am in ANCHOR_RE.finditer(line):
                    anchors.append({"anchor": am.group(0), "source_file": rel, "locator": f"L{lineno}"})
                for cp in CLICHE_PATTERNS:
                    cm = cp.search(line)
                    if cm:
                        cliches_in_draft.append({"source_file": rel, "locator": f"L{lineno}", "matched": cm.group(0)})
                for tm in TEX_CITE_RE.finditer(line):
                    for k in [x.strip() for x in tm.group(1).split(",") if x.strip()]:
                        if k not in draft_cited_keys:
                            draft_cited_keys.append(k)

    # Also scan case.json text fields for anchors
    case_str = json.dumps(case_data, ensure_ascii=False)
    for am in ANCHOR_RE.finditer(case_str):
        anchors.append({"anchor": am.group(0), "source_file": "case.json", "locator": "case_payload"})

    supplied_ids = {r["ref_id"] for r in refs}
    dangling_in_input_draft = [k for k in draft_cited_keys if k not in supplied_ids]

    return {
        "case_id": case_data.get("case_id", ""),
        "files_inventoried": files_inventoried,
        "supplied_references": refs,
        "supplied_ref_count": len(refs),
        "method_and_result_anchors": anchors,
        "cliches_detected_in_input_draft": cliches_in_draft,
        "draft_cited_keys": draft_cited_keys,
        "dangling_keys_in_input_draft": dangling_in_input_draft,
        "library_empty": len(refs) == 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit Introduction & Related Work input materials.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    in_dir = Path(args.input_dir)
    if not in_dir.exists():
        raise SystemExit(f"Input dir not found: {in_dir}")
    rep = audit_materials(in_dir)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"case_id": rep["case_id"], "refs": rep["supplied_ref_count"], "anchors": len(rep["method_and_result_anchors"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
