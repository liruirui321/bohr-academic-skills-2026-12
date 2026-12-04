#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) source metadata, paragraph, sentence, and
atomic-statement splitter for product-arena-09-0e8befd4 (Reading 14: Nanopublication, V2).

Auto-discovers /input, /app/input, ./input (never runs rglob('*') over Path.cwd()),
tolerates missing case.json, and emits candidate atomic clauses with predicate hints.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ABBREV_RE = re.compile(r"\b(?:Fig|Figs|Eq|Eqs|Tab|Ref|Refs|Dr|Prof|et al|e\.g|i\.e|vs|ca|No)\.", re.I)
SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+(?=[A-Z0-9\u4e00-\u9fff])")
CLAUSE_SPLIT_RE = re.compile(
    r"\s*(?:;\s*|,\s*(?:whereas|while|however|although|conversely)\b\s*|\band\s+(?=[A-Z0-9][a-zA-Z0-9_-]*\s+(?:achieved|yielded|showed|reduced|increased|inhibited|outperformed|caused|demonstrated)))",
    re.I,
)
NUM_METRIC_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:%|mg/g|W/cm2|°C|K|MPa|ms|s|nm|μm|AUC|F1)?\b")


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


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


def load_case_data(input_dir: Path) -> dict[str, Any]:
    for name in ("case.json", "input.json"):
        p = input_dir / name
        if p.exists() and p.is_file():
            try:
                d = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(d, dict):
                    return d
            except json.JSONDecodeError:
                pass
    return {}


def split_sentences(text: str) -> list[str]:
    protected = ABBREV_RE.sub(lambda m: m.group(0).replace(".", "<DOT>"), text)
    parts = [norm_ws(p.replace("<DOT>", ".")) for p in SENT_SPLIT_RE.split(protected) if norm_ws(p)]
    return parts if parts else ([norm_ws(text)] if norm_ws(text) else [])


def infer_predicate_hint(clause: str) -> str:
    low = clause.lower()
    if any(w in low for w in ("outperform", "higher than", "exceeded", "surpassed", "better than")):
        return "STATO:outperforms"
    if any(w in low for w in ("inhibit", "reduced", "suppressed", "decreased")):
        return "NCIT:inhibits"
    if any(w in low for w in ("caused", "induced", "resulted in", "led to")):
        return "RO:causes"
    if any(w in low for w in ("using", "utilized", "applied", "employed")):
        return "OBI:uses"
    if any(w in low for w in ("contradict", "inconsistent with")):
        return "SIO:contradicts"
    if NUM_METRIC_RE.search(clause):
        return "IAO:measured_in"
    return "SIO:associated_with"


def split_atomic_statements(sentence: str) -> list[dict[str, str]]:
    clauses = [norm_ws(c) for c in CLAUSE_SPLIT_RE.split(sentence) if len(norm_ws(c)) >= 12]
    if not clauses:
        clauses = [sentence] if len(norm_ws(sentence)) >= 12 else []
    return [{"text": cl, "suggested_predicate": infer_predicate_hint(cl)} for cl in clauses]


