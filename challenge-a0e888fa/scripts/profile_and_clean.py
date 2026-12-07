#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) workorder-driven data cleaner and quality auditor
for challenge-a0e888fa (Scientific Data Cleaning & Processing).

Reads /input (case.json, task.md, data dictionary, unit/QC rules, cleaning workorder,
CSV/TSV/JSON/SQLite tables), records immutable raw SHA-256 snapshots, repairs storage/
encoding faults (BOM, gb18030/latin-1, invisible chars, full-width digits, unicode minus,
European decimals vs comma thousands, delimiter shifts), classifies missing_unreported /
below_lod / invalid_or_corrupt / true_zero WITHOUT unauthorized mean/zero imputation,
disambiguates date formats safely, deduplicates on normalized primary keys, executes
reversible unit conversions, writes cleaned CSVs, and emits a 100%-reconciled
field-level quality audit JSON + Markdown report.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import hashlib
import json
import math
import re
import sqlite3
from pathlib import Path
from typing import Any

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-999", "-999.0", "-9999", "-9999.0", "missing", "--"}
NUMERIC_SENTINELS = {-999.0, -9999.0}
BELOW_LOD_TOKENS = {"nd", "n.d.", "<lod", "bdl", "<dl"}
BELOW_LOD_RE = re.compile(r"^<\s*\d+(?:[.,]\d+)?$")

FULLWIDTH_TRANS = str.maketrans("０１２３４５６７８９．，－％＋／", "0123456789.,-%+/")

BASE_UNIT_FACTORS: dict[tuple[str, str], float] = {
    ("ug/l", "mg/l"): 0.001,
    ("ug/ml", "mg/l"): 1.0,
    ("mg/dl", "mg/l"): 10.0,
    ("mg/dl", "g/l"): 0.01,
    ("mg/ml", "mg/l"): 1000.0,
    ("g/l", "mg/l"): 1000.0,
    ("ng/ml", "ug/l"): 1.0,
    ("ng/ml", "mg/l"): 0.001,
    ("mmol/l", "umol/l"): 1000.0,
    ("mg/kg", "ug/g"): 1.0,
    ("ppm", "mg/l"): 1.0,
    ("ppb", "ug/l"): 1.0,
    ("%", "fraction"): 0.01,
    ("percent", "fraction"): 0.01,
    ("%", "ratio"): 0.01,
    ("%", "ppm"): 10000.0,
    ("cm", "mm"): 10.0,
    ("m", "mm"): 1000.0,
    ("um", "mm"): 0.001,
    ("kg", "g"): 1000.0,
    ("g", "mg"): 1000.0,
    ("mg", "ug"): 1000.0,
    ("l", "ml"): 1000.0,
    ("ml", "ul"): 1000.0,
    ("kpa", "pa"): 1000.0,
    ("mpa", "kpa"): 1000.0,
    ("hr", "min"): 60.0,
    ("h", "min"): 60.0,
    ("min", "s"): 60.0,
}

# Automatically register exact inverse factors
UNIT_FACTORS: dict[tuple[str, str], float] = dict(BASE_UNIT_FACTORS)
for (u_src, u_dst), fac in list(BASE_UNIT_FACTORS.items()):
    if (u_dst, u_src) not in UNIT_FACTORS and fac != 0.0:
        UNIT_FACTORS[(u_dst, u_src)] = round(1.0 / fac, 12)

AFFINE_UNITS: dict[tuple[str, str], tuple[float, float]] = {
    ("c", "k"): (1.0, 273.15),
    ("k", "c"): (1.0, -273.15),
    ("c", "f"): (1.8, 32.0),
    ("f", "c"): (5.0 / 9.0, -32.0 * 5.0 / 9.0),
}

MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def repair_unicode(s: str) -> str:
    cleaned = (
        s.replace("\ufeff", "")
        .replace("\u200b", "")
        .replace("\u200c", "")
        .replace("\u200d", "")
        .replace("\u2060", "")
        .replace("\u2212", "-")
        .replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\uff0d", "-")
        .replace("\u00a0", " ")
        .replace("\u3000", " ")
    )
    return cleaned.strip()


def repair_numeric_unicode(s: str) -> str:
    return repair_unicode(s).translate(FULLWIDTH_TRANS)


def canonical_unit(unit: str) -> str:
    u = repair_numeric_unicode(unit).lower().replace("°", "").replace("\u00b5", "u").replace("\u03bc", "u")
    if u in ("degc", "celsius"):
        return "c"
    if u in ("degf", "fahrenheit"):
        return "f"
    if u in ("kelvin",):
        return "k"
    return u


def sniff_decode(raw: bytes) -> tuple[str, str, bool]:
    had_bom = raw.startswith(b"\xef\xbb\xbf")
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            txt = raw.decode(enc)
            return txt, enc, had_bom
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace", had_bom


