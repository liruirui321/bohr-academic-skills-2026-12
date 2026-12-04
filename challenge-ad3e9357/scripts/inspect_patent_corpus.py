#!/usr/bin/env python3
"""
V2.0.0 Zero-dependency (Python 3.9+ stdlib) patent corpus & technical literature inspector
for challenge-ad3e9357.

Features:
- Auto-discovers input dir (--input-dir -> /input -> /app/input -> ./input -> cwd)
- Tolerates missing case.json cleanly
- Normalizes patent identifiers (US/WO/EP/CN/JP/KR/DE/GB/FR/TW) and strictly separates
  application / publication (A1/A2/U1) / grant (B1/B2/C1/U) / priority roles
- Normalizes IPC/CPC classification codes (e.g., H01M 50/403 -> H01M50/403)
- Clusters observed family links via priority/application/PCT links while enforcing
  is_exhaustive_family=False and equal_claim_scope_assumed=False
- Extracts PDF pages via pdftotext (with stdlib fallback), flags low-text/garbled OCR
  boundaries, extracts source-located claim excerpts, and enforces unknown current
  official legal status when live official registry verification is absent.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import zlib
from datetime import date
from pathlib import Path
from typing import Any

INSPECTOR_VERSION = "2.0.0"

KIND_ROLE_MAP = {
    "A": "publication",
    "A1": "publication",
    "A2": "publication",
    "A3": "publication",
    "A8": "publication",
    "A9": "publication",
    "B": "grant",
    "B1": "grant",
    "B2": "grant",
    "C": "grant",
    "C1": "grant",
    "C2": "grant",
    "U": "grant",
    "U1": "publication",
}

PATENT_ID_RE = re.compile(
    r"\b(US|WO|EP|CN|JP|KR|DE|GB|FR|TW)\s*[-]?\s*(\d{4}/?\d{5,7}|\d{6,13})(?:\s*[-]?\s*([ABCU]\d?))?\b",
    re.I,
)
APP_NO_RE = re.compile(r"\b(?:PCT/[A-Z]{2}\d{4}/\d{5,6}|US\s*\d{2}/\d{3},?\d{3}|EP\d{8}\.\d|CN\d{12}\.[\dX])\b", re.I)
IPC_CPC_RE = re.compile(r"\b([A-HY])\s*(\d{2})\s*([A-Z])\s*(\d{1,4})\s*/\s*(\d{2,6})\b")
CLAIM_LINE_RE = re.compile(r"(?:^|\n)\s*(?:Claim\s+\d+|权利要求\s*\d+|\d+\.)\s*[^\n]{12,260}", re.I)
CID_PUA_RE = re.compile(r"\(cid:\d+\)|\ufffd|[\ue000-\uf8ff]")


def resolve_input_dir(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if p.exists():
            return p
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir() and any(cand.iterdir()):
            return cand
    if (Path.cwd() / "case.json").exists():
        return Path.cwd()
    return Path(explicit) if explicit else (Path.cwd() / "__no_input__")


def resolve_default_out(subpath: str) -> Path:
    if Path("/app").exists():
        return Path("/app") / subpath
    return Path.cwd() / subpath


def normalize_ipc_cpc(raw: str) -> dict[str, Any] | None:
    m = IPC_CPC_RE.search((raw or "").upper())
    if not m:
        return None
    sec, cls, subcls, main_g, sub_g = m.groups()
    canon = f"{sec}{cls}{subcls}{main_g}/{sub_g}"
    return {
        "raw_code": raw.strip(),
        "canonical_code": canon,
        "section": sec,
        "class": f"{sec}{cls}",
        "subclass": f"{sec}{cls}{subcls}",
        "group": f"{main_g}/{sub_g}",
        "scheme": "CPC" if sec == "Y" else "IPC/CPC",
    }


def normalize_patent_number(raw: str, explicit_role: str = "") -> dict[str, Any]:
    s = (raw or "").strip()
    if not s:
        return {
            "raw_number": raw,
            "canonical_id": "",
            "country_code": "",
            "serial": "",
            "kind_code": "",
            "number_role": "unknown",
            "valid_format": False,
        }
    if APP_NO_RE.search(s):
        canon = re.sub(r"[\s,]+", "", s).upper()
        cc = canon[:2] if canon[:2].isalpha() else "PCT"
        return {
            "raw_number": raw,
            "canonical_id": canon,
            "country_code": cc,
            "serial": canon,
            "kind_code": "",
            "number_role": explicit_role or "application",
            "valid_format": True,
        }

    m = PATENT_ID_RE.search(s.upper())
    if not m:
        return {
            "raw_number": raw,
            "canonical_id": re.sub(r"\s+", "", s).upper(),
            "country_code": "",
            "serial": "",
            "kind_code": "",
            "number_role": explicit_role or "unknown",
            "valid_format": False,
        }
    cc = m.group(1).upper()
    serial = m.group(2).replace("/", "")
    kind = (m.group(3) or "").upper()
    canon = f"{cc}{serial}{kind}"
    inferred_role = KIND_ROLE_MAP.get(kind, "")
    if not inferred_role:
        if cc == "US" and len(serial) >= 10:
            inferred_role = "publication"
        elif cc == "US" and 6 <= len(serial) <= 8:
            inferred_role = "grant"
        elif cc == "WO":
            inferred_role = "publication"
        else:
            inferred_role = "unknown"
    role = explicit_role if explicit_role in ("application", "publication", "grant", "priority") else inferred_role
    role_conflict = bool(explicit_role and inferred_role != "unknown" and explicit_role != inferred_role)
    return {
        "raw_number": raw,
        "canonical_id": canon,
        "country_code": cc,
        "serial": serial,
        "kind_code": kind,
        "number_role": role,
        "inferred_role_from_kind": inferred_role,
        "role_conflict": role_conflict,
        "valid_format": True,
    }


def _stdlib_pdf_pages(pdf_path: Path) -> list[str]:
    raw = pdf_path.read_bytes()
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL)
    texts: list[str] = []
    for st in streams:
        data = st
        try:
            data = zlib.decompress(st)
        except zlib.error:
            pass
        lits = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", data)
        if lits:
            joined = " ".join(x.decode("latin-1", errors="replace").replace("\\(", "(").replace("\\)", ")") for x in lits)
            if joined.strip():
                texts.append(joined)
    return texts if texts else [""]


def extract_pdf_pages(pdf_path: Path, min_chars: int = 40) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    pages: list[dict[str, Any]] = []
    method = "stdlib_fallback"
    raw_pages: list[str] = []

    if pdftotext:
        try:
            proc = subprocess.run(
                [pdftotext, str(pdf_path), "-"],
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
            )
            if proc.returncode == 0:
                method = "pdftotext"
                raw_pages = proc.stdout.split("\f")
                if len(raw_pages) > 1 and not raw_pages[-1].strip():
                    raw_pages = raw_pages[:-1]
        except (OSError, subprocess.TimeoutExpired):
            raw_pages = []

    if not raw_pages:
        raw_pages = _stdlib_pdf_pages(pdf_path)

    needs_ocr_pages: list[int] = []
    garbled_pages: list[int] = []
    for idx, txt in enumerate(raw_pages, start=1):
        clean_len = len(re.sub(r"\s+", "", txt))
        has_cid = bool(CID_PUA_RE.search(txt))
        needs_ocr = clean_len < min_chars
        if needs_ocr:
            needs_ocr_pages.append(idx)
        if has_cid:
            garbled_pages.append(idx)
        pages.append({
            "page": idx,
            "char_count": clean_len,
            "needs_ocr": needs_ocr,
            "has_garbled_glyphs": has_cid,
            "text_preview": txt.strip()[:1200],
        })

    return {
        "source_document_id": pdf_path.name,
        "page_count": len(pages),
        "extraction_method": method,
        "needs_ocr_pages": needs_ocr_pages,
        "garbled_pages": garbled_pages,
        "pages": pages,
    }


def _build_observed_families(patent_records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not patent_records:
        return []
    n = len(patent_records)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    link_owner: dict[str, int] = {}
    rec_members: list[list[str]] = []
    for idx, rec in enumerate(patent_records):
        members: list[str] = []
        keys: list[str] = []
        for f in ("publication_number", "grant_number", "patent_number", "application_number", "priority_number", "pct_number", "parent_application", "family_id"):
            val = rec.get(f)
            vals = val if isinstance(val, list) else ([val] if val else [])
            for v in vals:
                sv = str(v).strip()
                if not sv:
                    continue
                normed = normalize_patent_number(sv)
                cid = normed["canonical_id"] or sv.upper()
                if f in ("publication_number", "grant_number", "patent_number", "application_number") and cid not in members:
                    members.append(cid)
                keys.append(f"{f}:{cid}" if f == "family_id" else f"link:{cid}")
        rec_members.append(members)
        for k in keys:
            if k in link_owner:
                union(link_owner[k], idx)
            else:
                link_owner[k] = idx

    groups_map: dict[int, list[str]] = {}
    for idx, members in enumerate(rec_members):
        r = find(idx)
        bucket = groups_map.setdefault(r, [])
        for m in members:
            if m not in bucket:
                bucket.append(m)

    out: list[dict[str, Any]] = []
    for gi, r in enumerate(sorted(groups_map), start=1):
        if groups_map[r]:
            out.append({
                "group_id": f"OBS-FAM-{gi:02d}",
                "members": groups_map[r],
                "basis": "observed_identifier_or_priority_link",
                "is_exhaustive_family": False,
                "equal_claim_scope_assumed": False,
            })
    return out


def inspect_corpus(input_dir: Path, min_chars: int = 40) -> dict[str, Any]:
    if not input_dir.exists():
        return {
            "inspector_version": INSPECTOR_VERSION,
            "case_id": "",
            "output_contract": {},
            "corpus_boundary": {"finite_local_corpus": True, "current_official_legal_status_live_checked": False, "observed_links_exhaustive_family": False, "equal_claim_scope_assumed": False},
            "files_inventory": [],
            "normalized_patents": [],
            "normalized_ipc_cpc": [],
            "observed_family_groups": [],
            "legal_status_audit": [],
            "claim_candidates": [],
            "technical_papers": [],
            "pdf_documents": [],
            "uncertainties": [{"issue_type": "missing_input_dir", "description": f"Input dir missing: {input_dir}"}],
        }

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data: dict[str, Any] = {}
    if case_path.exists():
        try:
            loaded = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                case_data = loaded
        except json.JSONDecodeError:
            case_data = {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    normalized_patents: list[dict[str, Any]] = []
    normalized_ipc_cpc: list[dict[str, Any]] = []
    patent_records: list[dict[str, Any]] = []
    tech_papers: list[dict[str, Any]] = []
    pdf_docs: list[dict[str, Any]] = []
    claim_candidates: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []
    files_inventory: list[dict[str, Any]] = []

    if not case_path.exists():
        uncertainties.append({"issue_type": "missing_case_json", "description": "case.json absent; operated via flexible input discovery.", "manual_review_target": "input_dir"})

    for key in ("patent_records", "patents", "records"):
        if isinstance(case_data.get(key), list):
            patent_records.extend([r for r in case_data[key] if isinstance(r, dict)])
    for key in ("scientific_papers", "technical_literature", "comparison_papers", "papers"):
        if isinstance(case_data.get(key), list):
            tech_papers.extend([r for r in case_data[key] if isinstance(r, dict)])

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        files_inventory.append({"path": rel, "bytes": p.stat().st_size})
        if rel in ("case.json", "task.md"):
            continue
        ext = p.suffix.lower()
        if ext == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                if isinstance(obj.get("patents"), list):
                    patent_records.extend([x for x in obj["patents"] if isinstance(x, dict)])
                elif isinstance(obj.get("records"), list):
                    patent_records.extend([x for x in obj["records"] if isinstance(x, dict)])
                elif any(k in obj for k in ("publication_number", "patent_number", "grant_number", "application_number")):
                    patent_records.append(obj)
                elif any(k in obj for k in ("doi", "journal", "paper_id")):
                    tech_papers.append(obj)
            elif isinstance(obj, list):
                for item in obj:
                    if isinstance(item, dict):
                        if any(k in item for k in ("publication_number", "patent_number", "grant_number", "application_number")):
                            patent_records.append(item)
                        else:
                            tech_papers.append(item)
        elif ext in (".csv", ".tsv"):
            delim = "\t" if ext == ".tsv" else ","
            with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                for row in csv.DictReader(fh, delimiter=delim):
                    if any(k in row for k in ("publication_number", "patent_number", "grant_number", "application_number")):
                        patent_records.append(dict(row))
                    else:
                        tech_papers.append(dict(row))
        elif ext in (".md", ".txt"):
            txt = p.read_text(encoding="utf-8", errors="replace")
            for m in PATENT_ID_RE.finditer(txt):
                normalized_patents.append(normalize_patent_number(m.group(0)))
            for m in IPC_CPC_RE.finditer(txt):
                code_obj = normalize_ipc_cpc(m.group(0))
                if code_obj:
                    normalized_ipc_cpc.append(code_obj)
        elif ext == ".pdf":
            parsed = extract_pdf_pages(p, min_chars=min_chars)
            pdf_docs.append(parsed)
            if parsed["needs_ocr_pages"] or parsed["garbled_pages"]:
                uncertainties.append({
                    "issue_type": "ocr_boundary_retained",
                    "source_document_id": p.name,
                    "description": f"PDF {p.name} has low-text pages {parsed['needs_ocr_pages']} and garbled pages {parsed['garbled_pages']}; OCR boundary retained without guessing text.",
                    "manual_review_target": f"{p.name} pages {parsed['needs_ocr_pages'] or parsed['garbled_pages']}",
                })
            for pg in parsed["pages"]:
                txt = pg["text_preview"]
                for m in PATENT_ID_RE.finditer(txt):
                    normalized_patents.append(normalize_patent_number(m.group(0)))
                for m in IPC_CPC_RE.finditer(txt):
                    code_obj = normalize_ipc_cpc(m.group(0))
                    if code_obj:
                        normalized_ipc_cpc.append(code_obj)
                cm = CLAIM_LINE_RE.search(txt)
                if cm and not pg["needs_ocr"]:
                    claim_candidates.append({
                        "source_document_id": p.name,
                        "page": pg["page"],
                        "claim_version": "unverified_ocr" if pg["has_garbled_glyphs"] else ("granted" if "B2" in txt or "B1" in txt else "application"),
                        "verbatim_excerpt": cm.group(0).strip()[:240],
                    })

    legal_status_audit: list[dict[str, Any]] = []
    today_s = date.today().isoformat()
    for rec in patent_records:
        for field, role in (
            ("publication_number", "publication"),
            ("grant_number", "grant"),
            ("application_number", "application"),
            ("priority_number", "priority"),
            ("patent_number", ""),
        ):
            val = rec.get(field)
            if val:
                normed = normalize_patent_number(str(val), explicit_role=role)
                normalized_patents.append(normed)
                if normed.get("role_conflict"):
                    uncertainties.append({
                        "issue_type": "number_role_conflict",
                        "description": f"Number {val!r} supplied under field '{field}' conflicts with kind code role {normed['inferred_role_from_kind']!r}.",
                        "manual_review_target": f"patent:{val}",
                    })
        for cf in ("ipc", "cpc", "ipc_codes", "cpc_codes", "classification"):
            cv = rec.get(cf)
            cvals = cv if isinstance(cv, list) else ([cv] if cv else [])
            for item in cvals:
                code_obj = normalize_ipc_cpc(str(item))
                if code_obj:
                    normalized_ipc_cpc.append(code_obj)

        primary_id = str(
            rec.get("grant_number")
            or rec.get("publication_number")
            or rec.get("patent_number")
            or rec.get("application_number")
            or "UNKNOWN"
        )
        canon = normalize_patent_number(primary_id)["canonical_id"] or primary_id
        has_live = bool(rec.get("live_official_registry_verified"))
        legal_status_audit.append({
            "canonical_id": canon,
            "current_official_legal_status": str(rec.get("current_official_legal_status")) if has_live else "unknown",
            "observed_historical_status": str(rec.get("observed_status") or rec.get("legal_status") or "unspecified"),
            "observed_date": rec.get("observed_status_date") or rec.get("status_date") or None,
            "status_source": str(rec.get("status_source") or rec.get("source") or "local_corpus_snapshot"),
            "query_date": today_s,
            "access_tier": str(rec.get("access_tier") or "green"),
        })

    dedup_patents: list[dict[str, Any]] = []
    seen = set()
    for np in normalized_patents:
        key = (np["canonical_id"], np["number_role"])
        if np["canonical_id"] and key not in seen:
            seen.add(key)
            dedup_patents.append(np)

    dedup_ipc: list[dict[str, Any]] = []
    seen_ipc = set()
    for ic in normalized_ipc_cpc:
        if ic["canonical_code"] not in seen_ipc:
            seen_ipc.add(ic["canonical_code"])
            dedup_ipc.append(ic)

    observed_families = _build_observed_families(patent_records)

    return {
        "inspector_version": INSPECTOR_VERSION,
        "input_dir": str(input_dir),
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:1000],
        "corpus_boundary": {
            "finite_local_corpus": True,
            "current_official_legal_status_live_checked": False,
            "observed_links_exhaustive_family": False,
            "equal_claim_scope_assumed": False,
        },
        "files_inventory": files_inventory,
        "normalized_patents": dedup_patents,
        "normalized_ipc_cpc": dedup_ipc,
        "observed_family_groups": observed_families,
        "legal_status_audit": legal_status_audit,
        "claim_candidates": claim_candidates,
        "technical_papers": tech_papers,
        "pdf_documents": pdf_docs,
        "uncertainties": uncertainties,
    }


def render_markdown(idx: dict[str, Any]) -> str:
    lines = [
        f"# Patent & Technical Literature Index (`{idx['case_id'] or 'AUTO'}`)",
        "",
        f"- Normalized patent identifiers: **{len(idx['normalized_patents'])}**",
        f"- Normalized IPC/CPC codes: **{len(idx['normalized_ipc_cpc'])}** | Observed family groups: **{len(idx['observed_family_groups'])}**",
        f"- PDF facsimiles/documents: **{len(idx['pdf_documents'])}** | Technical papers: **{len(idx['technical_papers'])}**",
        f"- Legal status boundary: `current_official_legal_status_live_checked={idx['corpus_boundary']['current_official_legal_status_live_checked']}`",
        "",
        "## Normalized Patent Numbers",
        "| Canonical ID | Country | Role | Kind | Raw |",
        "| --- | --- | --- | --- | --- |",
    ]
    for p in idx["normalized_patents"]:
        lines.append(f"| {p['canonical_id']} | {p['country_code']} | {p['number_role']} | {p['kind_code']} | {p['raw_number']} |")
    lines.extend(["", "## PDF OCR & Facsimile Audit"])
    for d in idx["pdf_documents"]:
        lines.append(
            f"- `{d['source_document_id']}`: pages={d['page_count']}, method={d['extraction_method']}, needs_ocr={d['needs_ocr_pages']}, garbled={d['garbled_pages']}"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect finite patent corpus, PDF facsimiles, and technical literature.")
    parser.add_argument("--input-dir", default="", help="Input directory (auto-discovered if omitted)")
    parser.add_argument("--out", default="", help="Output JSON path")
    parser.add_argument("--md-out", default="", help="Optional markdown summary path")
    parser.add_argument("--min-chars", type=int, default=40)
    args = parser.parse_args()

    in_dir = resolve_input_dir(args.input_dir or None)
    out_p = Path(args.out) if args.out else resolve_default_out("work/patent_corpus_index.json")

    res = inspect_corpus(in_dir, min_chars=args.min_chars)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(res), encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "normalized_patents": len(res["normalized_patents"]), "ipc_cpc": len(res["normalized_ipc_cpc"]), "pdfs": len(res["pdf_documents"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
