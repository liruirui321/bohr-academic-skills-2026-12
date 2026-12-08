#!/usr/bin/env python3
"""Zero-dependency (Python 3.9+ stdlib) literature & bibliographic data cleaner for challenge-f4bca185."""

from __future__ import annotations

import argparse
import csv
import html
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

RULES_PATH = Path(__file__).resolve().parent.parent / "references" / "cleaning-rules.json"
_NT = r"[+-]?\d+(?:[., ]\d+)*(?:[eE][+-]?\d+)?"
PM_RE = re.compile(rf"^\s*({_NT})\s*(?:±|\+/-)\s*({_NT})\s*$")
RANGE_RE = re.compile(rf"^\s*(?:\[\s*({_NT})\s*,\s*({_NT})\s*\]|({_NT})\s*(?:[-–—~]|to|,\s+)\s*({_NT}))\s*$", re.I)
INEQ_RE = re.compile(rf"^\s*([<>≤≥]=?)\s*({_NT})\s*$")
NUM_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*$")
DOI_RE = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|doi\s*:\s*)?(10\.\d{4,9}/[^\s\"'<>]+)", re.I)
PMID_RE = re.compile(r"(?:https?://pubmed\.ncbi\.nlm\.nih\.gov/|pmid\s*[:#]?\s*)?(\d{5,10})/?$", re.I)
ARXIV_NEW_RE = re.compile(r"(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv\s*:\s*)?(\d{4}\.\d{4,5})(v\d+)?(?:\.pdf)?$", re.I)
ARXIV_OLD_RE = re.compile(r"(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv\s*:\s*)?([a-z-]+(?:\.[a-z-]+)?/\d{7})(v\d+)?(?:\.pdf)?$", re.I)
CP1252_MOJI = {"â€“": "–", "â€”": "—", "â€˜": "‘", "â€™": "’", "â€œ": "“", "â€\x9d": "”", "â€¢": "•", "Â°": "°", "Â±": "±", "Âµ": "µ"}
MOJIBAKE_HINT_RE = re.compile(r"(?:Ã[\x80-\xbf\u20ac\u201a\u0192\u201e\u2026\u2020\u2021\u02c6\u2030\u0160\u2039\u0152\u017d\u2018\u2019\u201c\u201d\u2022\u2013\u2014\u02dc\u2122\u0161\u203a\u0153\u017e\u0178]|â€|Â[°±µ])")
LATEX_MAP = [
    (re.compile(rf"(?:\{{\\{re.escape(a)}{k}\}}|\\{re.escape(a)}(?:{k}|\{{{k}\}}))"), v)
    for a, tbl in [('"', {"a": "ä", "o": "ö", "u": "ü", "A": "Ä", "O": "Ö", "U": "Ü"}), ("'", {"e": "é", "E": "É", "a": "á", "A": "Á", "i": "í", "o": "ó", "u": "ú", "c": "ć"}), ("`", {"e": "è", "a": "à"}), ("^", {"o": "ô", "e": "ê"}), ("~", {"n": "ñ", "a": "ã"})]
    for k, v in tbl.items()
] + [(re.compile(r"\{\\c\{c\}\}|\\c\{c\}|\\c c\b"), "ç"), (re.compile(r"\{\\v\{s\}\}|\\v\{s\}"), "š"), (re.compile(r"\{\\v\{c\}\}|\\v\{c\}"), "č"), (re.compile(r"\{\\v\{z\}\}|\\v\{z\}"), "ž"), (re.compile(r"\{\\aa\}|\\aa\b"), "å"), (re.compile(r"\{\\AA\}|\\AA\b"), "Å"), (re.compile(r"\{\\o\}|\\o\b"), "ø"), (re.compile(r"\{\\O\}|\\O\b"), "Ø"), (re.compile(r"\{\\ss\}|\\ss\b"), "ß"), (re.compile(r"\\&"), "&")]
_RIS_TAG = {"TY": "entry_type", "ID": "source_row_id", "TI": "title", "T1": "title", "JO": "journal", "JF": "journal", "T2": "journal", "JA": "journal", "PY": "year", "Y1": "year", "DO": "doi", "PM": "pmid", "AN": "pmid", "AB": "abstract", "VL": "volume", "SP": "pages"}


def _has_visible_files(d: Path) -> bool:
    try:
        return d.is_dir() and any(not p.name.startswith(".") for p in d.iterdir())
    except OSError:
        return False


def discover_input_dir(explicit: Path | str | None = None, case_json: Path | str | None = None) -> Path:
    """Resolve input dir across [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .], skipping empty/hidden-only implicit dirs."""
    if explicit is not None and str(explicit).strip() and Path(explicit).is_dir():
        return Path(explicit)
    if case_json is not None and str(case_json).strip():
        cp = Path(case_json)
        if cp.exists() and cp.parent.is_dir():
            return cp.parent
    for cand in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")):
        if _has_visible_files(cand):
            return cand
    return Path(explicit) if (explicit and str(explicit).strip()) else Path(".")


def fold_ascii(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c)).lower()


def norm_token(val: Any) -> str:
    return re.sub(r"\s+", " ", str(val or "")).strip().lower()