def detect_delimiter(header_line: str, default_delim: str) -> str:
    counts = {d: header_line.count(d) for d in (",", "\t", ";")}
    best = max(counts.items(), key=lambda kv: kv[1])
    return best[0] if best[1] > 0 else default_delim


def norm_key(val: str) -> str:
    return re.sub(r"[\s_\-]+", "", repair_unicode(val).lower())


def load_sentinel_rules(input_dir: Path, case_data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rules: dict[str, dict[str, Any]] = {}
    raw_rules = case_data.get("sentinel_and_unit_rules") or case_data.get("field_rules") or {}
    if isinstance(raw_rules, dict):
        for k, v in raw_rules.items():
            if isinstance(v, dict):
                rules[str(k)] = dict(v)
    for fname in ("sentinel-and-unit-rules.json", "sentinel_rules.json"):
        p = input_dir / fname
        if p.exists():
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
                fields = obj.get("fields", obj) if isinstance(obj, dict) else {}
                if isinstance(fields, dict):
                    for k, v in fields.items():
                        if isinstance(v, dict):
                            rules[str(k)] = {**rules.get(str(k), {}), **v}
            except json.JSONDecodeError:
                pass
    return rules


def infer_decimal_hint(values: list[str], fspec: dict[str, Any], frule: dict[str, Any]) -> str:
    explicit = str(fspec.get("decimal_separator") or frule.get("decimal_separator") or "").strip()
    if explicit in (",", "."):
        return "comma" if explicit == "," else "dot"
    eu_hits = 0
    us_hits = 0
    for v in values:
        s = repair_numeric_unicode(v)
        m = re.match(r"^([+-]?[\d.,]+)", s)
        if not m:
            continue
        tok = m.group(1)
        if (
            re.match(r"^[+-]?\d{1,3}(?:\.\d{3})+,\d+$", tok)
            or re.match(r"^[+-]?0,\d+$", tok)
            or re.match(r"^[+-]?\d+,(?:\d{1,2}|\d{4,})$", tok)
        ):
            eu_hits += 1
        elif re.match(r"^[+-]?\d{1,3}(?:,\d{3})+\.\d+$", tok) or re.match(r"^[+-]?\d+\.\d{1,2}$", tok):
            us_hits += 1
    if eu_hits > us_hits:
        return "comma"
    if us_hits > eu_hits:
        return "dot"
    return "auto"


def _normalize_number_token(num_tok: str, decimal_hint: str = "auto") -> tuple[str, bool]:
    """Return (ascii_float_str, was_european_decimal)."""
    if "," not in num_tok:
        return num_tok, False
    # Case 0: Scientific notation with decimal comma e.g. 1,25e-3
    if re.match(r"^[+-]?\d+,\d+[eE][+-]?\d+$", num_tok):
        return num_tok.replace(",", "."), True
    # Case 1: European thousands '.' + decimal ',' e.g. 1.250,50
    if re.match(r"^[+-]?\d{1,3}(?:\.\d{3})+,\d+$", num_tok):
        return num_tok.replace(".", "").replace(",", "."), True
    # Case 2: US thousands ',' + decimal '.' e.g. 1,250.50
    if "." in num_tok:
        return num_tok.replace(",", ""), False
    # Only comma present, no dot:
    # Leading zero like 0,123 or 1 or 2 or >=4 decimal digits like 12,5 / 0,025 / 12,3456 -> European decimal
    if re.match(r"^[+-]?0,\d+$", num_tok) or re.match(r"^[+-]?\d+,(?:\d{1,2}|\d{4,})$", num_tok):
        return num_tok.replace(",", "."), True
    # Multiple comma groups like 1,250,000 -> US thousands
    if re.match(r"^[+-]?\d{1,3}(?:,\d{3}){2,}$", num_tok):
        return num_tok.replace(",", ""), False
    # Exactly 3 digits after single comma, e.g. 1,250 -> check column decimal_hint
    if re.match(r"^[+-]?\d{1,3},\d{3}$", num_tok):
        if decimal_hint == "comma":
            return num_tok.replace(",", "."), True
        return num_tok.replace(",", ""), False
    # Fallback: single comma with non-thousand grouping
    return num_tok.replace(",", "."), True


def parse_numeric_with_inline_unit(
    raw_val: str,
    field_rule: dict[str, Any] | None = None,
    decimal_hint: str = "auto",
) -> tuple[str, float | None, str, bool]:
    """Return (kind, value, inline_unit, is_european_decimal)."""
    s = repair_numeric_unicode(raw_val)
    low = s.lower()
    rule = field_rule or {}
    fld_missing = {str(x).lower() for x in rule.get("missing_tokens", [])}
    fld_lod = {str(x).lower() for x in rule.get("below_lod_tokens", [])}
    preserve_neg = bool(rule.get("preserve_negative_sentinels", False))

    if low in (MISSING_TOKENS - {"-999", "-999.0", "-9999", "-9999.0"}) or low in fld_missing:
        return "missing_unreported", None, "", False
    if (not preserve_neg and not rule.get("missing_tokens")) and low in {"-999", "-999.0", "-9999", "-9999.0"}:
        return "missing_unreported", None, "", False
    if low in BELOW_LOD_TOKENS or low in fld_lod or BELOW_LOD_RE.match(low):
        return "below_lod", None, "", False

    m = re.match(r"^([+-]?[\d.,]+(?:[eE][+-]?\d+)?)\s*(%|°[cCfF]|[a-zA-Z\u00b5\u03bc][a-zA-Z\u00b5\u03bc0-9/^]*)?$", s)
    if m:
        num_str, is_eu = _normalize_number_token(m.group(1), decimal_hint=decimal_hint)
        unit_str = (m.group(2) or "").strip()
        try:
            v = float(num_str)
            if not math.isfinite(v):
                return "missing_unreported", None, "", False
            if (not preserve_neg and not rule.get("missing_tokens")) and v in NUMERIC_SENTINELS:
                return "missing_unreported", None, "", False
            if fld_missing and str(int(v) if v.is_integer() else v) in fld_missing:
                return "missing_unreported", None, "", False
            if v == 0.0:
                return "true_zero", 0.0, unit_str, is_eu
            return "numeric", v, unit_str, is_eu
        except ValueError:
            return "invalid_or_corrupt", None, "", False
    return "invalid_or_corrupt", None, "", False


def infer_date_convention(values: list[str], fspec: dict[str, Any], frule: dict[str, Any]) -> str:
    explicit = str(fspec.get("date_format") or frule.get("date_format") or "").upper()
    if any(tok in explicit for tok in ("DMY", "DD/MM", "DD-MM", "%D/%M", "%D-%M")):
        return "DMY"
    if any(tok in explicit for tok in ("MDY", "MM/DD", "MM-DD", "%M/%D", "%M-%D")):
        return "MDY"

    first_gt12 = False
    second_gt12 = False
    has_slash_ambig = False
    for v in values:
        s = repair_numeric_unicode(v)
        m = re.match(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})(?:[T\s].*)?$", s)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a > 12:
                first_gt12 = True
            if b > 12:
                second_gt12 = True
            if a <= 12 and b <= 12 and a != b:
                has_slash_ambig = True
    if first_gt12 and not second_gt12:
        return "DMY"
    if second_gt12 and not first_gt12:
        return "MDY"
    if first_gt12 and second_gt12:
        return "MIXED_AMBIGUOUS"
    if has_slash_ambig:
        return "AMBIGUOUS"
    return "ISO"


