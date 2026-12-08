#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) multi-document corpus & workorder indexer
and canonical comparison synthesizer for challenge-95061011.

Reads comparison-workorder.json + case.json + all supplied corpus documents,
audits read_status (ok / needs_ocr / empty / unreadable), extracts a canonical
comparison matrix with strict per-document (source_document_id, paragraph_id,
verbatim_excerpt) provenance, evaluates the 6-axis comparability gate before any
pooling, and classifies cross-document synthesis relations into:
  - corroborated_agreement
  - complementary_scope
  - version_time_evolution
  - direct_contradiction (preserving minority/conflicting findings)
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
import zipfile
import zlib
from pathlib import Path
from typing import Any

MANDATORY_AXES = ("task", "metric", "units", "material", "pollutant", "budget")
CANONICAL_MATRIX_FIELDS = (
    "method",
    "dataset_or_population",
    "sample_size",
    "primary_metric",
    "key_finding",
    "assumptions_or_limitations",
)
UNITS_RE = re.compile(
    r"(?:\b(?:mg/g|mg·g⁻¹|mmol/g|mg/L|ppm|ppb|min⁻¹|min\^-1|h⁻¹|h\^-1|mV|kJ/mol|°C|K|nm|μm|ms|s|S/cm|mAh/g)\b|%)"
)
COMPARABILITY_CUES = {
    "task": re.compile(r"\b(?:adsorption|photocataly\w+|degradation|catalysis|classification|regression|retrieval|extraction|synthesis|reduction|oxidation|benchmarking|pretraining)\b", re.I),
    "metric": re.compile(r"\b(?:removal efficiency|degradation rate|rate constant|k_app|k1|capacity|q_e|yield|accuracy|f1|rmse|mae|auc|roc-auc|bleu|rouge|conductivity|retention)\b", re.I),
    "units": UNITS_RE,
    "budget": re.compile(r"\b(?:\d+(?:\.\d+)?\s*(?:min|h|hr|hours?|days?|g/L|mg/L|mM|rpm|W|mW/cm2|tokens?|requests?|steps?|epochs?))\b", re.I),
}
LABELED_FIELD_PATTERNS: dict[str, tuple[str, ...]] = {
    "task": ("task", "objective", "problem"),
    "method": ("method", "approach", "model", "protocol", "architecture"),
    "dataset_or_population": ("dataset_or_population", "dataset", "population", "cohort", "corpus", "benchmark"),
    "sample_size": ("sample_size", "sample size", "n", "samples"),
    "material": ("material", "catalyst", "adsorbent", "system", "substrate"),
    "pollutant": ("pollutant", "dye", "analyte", "target", "contaminant"),
    "budget": ("budget", "conditions", "experimental_conditions", "reaction_conditions", "dose_and_time"),
    "metric": ("metric", "evaluation_metric"),
    "primary_metric": ("primary_metric",),
    "units": ("units", "unit"),
    "performance_value": ("performance_value", "score", "result_value"),
    "key_finding": ("key_finding", "finding", "conclusion", "main_conclusion", "outcome"),
    "assumptions_or_limitations": ("assumptions_or_limitations", "limitations", "limitation", "assumptions", "assumption", "caveat"),
    "year": ("year", "pub_year"),
    "version": ("version", "revision"),
}
NOT_REPORTED_TOKENS = {"not reported", "not_reported", "not_reported_in_doc", "nr", "n/r", "n.r.", "na", "n/a", "unreported", "unknown", "none reported"}
POSITIVE_CUES = re.compile(
    r"\b(?:improv\w+|increas\w+|gain|boost\w+|outperform\w+|higher|effective|enhanc\w+|reach\w+|superior)\b|(?:^|(?<=[\s(\[:=,]))\+\d+(?:\.\d+)?\s*%?",
    re.I,
)
NEGATIVE_CUES = re.compile(
    r"\b(?:decreas\w+|degrad\w+|fail\w+|drop\w+|worse|no significant|no improvement|inferior|harm\w+|suppress\w+|inhibits?)\b|(?:^|(?<=[\s(\[:=,]))-\d+(?:\.\d+)?\s*%?",
    re.I,
)
NUM_UNIT_RE = re.compile(r"([-+]?\d+(?:\.\d+)?)\s*(%|mg/g|mmol/g|mg/L|ppm|ppb|min\^-1|min⁻¹|h\^-1|h⁻¹|S/cm|mAh/g|RMSE|MAE|F1|AUC|accuracy)?", re.I)
SAMPLE_SIZE_RE = re.compile(r"(?:\bn\s*=\s*(\d+)\b|\b(\d+)\s+(?:samples?|patients?|subjects?|targets?|batches?|trials?|documents?|assays?)\b)", re.I)
VERSION_TOKEN_RE = re.compile(r"\b(?:v(\d+(?:\.\d+)?)|version\s*(\d+(?:\.\d+)?)|(20\d{2}|19\d{2}))\b", re.I)


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def run_cmd(args: list[str], timeout: int = 60) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, check=False, timeout=timeout)
        return proc.returncode, proc.stdout, proc.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, "", str(exc)


