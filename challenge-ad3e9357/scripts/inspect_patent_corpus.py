#!/usr/bin/env python3
"""
V3.0.0 Zero-dependency (Python 3.9+ stdlib) patent corpus & technical literature
inspector for challenge-ad3e9357.

Capabilities:
- Auto-discovers input dir and reads JSON/JSONL/CSV/TSV/BibTeX/RIS/MD/TXT/PDF with UTF-8/latin-1 fallback
- Separates application / publication (A1/A2/U1) / grant (B1/B2/C1/U) / priority IDs
- Maps IPC/CPC classification codes to domain hierarchy & generates expanded Boolean queries
- Collapses observed priority/application/INPADOC families with jurisdictions & earliest priority date
  while enforcing is_exhaustive_family=False and equal_claim_scope_assumed=False
- Normalizes assignee aliases and computes nominal 20-yr filing window without fabricating live status
- Separates patent claim scope from non-patent literature (NPL) and computes technical whitespace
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

INSPECTOR_VERSION = "3.0.0"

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

IPC_SECTION_LABELS = {
    "A": "Human Necessities",
    "B": "Performing Operations; Transporting",
    "C": "Chemistry; Metallurgy",
    "D": "Textiles; Paper",
    "E": "Fixed Constructions",
    "F": "Mechanical Engineering; Lighting; Heating; Weapons",
    "G": "Physics",
    "H": "Electricity",
    "Y": "General Tagging of New Technological Developments (CPC)",
}

IPC_SUBCLASS_LABELS = {
    "H01M": "Processes or means for direct conversion of chemical energy into electrical energy (batteries/fuel cells)",
    "H01L": "Semiconductor devices; electric solid-state devices",
    "C08L": "Compositions of macromolecular compounds",
    "C08G": "Macromolecular compounds obtained otherwise than by reactions only involving unsaturated carbon-to-carbon bonds",
    "C01B": "Non-metallic elements; compounds thereof",
    "A61K": "Preparations for medical, dental, or toiletry purposes",
    "A61P": "Specific therapeutic activity of chemical compounds or medicinal preparations",
    "B01D": "Separation",
    "B01J": "Chemical or physical processes, e.g. catalysis, colloid chemistry",
    "G06N": "Computing arrangements based on specific computational models",
    "G06F": "Electric digital data processing",
    "Y02E": "Reduction of greenhouse gas emissions related to energy generation, transmission or distribution",
}

ASSIGNEE_ALIAS_MAP = {
    "catl": "Contemporary Amperex Technology",
    "contemporary amperex technology": "Contemporary Amperex Technology",
    "samsung sdi": "Samsung SDI",
    "lg energy solution": "LG Energy Solution",
    "lg chem": "LG Chem",
    "toyota motor": "Toyota Motor",
    "tsmc": "Taiwan Semiconductor Manufacturing",
    "taiwan semiconductor manufacturing": "Taiwan Semiconductor Manufacturing",
    "byd": "BYD",
    "huawei technologies": "Huawei Technologies",
}

CORP_SUFFIX_RE = re.compile(
    r"\b(?:co\.?\s*,?\s*(?:ltd\.?|limited)|inc\.?|incorporated|corp\.?|corporation|"
    r"gmbh|llc|ltd\.?|limited|plc|s\.?a\.?|k\.?k\.?|a\.?g\.?|n\.?v\.?|kabushiki\s+kaisha|co\.?)\b",
    re.I,
)
PATENT_ID_RE = re.compile(
    r"\b(US|WO|EP|CN|JP|KR|DE|GB|FR|TW)\s*[-]?\s*(\d{2,4}(?:[/-]\d{4,7}|\s*,\s*\d{3}(?:\s*,\s*\d{3})+|\d{4,11}))(?:\s*[-]?\s*([ABCU]\d?))?\b",
    re.I,
)
APP_NO_RE = re.compile(
    r"\b(?:PCT/[A-Z]{2}\d{4}/\d{5,6}|US\s*\d{2}/\d{3},?\d{3}|EP\d{8}\.\d|CN\d{12}\.[\dX]|KR\s*\d{2}-\d{4}-\d{7})\b",
    re.I,
)
IPC_CPC_RE = re.compile(r"\b([A-HY])\s*(\d{2})\s*([A-Z])\s*(\d{1,4})\s*/\s*(\d{2,6})\b")
CLAIM_LINE_RE = re.compile(r"(?:^|\n)\s*(?:Claim\s+\d+|权利要求\s*\d+|\d+\.)\s*[^\n]{12,280}", re.I)
CID_PUA_RE = re.compile(r"\(cid:\d+\)|\ufffd|[\ue000-\uf8ff]")


def read_text_safe(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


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


def first_val(rec: dict[str, Any], *keys: str) -> Any:
    for k in keys:
        if rec.get(k) not in (None, "", []):
            return rec[k]
    return None


def normalize_ipc_cpc(raw: str, explicit_scheme: str = "") -> dict[str, Any] | None:
    m = IPC_CPC_RE.search((raw or "").upper())
    if not m:
        return None
    sec, cls, subcls, main_g, sub_g = m.groups()
    sub_code = f"{sec}{cls}{subcls}"
    canon = f"{sub_code}{main_g}/{sub_g}"
    scheme = "CPC" if (sec == "Y" or explicit_scheme.upper() == "CPC") else "IPC/CPC"
    return {
        "raw_code": raw.strip(),
        "canonical_code": canon,
        "section": sec,
        "section_label": IPC_SECTION_LABELS.get(sec, "Unknown Section"),
        "class": f"{sec}{cls}",
        "subclass": sub_code,
        "subclass_label": IPC_SUBCLASS_LABELS.get(sub_code, f"Subclass {sub_code}"),
        "main_group": f"{sub_code}{main_g}/00",
        "group": f"{main_g}/{sub_g}",
        "scheme": scheme,
    }


def normalize_assignee(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    cleaned = CORP_SUFFIX_RE.sub(" ", s)
    cleaned = re.sub(r"[,.;:()\"']+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    low = cleaned.lower()
    if low in ASSIGNEE_ALIAS_MAP:
        return ASSIGNEE_ALIAS_MAP[low]
    return cleaned.title() if cleaned.isupper() or cleaned.islower() else cleaned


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
        canon = re.sub(r"[\s,-]+", "", s).upper() if s.upper().startswith("KR") else re.sub(r"[\s,]+", "", s).upper()
        cc = "WO" if canon.startswith("PCT/") else (canon[:2] if canon[:2].isalpha() else "UNK")
        return {
            "raw_number": raw,
            "canonical_id": canon,
            "country_code": cc,
            "serial": canon,
            "kind_code": "",
            "number_role": explicit_role or "application",
            "inferred_role_from_kind": "application",
            "role_conflict": False,
            "valid_format": True,
        }

    m = PATENT_ID_RE.search(s.upper())
    if not m:
        # Fallback: strip internal commas/spaces/hyphens after 2-letter country prefix
        m_compact = re.match(r"^(US|WO|EP|CN|JP|KR|DE|GB|FR|TW)[\s,-]*([0-9][0-9,\s/-]{4,18}[0-9])\s*([ABCU]\d?)?$", s.upper())
        if not m_compact:
            return {
                "raw_number": raw,
                "canonical_id": re.sub(r"\s+", "", s).upper(),
                "country_code": "",
                "serial": "",
                "kind_code": "",
                "number_role": explicit_role or "unknown",
                "valid_format": False,
            }
        cc = m_compact.group(1).upper()
        serial = re.sub(r"[\s,/-]+", "", m_compact.group(2))
        kind = (m_compact.group(3) or "").upper()
    else:
        cc = m.group(1).upper()
        serial = re.sub(r"[\s,/-]+", "", m.group(2))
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
        elif cc in ("KR", "JP", "CN", "EP") and len(serial) >= 9:
            inferred_role = "application"
        else:
            inferred_role = "unknown"
    role = explicit_role if explicit_role in ("application", "publication", "grant", "priority") else inferred_role
    role_conflict = bool(
        explicit_role
        and inferred_role != "unknown"
        and explicit_role != inferred_role
        and not (explicit_role == "priority" and inferred_role == "application")
    )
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


def extract_pdf_pages(pdf_path: Path, min_chars: int = 40, include_full_text: bool = False) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    pages: list[dict[str, Any]] = []
    method = "stdlib_fallback"
    raw_pages: list[str] = []

    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=45, check=False)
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
        page_obj = {
            "page": idx,
            "char_count": clean_len,
            "needs_ocr": needs_ocr,
            "has_garbled_glyphs": has_cid,
            "text_preview": txt.strip()[:8000],
        }
        if include_full_text:
            page_obj["_full_text"] = txt.strip()
        pages.append(page_obj)

    return {
        "source_document_id": pdf_path.name,
        "page_count": len(pages),
        "extraction_method": method,
        "needs_ocr_pages": needs_ocr_pages,
        "garbled_pages": garbled_pages,
        "pages": pages,
    }


def _parse_ris_papers(text: str, rel: str) -> list[dict[str, Any]]:
    papers: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s*-\s*(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "ER":
            if cur:
                cur.setdefault("source_file", rel)
                papers.append(cur)
            cur = {}
        elif tag in ("TI", "T1"):
            cur["title"] = val
        elif tag in ("DO", "DI"):
            cur["doi"] = val
        elif tag in ("PY", "Y1"):
            cur["year"] = val
        elif tag in ("JO", "JF", "T2"):
            cur.setdefault("journal", val)
        elif tag in ("AB", "N2"):
            cur["abstract"] = val
    if cur:
        cur.setdefault("source_file", rel)
        papers.append(cur)
    return papers


def _parse_bib_papers(text: str, rel: str) -> list[dict[str, Any]]:
    papers: list[dict[str, Any]] = []
    for m in re.finditer(r"@([a-zA-Z]+)\s*\{\s*([^,\s]+)\s*,", text):
        if m.group(1).lower() in ("string", "preamble", "comment"):
            continue
        pos = m.end()
        depth, end_pos = 1, pos
        while end_pos < len(text) and depth > 0:
            if text[end_pos] == "{":
                depth += 1
            elif text[end_pos] == "}":
                depth -= 1
            end_pos += 1
        body = text[pos : end_pos - 1]
        rec: dict[str, Any] = {"paper_id": m.group(2).strip(), "source_file": rel}
        for fm in re.finditer(r"([a-zA-Z_][a-zA-Z0-9_-]*)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d{4}))", body, re.S):
            fk = fm.group(1).lower()
            fv = re.sub(r"[{}]", "", re.sub(r"\s+", " ", (fm.group(2) or fm.group(3) or fm.group(4) or "").strip()))
            rec[fk] = fv
        if rec.get("title") or rec.get("doi"):
            papers.append(rec)
    return papers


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
    rec_info: list[dict[str, Any]] = []
    for idx, rec in enumerate(patent_records):
        members: list[str] = []
        jurisdictions: list[str] = []
        keys: list[str] = []
        has_prio_link = False
        has_explicit_fam = False

        for field_names, is_member in (
            (("publication_number", "publication_id", "pub_number", "pub_no", "publication"), True),
            (("grant_number", "grant_id", "grant_no", "patent_number", "patent_id"), True),
            (("application_number", "app_number", "app_no", "filing_number"), True),
            (("priority_number", "priority", "priorities"), False),
            (("pct_number", "pct_app_no", "parent_application"), False),
            (("family_id", "inpadoc_family_id"), False),
        ):
            for fn in field_names:
                val = rec.get(fn)
                if not val:
                    continue
                vals = val if isinstance(val, list) else [val]
                for v in vals:
                    sv = str(v).strip()
                    if not sv:
                        continue
                    normed = normalize_patent_number(sv)
                    cid = normed["canonical_id"] or sv.upper()
                    if is_member and cid not in members:
                        members.append(cid)
                        if normed.get("country_code") and normed["country_code"] not in jurisdictions:
                            jurisdictions.append(normed["country_code"])
                    if "priority" in fn or "pct" in fn or "parent" in fn:
                        has_prio_link = True
                    if "family_id" in fn:
                        has_explicit_fam = True
                        keys.append(f"family:{cid}")
                    else:
                        keys.append(f"link:{cid}")
        pdate = str(first_val(rec, "priority_date", "earliest_priority_date") or "").strip()
        rec_info.append({
            "members": members,
            "jurisdictions": jurisdictions,
            "priority_date": pdate,
            "has_prio_link": has_prio_link,
            "has_explicit_fam": has_explicit_fam,
        })
        for k in keys:
            if k in link_owner:
                union(link_owner[k], idx)
            else:
                link_owner[k] = idx

    groups_map: dict[int, dict[str, Any]] = {}
    for idx, info in enumerate(rec_info):
        r = find(idx)
        bucket = groups_map.setdefault(r, {"members": [], "jurisdictions": [], "p_dates": [], "rec_count": 0, "prio": False, "fam": False})
        bucket["rec_count"] += 1
        for m in info["members"]:
            if m not in bucket["members"]:
                bucket["members"].append(m)
        for j in info["jurisdictions"]:
            if j not in bucket["jurisdictions"]:
                bucket["jurisdictions"].append(j)
        if info["priority_date"]:
            bucket["p_dates"].append(info["priority_date"])
        bucket["prio"] = bucket["prio"] or info["has_prio_link"]
        bucket["fam"] = bucket["fam"] or info["has_explicit_fam"]

    out: list[dict[str, Any]] = []
    for gi, r in enumerate(sorted(groups_map), start=1):
        b = groups_map[r]
        if not b["members"]:
            continue
        rep = next((m for m in b["members"] if re.search(r"(?:B\d?|C\d?)$", m)), b["members"][0])
        basis = "explicit_family_id" if b["fam"] else ("shared_priority_or_application" if b["prio"] else "observed_identifier_link")
        out.append({
            "group_id": f"OBS-FAM-{gi:02d}",
            "representative_id": rep,
            "members": b["members"],
            "member_records_collapsed": b["rec_count"],
            "jurisdictions": sorted(b["jurisdictions"]),
            "earliest_priority_date": min(b["p_dates"]) if b["p_dates"] else None,
            "basis": basis,
            "is_exhaustive_family": False,
            "equal_claim_scope_assumed": False,
        })
    return out


def _normalize_tech_paper(raw: dict[str, Any], idx: int) -> dict[str, Any]:
    doi = str(first_val(raw, "doi", "DOI", "DO") or "").strip().lower()
    doi = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi)
    yr_raw = first_val(raw, "year", "pub_year", "publication_year", "PY")
    ym = re.search(r"\b(19\d{2}|20\d{2})\b", str(yr_raw or ""))
    return {
        "paper_id": str(first_val(raw, "paper_id", "id", "pmid") or f"NPL-{idx:02d}"),
        "corpus_role": "non_patent_literature",
        "title": str(first_val(raw, "title", "paper_title", "TI") or "").strip(),
        "doi": doi,
        "year": int(ym.group(1)) if ym else None,
        "venue": str(first_val(raw, "journal", "venue", "source") or "").strip(),
        "abstract": str(first_val(raw, "abstract", "summary", "AB") or "").strip(),
        "access_tier": str(raw.get("access_tier") or "green").lower(),
        "claim_exclusivity_note": "NPL scientific literature establishes prior art/benchmarks only; conveys no patent claim scope.",
    }


def _build_topic_query_expansion(
    case_data: dict[str, Any],
    task_text: str,
    dedup_ipc: list[dict[str, Any]],
) -> dict[str, Any]:
    seed_q = str(first_val(case_data, "topic_query", "research_question", "query", "topic") or "")
    if not seed_q and task_text:
        seed_q = task_text[:250]
    stop = {"the", "and", "for", "with", "from", "into", "patent", "patents", "search", "corpus", "local", "case"}
    kw_tokens = []
    seen_kw = set()
    for tok in re.findall(r"[A-Za-z0-9\u4e00-\u9fff-]{3,}", seed_q):
        low = tok.lower()
        if low not in stop and low not in seen_kw:
            seen_kw.add(low)
            kw_tokens.append(tok)
            if len(kw_tokens) >= 6:
                break
    ipc_clauses = [f"IC=({c['canonical_code']} OR {c['main_group']})" for c in dedup_ipc[:6]]
    kw_clause = " OR ".join(f'"{k}"' for k in kw_tokens) if kw_tokens else '"technical topic"'
    patent_bool = f"({kw_clause})" + (f" AND ({' OR '.join(ipc_clauses)})" if ipc_clauses else "")
    npl_bool = f"({kw_clause}) NOT (\"patent claim\" OR \"jurisdiction\")"
    return {
        "seed_keywords": kw_tokens,
        "ipc_cpc_codes": [c["canonical_code"] for c in dedup_ipc],
        "ipc_cpc_broad_groups": sorted({c["main_group"] for c in dedup_ipc}),
        "patent_boolean_query": patent_bool,
        "npl_boolean_query": npl_bool,
    }


def inspect_corpus(input_dir: Path, min_chars: int = 40) -> dict[str, Any]:
    if not input_dir.exists():
        return {
            "inspector_version": INSPECTOR_VERSION,
            "case_id": "",
            "has_case_json": False,
            "status": "cannot_determine",
            "output_contract": {},
            "corpus_boundary": {"finite_local_corpus": True, "current_official_legal_status_live_checked": False, "observed_links_exhaustive_family": False, "equal_claim_scope_assumed": False},
            "files_inventory": [],
            "normalized_patents": [],
            "normalized_ipc_cpc": [],
            "normalized_assignees": [],
            "observed_family_groups": [],
            "patent_dedup_summary": {"raw_patent_records": 0, "unique_patent_ids": 0, "observed_family_groups_count": 0},
            "legal_status_audit": [],
            "claim_candidates": [],
            "technical_papers": [],
            "topic_query_expansion": {},
            "whitespace_and_omission_analysis": {},
            "pdf_documents": [],
            "uncertainties": [{"issue_type": "missing_input_dir", "description": f"Input dir missing: {input_dir}"}],
        }

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    has_case_json = case_path.exists()
    case_data: dict[str, Any] = {}
    uncertainties: list[dict[str, Any]] = []
    if has_case_json:
        try:
            loaded = json.loads(read_text_safe(case_path))
            if isinstance(loaded, dict):
                case_data = loaded
        except json.JSONDecodeError as exc:
            uncertainties.append({"issue_type": "corrupt_case_json", "description": f"Invalid case.json: {exc}", "manual_review_target": "case.json"})
    else:
        uncertainties.append({"issue_type": "missing_case_json", "description": "case.json absent; operated via flexible input discovery.", "manual_review_target": "input_dir"})

    task_text = read_text_safe(task_path) if task_path.exists() else ""

    normalized_patents: list[dict[str, Any]] = []
    normalized_ipc_cpc: list[dict[str, Any]] = []
    patent_records: list[dict[str, Any]] = []
    raw_papers: list[dict[str, Any]] = []
    pdf_docs: list[dict[str, Any]] = []
    claim_candidates: list[dict[str, Any]] = []
    files_inventory: list[dict[str, Any]] = []

    for key in ("patent_records", "patents", "records"):
        if isinstance(case_data.get(key), list):
            patent_records.extend(r for r in case_data[key] if isinstance(r, dict))
    for key in ("scientific_papers", "technical_literature", "comparison_papers", "papers", "npl_literature"):
        if isinstance(case_data.get(key), list):
            raw_papers.extend(r for r in case_data[key] if isinstance(r, dict))

    pat_keys = (
        "publication_number", "publication_id", "pub_number", "pub_no", "publication",
        "patent_number", "patent_id", "grant_number", "grant_no", "grant_id",
        "application_number", "app_number", "app_no", "filing_number",
    )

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
                obj = json.loads(read_text_safe(p))
            except json.JSONDecodeError as exc:
                uncertainties.append({"issue_type": "corrupt_file", "description": f"Malformed JSON {rel}: {exc}", "manual_review_target": rel})
                continue
            if isinstance(obj, dict):
                matched_container = False
                for pk in ("patents", "patent_records", "records"):
                    if isinstance(obj.get(pk), list):
                        for item in obj[pk]:
                            if isinstance(item, dict):
                                if any(k in item for k in pat_keys):
                                    patent_records.append(item)
                                else:
                                    raw_papers.append(item)
                        matched_container = True
                for nk in ("papers", "npl", "literature", "articles", "technical_literature", "scientific_papers", "comparison_papers", "npl_literature"):
                    if isinstance(obj.get(nk), list):
                        raw_papers.extend(x for x in obj[nk] if isinstance(x, dict))
                        matched_container = True
                if not matched_container:
                    if any(k in obj for k in pat_keys):
                        patent_records.append(obj)
                    elif any(k in obj for k in ("doi", "journal", "paper_id", "title")):
                        raw_papers.append(obj)
            elif isinstance(obj, list):
                for item in obj:
                    if isinstance(item, dict):
                        if any(k in item for k in pat_keys):
                            patent_records.append(item)
                        elif any(k in item for k in ("doi", "journal", "paper_id", "title")):
                            raw_papers.append(item)
        elif ext in (".csv", ".tsv"):
            delim = "\t" if ext == ".tsv" else ","
            for row in csv.DictReader(read_text_safe(p).splitlines(), delimiter=delim):
                if any(k in row for k in pat_keys):
                    patent_records.append(dict(row))
                elif any(row.get(k) for k in ("doi", "journal", "paper_id", "title")):
                    raw_papers.append(dict(row))
        elif ext == ".bib":
            raw_papers.extend(_parse_bib_papers(read_text_safe(p), rel))
        elif ext == ".ris":
            raw_papers.extend(_parse_ris_papers(read_text_safe(p), rel))
        elif ext in (".md", ".txt"):
            txt = read_text_safe(p)
            for m in PATENT_ID_RE.finditer(txt):
                normalized_patents.append(normalize_patent_number(m.group(0)))
            for m in IPC_CPC_RE.finditer(txt):
                code_obj = normalize_ipc_cpc(m.group(0))
                if code_obj:
                    normalized_ipc_cpc.append(code_obj)
        elif ext == ".pdf":
            parsed = extract_pdf_pages(p, min_chars=min_chars, include_full_text=True)
            if parsed["needs_ocr_pages"] or parsed["garbled_pages"]:
                uncertainties.append({
                    "issue_type": "ocr_boundary_retained",
                    "source_document_id": p.name,
                    "description": f"PDF {p.name} has low-text pages {parsed['needs_ocr_pages']} and garbled pages {parsed['garbled_pages']}; OCR boundary retained without guessing text.",
                    "manual_review_target": f"{p.name} pages {parsed['needs_ocr_pages'] or parsed['garbled_pages']}",
                })
            for pg in parsed["pages"]:
                txt = pg.pop("_full_text", pg["text_preview"])
                for m in PATENT_ID_RE.finditer(txt):
                    normalized_patents.append(normalize_patent_number(m.group(0)))
                for m in IPC_CPC_RE.finditer(txt):
                    code_obj = normalize_ipc_cpc(m.group(0))
                    if code_obj:
                        normalized_ipc_cpc.append(code_obj)
                for cm in CLAIM_LINE_RE.finditer(txt):
                    if not pg["needs_ocr"]:
                        ex_txt = cm.group(0).strip()[:240]
                        is_dep = bool(re.search(r"\bof claim\s+\d+|\baccording to claim\s+\d+|权利要求\s*\d+\s*所述", ex_txt, re.I))
                        claim_candidates.append({
                            "source_document_id": p.name,
                            "corpus_role": "patent_claim_scope",
                            "page": pg["page"],
                            "claim_type": "dependent" if is_dep else "independent",
                            "claim_version": "unverified_ocr" if pg["has_garbled_glyphs"] else ("granted" if "B2" in txt or "B1" in txt else "application"),
                            "verbatim_excerpt": ex_txt,
                        })
            pdf_docs.append(parsed)

    legal_status_audit: list[dict[str, Any]] = []
    assignee_buckets: dict[str, dict[str, Any]] = {}
    seen_obs_status: dict[str, str] = {}
    today_s = date.today().isoformat()
    has_red_tier = False
    has_role_conflict = False
    has_status_conflict = False

    for rec in patent_records:
        for field_aliases, role in (
            (("publication_number", "publication_id", "pub_number", "pub_no", "publication"), "publication"),
            (("grant_number", "grant_id", "grant_no"), "grant"),
            (("application_number", "app_number", "app_no", "filing_number"), "application"),
            (("priority_number", "priority", "priorities"), "priority"),
            (("patent_number", "patent_id"), ""),
        ):
            val = first_val(rec, *field_aliases)
            if not val:
                continue
            vals = val if isinstance(val, list) else [val]
            for v in vals:
                normed = normalize_patent_number(str(v), explicit_role=role)
                normalized_patents.append(normed)
                if normed.get("role_conflict"):
                    has_role_conflict = True
                    uncertainties.append({
                        "issue_type": "number_role_conflict",
                        "description": f"Number {v!r} under role '{role}' conflicts with kind code role {normed['inferred_role_from_kind']!r}.",
                        "manual_review_target": f"patent:{v}",
                    })

        for cf in ("ipc", "cpc", "ipc_codes", "cpc_codes", "classification", "classifications"):
            cv = rec.get(cf)
            cvals = cv if isinstance(cv, list) else ([cv] if cv else [])
            scheme_hint = "CPC" if "cpc" in cf else ""
            for item in cvals:
                code_obj = normalize_ipc_cpc(str(item), explicit_scheme=scheme_hint)
                if code_obj:
                    normalized_ipc_cpc.append(code_obj)

        raw_asg = first_val(rec, "assignee", "assignees", "applicant", "applicants")
        asg_list = raw_asg if isinstance(raw_asg, list) else ([raw_asg] if raw_asg else [])
        primary_id = str(
            first_val(rec, "grant_number", "grant_id", "grant_no", "publication_number", "publication_id", "pub_number", "pub_no", "patent_number", "patent_id", "application_number", "app_number", "app_no", "filing_number")
            or "UNKNOWN"
        )
        p_norm = normalize_patent_number(primary_id)
        canon = p_norm["canonical_id"] or primary_id
        for a_item in asg_list:
            can_a = normalize_assignee(a_item)
            if not can_a:
                continue
            b = assignee_buckets.setdefault(can_a, {"canonical_assignee": can_a, "raw_aliases": [], "patents": [], "jurisdictions": []})
            if str(a_item).strip() not in b["raw_aliases"]:
                b["raw_aliases"].append(str(a_item).strip())
            if canon not in b["patents"]:
                b["patents"].append(canon)
            if p_norm.get("country_code") and p_norm["country_code"] not in b["jurisdictions"]:
                b["jurisdictions"].append(p_norm["country_code"])

        filing_d = str(first_val(rec, "filing_date", "application_date") or "").strip() or None
        prio_d = str(first_val(rec, "priority_date", "earliest_priority_date") or "").strip() or None
        fy_m = re.search(r"\b(19\d{2}|20\d{2})\b", filing_d or "")
        nom_end = f"{int(fy_m.group(1)) + 20}" if fy_m else None

        obs_st = str(first_val(rec, "observed_status", "legal_status") or "unspecified")
        if canon in seen_obs_status and obs_st != "unspecified" and seen_obs_status[canon] != "unspecified" and seen_obs_status[canon].lower() != obs_st.lower():
            has_status_conflict = True
            uncertainties.append({
                "issue_type": "legal_status_conflict",
                "description": f"Conflicting observed historical status for {canon}: {seen_obs_status[canon]!r} vs {obs_st!r}.",
                "manual_review_target": f"patent:{canon}",
            })
        elif obs_st != "unspecified":
            seen_obs_status[canon] = obs_st

        tier = str(rec.get("access_tier") or "green").lower()
        if tier == "red":
            has_red_tier = True
            uncertainties.append({
                "issue_type": "red_tier_restricted_source",
                "description": f"Patent record {canon} comes from restricted red-tier database; full text gated.",
                "manual_review_target": f"patent:{canon}",
            })

        has_live = bool(rec.get("live_official_registry_verified"))
        legal_status_audit.append({
            "canonical_id": canon,
            "current_official_legal_status": str(rec.get("current_official_legal_status")) if has_live else "unknown",
            "observed_historical_status": obs_st,
            "observed_date": first_val(rec, "observed_status_date", "status_date"),
            "priority_date": prio_d,
            "filing_date": filing_d,
            "nominal_20yr_window_end": nom_end,
            "expiration_basis": "nominal_20yr_from_filing_excluding_pte_pta_td_and_annuity_lapse" if nom_end else "not_computed",
            "status_source": str(first_val(rec, "status_source", "source") or "local_corpus_snapshot"),
            "query_date": today_s,
            "access_tier": tier,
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

    norm_assignees = [
        {
            "canonical_assignee": v["canonical_assignee"],
            "raw_aliases": v["raw_aliases"],
            "patent_count": len(v["patents"]),
            "jurisdictions": sorted(v["jurisdictions"]),
        }
        for v in sorted(assignee_buckets.values(), key=lambda x: (-len(x["patents"]), x["canonical_assignee"]))
    ]

    observed_families = _build_observed_families(patent_records)
    tech_papers = [
        np_paper
        for idx, tp in enumerate(raw_papers, start=1)
        for np_paper in [_normalize_tech_paper(tp, idx)]
        if np_paper["title"] or np_paper["doi"]
    ]
    if any(tp["access_tier"] == "red" for tp in tech_papers):
        has_red_tier = True
        uncertainties.append({
            "issue_type": "red_tier_restricted_source",
            "description": "One or more NPL papers marked red-tier; full text gated.",
            "manual_review_target": "technical_literature",
        })

    topic_exp = _build_topic_query_expansion(case_data, task_text, dedup_ipc)
    patent_jurisdictions = sorted({p["country_code"] for p in dedup_patents if p.get("country_code")})
    missing_major_jur = [j for j in ("US", "EP", "WO", "CN", "JP", "KR") if j not in patent_jurisdictions]
    ocr_blind_spots = [
        {"source_document_id": d["source_document_id"], "needs_ocr_pages": d["needs_ocr_pages"], "garbled_pages": d["garbled_pages"]}
        for d in pdf_docs if d["needs_ocr_pages"] or d["garbled_pages"]
    ]
    npl_keywords_only = []
    pat_blob = json.dumps(patent_records, ensure_ascii=False).lower()
    for kw in topic_exp["seed_keywords"]:
        if kw.lower() not in pat_blob and any(kw.lower() in (tp["title"] + " " + tp["abstract"]).lower() for tp in tech_papers):
            npl_keywords_only.append(kw)

    whitespace_analysis = {
        "observed_jurisdictions": patent_jurisdictions,
        "unrepresented_major_jurisdictions": missing_major_jur,
        "observed_ipc_cpc_subclasses": sorted({c["subclass"] for c in dedup_ipc}),
        "npl_topics_without_local_patent_match": npl_keywords_only,
        "ocr_blind_spots": ocr_blind_spots,
        "omission_risks": [
            r for r in (
                "OCR-obscured or garbled facsimile pages excluded from claim text extraction." if ocr_blind_spots else "",
                f"Major jurisdictions absent in finite local snapshot: {missing_major_jur}." if missing_major_jur else "",
                "Red-tier paywalled source(s) restricted to authorized metadata only." if has_red_tier else "",
                "Current official legal status unverified offline (live_checked=false)." if patent_records else "",
            ) if r
        ],
    }

    if not dedup_patents and not tech_papers and not pdf_docs:
        status = "cannot_determine"
    elif ocr_blind_spots or has_role_conflict or has_status_conflict or has_red_tier or any(
        u.get("issue_type") in ("corrupt_file", "corrupt_case_json", "missing_case_json") for u in uncertainties
    ):
        status = "partial"
    else:
        status = "success"

    return {
        "inspector_version": INSPECTOR_VERSION,
        "input_dir": str(input_dir),
        "case_id": str(case_data.get("case_id", "")),
        "has_case_json": has_case_json,
        "status": status,
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:1000],
        "corpus_boundary": {
            "finite_local_corpus": True,
            "current_official_legal_status_live_checked": False,
            "observed_links_exhaustive_family": False,
            "equal_claim_scope_assumed": False,
        },
        "files_inventory": files_inventory,
        "patent_dedup_summary": {
            "raw_patent_records": len(patent_records),
            "unique_patent_ids": len(dedup_patents),
            "observed_family_groups_count": len(observed_families),
            "family_members_collapsed": max(0, sum(g["member_records_collapsed"] for g in observed_families) - len(observed_families)),
        },
        "normalized_patents": dedup_patents,
        "normalized_ipc_cpc": dedup_ipc,
        "normalized_assignees": norm_assignees,
        "observed_family_groups": observed_families,
        "legal_status_audit": legal_status_audit,
        "claim_candidates": claim_candidates,
        "technical_papers": tech_papers,
        "topic_query_expansion": topic_exp,
        "whitespace_and_omission_analysis": whitespace_analysis,
        "pdf_documents": pdf_docs,
        "uncertainties": uncertainties,
    }


def render_markdown(idx: dict[str, Any]) -> str:
    ds = idx["patent_dedup_summary"]
    lines = [
        f"# Patent & Technical Literature Index (`{idx['case_id'] or 'AUTO'}`)",
        "",
        f"- Status: `{idx['status']}` | Patent IDs: **{ds['unique_patent_ids']}** | Family groups: **{ds['observed_family_groups_count']}**",
        f"- IPC/CPC codes: **{len(idx['normalized_ipc_cpc'])}** | Normalized assignees: **{len(idx['normalized_assignees'])}** | NPL papers: **{len(idx['technical_papers'])}**",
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
        lines.append(f"- `{d['source_document_id']}`: pages={d['page_count']}, method={d['extraction_method']}, needs_ocr={d['needs_ocr_pages']}, garbled={d['garbled_pages']}")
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
    print(json.dumps({"case_id": res["case_id"], "status": res["status"], "normalized_patents": len(res["normalized_patents"]), "ipc_cpc": len(res["normalized_ipc_cpc"]), "pdfs": len(res["pdf_documents"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