def _valid_ymd(yr: int, mo: int, dy: int) -> str | None:
    try:
        datetime.date(yr, mo, dy)
        return f"{yr:04d}-{mo:02d}-{dy:02d}"
    except ValueError:
        return None


def norm_date(raw_val: str, date_conv: str = "ISO") -> tuple[str | None, str]:
    """Return (iso_date_or_none, status_tag: ok|ambiguous|invalid)."""
    s = repair_numeric_unicode(raw_val)
    # YYYY-MM-DD / YYYY/M/D
    m = re.match(r"^(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})(?:[T\s].*)?$", s)
    if m:
        iso = _valid_ymd(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return (iso, "ok") if iso else (None, "invalid")
    # Chinese date: 2026年05月15日
    mc = re.match(r"^(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日?$", s)
    if mc:
        iso = _valid_ymd(int(mc.group(1)), int(mc.group(2)), int(mc.group(3)))
        return (iso, "ok") if iso else (None, "invalid")
    # DD-Mon-YYYY
    mm = re.match(r"^(\d{1,2})[/\-\s]([A-Za-z]{3,9})[/\-\s](\d{4})$", s)
    if mm:
        dy = int(mm.group(1))
        mo = MONTH_MAP.get(mm.group(2)[:3].lower())
        yr = int(mm.group(3))
        if mo:
            iso = _valid_ymd(yr, mo, dy)
            return (iso, "ok") if iso else (None, "invalid")
        return None, "invalid"
    # XX/YY/YYYY
    ms = re.match(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})(?:[T\s].*)?$", s)
    if ms:
        a, b, yr = int(ms.group(1)), int(ms.group(2)), int(ms.group(3))
        if a > 12 and 1 <= b <= 12 and date_conv == "DMY":
            iso = _valid_ymd(yr, b, a)
            return (iso, "ok") if iso else (None, "invalid")
        if b > 12 and 1 <= a <= 12 and date_conv == "MDY":
            iso = _valid_ymd(yr, a, b)
            return (iso, "ok") if iso else (None, "invalid")
        if a <= 12 and b <= 12:
            if date_conv == "DMY":
                iso = _valid_ymd(yr, b, a)
                return (iso, "ok") if iso else (None, "invalid")
            if date_conv == "MDY":
                iso = _valid_ymd(yr, a, b)
                return (iso, "ok") if iso else (None, "invalid")
            if a == b:
                iso = _valid_ymd(yr, a, b)
                return (iso, "ok") if iso else (None, "invalid")
            return None, "ambiguous"
        return None, "ambiguous" if date_conv == "MIXED_AMBIGUOUS" else "invalid"
    return None, "invalid"