def _decode_pdf_literal(raw_bytes: bytes) -> str:
    out = bytearray()
    i = 0
    while i < len(raw_bytes):
        ch = raw_bytes[i]
        if ch == 0x5C and i + 1 < len(raw_bytes):
            nxt = raw_bytes[i + 1]
            mapping = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}
            if nxt in mapping:
                out.append(mapping[nxt])
                i += 2
                continue
            out.append(nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        return out.decode("latin-1", errors="replace")


def extract_pdf_paragraphs(pdf_path: Path) -> tuple[list[dict[str, Any]], str]:
    pdftotext_bin = shutil.which("pdftotext")
    text_pages: list[tuple[int, str]] = []
    if pdftotext_bin:
        rc, out, _ = run_cmd([pdftotext_bin, "-layout", str(pdf_path), "-"])
        if rc == 0 and out.strip():
            chunks = out.split("\f")
            for idx, ch in enumerate(chunks, start=1):
                if idx == len(chunks) and not ch.strip():
                    continue
                text_pages.append((idx, ch))

    raw = pdf_path.read_bytes()
    if not text_pages:
        for idx, m in enumerate(re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL), start=1):
            chunk = m.group(1)
            try:
                chunk = zlib.decompress(chunk)
            except zlib.error:
                pass
            parts = [_decode_pdf_literal(t.group(1)) for t in re.finditer(rb"\(((?:\\.|[^\\)])*)\)\s*(?:Tj|')", chunk, re.DOTALL)]
            if parts:
                text_pages.append((idx, "\n".join(parts)))

    paras: list[dict[str, Any]] = []
    pidx = 0
    for pg_num, pg_txt in text_pages:
        for chunk in re.split(r"\n\s*\n", pg_txt):
            cleaned = norm_ws(chunk)
            if cleaned:
                pidx += 1
                paras.append({"paragraph_id": f"P{pidx:03d}", "page": pg_num, "text": cleaned})

    if paras:
        return paras, "ok"
    if not raw.startswith(b"%PDF"):
        return [], "unreadable"
    if b"/Encrypt" in raw:
        return [], "encrypted"
    return [], "needs_ocr"


def extract_document_paragraphs(path: Path) -> tuple[list[dict[str, Any]], str]:
    if path.stat().st_size == 0:
        return [], "empty"
    sfx = path.suffix.lower()
    if sfx == ".pdf":
        return extract_pdf_paragraphs(path)
    if sfx == ".docx":
        paras: list[dict[str, Any]] = []
        try:
            with zipfile.ZipFile(path) as zf:
                if "word/document.xml" in zf.namelist():
                    root = ET.fromstring(zf.read("word/document.xml"))
                    for p in root.iter():
                        if p.tag.endswith("}p"):
                            t = norm_ws("".join(el.text or "" for el in p.iter() if el.tag.endswith("}t")))
                            if t:
                                paras.append({"paragraph_id": f"P{len(paras)+1:03d}", "page": 1, "text": t})
            return paras, ("ok" if paras else "empty")
        except (zipfile.BadZipFile, ET.ParseError, OSError):
            return [], "unreadable"
    if sfx == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return [], "unreadable"
        if isinstance(data, dict) and isinstance(data.get("paragraphs"), list):
            out = []
            for idx, item in enumerate(data["paragraphs"], start=1):
                if isinstance(item, dict):
                    pid = str(item.get("paragraph_id") or f"P{idx:03d}")
                    txt = norm_ws(str(item.get("text") or item.get("content") or ""))
                    if txt:
                        out.append({"paragraph_id": pid, "page": int(item.get("page", 1)), "text": txt})
                elif isinstance(item, str) and norm_ws(item):
                    out.append({"paragraph_id": f"P{idx:03d}", "page": 1, "text": norm_ws(item)})
            return out, ("ok" if out else "empty")
        txt = norm_ws(json.dumps(data, ensure_ascii=False))
        return ([{"paragraph_id": "P001", "page": 1, "text": txt}] if txt else []), ("ok" if txt else "empty")
    if sfx in (".csv", ".tsv"):
        delim = "\t" if sfx == ".tsv" else ","
        out = []
        with path.open(encoding="utf-8-sig", errors="replace", newline="") as fh:
            for idx, row in enumerate(csv.reader(fh, delimiter=delim), start=1):
                line = norm_ws(" | ".join(row))
                if line:
                    out.append({"paragraph_id": f"P{idx:03d}", "page": 1, "text": line})
        return out, ("ok" if out else "empty")

    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    out = []
    for chunk in re.split(r"\n\s*\n", raw):
        txt = norm_ws(chunk)
        if txt:
            m = re.match(r"^\[?(P\d{2,4})\]?[:\s]+(.+)$", txt)
            if m:
                out.append({"paragraph_id": m.group(1), "page": 1, "text": norm_ws(m.group(2))})
            else:
                out.append({"paragraph_id": f"P{len(out)+1:03d}", "page": 1, "text": txt})
    return out, ("ok" if out else "empty")


def extract_cues(paragraphs: list[dict[str, Any]]) -> dict[str, list[str]]:
    full = " ".join(p["text"] for p in paragraphs)
    cues: dict[str, list[str]] = {}
    for axis, pat in COMPARABILITY_CUES.items():
        vals = sorted({norm_ws(m.group(0)) for m in pat.finditer(full)})
        cues[axis] = vals[:15]
    return cues


def _make_not_reported(did: str) -> dict[str, Any]:
    return {
        "value": "not_reported_in_doc",
        "cell_status": "not_reported",
        "source_document_id": did,
        "paragraph_id": None,
    }


def _make_cell(did: str, pid: str, val: Any, excerpt: str, unit: str = "none", metric: str = "") -> dict[str, Any]:
    cell: dict[str, Any] = {
        "value": val,
        "unit": unit,
        "source_document_id": did,
        "paragraph_id": pid,
        "verbatim_excerpt": norm_ws(excerpt)[:220],
        "cell_status": "reported",
    }
    if metric:
        cell["metric"] = metric
    return cell