def parse_input_file(path: Path, case_data: dict[str, Any]) -> dict[str, Any]:
    sid = path.stem
    suf = path.suffix.lower()
    paragraphs: list[dict[str, Any]] = []
    meta: dict[str, Any] = {
        "source_id": sid,
        "title": case_data.get("title") or sid,
        "authors": case_data.get("authors") if isinstance(case_data.get("authors"), list) else [],
        "year": case_data.get("year") or "unreported",
        "doi": case_data.get("doi") or "unreported",
        "version": case_data.get("version") or "1.0",
        "source_hash": sha256_file(path),
        "has_pdf_pages": False,
        "encrypted": False,
        "needs_ocr_pages": [],
    }

    if suf == ".pdf":
        meta["has_pdf_pages"] = True
        pdfinfo = shutil.which("pdfinfo")
        pdftotext = shutil.which("pdftotext")
        if pdfinfo:
            pr = subprocess.run([pdfinfo, str(path)], capture_output=True, text=True, timeout=15, check=False)
            if "encrypted: yes" in pr.stdout.lower() or "password" in (pr.stderr or "").lower():
                meta["encrypted"] = True
        if not meta["encrypted"] and pdftotext:
            pr = subprocess.run([pdftotext, str(path), "-"], capture_output=True, text=True, timeout=15, check=False)
            if pr.returncode == 0:
                for pg_i, pg_txt in enumerate(pr.stdout.split("\f"), start=1):
                    if len(re.sub(r"\s+", "", pg_txt)) < 40 and pg_txt.strip() == "":
                        continue
                    if len(re.sub(r"\s+", "", pg_txt)) < 40:
                        meta["needs_ocr_pages"].append(pg_i)
                    for b_i, chunk in enumerate(re.split(r"\n\s*\n", pg_txt), start=1):
                        t = norm_ws(chunk)
                        if t:
                            paragraphs.append({"paragraph_id": f"{sid}-p{pg_i}-b{b_i}", "section": f"page_{pg_i}", "page": pg_i, "text": t})
        if not paragraphs and not meta["encrypted"]:
            if b"/Encrypt" in path.read_bytes():
                meta["encrypted"] = True
            else:
                meta["needs_ocr_pages"].append(1)

    elif suf in (".md", ".txt"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        sec = "Body"
        buf: list[str] = []
        idx = 0

        def flush() -> None:
            nonlocal idx
            t = norm_ws(" ".join(buf))
            buf.clear()
            if t:
                idx += 1
                paragraphs.append({"paragraph_id": f"{sid}-p{idx}", "section": sec, "page": None, "text": t})

        for line in raw.splitlines():
            s = line.strip()
            if not s:
                flush()
                continue
            if s.startswith("#"):
                flush()
                hd = s.lstrip("#").strip()
                if s.startswith("# ") and meta["title"] == sid:
                    meta["title"] = hd
                sec = hd or sec
                continue
            buf.append(s)
        flush()

    elif suf == ".xml":
        try:
            root = ET.parse(path).getroot()
            for el in root.iter():
                lt = local_tag(el.tag)
                if lt == "article-title" and meta["title"] == sid:
                    meta["title"] = norm_ws("".join(el.itertext()))
                elif lt == "article-id" and el.attrib.get("pub-id-type") == "doi":
                    meta["doi"] = norm_ws("".join(el.itertext()))
                elif lt == "year" and meta["year"] == "unreported":
                    meta["year"] = norm_ws("".join(el.itertext()))
                elif lt == "p":
                    t = norm_ws("".join(el.itertext()))
                    if t:
                        pid = el.attrib.get("id") or f"{sid}-p{len(paragraphs) + 1}"
                        paragraphs.append({"paragraph_id": pid, "section": "Body", "page": None, "text": t})
        except ET.ParseError:
            pass

    elif suf == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except json.JSONDecodeError:
            data = {}
        if isinstance(data, dict):
            meta["title"] = str(data.get("title") or meta["title"])
            meta["doi"] = str(data.get("doi") or meta["doi"])
            meta["year"] = str(data.get("year") or meta["year"])
            if isinstance(data.get("authors"), list):
                meta["authors"] = data["authors"]
            items = data.get("paragraphs") or data.get("sections") or data.get("blocks") or []
            for idx, it in enumerate(items, start=1):
                if isinstance(it, dict):
                    t = norm_ws(str(it.get("text") or it.get("content") or ""))
                    pid = str(it.get("paragraph_id") or it.get("id") or f"{sid}-p{idx}")
                    sec = str(it.get("section") or it.get("heading") or "Body")
                    if t:
                        paragraphs.append({"paragraph_id": pid, "section": sec, "page": None, "text": t})

    sentences: list[dict[str, Any]] = []
    atomic_candidates: list[dict[str, Any]] = []
    for p in paragraphs:
        for s_i, st in enumerate(split_sentences(p["text"]), start=1):
            sent_id = f"{p['paragraph_id']}-s{s_i}"
            sentences.append(
                {
                    "sentence_id": sent_id,
                    "source_id": sid,
                    "paragraph_id": p["paragraph_id"],
                    "section": p["section"],
                    "page": p["page"],
                    "text": st,
                }
            )
            for c_i, atom in enumerate(split_atomic_statements(st), start=1):
                atomic_candidates.append(
                    {
                        "candidate_id": f"{sent_id}-c{c_i}",
                        "sentence_id": sent_id,
                        "source_id": sid,
                        "paragraph_id": p["paragraph_id"],
                        "section": p["section"],
                        "page": p["page"],
                        "text": atom["text"],
                        "suggested_predicate": atom["suggested_predicate"],
                    }
                )

    return {"metadata": meta, "paragraphs": paragraphs, "sentences": sentences, "atomic_candidates": atomic_candidates}


def inspect_input_dir(input_dir: Path, allow_recursive: bool = False) -> dict[str, Any]:
    case_data = load_case_data(input_dir)
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    sources: list[dict[str, Any]] = []
    if input_dir.exists():
        iterator = sorted(input_dir.rglob("*")) if allow_recursive else sorted(input_dir.iterdir())
        for fpath in iterator:
            if not fpath.is_file() or fpath.name in ("case.json", "input.json", "task.md") or fpath.name.startswith("."):
                continue
            if fpath.suffix.lower() in (".pdf", ".md", ".txt", ".xml", ".json"):
                sources.append(parse_input_file(fpath, case_data))

    return {
        "input_dir": str(input_dir),
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_md[:2000],
        "sources": sources,
    }


def render_markdown(idx: dict[str, Any]) -> str:
    lines = [f"# Nanopublication Source Index (`case_id`: `{idx.get('case_id') or 'NO_CASE_ID'}`)", ""]
    for src in idx.get("sources", []):
        m = src["metadata"]
        lines.append(f"## `{m['source_id']}` — {m['title']} (DOI: `{m['doi']}`, Year: `{m['year']}`)")
        for c in src.get("atomic_candidates", [])[:120]:
            pg = f"p.{c['page']} " if c.get("page") is not None else ""
            lines.append(f"- **[{c['candidate_id']}]** `{c['suggested_predicate']}` ({pg}{c['section']}): {c['text']}")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect sources & split atomic Nanopublication candidates.")
    parser.add_argument("--input-dir", default="", help="Auto-discovers /input, /app/input, ./input if omitted.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--out", default="/app/work/source_index.json")
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    idx = inspect_input_dir(in_dir, allow_recursive=allow_rec)

    out_path = Path(args.out)
    if args.out == "/app/work/source_index.json" and not Path("/app").exists():
        out_path = Path.cwd() / "work" / "source_index.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(idx), encoding="utf-8")
    total_atoms = sum(len(s.get("atomic_candidates", [])) for s in idx["sources"])
    print(json.dumps({"case_id": idx["case_id"], "sources": len(idx["sources"]), "atomic_candidates": total_atoms}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