def convert_unit(
    val: float,
    from_unit: str,
    to_unit: str,
    fspec: dict[str, Any],
    frule: dict[str, Any],
) -> tuple[float | None, dict[str, Any] | None, str | None]:
    """
    Convert val from from_unit to to_unit.
    Returns (converted_val_or_none, conversion_rule_dict_or_none, ambiguity_reason_or_none).
    """
    cu_src = canonical_unit(from_unit)
    cu_dst = canonical_unit(to_unit)
    if not cu_src or not cu_dst or cu_src == cu_dst:
        return val, None, None

    # Multiplicative lookup
    fac = UNIT_FACTORS.get((cu_src, cu_dst))
    if fac is not None:
        conv_v = round(val * fac, 8)
        rule = {
            "from_unit": from_unit,
            "to_unit": to_unit,
            "factor": fac,
            "inverse_factor": round(1.0 / fac, 12),
        }
        return conv_v, rule, None

    # Affine lookup (e.g. Celsius <-> Kelvin)
    aff = AFFINE_UNITS.get((cu_src, cu_dst))
    if aff is not None:
        scale, offset = aff
        conv_v = round(val * scale + offset, 8)
        rule = {
            "from_unit": from_unit,
            "to_unit": to_unit,
            "factor": scale,
            "inverse_factor": round(1.0 / scale, 12),
            "offset": offset,
        }
        return conv_v, rule, None

    # Molar-mass dependent conversions (mg/dL <-> mmol/L or mg/L <-> mmol/L)
    mw = fspec.get("molecular_weight") or fspec.get("molar_mass") or frule.get("molecular_weight") or frule.get("molar_mass")
    molar_pairs = {("mg/dl", "mmol/l"), ("mmol/l", "mg/dl"), ("mg/l", "mmol/l"), ("mmol/l", "mg/l")}
    if (cu_src, cu_dst) in molar_pairs:
        if mw is None or float(mw) <= 0:
            return None, None, f"Cannot convert {from_unit} -> {to_unit} without analyte molecular_weight/molar_mass."
        mw_f = float(mw)
        if (cu_src, cu_dst) == ("mg/dl", "mmol/l"):
            fac_m = round(10.0 / mw_f, 10)
        elif (cu_src, cu_dst) == ("mmol/l", "mg/dl"):
            fac_m = round(mw_f / 10.0, 10)
        elif (cu_src, cu_dst) == ("mg/l", "mmol/l"):
            fac_m = round(1.0 / mw_f, 10)
        else:
            fac_m = round(mw_f, 10)
        conv_v = round(val * fac_m, 8)
        rule = {
            "from_unit": from_unit,
            "to_unit": to_unit,
            "factor": fac_m,
            "inverse_factor": round(1.0 / fac_m, 12),
            "molecular_weight": mw_f,
        }
        return conv_v, rule, None

    return None, None, f"No reversible conversion factor registered for {from_unit} -> {to_unit}."


def load_raw_tables(input_dir: Path) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        suf = p.suffix.lower()
        if suf in (".csv", ".tsv"):
            raw = p.read_bytes()
            txt, enc, had_bom = sniff_decode(raw)
            lines = [ln for ln in txt.splitlines() if ln.strip() != ""]
            skipped_comments = 0
            while len(lines) > 1 and lines[0].lstrip().startswith("#"):
                lines.pop(0)
                skipped_comments += 1
            delim = detect_delimiter(lines[0] if lines else ",", "\t" if suf == ".tsv" else ",")
            rdr = csv.DictReader(lines, delimiter=delim)
            hdrs = [repair_unicode(h) for h in (rdr.fieldnames or [])]
            rows = [{repair_unicode(k): v for k, v in r.items() if k is not None} for r in rdr]
            tables.append({
                "source": rel,
                "name": p.stem,
                "sha256": sha256_file(p),
                "encoding_detected": enc,
                "had_bom": had_bom,
                "delimiter_detected": delim,
                "skipped_comment_lines": skipped_comments,
                "headers": hdrs,
                "rows": rows,
            })
        elif suf in (".db", ".sqlite", ".sqlite3"):
            conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            try:
                cur = conn.cursor()
                tnames = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]
                for tn in tnames:
                    cur.execute(f'SELECT * FROM "{tn}"')
                    hdrs = [repair_unicode(d[0]) for d in cur.description or []]
                    rows = [dict(zip(hdrs, rec)) for rec in cur.fetchall()]
                    tables.append({
                        "source": f"{rel}::{tn}",
                        "name": tn,
                        "sha256": sha256_file(p),
                        "encoding_detected": "utf-8",
                        "had_bom": False,
                        "delimiter_detected": "sqlite",
                        "headers": hdrs,
                        "rows": rows,
                    })
            finally:
                conn.close()
    return tables