def _extract_labeled_pairs(paragraphs: list[dict[str, Any]]) -> dict[str, tuple[str, str, str]]:
    """Extract `Key: Value` pairs from paragraph lines/clauses preserving exact paragraph_id and excerpt."""
    found: dict[str, tuple[str, str, str]] = {}
    alias_to_canon = {
        alias.lower(): canon
        for canon, aliases in LABELED_FIELD_PATTERNS.items()
        for alias in aliases
    }
    sorted_aliases = sorted(alias_to_canon.keys(), key=len, reverse=True)
    key_pat = re.compile(r"(?:^|[;|]\s*)(" + "|".join(re.escape(a) for a in sorted_aliases) + r")\s*:\s*([^;|]+)", re.I)
    for p in paragraphs:
        pid = p["paragraph_id"]
        txt = p["text"]
        for m in key_pat.finditer(txt):
            raw_k = m.group(1).strip().lower()
            raw_v = norm_ws(m.group(2)).rstrip(".")
            canon = alias_to_canon.get(raw_k)
            if not canon or not raw_v:
                continue
            if canon not in found:
                found[canon] = (raw_v, pid, m.group(0).strip(" ;|"))
    return found


def _infer_numeric_and_unit(val_str: str) -> tuple[str | None, str]:
    m = re.search(r"([-+]?\d+(?:\.\d+)?)\s*(%|mg/g|mmol/g|mg/L|ppm|ppb|min\^-1|min⁻¹|h\^-1|h⁻¹|S/cm|mAh/g)?", val_str)
    if not m:
        return None, "unit_not_reported"
    num_s = m.group(1)
    unit_s = m.group(2) or ""
    if not unit_s:
        unit_s = "unit_not_reported"
    return num_s, unit_s