def normalize_unit_key(raw_unit: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\s*/\s*", "/", raw_unit.replace("μ", "µ").replace("⁻¹", "-1").replace("²", "2").strip().lower()))


def normalize_locale_number(raw_str: str) -> tuple[float | None, bool]:
    s = re.sub(r"(?<=\d) (?=\d{3}(?:\D|$))", "", raw_str.strip().replace("\u00a0", " "))
    orig = raw_str.strip().replace("\u00a0", " ")
    if re.match(r"^[+-]?\d{1,3}(?:\.\d{3})+,\d+$", s):
        s = s.replace(".", "").replace(",", ".")
    elif re.match(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$", s):
        s = s.replace(",", ".") if re.match(r"^[+-]?0,\d{3}$", s) else s.replace(",", "")
    elif re.match(r"^[+-]?\d+,\d+$", s):
        s = s.replace(",", ".")
    return (float(s), s != orig) if NUM_RE.match(s) else (None, False)


def clean_bib_text(raw: Any) -> tuple[str, list[str]]:
    if raw is None:
        return "", []
    s, applied = str(raw), []
    if s.startswith("\ufeff"):
        s = s.lstrip("\ufeff")
        applied.append("R030")
    before = s
    for bad, good in CP1252_MOJI.items():
        s = s.replace(bad, good)
    if MOJIBAKE_HINT_RE.search(s):
        for enc in ("latin-1", "cp1252"):
            try:
                if (rep := s.encode(enc).decode("utf-8")) != s:
                    s = rep
                    break
            except (UnicodeEncodeError, UnicodeDecodeError):
                pass
    if s != before and "R030" not in applied:
        applied.append("R030")
    before = s
    if "&" in s and ";" in s:
        s = html.unescape(s)
    for pat, repl in LATEX_MAP:
        s = pat.sub(repl, s)
    s = s.replace("{", "").replace("}", "") if ("\\" not in s and "{" in s and "}" in s) else re.sub(r"\{([^{}]+)\}", r"\1", s)
    if s != before:
        applied.append("R031")
    before = s
    s = re.sub(r"\s+([,.;:])", r"\1", re.sub(r"\s+", " ", s).strip()).strip(" \t\r\n")
    if s.endswith((",", ";")):
        s = s[:-1].strip()
    if s != before:
        applied.append("R032")
    return s, applied


def _norm_id(raw: Any, pat: re.Pattern[str], strip_chars: str = "", lower: bool = False) -> tuple[str | None, str]:
    s, _ = clean_bib_text(raw)
    if not s:
        return None, "missing"
    m = pat.match(s.rstrip(strip_chars) if strip_chars else s.strip())
    if not m:
        return None, "invalid"
    return (m.group(1).lower().rstrip(strip_chars) if lower else m.group(1)), "valid"


def normalize_arxiv(raw: Any) -> tuple[str | None, str | None, str]:
    s, _ = clean_bib_text(raw)
    if not s:
        return None, None, "missing"
    for pat in (ARXIV_NEW_RE, ARXIV_OLD_RE):
        if m := pat.match(s.strip()):
            return m.group(1).lower(), (m.group(2).lower() if m.group(2) else None), "valid"
    return None, None, "invalid"


def normalize_authors(raw: Any) -> tuple[list[str], str]:
    if raw is None:
        return [], ""
    if isinstance(raw, list):
        parts = [clean_bib_text(x)[0] for x in raw if clean_bib_text(x)[0]]
    else:
        s = clean_bib_text(raw)[0]
        if not s:
            return [], ""
        parts = [p.strip(" ,;") for p in (re.split(r"\s+and\s+", s, flags=re.I) if re.search(r"\s+and\s+", s, re.I) else (s.split(";") if ";" in s else [s])) if p.strip(" ,;")]
    canon = []
    for p in (re.sub(r"\s+", " ", x).strip() for x in parts):
        if not p:
            continue
        if "," in p:
            last, first = [x.strip() for x in p.split(",", 1)]
            canon.append(f"{last}, {first}" if first else last)
        else:
            toks = p.split()
            canon.append(f"{toks[-1]}, {' '.join(toks[:-1])}" if len(toks) >= 2 else p)
    return canon, (fold_ascii(canon[0].split(",", 1)[0].strip()) if canon else "")


def normalize_year(raw: Any, missing_tokens: set[str]) -> tuple[int | None, str]:
    if raw is None:
        return None, "missing"
    s = clean_bib_text(raw)[0]
    if s.lower() in missing_tokens:
        return None, "missing"
    m = re.match(r"^(1[4-9]\d{2}|20\d{2}|2100)(?:[a-z]|[/-]\d{1,2}(?:[/-]\d{1,2})?)?$", s, re.I)
    return (int(m.group(1)), "valid") if m else (None, "invalid")


def _scan_balanced(text: str, pos: int, open_ch: str, close_ch: str) -> tuple[str, int]:
    d, start, n = 1, pos, len(text)
    while pos < n and d > 0:
        d += (text[pos] == open_ch) - (text[pos] == close_ch)
        pos += 1
    return text[start : pos - 1], pos


def parse_bibtex(text: str, source_stem: str = "") -> list[dict[str, Any]]:
    text, entries, prefix, i, n = text.lstrip("\ufeff"), [], (f"{source_stem}-BIB" if source_stem else "BIB"), 0, len(text.lstrip("\ufeff"))
    while i < n and (at := text.find("@", i)) >= 0:
        if not (mh := re.match(r"@([A-Za-z]+)\s*([{(])", text[at:])):
            i = at + 1
            continue
        etype, och = mh.group(1).lower(), mh.group(2)
        body, i = _scan_balanced(text, at + mh.end(), och, "}" if och == "{" else ")")
        if etype in ("comment", "preamble", "string") or "," not in body:
            continue
        citekey, fstr = body.split(",", 1)
        rec: dict[str, Any] = {"source_row_id": citekey.strip() or f"{prefix}-{len(entries)+1:04d}", "entry_type": etype}
        fp, fn = 0, len(fstr)
        while fp < fn:
            while fp < fn and fstr[fp] in " \t\r\n,":
                fp += 1
            if not (mf := re.match(r"([A-Za-z0-9_-]+)\s*=\s*", fstr[fp:])):
                break
            fkey, fp = mf.group(1).lower(), fp + mf.end()
            if fp >= fn:
                break
            if fstr[fp] == "{":
                val, fp = _scan_balanced(fstr, fp + 1, "{", "}")
            elif fstr[fp] == '"':
                vs = fp = fp + 1
                while fp < fn and not (fstr[fp] == '"' and fstr[fp - 1] != "\\"):
                    fp += 1
                val, fp = fstr[vs:fp], fp + 1
            else:
                vs = fp
                while fp < fn and fstr[fp] not in ",\r\n":
                    fp += 1
                val = fstr[vs:fp]
            rec[fkey] = val.strip()
        entries.append(rec)
    return entries


def parse_ris(text: str, source_stem: str = "") -> list[dict[str, Any]]:
    records, cur, authors, last_tag = [], {}, [], ""
    prefix = f"{source_stem}-RIS" if source_stem else "RIS"

    def flush() -> None:
        nonlocal cur, authors, last_tag
        if cur:
            if authors:
                cur["authors"] = authors
            cur.setdefault("source_row_id", cur.get("id") or f"{prefix}-{len(records)+1:04d}")
            records.append(cur)
        cur, authors, last_tag = {}, [], ""

    for line in text.lstrip("\ufeff").splitlines():
        if m := re.match(r"^([A-Z0-9]{2})\s{1,2}-\s*(.*)$", line):
            tag, val = m.group(1), m.group(2).strip()
            last_tag = tag
            if tag == "ER":
                flush()
            elif tag in ("AU", "A1") and val:
                authors.append(val)
            elif tag == "EP" and cur.get("pages"):
                cur["pages"] = f"{cur['pages']}-{val}"
            elif tag == "UR" and "arxiv" in val.lower():
                cur.setdefault("arxiv_id", val)
            elif tag == "ID":
                cur["source_row_id"] = val
            elif tag in _RIS_TAG:
                cur.setdefault(_RIS_TAG[tag], val)
        elif line.strip() and last_tag in ("TI", "T1", "AB"):
            k = "title" if last_tag in ("TI", "T1") else "abstract"
            cur[k] = f"{cur.get(k, '')} {line.strip()}".strip()
    flush()
    return records


def parse_numeric_expression(raw: Any, missing_tokens: set[str]) -> dict[str, Any]:
    if raw is None or str(raw).strip().lower() in missing_tokens:
        return {"is_missing": True, "kind": "missing", "numeric": None, "locale_norm": False}
    s = str(raw).strip()
    num_s, loc_ch = normalize_locale_number(s)
    if num_s is not None:
        return {"is_missing": False, "kind": "scalar", "numeric": num_s, "comparator": "=", "locale_norm": loc_ch}
    if m := PM_RE.match(s):
        v, u = normalize_locale_number(m.group(1)), normalize_locale_number(m.group(2))
        if v[0] is not None and u[0] is not None:
            return {"is_missing": False, "kind": "plus_minus", "numeric": v[0], "uncertainty": u[0], "comparator": "=", "locale_norm": v[1] or u[1]}
    if m := RANGE_RE.match(s):
        s1, s2 = (m.group(1), m.group(2)) if m.group(1) is not None else (m.group(3), m.group(4))
        lo, hi = normalize_locale_number(s1), normalize_locale_number(s2)
        if lo[0] is not None and hi[0] is not None:
            return {"is_missing": False, "kind": "range", "range_low": lo[0], "range_high": hi[0], "numeric": (lo[0] + hi[0]) / 2.0, "comparator": "range", "locale_norm": lo[1] or hi[1]}
    if m := INEQ_RE.match(s):
        v = normalize_locale_number(m.group(2))
        if v[0] is not None:
            return {"is_missing": False, "kind": "inequality", "comparator": m.group(1), "numeric": v[0], "locale_norm": v[1]}
    return {"is_missing": False, "kind": "non_numeric", "numeric": None, "locale_norm": False}


def load_input_rows(input_dir: Path) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    case_path = input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8-sig")) if case_path.exists() else {}
    rows, inventory, unreadable = [], [], []

    def add_rows(items: list[dict[str, Any]], src: str, bom: bool = False) -> None:
        rows.extend({"__source_file": src, "__had_bom": bom, **x} for x in items if isinstance(x, dict))

    for key in ("records", "extracted_records", "rows", "data", "entries"):
        if isinstance(case_data.get(key), list):
            add_rows(case_data[key], "case.json")

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.startswith("."):
            continue
        rel, sz = p.relative_to(input_dir).as_posix(), p.stat().st_size
        inventory.append({"path": rel, "bytes": sz})
        if rel in ("case.json", "task.md"):
            continue
        if sz == 0:
            unreadable.append({"path": rel, "reason": "empty_file"})
            continue
        ext, raw_bytes = p.suffix.lower(), p.read_bytes()
        has_bom, txt = raw_bytes.startswith(b"\xef\xbb\xbf"), raw_bytes.decode("utf-8-sig", errors="replace")
        stem = re.sub(r"[^A-Za-z0-9_-]+", "_", rel.rsplit(".", 1)[0]).strip("_")
        if ext in (".bib", ".ris"):
            parsed = parse_bibtex(txt, stem) if ext == ".bib" else parse_ris(txt, stem)
            if not parsed:
                unreadable.append({"path": rel, "reason": f"unparseable_or_empty_{ext[1:]}"})
            add_rows(parsed, rel, has_bom)
        elif ext in (".csv", ".tsv"):
            with p.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
                reader = csv.DictReader(fh, delimiter="\t" if ext == ".tsv" else ",")
                if not reader.fieldnames:
                    unreadable.append({"path": rel, "reason": "missing_csv_header"})
                else:
                    add_rows([dict(r) for r in reader], rel, has_bom)
        elif ext == ".json":
            try:
                obj = json.loads(txt)
            except json.JSONDecodeError as exc:
                unreadable.append({"path": rel, "reason": f"corrupt_json: {exc}"})
                continue
            if isinstance(obj, list):
                add_rows(obj, rel, has_bom)
            elif isinstance(obj, dict):
                for key in ("records", "rows", "data", "entries"):
                    if isinstance(obj.get(key), list):
                        add_rows(obj[key], rel, has_bom)
        elif ext == ".jsonl":
            for ln_no, ln in enumerate(txt.splitlines(), start=1):
                if ln.strip():
                    try:
                        if isinstance((obj := json.loads(ln)), dict):
                            add_rows([obj], rel, has_bom)
                    except json.JSONDecodeError:
                        unreadable.append({"path": f"{rel}#L{ln_no}", "reason": "corrupt_jsonl_line"})
        elif ext == ".pdf":
            unreadable.append({"path": rel, "reason": "unreadable_or_encrypted_pdf" if (not raw_bytes.startswith(b"%PDF") or b"/Encrypt" in raw_bytes) else "pdf_requires_text_or_ocr_inspection"})
    return case_data, rows, inventory, unreadable


def _hybrid_meas_match(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if a.get("record_kind") != "hybrid" and b.get("record_kind") != "hybrid":
        return True
    return all(a.get(k) == b.get(k) for k in ("entity_canonical", "metric_canonical", "condition_signature", "normalized_value", "normalized_unit")) and str(a.get("raw_value")) == str(b.get("raw_value"))


def clean_dataset(input_dir: Path, conflict_tol: float = 0.05) -> dict[str, Any]:
    rules = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    alias_lookup = {al.strip().lower(): canon for canon, aliases in rules["field_aliases"].items() for al in aliases}
    missing_tokens = {t.lower() for t in rules["missing_tokens"]}
    unit_idx = {normalize_unit_key(uk): (dim, spec["canonical"], ur) for dim, spec in rules["unit_conversions"].items() for uk, ur in spec["units"].items()}
    case_data, raw_rows, inventory, unreadable_files = load_input_rows(input_dir)
    unmapped_cols, change_log, pending_review, standardized_rows = set(), [], [], []
    uncertainties = [{"issue_type": "unreadable_input_file", "description": f"Input file {uf['path']} could not be cleanly parsed ({uf['reason']}).", "manual_review_target": uf["path"]} for uf in unreadable_files]

    def _log(rid: str, fld: str, rule_id: str, before: Any, after: Any, formula: str = "") -> None:
        entry = {"source_row_id": rid, "field": fld, "rule_id": rule_id, "before": before, "after": after}
        if formula:
            entry["formula"] = formula
        change_log.append(entry)

    def _flag(issue: str, rid: str, raw_key: str, raw_val: Any, reason: str, desc: str, add_unc: bool = True) -> None:
        pending_review.append({"issue_type": issue, "source_row_id": rid, raw_key: raw_val, "reason": reason})
        if add_unc:
            uncertainties.append({"issue_type": issue, "source_row_id": rid, "description": desc, "manual_review_target": f"row:{rid}"})

    for r_idx, raw_r in enumerate(raw_rows, start=1):
        mapped, extra = {}, {}
        for k, v in raw_r.items():
            if k is None:
                unmapped_cols.add("__csv_overflow")
                extra["__csv_overflow"] = v
            elif not k.startswith("__"):
                if ck := alias_lookup.get(k.strip().lower()):
                    if ck not in mapped or (mapped[ck] in ("", None) and v not in ("", None)):
                        mapped[ck] = v
                else:
                    unmapped_cols.add(k)
                    extra[k] = v

        row_id = str(mapped.get("source_row_id") or f"ROW-{r_idx:04d}")
        source_doc = str(mapped.get("source_doc") or raw_r.get("__source_file") or "unknown_source")
        if raw_r.get("__had_bom"):
            _log(row_id, "file_encoding", "R030", "utf-8-bom", "utf-8", "strip_utf8_bom")
        if "\ufffd" in json.dumps(raw_r, ensure_ascii=False):
            uncertainties.append({"issue_type": "encoding_artifact", "source_row_id": row_id, "description": f"Row {row_id} contains unrecoverable Unicode replacement character (\\ufffd).", "manual_review_target": f"row:{row_id}"})

        has_bib = any(mapped.get(f) not in (None, "") for f in ("title", "authors", "doi", "pmid", "arxiv_id", "journal"))
        has_meas = any(mapped.get(f) not in (None, "") for f in ("entity", "metric", "value", "unit"))
        record_kind = "hybrid" if (has_bib and has_meas) else ("bibliographic" if has_bib else "measurement")
        bib_meta, bib_converted = {}, False
        if has_bib:
            title_clean, t_rules = clean_bib_text(mapped.get("title"))
            journal_clean, j_rules = clean_bib_text(mapped.get("journal"))
            for tr in t_rules:
                bib_converted = True
                _log(row_id, "title", tr, mapped.get("title"), title_clean)
            for jr in j_rules:
                bib_converted = True
                _log(row_id, "journal", jr, mapped.get("journal"), journal_clean)
            authors_canon, first_surname = normalize_authors(mapped.get("authors"))
            if mapped.get("authors") and authors_canon:
                bib_converted = True
                _log(row_id, "authors", "R043", mapped.get("authors"), authors_canon)
            doi_c, doi_s = _norm_id(mapped.get("doi"), DOI_RE, ".,; ", lower=True)
            pmid_c, pmid_s = _norm_id(mapped.get("pmid"), PMID_RE)
            arxiv_c, arxiv_v, arxiv_s = normalize_arxiv(mapped.get("arxiv_id"))
            yr_c, yr_s = normalize_year(mapped.get("year"), missing_tokens)
            for fld, rc_id, iss, rkey, rv, cv, st, add_u in (
                ("doi", "R040", "invalid_doi", "raw_doi", mapped.get("doi"), doi_c, doi_s, True),
                ("pmid", "R041", "invalid_pmid", "raw_pmid", mapped.get("pmid"), pmid_c, pmid_s, True),
                ("arxiv_id", "R042", "invalid_arxiv", "raw_arxiv", mapped.get("arxiv_id"), arxiv_c, arxiv_s, False),
                ("year", "R044", "invalid_year", "raw_year", mapped.get("year"), yr_c, yr_s, True),
            ):
                if st == "valid" and str(cv) != str(rv or "").strip():
                    bib_converted = True
                    _log(row_id, fld, rc_id, rv, cv)
                elif st == "invalid":
                    _flag(iss, row_id, rkey, rv, f"Invalid {fld}; left null without fabrication.", f"Invalid {fld} {rv!r} on {row_id}; kept null.", add_unc=add_u)
            bib_meta = {
                "title_raw": mapped.get("title"), "title_clean": title_clean,
                "title_norm": re.sub(r"[^a-z0-9]+", " ", fold_ascii(title_clean)).strip(),
                "authors_raw": mapped.get("authors"), "authors_canonical": authors_canon, "first_author_surname": first_surname,
                "journal_raw": mapped.get("journal"), "journal_canonical": journal_clean,
                "year_raw": mapped.get("year"), "year_clean": yr_c,
                "doi_raw": mapped.get("doi"), "doi_canonical": doi_c, "pmid_raw": mapped.get("pmid"), "pmid_canonical": pmid_c,
                "arxiv_raw": mapped.get("arxiv_id"), "arxiv_canonical": arxiv_c, "arxiv_version": arxiv_v,
                "volume": clean_bib_text(mapped.get("volume"))[0] or None,
                "pages": clean_bib_text(mapped.get("pages"))[0] or None,
                "abstract": clean_bib_text(mapped.get("abstract"))[0] or None,
            }

        entity_raw, metric_raw = str(mapped.get("entity") or ""), str(mapped.get("metric") or "")
        cond_parts = [f"{ck}={norm_token(mapped[ck])}" for ck in ("temperature", "pressure", "condition") if mapped.get(ck) not in (None, "")]
        cond_parts.extend(f"{ek.strip().lower()}={norm_token(ev)}" for ek, ev in extra.items() if ek.strip().lower() in ("ph", "solvent", "sample_id") and ev not in (None, ""))
        condition_sig = "|".join(cond_parts) if cond_parts else ("bibliographic_record" if record_kind == "bibliographic" else "unspecified_condition")

        raw_val, raw_unit = mapped.get("value"), mapped.get("unit")
        raw_unit_str = str(raw_unit).strip() if raw_unit is not None else ""
        norm_val, norm_unit = None, None
        if record_kind == "bibliographic" and raw_val is None:
            parsed_v = {"is_missing": False, "kind": "bibliographic_only", "numeric": None}
            conv_status = "converted" if bib_converted else "already_canonical"
        else:
            parsed_v = parse_numeric_expression(raw_val, missing_tokens)
            if parsed_v.get("locale_norm"):
                _log(row_id, "numeric_format", "R007", raw_val, parsed_v["numeric"], "locale_numeric_normalization")
            if parsed_v["is_missing"]:
                conv_status = "missing"
            elif parsed_v["kind"] == "non_numeric":
                conv_status = "non_numeric"
                _flag("non_numeric_value", row_id, "raw_value", raw_val, "Value could not be parsed as scalar, +/-, range, or inequality.", "", add_unc=False)
            elif (uk := normalize_unit_key(raw_unit_str)) in unit_idx:
                _dim, canon_u, u_rule = unit_idx[uk]
                norm_val, norm_unit = round(float(parsed_v["numeric"]) * u_rule["scale"] + u_rule["offset"], 6), canon_u
                conv_status = "already_canonical" if (u_rule["scale"] == 1.0 and u_rule["offset"] == 0.0 and raw_unit_str == canon_u) else "converted"
                if conv_status == "converted" or parsed_v["kind"] != "scalar":
                    _log(row_id, "value_unit", "R010" if conv_status == "converted" else "R008", {"value": raw_val, "unit": raw_unit_str}, {"value": norm_val, "unit": norm_unit}, u_rule["formula"])
            else:
                conv_status = "unknown_unit"
                _flag("unknown_unit", row_id, "raw_unit", raw_unit_str, f"Unit {raw_unit_str!r} is unrecognized or unmapped; left unconverted.", f"Row {row_id} has unrecognized unit {raw_unit_str!r}; normalized_value kept null.")
                pending_review[-1]["raw_value"] = raw_val

        rec_out = {
            "source_row_id": row_id, "source_doc": source_doc, "page": mapped.get("page"), "table_id": str(mapped.get("table_id") or ""),
            "record_kind": record_kind, "entity_raw": entity_raw, "entity_canonical": norm_token(entity_raw).replace(" ", "_"),
            "metric_raw": metric_raw, "metric_canonical": norm_token(metric_raw).replace(" ", "_"), "condition_signature": condition_sig,
            "raw_value": raw_val, "raw_unit": raw_unit_str if raw_unit is not None else None, "parsed_kind": parsed_v["kind"],
            "normalized_value": norm_val, "normalized_unit": norm_unit, "conversion_status": conv_status, "extra_fields": extra,
        }
        rec_out.update(bib_meta)
        standardized_rows.append(rec_out)

    dedup_seen, bib_norm_idx = {}, {}
    id_indices: dict[str, dict[str, dict[str, Any]]] = {"doi_canonical": {}, "pmid_canonical": {}, "arxiv_canonical": {}}
    cleaned_records, merged_duplicates = [], []
    exact_dups_removed = norm_dups_removed = 0

    def merge_completeness(kept: dict[str, Any], incoming: dict[str, Any], tier: str, rule_id: str) -> None:
        filled = []
        for fld in ("doi_canonical", "pmid_canonical", "arxiv_canonical", "journal_canonical", "year_clean", "volume", "pages", "abstract", "title_clean"):
            iv, kv = incoming.get(fld), kept.get(fld)
            if (not kv and iv) or (fld in ("abstract", "title_clean") and kv and iv and len(str(iv).strip()) > len(str(kv).strip()) + 10):
                kept[fld] = iv
                filled.append(fld)
        if not kept.get("authors_canonical") and incoming.get("authors_canonical"):
            kept["authors_canonical"], kept["first_author_surname"] = incoming["authors_canonical"], incoming.get("first_author_surname", "")
            filled.append("authors_canonical")
        for ik, idx_map in id_indices.items():
            if incoming.get(ik) and incoming[ik] not in idx_map:
                idx_map[incoming[ik]] = kept
        kept.setdefault("merged_from_ids", [kept["source_row_id"]]).append(incoming["source_row_id"])
        merged_duplicates.append({"dropped_source_row_id": incoming["source_row_id"], "kept_source_row_id": kept["source_row_id"], "rule_id": rule_id, "dedup_tier": tier, "merged_fields_filled": filled, "condition_signature": incoming["condition_signature"], "source_doc": incoming["source_doc"], "reason": f"Matched via {tier}; merged {filled} into {kept['source_row_id']}."})
        _log(incoming["source_row_id"], "record_merge", rule_id, incoming["source_row_id"], kept["source_row_id"], f"{tier}_completeness_merge")

    for rec in standardized_rows:
        if rec["record_kind"] in ("bibliographic", "hybrid"):
            doi_c, pmid_c, arxiv_c = rec.get("doi_canonical"), rec.get("pmid_canonical"), rec.get("arxiv_canonical")
            t_norm, f_auth, yr = rec.get("title_norm", ""), rec.get("first_author_surname", ""), rec.get("year_clean")
            matched_kept, tier, rule_id, is_exact = None, "", "", True
            for ik, val, tname in (("doi_canonical", doi_c, "exact_doi"), ("pmid_canonical", pmid_c, "exact_pmid"), ("arxiv_canonical", arxiv_c, "exact_arxiv")):
                if val and val in id_indices[ik] and _hybrid_meas_match(id_indices[ik][val], rec):
                    matched_kept, tier, rule_id = id_indices[ik][val], tname, "R050"
                    break
            if matched_kept is None and t_norm and isinstance(yr, int) and (t_norm, f_auth, yr) in bib_norm_idx:
                cand = bib_norm_idx[(t_norm, f_auth, yr)]
                if (doi_c and cand.get("doi_canonical") and doi_c != cand["doi_canonical"]) or (pmid_c and cand.get("pmid_canonical") and pmid_c != cand["pmid_canonical"]):
                    pending_review.append({"issue_type": "identifier_conflict", "row_ids": [cand["source_row_id"], rec["source_row_id"]], "reason": "Matched normalized title/author/year but carry conflicting DOIs/PMIDs; kept separate."})
                    uncertainties.append({"issue_type": "identifier_conflict", "description": f"Rows {cand['source_row_id']} and {rec['source_row_id']} share title/author/year but have conflicting identifiers.", "manual_review_target": f"{cand['source_row_id']},{rec['source_row_id']}"})
                elif _hybrid_meas_match(cand, rec):
                    matched_kept = cand
                    is_exact = rec.get("title_raw") == cand.get("title_raw") and rec.get("authors_canonical") == cand.get("authors_canonical") and rec.get("journal_canonical") == cand.get("journal_canonical")
                    tier, rule_id = ("exact_bib", "R050") if is_exact else ("normalized_title_first_author_year", "R051")
            if matched_kept is not None:
                exact_dups_removed += int(is_exact)
                norm_dups_removed += int(not is_exact)
                merge_completeness(matched_kept, rec, tier, rule_id)
            else:
                cleaned_records.append(rec)
                for ik, val in (("doi_canonical", doi_c), ("pmid_canonical", pmid_c), ("arxiv_canonical", arxiv_c)):
                    if val:
                        id_indices[ik][val] = rec
                if t_norm and isinstance(yr, int):
                    bib_norm_idx[(t_norm, f_auth, yr)] = rec
        else:
            dup_key = (norm_token(rec["source_doc"]), rec["entity_canonical"], rec["metric_canonical"], rec["condition_signature"], rec["normalized_value"], rec["normalized_unit"], str(rec["raw_value"]))
            if dup_key in dedup_seen:
                kept = dedup_seen[dup_key]
                exact_dups_removed += 1
                merged_duplicates.append({"dropped_source_row_id": rec["source_row_id"], "kept_source_row_id": kept["source_row_id"], "rule_id": "R020", "dedup_tier": "exact_measurement_row", "condition_signature": rec["condition_signature"], "source_doc": rec["source_doc"], "reason": "Identical source_doc, entity, metric, condition_signature, and value."})
                _log(rec["source_row_id"], "record_merge", "R020", rec["source_row_id"], kept["source_row_id"], "exact_context_and_source_duplicate_merge")
            else:
                dedup_seen[dup_key] = rec
                cleaned_records.append(rec)

    groups: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    dim_check: dict[tuple[str, str, str], set[str]] = {}
    for rec in cleaned_records:
        if rec["normalized_value"] is not None:
            groups.setdefault((rec["entity_canonical"], rec["metric_canonical"], rec["condition_signature"], str(rec["normalized_unit"])), []).append(rec)
            dim_check.setdefault((rec["entity_canonical"], rec["metric_canonical"], rec["condition_signature"]), set()).add(str(rec["normalized_unit"]))
    for gk3, units_seen in dim_check.items():
        if len(units_seen) > 1:
            pending_review.append({"issue_type": "unit_dimension_mismatch", "entity_canonical": gk3[0], "metric_canonical": gk3[1], "condition_signature": gk3[2], "units": sorted(units_seen), "reason": "Incompatible canonical unit dimensions under matched condition."})
            uncertainties.append({"issue_type": "unit_dimension_mismatch", "description": f"Incompatible canonical unit dimensions for {gk3}: {sorted(units_seen)}.", "manual_review_target": gk3[0]})

    conflict_count = 0
    for gk, grp in groups.items():
        if len(grp) < 2:
            continue
        vals = [float(x["normalized_value"]) for x in grp]
        v_min, v_max = min(vals), max(vals)
        if (v_max - v_min) / max(abs(v_max), abs(v_min), 1e-12) > conflict_tol:
            conflict_count += 1
            row_ids = [x["source_row_id"] for x in grp]
            pending_review.append({"issue_type": "scientific_conflict", "row_ids": row_ids, "entity_canonical": gk[0], "metric_canonical": gk[1], "condition_signature": gk[2], "normalized_unit": gk[3], "values": vals, "source_docs": sorted({x["source_doc"] for x in grp}), "distinction": "deterministic_unit_conversion_complete; divergence_is_genuine_scientific_conflict", "reason": "Conflicting values under identical condition_signature after deterministic unit conversion; preserved separately."})
            uncertainties.append({"issue_type": "scientific_conflict", "description": f"Genuine scientific conflict (post unit-conversion) across rows {row_ids} for {gk[:3]}: values={vals} {gk[3]}.", "manual_review_target": ",".join(row_ids)})

    raw_count, unique_count = len(standardized_rows), len(cleaned_records)
    unknown_u_count = sum(1 for r in cleaned_records if r["conversion_status"] == "unknown_unit")
    missing_v_count = sum(1 for r in cleaned_records if r["conversion_status"] == "missing")
    non_num_count = sum(1 for r in cleaned_records if r["conversion_status"] == "non_numeric")
    reconciled = (raw_count - exact_dups_removed - norm_dups_removed == unique_count)
    blocking = bool(unreadable_files) or unknown_u_count > 0 or conflict_count > 0 or non_num_count > 0 or any(u.get("issue_type") in ("encoding_artifact", "invalid_doi", "invalid_pmid", "invalid_year", "identifier_conflict", "unit_dimension_mismatch") for u in uncertainties)
    status = "cannot_determine" if unique_count == 0 else ("partial" if blocking else "success")

    return {
        "case_id": str(case_data.get("case_id", "")), "status": status,
        "status_reason": f"Ingested {raw_count} record(s), removed {exact_dups_removed} exact and {norm_dups_removed} normalized duplicate(s) -> {unique_count} unique record(s) (reconciled={reconciled}); conflicts={conflict_count}, unknown_units={unknown_u_count}.",
        "output_contract": case_data.get("output_contract", {}), "files_inventory": inventory, "unreadable_files": unreadable_files,
        "summary_stats": {"input_row_count": raw_count, "output_row_count": unique_count, "merged_duplicate_count": len(merged_duplicates), "exact_duplicates_removed": exact_dups_removed, "normalized_duplicates_removed": norm_dups_removed, "unknown_unit_count": unknown_u_count, "missing_value_count": missing_v_count, "scientific_conflict_count": conflict_count},
        "count_reconciliation": {"raw_records": raw_count, "exact_duplicates_removed": exact_dups_removed, "normalized_duplicates_removed": norm_dups_removed, "unique_records": unique_count, "reconciled": reconciled},
        "cleaned_records": cleaned_records, "merged_duplicates": merged_duplicates, "change_log": change_log, "pending_review": pending_review,
        "unmapped_columns": sorted(unmapped_cols),
        "evidence": [{"element_id": f"EV-{i+1}", "source_document_id": r["source_doc"], "locator": r["source_row_id"], "verbatim_excerpt": str(r.get("title_raw") or r.get("entity_raw") or r.get("source_row_id"))[:160]} for i, r in enumerate(cleaned_records[:6])],
        "uncertainties": uncertainties,
    }


def build_result(bundle: dict[str, Any], case_data: dict[str, Any] | None = None) -> dict[str, Any]:
    cd = case_data or {}
    status = bundle.get("status", "success")
    return {
        "case_id": str(cd.get("case_id") or bundle.get("case_id") or ""),
        "status": status if status in ("success", "partial", "cannot_determine", "failed") else "success",
        "status_reason": bundle.get("status_reason") or "Cleaned and standardized literature records.",
        "result": {k: bundle.get(k, [] if k != "summary_stats" and k != "count_reconciliation" else {}) for k in ("summary_stats", "count_reconciliation", "cleaned_records", "merged_duplicates", "change_log", "pending_review", "unmapped_columns")},
        "evidence": bundle.get("evidence", []),
        "uncertainties": bundle.get("uncertainties", []),
    }


def write_csv(records: list[dict[str, Any]], csv_path: Path) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["source_row_id", "source_doc", "page", "table_id", "entity_canonical", "metric_canonical", "condition_signature", "raw_value", "raw_unit", "normalized_value", "normalized_unit", "conversion_status"]
    if any(r.get("record_kind") in ("bibliographic", "hybrid") for r in records):
        fields.extend(["title_clean", "authors_canonical", "journal_canonical", "year_clean", "doi_canonical", "pmid_canonical", "arxiv_canonical"])
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for r in records:
            row = {k: r.get(k) for k in fields}
            if isinstance(row.get("authors_canonical"), list):
                row["authors_canonical"] = "; ".join(row["authors_canonical"])
            writer.writerow(row)


def main() -> int:
    parser = argparse.ArgumentParser(description="Clean and standardize literature & bibliographic records with provenance.")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--out-json", default="/app/work/cleaned_bundle.json")
    parser.add_argument("--out-csv", default="/app/output/cleaned_data.csv")
    parser.add_argument("--out-result", default="")
    parser.add_argument("--md-out", default="")
    parser.add_argument("--conflict-tol", type=float, default=0.05)
    args = parser.parse_args()

    in_dir = discover_input_dir(args.input_dir or None, args.case_json or None)
    bundle = clean_dataset(in_dir, conflict_tol=args.conflict_tol)
    Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_json).write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    write_csv(bundle["cleaned_records"], Path(args.out_csv))
    if args.out_result:
        case_p = Path(args.case_json) if args.case_json else (in_dir / "case.json")
        case_data = json.loads(case_p.read_text(encoding="utf-8-sig")) if case_p.exists() else {}
        Path(args.out_result).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_result).write_text(json.dumps(build_result(bundle, case_data), ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        s, rc = bundle["summary_stats"], bundle["count_reconciliation"]
        Path(args.md_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.md_out).write_text(f"# Literature Cleaning Report (`{bundle['case_id']}`)\n- Status: `{bundle['status']}` | Reconciled: `{rc['reconciled']}` (`{rc['raw_records']} - {rc['exact_duplicates_removed']} - {rc['normalized_duplicates_removed']} == {rc['unique_records']}`)\n- Unknown units: **{s['unknown_unit_count']}** | Missing preserved: **{s['missing_value_count']}** | Conflicts: **{s['scientific_conflict_count']}**\n", encoding="utf-8")
    print(json.dumps({"case_id": bundle["case_id"], "status": bundle["status"], "summary_stats": bundle["summary_stats"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