def _canonical_cmp_val(
    raw_val: str,
    fspec: dict[str, Any],
    frule: dict[str, Any],
    decimal_hint: str,
    date_conv: str,
) -> str:
    rep = repair_unicode(raw_val)
    if not rep:
        return ""
    ftype = str(fspec.get("type", "")).lower()
    if ftype == "date":
        nd, _ = norm_date(rep, date_conv)
        return nd if nd is not None else rep
    if ftype in ("numeric", "float", "int", "number") or not ftype:
        kind, num_v, inline_unit, _ = parse_numeric_with_inline_unit(rep, frule, decimal_hint)
        if kind == "missing_unreported":
            return ""
        if kind in ("numeric", "true_zero") and num_v is not None:
            target_unit = str(fspec.get("target_unit") or fspec.get("unit") or frule.get("target_unit") or "").strip()
            src_unit = inline_unit or str(fspec.get("source_unit") or frule.get("source_unit") or target_unit).strip()
            if target_unit and src_unit and canonical_unit(src_unit) != canonical_unit(target_unit):
                conv_v, _, _ = convert_unit(float(num_v), src_unit, target_unit, fspec, frule)
                if conv_v is not None:
                    return f"num:{conv_v}"
            return f"num:{float(num_v)}"
        if not ftype:
            nd, _ = norm_date(rep, date_conv)
            if nd is not None:
                return nd
    return rep