def _extract_doc_matrix_row(doc: dict[str, Any], extra_fields: list[str]) -> dict[str, Any]:
    did = doc["source_document_id"]
    paras = doc["paragraphs"]
    labeled = _extract_labeled_pairs(paras)
    fields: dict[str, Any] = {}

    def set_from_labeled(canon_name: str, unit_override: str | None = None) -> bool:
        if canon_name not in labeled:
            return False
        val, pid, ex = labeled[canon_name]
        if norm_cmp(val) in NOT_REPORTED_TOKENS:
            fields[canon_name] = _make_not_reported(did)
            return True
        fields[canon_name] = _make_cell(did, pid, val, ex, unit=unit_override or "none")
        return True

    # 1. Populate labeled fields first
    for f in ("task", "method", "dataset_or_population", "sample_size", "material", "pollutant", "budget", "metric", "units", "key_finding", "assumptions_or_limitations", "year", "version"):
        set_from_labeled(f)

    # 2. Fallback prose extraction per field strictly within this doc's own paragraphs
    if "task" not in fields:
        for p in paras:
            m = COMPARABILITY_CUES["task"].search(p["text"])
            if m:
                fields["task"] = _make_cell(did, p["paragraph_id"], m.group(0).lower(), p["text"])
                break
        if "task" not in fields:
            fields["task"] = _make_not_reported(did)

    if "method" not in fields:
        for p in paras:
            if re.search(r"\b(?:using|via|method|model|catalyst|approach|framework|trained|synthesized)\b", p["text"], re.I):
                fields["method"] = _make_cell(did, p["paragraph_id"], p["text"][:120], p["text"])
                break
        if "method" not in fields:
            fields["method"] = _make_not_reported(did)

    if "dataset_or_population" not in fields:
        if "pollutant" in fields and fields["pollutant"].get("cell_status") == "reported":
            pc = fields["pollutant"]
            fields["dataset_or_population"] = _make_cell(did, pc["paragraph_id"], pc["value"], pc["verbatim_excerpt"])
        else:
            fields["dataset_or_population"] = _make_not_reported(did)

    if "sample_size" not in fields:
        for p in paras:
            m = SAMPLE_SIZE_RE.search(p["text"])
            if m:
                n_val = m.group(1) or m.group(2)
                fields["sample_size"] = _make_cell(did, p["paragraph_id"], int(n_val), m.group(0), unit="samples")
                break
        if "sample_size" not in fields:
            fields["sample_size"] = _make_not_reported(did)
    elif fields["sample_size"].get("cell_status") == "reported":
        sv = str(fields["sample_size"]["value"])
        m_n = re.search(r"\d+", sv)
        if m_n and fields["sample_size"].get("unit") in ("none", ""):
            fields["sample_size"]["unit"] = "samples"

    if "metric" not in fields:
        if fields.get("primary_metric", {}).get("cell_status") == "not_reported":
            fields["metric"] = _make_not_reported(did)
        else:
            for p in paras:
                m = COMPARABILITY_CUES["metric"].search(p["text"])
                if m:
                    fields["metric"] = _make_cell(did, p["paragraph_id"], m.group(0).lower(), p["text"])
                    break
            if "metric" not in fields:
                fields["metric"] = _make_not_reported(did)

    if "units" not in fields:
        # Check metric cell or prose for unit
        unit_found = None
        unit_pid = None
        unit_ex = ""
        for p in paras:
            m = UNITS_RE.search(p["text"])
            if m:
                unit_found = m.group(0)
                unit_pid = p["paragraph_id"]
                unit_ex = p["text"]
                break
        if unit_found and unit_pid:
            fields["units"] = _make_cell(did, unit_pid, unit_found, unit_ex)
        else:
            fields["units"] = _make_not_reported(did)

    # Link metric cell's unit to resolved units value when reported
    if fields["metric"].get("cell_status") == "reported" and fields["units"].get("cell_status") == "reported":
        fields["metric"]["unit"] = str(fields["units"]["value"])

    if "material" not in fields:
        fields["material"] = _make_not_reported(did)
    if "pollutant" not in fields:
        if fields["dataset_or_population"].get("cell_status") == "reported":
            dc = fields["dataset_or_population"]
            fields["pollutant"] = _make_cell(did, dc["paragraph_id"], dc["value"], dc["verbatim_excerpt"])
        else:
            fields["pollutant"] = _make_not_reported(did)
    if "budget" not in fields:
        for p in paras:
            m = COMPARABILITY_CUES["budget"].search(p["text"])
            if m:
                fields["budget"] = _make_cell(did, p["paragraph_id"], m.group(0), p["text"])
                break
        if "budget" not in fields:
            fields["budget"] = _make_not_reported(did)

    # primary_metric & performance_value (never scrape prose % if metric/primary_metric explicitly not reported!)
    explicit_metric_nr = (
        ("primary_metric" in labeled and norm_cmp(labeled["primary_metric"][0]) in NOT_REPORTED_TOKENS)
        or ("metric" in labeled and norm_cmp(labeled["metric"][0]) in NOT_REPORTED_TOKENS)
    )
    if explicit_metric_nr and "performance_value" not in labeled:
        fields["primary_metric"] = _make_not_reported(did)
        if "metric" not in labeled or norm_cmp(labeled["metric"][0]) in NOT_REPORTED_TOKENS:
            fields["metric"] = _make_not_reported(did)
        fields["performance_value"] = _make_not_reported(did)
    elif "performance_value" in labeled:
        pv_raw, pv_pid, pv_ex = labeled["performance_value"]
        if norm_cmp(pv_raw) in NOT_REPORTED_TOKENS:
            fields["primary_metric"] = _make_not_reported(did)
            fields["performance_value"] = _make_not_reported(did)
        else:
            num_s, u_s = _infer_numeric_and_unit(pv_raw)
            if u_s == "unit_not_reported" and fields["units"].get("cell_status") == "reported":
                u_s = str(fields["units"]["value"])
            m_name = str(fields["metric"]["value"]) if fields["metric"].get("cell_status") == "reported" else "primary_metric"
            fields["performance_value"] = _make_cell(did, pv_pid, num_s or pv_raw, pv_ex, unit=u_s, metric=m_name)
            fields["primary_metric"] = _make_cell(did, pv_pid, f"{m_name}: {pv_raw}", pv_ex, unit=u_s, metric=m_name)
    elif "primary_metric" in labeled:
        pm_raw, pm_pid, pm_ex = labeled["primary_metric"]
        if norm_cmp(pm_raw) in NOT_REPORTED_TOKENS:
            fields["primary_metric"] = _make_not_reported(did)
            fields["performance_value"] = _make_not_reported(did)
        else:
            num_s, u_s = _infer_numeric_and_unit(pm_raw)
            if u_s == "unit_not_reported" and fields["units"].get("cell_status") == "reported":
                u_s = str(fields["units"]["value"])
            fields["primary_metric"] = _make_cell(did, pm_pid, pm_raw, pm_ex, unit=u_s)
            if num_s is not None:
                fields["performance_value"] = _make_cell(did, pm_pid, num_s, pm_ex, unit=u_s, metric=str(fields["metric"]["value"]))
    else:
        # Look for metric + numeric value in text (excluding binder/material % composition phrases)
        pv_cell = None
        for p in paras:
            cleaned_p = re.sub(r"\b\d+(?:\.\d+)?\s*%\s*(?:binder|wt|loading|rh|humidity)\b", " ", p["text"], flags=re.I)
            m = re.search(r"([-+]?\d+(?:\.\d+)?)\s*(%|mg/g|mmol/g|min\^-1|min⁻¹|h\^-1|S/cm|mAh/g)", cleaned_p)
            if m:
                pv_cell = _make_cell(
                    did,
                    p["paragraph_id"],
                    m.group(1),
                    p["text"],
                    unit=m.group(2),
                    metric=str(fields["metric"]["value"]) if fields["metric"].get("cell_status") == "reported" else "reported_metric",
                )
                break
        if pv_cell:
            fields["performance_value"] = pv_cell
            fields["primary_metric"] = _make_cell(
                did,
                pv_cell["paragraph_id"],
                f"{pv_cell['metric']}: {pv_cell['value']} {pv_cell['unit']}",
                pv_cell["verbatim_excerpt"],
                unit=pv_cell["unit"],
                metric=pv_cell["metric"],
            )
        else:
            fields["primary_metric"] = _make_not_reported(did)
            fields["performance_value"] = _make_not_reported(did)

    if "key_finding" not in fields:
        for p in paras:
            if POSITIVE_CUES.search(p["text"]) or NEGATIVE_CUES.search(p["text"]):
                fields["key_finding"] = _make_cell(did, p["paragraph_id"], p["text"][:160], p["text"])
                break
        if "key_finding" not in fields:
            fields["key_finding"] = _make_not_reported(did)

    if "assumptions_or_limitations" not in fields:
        for p in paras:
            if re.search(r"\b(?:limitation|caveat|assum\w+|only\s+(?:tested|evaluated)|small\s+sample|without\s+tuning|shortcoming)\b", p["text"], re.I):
                fields["assumptions_or_limitations"] = _make_cell(did, p["paragraph_id"], p["text"][:160], p["text"])
                break
        if "assumptions_or_limitations" not in fields:
            fields["assumptions_or_limitations"] = _make_not_reported(did)

    for ef in extra_fields:
        if ef not in fields:
            set_from_labeled(ef)
            if ef not in fields:
                fields[ef] = _make_not_reported(did)

    # Infer claim direction for synthesis relation classification (ignore neutral metric names like "selectivity gain")
    kf_txt = str(fields["key_finding"].get("value", "")) if fields["key_finding"].get("cell_status") == "reported" else ""
    pv_cell_val = fields.get("performance_value", {})
    pv_txt = str(pv_cell_val.get("value", "")) if isinstance(pv_cell_val, dict) and pv_cell_val.get("cell_status") == "reported" else ""
    pv_signed_neg = bool(re.match(r"^\s*-\d+(?:\.\d+)?\s*%?$", pv_txt))
    pv_signed_pos = bool(re.match(r"^\s*\+\d+(?:\.\d+)?\s*%?$", pv_txt))
    combined_claim = f"{kf_txt} {pv_txt}".strip()
    neg_hit = pv_signed_neg or bool(NEGATIVE_CUES.search(combined_claim))
    pos_cleaned = re.sub(r"\b(?:no|not|without|lack\s+of)\s+(?:\w+\s+){0,2}(?:improv\w+|gain\w*|enhanc\w+|increas\w+|effect\w*)", " ", combined_claim, flags=re.I)
    pos_hit = pv_signed_pos or bool(POSITIVE_CUES.search(pos_cleaned))
    if neg_hit and not pos_hit:
        claim_dir = "negative"
    elif pos_hit and not neg_hit:
        claim_dir = "positive"
    elif pos_hit and neg_hit:
        if pv_signed_neg or re.search(r"\bno\s+(?:net\s+|significant\s+)?improv\w*|\bdrop\w*|\bdecreas\w*|\bnegative|\binhibit\w*", combined_claim, re.I):
            claim_dir = "negative"
        else:
            claim_dir = "mixed"
    else:
        claim_dir = "neutral_or_unreported"

    # Extract year/version if not explicitly labeled
    if "year" not in fields:
        m_y = re.search(r"\b(20[0-2]\d|199\d)\b", did + " " + " ".join(p["text"] for p in paras[:2]))
        if m_y:
            pid0 = paras[0]["paragraph_id"] if paras else "P001"
            ex0 = paras[0]["text"] if paras else did
            fields["year"] = _make_cell(did, pid0, m_y.group(1), ex0)
    if "version" not in fields:
        m_v = re.search(r"\b(v\d+(?:\.\d+)?)\b", did + " " + " ".join(p["text"] for p in paras[:2]), re.I)
        if m_v:
            pid0 = paras[0]["paragraph_id"] if paras else "P001"
            ex0 = paras[0]["text"] if paras else did
            fields["version"] = _make_cell(did, pid0, m_v.group(1).lower(), ex0)

    return {
        "source_document_id": did,
        "claim_direction": claim_dir,
        "fields": fields,
    }