def clean_table(
    tbl: dict[str, Any],
    dictionary: dict[str, Any],
    workorder: dict[str, Any],
    out_dir: Path,
    sentinel_rules: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    headers: list[str] = tbl["headers"]
    raw_rows: list[dict[str, Any]] = tbl["rows"]
    raw_pk = workorder.get("primary_key", [])
    if isinstance(raw_pk, str):
        raw_pk = [raw_pk]
    pk_cols: list[str] = [c for c in raw_pk if c in headers]
    if not pk_cols:
        for cand in ("sample_id", "record_id", "id"):
            if cand in headers:
                pk_cols = [cand]
                break

    col_hints: dict[str, tuple[dict[str, Any], dict[str, Any], str, str]] = {}
    for h in headers:
        fspec = dictionary.get(h, {}) if isinstance(dictionary, dict) else {}
        frule = (sentinel_rules or {}).get(h, {})
        nonempty = [repair_unicode(str(r.get(h, "") or "")) for r in raw_rows if repair_unicode(str(r.get(h, "") or ""))]
        col_hints[h] = (fspec, frule, infer_decimal_hint(nonempty, fspec, frule), infer_date_convention(nonempty, fspec, frule))

    seen_exact: set[tuple[tuple[str, str], ...]] = set()
    seen_pk: dict[tuple[str, ...], int] = {}
    kept_rows: list[dict[str, Any]] = []
    dedup_log: list[dict[str, Any]] = []
    table_uncertainties: list[dict[str, Any]] = []

    for r_idx, row in enumerate(raw_rows):
        sig = tuple((h, repair_unicode(str(row.get(h, "") or ""))) for h in headers)
        if sig in seen_exact:
            dedup_log.append({"dropped_row_index": r_idx, "reason": "exact_duplicate"})
            continue
        seen_exact.add(sig)
        if pk_cols:
            pk_val = tuple(norm_key(str(row.get(c, "") or "")) for c in pk_cols)
            if all(pk_val) and pk_val in seen_pk:
                k_idx = seen_pk[pk_val]
                conflicts = [
                    h for h in headers
                    if h not in pk_cols
                    and _canonical_cmp_val(str(row.get(h, "") or ""), *col_hints[h])
                    != _canonical_cmp_val(str(kept_rows[k_idx].get(h, "") or ""), *col_hints[h])
                ]
                dedup_log.append({
                    "dropped_row_index": r_idx,
                    "kept_row_index": k_idx,
                    "reason": "normalized_primary_key_duplicate",
                    "key": list(pk_val),
                    "conflicting_fields": conflicts,
                })
                if conflicts:
                    table_uncertainties.append({
                        "issue_type": "conflicting_duplicate_pk",
                        "table": tbl["source"],
                        "primary_key": list(pk_val),
                        "kept_row_index": k_idx,
                        "dropped_row_index": r_idx,
                        "conflicting_fields": conflicts,
                        "description": f"Normalized PK {list(pk_val)} has conflicting non-equivalent values across duplicate rows in {conflicts}; kept first row cleanly without guessing.",
                    })
                continue
            seen_pk[pk_val] = len(kept_rows)
        kept_rows.append(dict(row))

    field_profiles: dict[str, Any] = {}
    cleaned_rows: list[dict[str, Any]] = [dict() for _ in kept_rows]
    change_log: list[dict[str, Any]] = []
    unit_conversion_map: list[dict[str, Any]] = []

    for h in headers:
        fspec = dictionary.get(h, {}) if isinstance(dictionary, dict) else {}
        frule = (sentinel_rules or {}).get(h, {})
        ftype = str(fspec.get("type", "")).lower()
        target_unit = str(fspec.get("target_unit") or fspec.get("unit") or frule.get("target_unit") or "").strip()
        src_unit_default = str(fspec.get("source_unit") or frule.get("source_unit") or target_unit).strip()
        qc_min = fspec.get("min", frule.get("min"))
        qc_max = fspec.get("max", frule.get("max"))

        col_raw_nonempty = [repair_unicode(str(r.get(h, "") or "")) for r in kept_rows if repair_unicode(str(r.get(h, "") or ""))]
        decimal_hint = infer_decimal_hint(col_raw_nonempty, fspec, frule)
        date_conv = infer_date_convention(col_raw_nonempty, fspec, frule)

        if not ftype:
            num_hits = sum(1 for v in col_raw_nonempty if parse_numeric_with_inline_unit(v, frule, decimal_hint)[0] in ("numeric", "true_zero"))
            date_conv_use = date_conv if date_conv in ("DMY", "MDY", "ISO") else "ISO"
            date_hits = sum(
                1 for v in col_raw_nonempty
                if (nd_res := norm_date(v, date_conv_use))[0] is not None or nd_res[1] == "ambiguous"
            )
            if col_raw_nonempty and num_hits >= 0.5 * len(col_raw_nonempty):
                ftype = "numeric"
            elif col_raw_nonempty and date_hits >= 0.6 * len(col_raw_nonempty):
                ftype = "date"
            else:
                ftype = "string"

        stats = {
            "inferred_or_dict_type": ftype,
            "target_unit": target_unit or "unit_not_reported",
            "sentinel_rule_source": "per_field_rule" if frule else "default_standard",
            "valid_count": 0,
            "missing_count": 0,
            "below_lod_count": 0,
            "invalid_fault_count": 0,
            "true_zero_count": 0,
            "unit_converted_count": 0,
            "qc_out_of_bounds_count": 0,
            "european_decimal_count": 0,
            "ambiguous_date_count": 0,
            "ambiguous_unit_count": 0,
        }

        conv_seen: set[tuple[str, str]] = set()
        ambig_unit_logged = False
        ambig_date_logged = False

        for r_idx, row in enumerate(kept_rows):
            raw_val = "" if row.get(h) is None else str(row.get(h))
            rep_val = repair_unicode(raw_val)

            if ftype in ("numeric", "float", "int", "number"):
                kind, num_v, inline_unit, is_eu = parse_numeric_with_inline_unit(rep_val, frule, decimal_hint)
                if kind == "missing_unreported":
                    stats["missing_count"] += 1
                    cleaned_rows[r_idx][h] = ""
                    if rep_val != "":
                        change_log.append({"row": r_idx, "col": h, "raw": raw_val, "cleaned": "", "action": "sentinel_to_null_no_imputation"})
                elif kind == "below_lod":
                    stats["below_lod_count"] += 1
                    cleaned_rows[r_idx][h] = rep_val
                    change_log.append({"row": r_idx, "col": h, "raw": raw_val, "cleaned": rep_val, "action": "flagged_below_lod_preserved"})
                elif kind == "invalid_or_corrupt":
                    stats["invalid_fault_count"] += 1
                    cleaned_rows[r_idx][h] = ""
                    change_log.append({"row": r_idx, "col": h, "raw": raw_val, "cleaned": "", "action": "corrupt_value_cleared_no_imputation"})
                else:
                    if is_eu:
                        stats["european_decimal_count"] += 1
                        change_log.append({"row": r_idx, "col": h, "raw": raw_val, "cleaned": str(num_v), "action": "european_decimal_normalized"})
                    if kind == "true_zero":
                        stats["true_zero_count"] += 1
                    used_unit = inline_unit or src_unit_default
                    final_v = float(num_v)  # type: ignore[arg-type]
                    if target_unit and used_unit and canonical_unit(used_unit) != canonical_unit(target_unit):
                        conv_v, conv_rule, ambig_msg = convert_unit(final_v, used_unit, target_unit, fspec, frule)
                        if conv_v is not None and conv_rule is not None:
                            final_v = conv_v
                            stats["unit_converted_count"] += 1
                            ckey = (used_unit, target_unit)
                            if ckey not in conv_seen:
                                conv_seen.add(ckey)
                                unit_conversion_map.append({"column": h, **conv_rule})
                            change_log.append({"row": r_idx, "col": h, "raw": raw_val, "cleaned": str(final_v), "action": f"unit_convert_{used_unit}_to_{target_unit}"})
                        else:
                            stats["ambiguous_unit_count"] += 1
                            if not ambig_unit_logged:
                                ambig_unit_logged = True
                                table_uncertainties.append({
                                    "issue_type": "ambiguous_unit_conversion",
                                    "table": tbl["source"],
                                    "column": h,
                                    "description": ambig_msg or f"Unable to convert {used_unit} -> {target_unit} for column '{h}'.",
                                })
                    if (qc_min is not None and final_v < float(qc_min)) or (qc_max is not None and final_v > float(qc_max)):
                        stats["qc_out_of_bounds_count"] += 1
                        change_log.append({"row": r_idx, "col": h, "raw": raw_val, "cleaned": str(final_v), "action": "flagged_qc_out_of_bounds"})
                    stats["valid_count"] += 1
                    cleaned_rows[r_idx][h] = str(final_v)
            elif ftype == "date":
                if rep_val.lower() in MISSING_TOKENS:
                    stats["missing_count"] += 1
                    cleaned_rows[r_idx][h] = ""
                else:
                    nd, dtag = norm_date(rep_val, date_conv)
                    if nd is not None:
                        stats["valid_count"] += 1
                        cleaned_rows[r_idx][h] = nd
                        if nd != raw_val:
                            change_log.append({"row": r_idx, "col": h, "raw": raw_val, "cleaned": nd, "action": "iso_date_normalized"})
                    elif dtag == "ambiguous":
                        stats["ambiguous_date_count"] += 1
                        stats["valid_count"] += 1
                        cleaned_rows[r_idx][h] = rep_val
                        if not ambig_date_logged:
                            ambig_date_logged = True
                            table_uncertainties.append({
                                "issue_type": "ambiguous_date_format",
                                "table": tbl["source"],
                                "column": h,
                                "description": f"Column '{h}' contains ambiguous MM/DD vs DD/MM dates (e.g. {rep_val!r}) with no disambiguating day > 12 or explicit date_format; preserved raw value.",
                            })
                    else:
                        stats["invalid_fault_count"] += 1
                        cleaned_rows[r_idx][h] = ""
                        change_log.append({"row": r_idx, "col": h, "raw": raw_val, "cleaned": "", "action": "invalid_date_cleared_no_imputation"})
            else:
                if rep_val.lower() in MISSING_TOKENS:
                    stats["missing_count"] += 1
                    cleaned_rows[r_idx][h] = ""
                else:
                    stats["valid_count"] += 1
                    cleaned_rows[r_idx][h] = rep_val
                    if rep_val != raw_val:
                        change_log.append({"row": r_idx, "col": h, "raw": raw_val, "cleaned": rep_val, "action": "unicode_whitespace_repaired"})

        field_profiles[h] = stats

    out_csv_name = f"cleaned_{tbl['name']}.csv"
    out_csv_path = out_dir / out_csv_name
    out_csv_path.parent.mkdir(parents=True, exist_ok=True)
    with out_csv_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=headers)
        w.writeheader()
        w.writerows(cleaned_rows)

    action_counts: dict[str, int] = {}
    for ch in change_log:
        act = str(ch.get("action", "unknown"))
        action_counts[act] = action_counts.get(act, 0) + 1

    return {
        "source": tbl["source"],
        "cleaned_csv": out_csv_name,
        "primary_keys_kept": [
            norm_key(str(r.get(pk_cols[0], "") or "")) for r in cleaned_rows
        ] if pk_cols else [],
        "raw_snapshot": {
            "sha256": tbl["sha256"],
            "encoding_detected": tbl["encoding_detected"],
            "had_bom": tbl["had_bom"],
            "delimiter_detected": tbl["delimiter_detected"],
        },
        "row_conservation": {
            "raw_rows": len(raw_rows),
            "duplicates_removed": len(dedup_log),
            "excluded_invalid_rows": 0,
            "cleaned_rows": len(cleaned_rows),
        },
        "deduplication_log": dedup_log,
        "unit_conversion_map": unit_conversion_map,
        "field_profiles": field_profiles,
        "change_log_count": len(change_log),
        "change_log_summary": action_counts,
        "change_log_sample": change_log[:50],
        "uncertainties": table_uncertainties,
    }