def _cell_val_norm(row: dict[str, Any], field_name: str) -> str:
    cell = row["fields"].get(field_name, {})
    if not isinstance(cell, dict) or cell.get("cell_status") == "not_reported":
        return "not_reported"
    v = norm_cmp(str(cell.get("value", "")))
    return "not_reported" if v in NOT_REPORTED_TOKENS else v


def _assess_comparability_and_synthesize(
    matrix: list[dict[str, Any]],
    excluded_docs: list[dict[str, Any]],
    all_docs: list[dict[str, Any]],
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    noncomparable_pairs: set[frozenset[str]] = set()
    noncomparable_conditions: list[dict[str, Any]] = []
    unreported_conditions: list[dict[str, Any]] = []

    # Collect unreported cells
    for row in matrix:
        did = row["source_document_id"]
        for fname, cell in row["fields"].items():
            if isinstance(cell, dict) and (cell.get("cell_status") == "not_reported" or str(cell.get("value", "")).lower() in NOT_REPORTED_TOKENS):
                unreported_conditions.append({
                    "source_document_id": did,
                    "field": fname,
                    "description": f"Field '{fname}' was not reported in {did}.",
                })

    # Pairwise 6-axis checks + synthesis relations
    synthesis_relations: list[dict[str, Any]] = []
    conflict_attributions: list[dict[str, Any]] = []
    noncomp_doc_axes: dict[str, set[str]] = {}
    comparable_adj: dict[str, set[str]] = {r["source_document_id"]: set() for r in matrix}

    for i in range(len(matrix)):
        for j in range(i + 1, len(matrix)):
            r1, r2 = matrix[i], matrix[j]
            d1, d2 = r1["source_document_id"], r2["source_document_id"]
            axis_status: dict[str, str] = {}
            diff_axes: list[str] = []
            unrep_axes: list[str] = []
            for ax in MANDATORY_AXES:
                v1 = _cell_val_norm(r1, ax)
                v2 = _cell_val_norm(r2, ax)
                if v1 == "not_reported" or v2 == "not_reported":
                    axis_status[ax] = "unreported"
                    unrep_axes.append(ax)
                elif v1 == v2:
                    axis_status[ax] = "comparable"
                else:
                    axis_status[ax] = "noncomparable"
                    diff_axes.append(ax)

            overall_comp = (len(diff_axes) == 0 and len(unrep_axes) == 0)
            if overall_comp:
                comparable_adj[d1].add(d2)
                comparable_adj[d2].add(d1)
            else:
                noncomparable_pairs.add(frozenset((d1, d2)))
                for ax in diff_axes:
                    noncomp_doc_axes.setdefault(d2, set()).add(ax)
                    noncomp_doc_axes.setdefault(d1, set()).add(ax)

            rationale_parts = []
            if diff_axes:
                rationale_parts.append(f"Differs on {diff_axes}")
            if unrep_axes:
                rationale_parts.append(f"Unreported on {unrep_axes}")
            if not rationale_parts:
                rationale_parts.append("All 6 mandatory comparability axes match.")

            checks.append({
                "group": [d1, d2],
                "axis_status": axis_status,
                "overall_comparable": overall_comp,
                "rationale": "; ".join(rationale_parts),
            })

            # Classify synthesis relation type
            ver1 = _cell_val_norm(r1, "version")
            ver2 = _cell_val_norm(r2, "version")
            yr1 = _cell_val_norm(r1, "year")
            yr2 = _cell_val_norm(r2, "year")
            mat1 = _cell_val_norm(r1, "material")
            mat2 = _cell_val_norm(r2, "material")
            pol1 = _cell_val_norm(r1, "pollutant")
            pol2 = _cell_val_norm(r2, "pollutant")
            task1 = _cell_val_norm(r1, "task")
            task2 = _cell_val_norm(r2, "task")

            def prov_for(row: dict[str, Any], preferred: tuple[str, ...] = ("key_finding", "primary_metric", "method", "task")) -> dict[str, str]:
                for pf in preferred:
                    c = row["fields"].get(pf)
                    if isinstance(c, dict) and c.get("paragraph_id"):
                        return {
                            "source_document_id": row["source_document_id"],
                            "paragraph_id": str(c["paragraph_id"]),
                            "verbatim_excerpt": str(c.get("verbatim_excerpt", "")),
                        }
                return {"source_document_id": row["source_document_id"], "paragraph_id": "P001", "verbatim_excerpt": ""}

            p1 = prov_for(r1)
            p2 = prov_for(r2)
            base1 = re.sub(r"[_-]?(?:v\d+|20\d{2}|revised|preprint)", "", Path(d1).stem.lower())
            base2 = re.sub(r"[_-]?(?:v\d+|20\d{2}|revised|preprint)", "", Path(d2).stem.lower())

            is_version_chain = (
                (ver1 != "not_reported" and ver2 != "not_reported" and ver1 != ver2 and (base1 == base2 or (mat1 == mat2 and pol1 == pol2 and mat1 != "not_reported")))
                or (base1 == base2 and base1 != "" and (yr1 != yr2 or ver1 != ver2))
            )

            dir1, dir2 = r1["claim_direction"], r2["claim_direction"]
            pv1_cell = r1["fields"].get("performance_value", {})
            pv2_cell = r2["fields"].get("performance_value", {})
            pv1 = float(pv1_cell["value"]) if isinstance(pv1_cell, dict) and re.match(r"^[-+]?\d+(?:\.\d+)?$", str(pv1_cell.get("value", ""))) else None
            pv2 = float(pv2_cell["value"]) if isinstance(pv2_cell, dict) and re.match(r"^[-+]?\d+(?:\.\d+)?$", str(pv2_cell.get("value", ""))) else None

            same_scope = (
                task1 == task2
                and (mat1 == mat2 or (mat1 == "not_reported" and mat2 == "not_reported"))
                and (pol1 == pol2 or (pol1 == "not_reported" and pol2 == "not_reported"))
            )
            opposing_dirs = ({dir1, dir2} == {"positive", "negative"})
            numeric_conflict = (
                same_scope
                and pv1 is not None
                and pv2 is not None
                and _cell_val_norm(r1, "metric") == _cell_val_norm(r2, "metric")
                and _cell_val_norm(r1, "units") == _cell_val_norm(r2, "units")
                and ((pv1 * pv2 < 0) or (abs(pv1 - pv2) / max(abs(pv1), abs(pv2), 1e-9) > 0.25))
            )

            if is_version_chain:
                rel_type = "version_time_evolution"
                summary = f"{d1} ({ver1 if ver1 != 'not_reported' else yr1}) -> {d2} ({ver2 if ver2 != 'not_reported' else yr2}) documents protocol/version evolution."
            elif opposing_dirs or numeric_conflict:
                rel_type = "direct_contradiction"
                summary = f"Direct claim/numerical contradiction between {d1} ({dir1}) and {d2} ({dir2}) on shared scope."
                conflict_attributions.append({
                    "conflict_id": f"CONF-{len(conflict_attributions) + 1}",
                    "relation_type": "direct_contradiction",
                    "documents_involved": [d1, d2],
                    "consistency_label": "contradictory",
                    "attributed_factors": diff_axes or ["experimental_condition_or_sample_regime"],
                    "explanation": summary,
                    "provenance": [p1, p2],
                })
            elif overall_comp and dir1 == dir2 and dir1 != "neutral_or_unreported":
                rel_type = "corroborated_agreement"
                summary = f"{d1} and {d2} corroborate {dir1} outcomes under matched 6-axis conditions."
                if pv1 is not None and pv2 is not None and abs(pv1 - pv2) > 1e-6:
                    conflict_attributions.append({
                        "conflict_id": f"CONF-{len(conflict_attributions) + 1}",
                        "relation_type": "corroborated_agreement",
                        "documents_involved": [d1, d2],
                        "consistency_label": "consistent" if abs(pv1 - pv2) / max(abs(pv1), abs(pv2), 1e-9) <= 0.1 else "partially_consistent",
                        "attributed_factors": ["batch_or_surface_state_variance"],
                        "explanation": f"Both report {dir1} results ({pv1} vs {pv2} {_cell_val_norm(r1, 'units')}).",
                        "provenance": [p1, p2],
                    })
            else:
                rel_type = "complementary_scope"
                summary = f"{d1} and {d2} address complementary scopes ({diff_axes or unrep_axes})."

            synthesis_relations.append({
                "relation_id": f"REL-{len(synthesis_relations) + 1}",
                "relation_type": rel_type,
                "documents": [d1, d2],
                "summary": summary,
                "sides": [
                    {"side": "A", "claim_direction": dir1, **p1},
                    {"side": "B", "claim_direction": dir2, **p2},
                ],
            })

    # Build comparable_subsets via connected components where all pairs in component are comparable
    visited: set[str] = set()
    comparable_subsets: list[dict[str, Any]] = []
    row_by_id = {r["source_document_id"]: r for r in matrix}
    for row in matrix:
        did = row["source_document_id"]
        if did in visited:
            continue
        comp_group = [did]
        for other in matrix:
            od = other["source_document_id"]
            if od != did and od not in visited:
                if all(frozenset((od, member)) not in noncomparable_pairs for member in comp_group):
                    comp_group.append(od)
        if len(comp_group) >= 2:
            for member in comp_group:
                visited.add(member)
            shared = {ax: row_by_id[comp_group[0]]["fields"][ax]["value"] for ax in MANDATORY_AXES}
            pvals = []
            for member in comp_group:
                pvc = row_by_id[member]["fields"].get("performance_value", {})
                if isinstance(pvc, dict) and re.match(r"^[-+]?\d+(?:\.\d+)?$", str(pvc.get("value", ""))):
                    pvals.append((member, float(pvc["value"])))
            if len(pvals) >= 2:
                vals_only = [v for _, v in pvals]
                mean_v = round(sum(vals_only) / len(vals_only), 4)
                quant_txt = (
                    f"Pooled {shared['metric']} ({shared['units']}) across {len(comp_group)} comparable docs "
                    f"gives mean={mean_v}, range=[{min(vals_only)}, {max(vals_only)}]."
                )
            else:
                quant_txt = f"Comparable across all 6 axes for {comp_group}; numeric synthesis stratified qualitatively."
            comparable_subsets.append({
                "subset_id": f"SUBSET-{len(comparable_subsets) + 1}",
                "documents": comp_group,
                "shared_conditions": shared,
                "quantitative_synthesis": quant_txt,
            })

    # Noncomparable conditions list
    pooled_docs = {d for sub in comparable_subsets for d in sub["documents"]}
    for row in matrix:
        did = row["source_document_id"]
        if did not in pooled_docs and noncomp_doc_axes.get(did):
            noncomparable_conditions.append({
                "source_document_id": did,
                "noncomparable_axes": sorted(noncomp_doc_axes[did]),
                "reason": f"Excluded from pooled quantitative synthesis due to noncomparable {sorted(noncomp_doc_axes[did])}.",
            })
    if not noncomparable_conditions and noncomparable_pairs:
        for pair in sorted(tuple(sorted(p)) for p in noncomparable_pairs):
            noncomparable_conditions.append({
                "source_document_id": pair[1],
                "noncomparable_axes": sorted(noncomp_doc_axes.get(pair[1], {"comparability_mismatch"})),
                "reason": f"Pair {pair[0]} vs {pair[1]} is not comparable across all 6 mandatory axes.",
            })

    # Preserve minority findings explicitly (never smooth away!)
    dir_counts: dict[str, list[dict[str, Any]]] = {}
    for row in matrix:
        if row["claim_direction"] in ("positive", "negative"):
            dir_counts.setdefault(row["claim_direction"], []).append(row)
    minority_findings: list[dict[str, Any]] = []
    if "positive" in dir_counts and "negative" in dir_counts:
        maj_dir = "positive" if len(dir_counts["positive"]) >= len(dir_counts["negative"]) else "negative"
        min_dir = "negative" if maj_dir == "positive" else "positive"
        for mrow in dir_counts[min_dir]:
            kf = mrow["fields"].get("key_finding", {})
            lim = mrow["fields"].get("assumptions_or_limitations", {})
            minority_findings.append({
                "source_document_id": mrow["source_document_id"],
                "paragraph_id": kf.get("paragraph_id") or "P001",
                "verbatim_excerpt": kf.get("verbatim_excerpt") or str(kf.get("value", "")),
                "minority_direction": min_dir,
                "majority_direction": maj_dir,
                "explanation": f"Preserved {min_dir} finding contrary to {maj_dir} majority; context/limitation: {lim.get('value', 'see doc')}.",
            })

    return {
        "comparability_assessment": {
            "axes_tested": list(MANDATORY_AXES),
            "pairwise_or_group_checks": checks,
        },
        "comparable_subsets": comparable_subsets,
        "noncomparable_conditions": noncomparable_conditions,
        "unreported_conditions": unreported_conditions,
        "synthesis_relations": synthesis_relations,
        "conflict_attributions": conflict_attributions,
        "minority_findings_preserved": minority_findings,
    }


def analyze_corpus(input_dir: Path, case_path: Path | None = None, workorder_path: Path | None = None) -> dict[str, Any]:
    case_p = case_path or (input_dir / "case.json")
    wo_p = workorder_path or (input_dir / "comparison-workorder.json")

    case_data: dict[str, Any] = json.loads(case_p.read_text(encoding="utf-8")) if case_p.exists() else {}
    workorder: dict[str, Any] = json.loads(wo_p.read_text(encoding="utf-8")) if wo_p.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    skip_names = {"case.json", "task.md", "comparison-workorder.json"}
    corpus_files = sorted(
        p for p in input_dir.rglob("*")
        if p.is_file()
        and p.name not in skip_names
        and p.suffix.lower() in {".txt", ".md", ".json", ".pdf", ".docx", ".csv", ".tsv"}
    )

    documents: list[dict[str, Any]] = []
    excluded_or_unreadable: list[dict[str, Any]] = []
    document_inventory: list[dict[str, Any]] = []
    seen_hashes: dict[str, str] = {}
    duplicates: list[dict[str, str]] = []

    for inline in workorder.get("documents", []) if isinstance(workorder.get("documents"), list) else []:
        if isinstance(inline, dict) and inline.get("source_document_id") and inline.get("paragraphs"):
            did = str(inline["source_document_id"])
            paras = [
                {
                    "paragraph_id": str(p.get("paragraph_id") or f"P{i+1:03d}"),
                    "page": int(p.get("page", 1)),
                    "text": norm_ws(str(p.get("text") or p.get("content") or "")),
                }
                for i, p in enumerate(inline["paragraphs"])
                if isinstance(p, dict) and norm_ws(str(p.get("text") or p.get("content") or ""))
            ]
            digest = hashlib.sha256(" ".join(p["text"] for p in paras).encode("utf-8")).hexdigest()
            doc_rec = {
                "source_document_id": did,
                "path": f"inline:{did}",
                "read_status": "ok" if paras else "empty",
                "paragraph_count": len(paras),
                "paragraphs": paras,
                "comparability_cues": extract_cues(paras),
                "sha256": digest,
            }
            document_inventory.append({"source_document_id": did, "read_status": doc_rec["read_status"], "paragraph_count": len(paras)})
            if paras:
                documents.append(doc_rec)
                seen_hashes[digest] = did
            else:
                excluded_or_unreadable.append({"source_document_id": did, "reason": "empty_inline_document"})

    existing_ids = {d["source_document_id"] for d in documents} | {d["source_document_id"] for d in excluded_or_unreadable}
    for fpath in corpus_files:
        rel_id = fpath.relative_to(input_dir).as_posix()
        did = fpath.name if sum(1 for p in corpus_files if p.name == fpath.name) == 1 else rel_id
        if did in existing_ids:
            continue
        paras, read_status = extract_document_paragraphs(fpath)
        digest = hashlib.sha256(fpath.read_bytes()).hexdigest()
        document_inventory.append({"source_document_id": did, "read_status": read_status, "paragraph_count": len(paras)})
        if read_status != "ok" or not paras:
            excluded_or_unreadable.append({"source_document_id": did, "read_status": read_status, "reason": f"Document could not be read ({read_status})"})
            continue
        txt_digest = hashlib.sha256(" ".join(p["text"] for p in paras).encode("utf-8")).hexdigest()
        if txt_digest in seen_hashes:
            duplicates.append({"duplicate": did, "matches": seen_hashes[txt_digest]})
        else:
            seen_hashes[txt_digest] = did
        documents.append({
            "source_document_id": did,
            "path": str(fpath),
            "read_status": "ok",
            "paragraph_count": len(paras),
            "paragraphs": paras,
            "comparability_cues": extract_cues(paras),
            "sha256": txt_digest,
        })

    extra_fields = [str(f) for f in (workorder.get("common_fields") or []) if str(f) not in CANONICAL_MATRIX_FIELDS]
    matrix = [_extract_doc_matrix_row(d, extra_fields) for d in documents]
    synth = _assess_comparability_and_synthesize(matrix, excluded_or_unreadable, documents)

    uncertainties: list[dict[str, Any]] = []
    for ex in excluded_or_unreadable:
        uncertainties.append({
            "issue_type": ex.get("read_status", "unreadable_document"),
            "source_document_id": ex["source_document_id"],
            "description": ex["reason"],
        })
    for u in synth["unreported_conditions"][:10]:
        uncertainties.append({
            "issue_type": "unreported_condition",
            "source_document_id": u["source_document_id"],
            "description": u["description"],
        })

    if len(documents) == 0:
        status = "cannot_determine"
    elif excluded_or_unreadable or len(documents) < 2:
        status = "partial"
    else:
        status = "success"

    evidence: list[dict[str, Any]] = []
    for row in matrix:
        for fname in ("key_finding", "primary_metric", "method", "task"):
            c = row["fields"].get(fname)
            if isinstance(c, dict) and c.get("paragraph_id") and c.get("verbatim_excerpt"):
                evidence.append({
                    "claim_id": f"EV-{len(evidence) + 1}",
                    "source_document_id": row["source_document_id"],
                    "paragraph_id": c["paragraph_id"],
                    "verbatim_excerpt": c["verbatim_excerpt"],
                })
                break

    case_id = str(case_data.get("case_id") or workorder.get("case_id") or "UNKNOWN_CASE")
    return {
        "case_id": case_id,
        "output_contract": case_data.get("output_contract") or workorder.get("output_contract") or {},
        "workorder_present": wo_p.exists(),
        "workorder": workorder,
        "mandatory_comparability_axes": list(MANDATORY_AXES),
        "canonical_matrix_fields": list(CANONICAL_MATRIX_FIELDS),
        "document_count": len(documents) + len(excluded_or_unreadable),
        "readable_document_count": len(documents),
        "document_inventory": document_inventory,
        "duplicate_documents": duplicates,
        "excluded_or_unreadable_documents": excluded_or_unreadable,
        "documents": documents,
        "status": status,
        "status_reason": (
            f"Indexed {len(documents)} readable corpus document(s) and {len(excluded_or_unreadable)} unreadable/empty document(s); "
            f"classified {len(synth['synthesis_relations'])} synthesis relation(s), "
            f"{len(synth['comparable_subsets'])} comparable subset(s), and preserved {len(synth['minority_findings_preserved'])} minority finding(s)."
        ),
        "comparison_matrix": matrix,
        "documents_covered": [d["source_document_id"] for d in documents],
        **synth,
        "evidence": evidence,
        "uncertainties": uncertainties,
        "task_excerpt": task_md[:1500],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Index comparison-workorder.json and corpus documents.")
    parser.add_argument("--input-dir", type=Path, default=Path("/input"))
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--workorder-json", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=Path("/app/work/corpus_index.json"))
    parser.add_argument("--md-out", type=Path, default=None)
    args = parser.parse_args()

    input_dir = args.case_json.parent if args.case_json else args.input_dir
    index_payload = analyze_corpus(input_dir, args.case_json, args.workorder_json)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(index_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.md_out:
        md = [
            f"# Corpus Index & Synthesis `{index_payload['case_id']}` ({index_payload['readable_document_count']} readable / {index_payload['document_count']} total)",
            f"- Mandatory comparability axes: {index_payload['mandatory_comparability_axes']}",
            f"- Status: `{index_payload['status']}`",
            "",
        ]
        for d in index_payload["documents"]:
            md.append(f"## `{d['source_document_id']}` ({d['paragraph_count']} paragraphs)")
            for p in d["paragraphs"]:
                md.append(f"- **[{d['source_document_id']} | {p['paragraph_id']} | p.{p['page']}]** {p['text']}")
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text("\n".join(md) + "\n", encoding="utf-8")

    print(json.dumps({
        "case_id": index_payload["case_id"],
        "documents": index_payload["document_count"],
        "readable": index_payload["readable_document_count"],
        "duplicates": len(index_payload["duplicate_documents"]),
        "status": index_payload["status"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