def analyze_cross_table(cleaned_reports: list[dict[str, Any]]) -> dict[str, Any]:
    if len(cleaned_reports) < 2:
        return {"multi_table": False, "table_count": len(cleaned_reports), "shared_pk_count": 0, "shared_unit_systems": {}}
    pk_sets = [set(k for k in rep.get("primary_keys_kept", []) if k) for rep in cleaned_reports]
    shared_pks = sorted(set.intersection(*pk_sets)) if all(pk_sets) else []
    unit_map: dict[str, dict[str, str]] = {}
    for rep in cleaned_reports:
        for col, fp in rep.get("field_profiles", {}).items():
            u = fp.get("target_unit", "unit_not_reported")
            if u and u != "unit_not_reported":
                unit_map.setdefault(col, {})[rep["source"]] = u
    return {
        "multi_table": True,
        "table_count": len(cleaned_reports),
        "shared_pk_count": len(shared_pks),
        "shared_pks_sample": shared_pks[:20],
        "shared_unit_systems": {k: v for k, v in unit_map.items() if len(v) > 1},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Workorder-driven data cleaner & quality auditor for challenge-a0e888fa.")
    ap.add_argument("--input-dir", required=True, type=Path)
    ap.add_argument("--work-dir", required=False, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--rules-out", required=False, type=Path)
    ap.add_argument("--md-out", required=False, type=Path)
    args = ap.parse_args()

    case_path = args.input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    dictionary = case_data.get("data_dictionary", {}) or case_data.get("dictionary", {})
    workorder = case_data.get("cleaning_workorder", {}) or case_data.get("workorder", {})
    sentinel_rules = load_sentinel_rules(args.input_dir, case_data)

    raw_tables = load_raw_tables(args.input_dir)
    cleaned_reports = [clean_table(t, dictionary, workorder, args.out_dir, sentinel_rules=sentinel_rules) for t in raw_tables]
    cross_table = analyze_cross_table(cleaned_reports)

    all_convs = [c for rep in cleaned_reports for c in rep.get("unit_conversion_map", [])]
    all_uncs = [u for rep in cleaned_reports for u in rep.get("uncertainties", [])]
    global_summary: dict[str, int] = {}
    for rep in cleaned_reports:
        for act, cnt in rep.get("change_log_summary", {}).items():
            global_summary[act] = global_summary.get(act, 0) + int(cnt)
        rep.pop("primary_keys_kept", None)

    blocking_issues = {"ambiguous_date_format", "ambiguous_unit_conversion"}
    has_blocking = (not cleaned_reports) or any(u.get("issue_type") in blocking_issues for u in all_uncs)
    status = "partial" if has_blocking else "success"

    applied_rules = {
        "case_id": case_data.get("case_id", ""),
        "canonical_pk_normalization": "lower().strip().replace(/[\\s_\\-]+/, '')",
        "imputation_performed": False,
        "per_field_sentinel_rules": sentinel_rules,
        "unit_conversions": all_convs,
    }
    rules_path = args.rules_out or (args.out_dir / "applied_rules.json")
    rules_path.parent.mkdir(parents=True, exist_ok=True)
    rules_path.write_text(json.dumps(applied_rules, indent=2, ensure_ascii=False), encoding="utf-8")

    payload = {
        "case_id": case_data.get("case_id", ""),
        "status": status,
        "output_contract": case_data.get("output_contract", {}),
        "imputation_performed": False,
        "applied_rules_path": rules_path.name,
        "table_count": len(cleaned_reports),
        "change_log_summary": global_summary,
        "cross_table_consistency": cross_table,
        "tables": cleaned_reports,
        "uncertainties": all_uncs,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.md_out:
        lines = [f"# Data Cleaning Audit (`case_id={payload['case_id']}`)", ""]
        for t in cleaned_reports:
            rc = t["row_conservation"]
            lines.append(f"## {t['source']} -> `{t['cleaned_csv']}` (raw={rc['raw_rows']}, dups_removed={rc['duplicates_removed']}, cleaned={rc['cleaned_rows']})")
            for cname, fp in t["field_profiles"].items():
                lines.append(f"- `{cname}`: valid={fp['valid_count']}, missing={fp['missing_count']}, below_lod={fp['below_lod_count']}, invalid={fp['invalid_fault_count']}, zero={fp['true_zero_count']}, converted={fp['unit_converted_count']}")
            lines.append("")
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text("\n".join(lines), encoding="utf-8")

    print(f"Cleaned {len(cleaned_reports)} table(s) for case_id={payload['case_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
