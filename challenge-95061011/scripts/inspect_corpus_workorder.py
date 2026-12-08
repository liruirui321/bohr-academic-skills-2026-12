#!/usr/bin/env python3
"""Zero-dependency (Python 3.9+ stdlib) multi-document corpus indexer & comparator for challenge-95061011."""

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
POOLING_GUARDS = MANDATORY_AXES + ("dataset_or_population", "assay")
CANONICAL_MATRIX_FIELDS = ("method", "dataset_or_population", "sample_size", "primary_metric", "key_finding", "assumptions_or_limitations")
UNITS_RE = re.compile(r"(?:\b(?:mg/g|mg·g⁻¹|mmol/g|mg/L|ppm|ppb|min⁻¹|min\^-1|h⁻¹|h\^-1|mV|kJ/mol|°C|K|nm|μm|ms|s|S/cm|mAh/g)\b|%)")
TF_LOC_RE = re.compile(r"\b((?:Table|Figure|Fig\.?)\s*[A-Za-z0-9.-]+)", re.I)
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
    "assay": ("assay", "assay_type", "experimental_assay"),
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
POSITIVE_CUES = re.compile(r"\b(?:improv\w+|increas\w+|gain|boost\w+|outperform\w+|higher|effective|enhanc\w+|reach\w+|superior)\b|(?:^|(?<=[\s(\[:=,]))\+\d+(?:\.\d+)?\s*%?", re.I)
NEGATIVE_CUES = re.compile(r"\b(?:decreas\w+|degrad\w+|fail\w+|drop\w+|worse|no significant|no improvement|inferior|harm\w+|suppress\w+|inhibits?)\b|(?:^|(?<=[\s(\[:=,]))-\d+(?:\.\d+)?\s*%?", re.I)
SAMPLE_SIZE_RE = re.compile(r"(?:\bn\s*=\s*(\d+)\b|\b(\d+)\s+(?:samples?|patients?|subjects?|targets?|batches?|trials?|documents?|assays?)\b)", re.I)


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


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def norm_cmp(text: str) -> str:
    return norm_ws(text).lower()


def extract_pdf_paragraphs(pdf_path: Path) -> tuple[list[dict[str, Any]], str]:
    def _decode(raw_b: bytes) -> str:
        out, i, mp = bytearray(), 0, {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}
        while i < len(raw_b):
            if raw_b[i] == 0x5C and i + 1 < len(raw_b):
                out.append(mp.get(raw_b[i + 1], raw_b[i + 1]))
                i += 2
            else:
                out.append(raw_b[i])
                i += 1
        try:
            return out.decode("utf-8")
        except UnicodeDecodeError:
            return out.decode("latin-1", errors="replace")

    text_pages: list[tuple[int, str]] = []
    if pdftotext_bin := shutil.which("pdftotext"):
        try:
            proc = subprocess.run([pdftotext_bin, "-layout", str(pdf_path), "-"], capture_output=True, text=True, check=False, timeout=60)
            if proc.returncode == 0 and proc.stdout.strip():
                chunks = proc.stdout.split("\f")
                text_pages = [(i, ch) for i, ch in enumerate(chunks, 1) if not (i == len(chunks) and not ch.strip())]
        except (OSError, subprocess.TimeoutExpired):
            pass
    raw = pdf_path.read_bytes()
    if not text_pages:
        for idx, m in enumerate(re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL), start=1):
            chunk = m.group(1)
            try:
                chunk = zlib.decompress(chunk)
            except zlib.error:
                pass
            if parts := [_decode(t.group(1)) for t in re.finditer(rb"\(((?:\\.|[^\\)])*)\)\s*(?:Tj|')", chunk, re.DOTALL)]:
                text_pages.append((idx, "\n".join(parts)))
    paras = [{"paragraph_id": f"P{i:03d}", "page": pg, "text": cl} for i, (pg, cl) in enumerate(((pg_n, norm_ws(ch)) for pg_n, pg_t in text_pages for ch in re.split(r"\n\s*\n", pg_t) if norm_ws(ch)), 1)]
    return (paras, "ok") if paras else ([], "unreadable" if not raw.startswith(b"%PDF") else ("encrypted" if b"/Encrypt" in raw else "needs_ocr"))


def extract_document_paragraphs(path: Path) -> tuple[list[dict[str, Any]], str]:
    if path.stat().st_size == 0:
        return [], "empty"
    sfx = path.suffix.lower()
    if sfx == ".pdf":
        return extract_pdf_paragraphs(path)
    if sfx == ".docx":
        try:
            paras = []
            with zipfile.ZipFile(path) as zf:
                if "word/document.xml" in zf.namelist():
                    for p in ET.fromstring(zf.read("word/document.xml")).iter():
                        if p.tag.endswith("}p") and (t := norm_ws("".join(e.text or "" for e in p.iter() if e.tag.endswith("}t")))):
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
            out = [{"paragraph_id": str(it.get("paragraph_id") or f"P{i:03d}") if isinstance(it, dict) else f"P{i:03d}", "page": int(it.get("page", 1)) if isinstance(it, dict) else 1, "text": txt} for i, it in enumerate(data["paragraphs"], 1) if (txt := norm_ws(str(it.get("text") or it.get("content") or "")) if isinstance(it, dict) else norm_ws(str(it)))]
            return out, ("ok" if out else "empty")
        txt = norm_ws(json.dumps(data, ensure_ascii=False))
        return ([{"paragraph_id": "P001", "page": 1, "text": txt}] if txt else []), ("ok" if txt else "empty")
    if sfx in (".csv", ".tsv"):
        with path.open(encoding="utf-8-sig", errors="replace", newline="") as fh:
            out = [{"paragraph_id": f"P{i:03d}", "page": 1, "text": line} for i, row in enumerate(csv.reader(fh, delimiter="\t" if sfx == ".tsv" else ","), 1) if (line := norm_ws(" | ".join(row)))]
        return out, ("ok" if out else "empty")
    out = [
        {"paragraph_id": m.group(1) if (m := re.match(r"^\[?(P\d{2,4})\]?[:\s]+(.+)$", txt)) else f"P{i:03d}", "page": 1, "text": norm_ws(m.group(2)) if m else txt}
        for i, chunk in enumerate(re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig", errors="replace")), 1)
        if (txt := norm_ws(chunk))
    ]
    return out, ("ok" if out else "empty")


def extract_cues(paragraphs: list[dict[str, Any]]) -> dict[str, list[str]]:
    full = " ".join(p["text"] for p in paragraphs)
    return {ax: sorted({norm_ws(m.group(0)) for m in pat.finditer(full)})[:15] for ax, pat in COMPARABILITY_CUES.items()}


def _make_not_reported(did: str) -> dict[str, Any]:
    return {"value": "not_reported_in_doc", "cell_status": "not_reported", "source_document_id": did, "paragraph_id": None}


def _make_cell(did: str, pid: str, page: int, val: Any, excerpt: str, unit: str = "none", metric: str = "") -> dict[str, Any]:
    ex = norm_ws(excerpt)[:220]
    tf_m = TF_LOC_RE.search(ex)
    loc = f"{did} | p.{page} | {pid}" + (f" | {tf_m.group(1)}" if tf_m else "")
    cell: dict[str, Any] = {"value": val, "unit": unit, "source_document_id": did, "paragraph_id": pid, "page": page, "locator": loc, "verbatim_excerpt": ex, "cell_status": "reported"}
    if metric:
        cell["metric"] = metric
    return cell


def _extract_labeled_pairs(paragraphs: list[dict[str, Any]]) -> dict[str, tuple[str, str, int, str]]:
    found: dict[str, tuple[str, str, int, str]] = {}
    alias_to_canon = {a.lower(): c for c, als in LABELED_FIELD_PATTERNS.items() for a in als}
    key_pat = re.compile(r"(?:^|[;|]\s*)(" + "|".join(re.escape(a) for a in sorted(alias_to_canon, key=len, reverse=True)) + r")\s*:\s*([^;|]+)", re.I)
    for p in paragraphs:
        for m in key_pat.finditer(p["text"]):
            canon, raw_v = alias_to_canon.get(m.group(1).strip().lower()), norm_ws(m.group(2)).rstrip(".")
            if canon and raw_v and canon not in found:
                found[canon] = (raw_v, p["paragraph_id"], int(p.get("page", 1)), m.group(0).strip(" ;|"))
    return found


def _infer_num_unit(val_str: str) -> tuple[str | None, str]:
    m = re.search(r"([-+]?\d+(?:\.\d+)?)\s*(%|mg/g|mmol/g|mg/L|ppm|ppb|min\^-1|min⁻¹|h\^-1|h⁻¹|S/cm|mAh/g)?", val_str)
    return (m.group(1), m.group(2) or "unit_not_reported") if m else (None, "unit_not_reported")


def _extract_doc_matrix_row(doc: dict[str, Any], extra_fields: list[str]) -> dict[str, Any]:
    did, paras = doc["source_document_id"], doc["paragraphs"]
    labeled = _extract_labeled_pairs(paras)
    fields: dict[str, Any] = {}

    def set_labeled(cname: str) -> bool:
        if cname not in labeled:
            return False
        val, pid, pg, ex = labeled[cname]
        fields[cname] = _make_not_reported(did) if norm_cmp(val) in NOT_REPORTED_TOKENS else _make_cell(did, pid, pg, val, ex)
        return True

    for f in ("task", "method", "dataset_or_population", "assay", "sample_size", "material", "pollutant", "budget", "metric", "units", "key_finding", "assumptions_or_limitations", "year", "version"):
        set_labeled(f)

    prose_fallbacks = (
        ("task", COMPARABILITY_CUES["task"], lambda m, t: m.group(0).lower()),
        ("method", re.compile(r"\b(?:using|via|method|model|catalyst|approach|framework|trained|synthesized)\b", re.I), lambda m, t: t[:120]),
        ("units", UNITS_RE, lambda m, t: m.group(0)),
        ("budget", COMPARABILITY_CUES["budget"], lambda m, t: m.group(0)),
        ("assumptions_or_limitations", re.compile(r"\b(?:limitation|caveat|assum\w+|only\s+(?:tested|evaluated)|small\s+sample|without\s+tuning|shortcoming)\b", re.I), lambda m, t: t[:160]),
    )
    for fname, pat, val_fn in prose_fallbacks:
        if fname not in fields:
            for p in paras:
                if m := pat.search(p["text"]):
                    fields[fname] = _make_cell(did, p["paragraph_id"], int(p.get("page", 1)), val_fn(m, p["text"]), p["text"])
                    break
            fields.setdefault(fname, _make_not_reported(did))

    if "dataset_or_population" not in fields:
        pc = fields.get("pollutant", {})
        fields["dataset_or_population"] = _make_cell(did, pc["paragraph_id"], int(pc.get("page", 1)), pc["value"], pc["verbatim_excerpt"]) if pc.get("cell_status") == "reported" else _make_not_reported(did)
    if "sample_size" not in fields:
        for p in paras:
            if m := SAMPLE_SIZE_RE.search(p["text"]):
                fields["sample_size"] = _make_cell(did, p["paragraph_id"], int(p.get("page", 1)), int(m.group(1) or m.group(2)), m.group(0), unit="samples")
                break
        fields.setdefault("sample_size", _make_not_reported(did))
    elif fields["sample_size"].get("cell_status") == "reported" and re.search(r"\d+", str(fields["sample_size"]["value"])) and fields["sample_size"].get("unit") in ("none", ""):
        fields["sample_size"]["unit"] = "samples"

    if "metric" not in fields:
        if fields.get("primary_metric", {}).get("cell_status") == "not_reported":
            fields["metric"] = _make_not_reported(did)
        else:
            for p in paras:
                if m := COMPARABILITY_CUES["metric"].search(p["text"]):
                    fields["metric"] = _make_cell(did, p["paragraph_id"], int(p.get("page", 1)), m.group(0).lower(), p["text"])
                    break
            fields.setdefault("metric", _make_not_reported(did))
    if fields["metric"].get("cell_status") == "reported" and fields["units"].get("cell_status") == "reported":
        fields["metric"]["unit"] = str(fields["units"]["value"])

    fields.setdefault("material", _make_not_reported(did))
    if "pollutant" not in fields:
        dc = fields["dataset_or_population"]
        fields["pollutant"] = _make_cell(did, dc["paragraph_id"], int(dc.get("page", 1)), dc["value"], dc["verbatim_excerpt"]) if dc.get("cell_status") == "reported" else _make_not_reported(did)

    explicit_nr = any(k in labeled and norm_cmp(labeled[k][0]) in NOT_REPORTED_TOKENS for k in ("primary_metric", "metric"))
    if explicit_nr and "performance_value" not in labeled:
        fields["primary_metric"] = fields["performance_value"] = _make_not_reported(did)
        if "metric" not in labeled or norm_cmp(labeled["metric"][0]) in NOT_REPORTED_TOKENS:
            fields["metric"] = _make_not_reported(did)
    elif "performance_value" in labeled:
        pv_raw, pv_pid, pv_pg, pv_ex = labeled["performance_value"]
        if norm_cmp(pv_raw) in NOT_REPORTED_TOKENS:
            fields["primary_metric"] = fields["performance_value"] = _make_not_reported(did)
        else:
            num_s, u_s = _infer_num_unit(pv_raw)
            if u_s == "unit_not_reported" and fields["units"].get("cell_status") == "reported":
                u_s = str(fields["units"]["value"])
            m_name = str(fields["metric"]["value"]) if fields["metric"].get("cell_status") == "reported" else "primary_metric"
            fields["performance_value"] = _make_cell(did, pv_pid, pv_pg, num_s or pv_raw, pv_ex, unit=u_s, metric=m_name)
            fields["primary_metric"] = _make_cell(did, pv_pid, pv_pg, f"{m_name}: {pv_raw}", pv_ex, unit=u_s, metric=m_name)
    elif "primary_metric" in labeled:
        pm_raw, pm_pid, pm_pg, pm_ex = labeled["primary_metric"]
        if norm_cmp(pm_raw) in NOT_REPORTED_TOKENS:
            fields["primary_metric"] = fields["performance_value"] = _make_not_reported(did)
        else:
            num_s, u_s = _infer_num_unit(pm_raw)
            if u_s == "unit_not_reported" and fields["units"].get("cell_status") == "reported":
                u_s = str(fields["units"]["value"])
            fields["primary_metric"] = _make_cell(did, pm_pid, pm_pg, pm_raw, pm_ex, unit=u_s)
            if num_s is not None:
                fields["performance_value"] = _make_cell(did, pm_pid, pm_pg, num_s, pm_ex, unit=u_s, metric=str(fields["metric"]["value"]))
    else:
        pv_cell = None
        for p in paras:
            cleaned_p = re.sub(r"\b\d+(?:\.\d+)?\s*%\s*(?:binder|wt|loading|rh|humidity)\b", " ", p["text"], flags=re.I)
            if m := re.search(r"([-+]?\d+(?:\.\d+)?)\s*(%|mg/g|mmol/g|min\^-1|min⁻¹|h\^-1|S/cm|mAh/g)", cleaned_p):
                m_name = str(fields["metric"]["value"]) if fields["metric"].get("cell_status") == "reported" else "reported_metric"
                pv_cell = _make_cell(did, p["paragraph_id"], int(p.get("page", 1)), m.group(1), p["text"], unit=m.group(2), metric=m_name)
                break
        if pv_cell:
            fields["performance_value"] = pv_cell
            fields["primary_metric"] = _make_cell(did, pv_cell["paragraph_id"], int(pv_cell["page"]), f"{pv_cell['metric']}: {pv_cell['value']} {pv_cell['unit']}", pv_cell["verbatim_excerpt"], unit=pv_cell["unit"], metric=pv_cell["metric"])
        else:
            fields["primary_metric"] = fields["performance_value"] = _make_not_reported(did)

    if "key_finding" not in fields:
        for p in paras:
            if POSITIVE_CUES.search(p["text"]) or NEGATIVE_CUES.search(p["text"]):
                fields["key_finding"] = _make_cell(did, p["paragraph_id"], int(p.get("page", 1)), p["text"][:160], p["text"])
                break
        fields.setdefault("key_finding", _make_not_reported(did))

    for ef in extra_fields:
        if ef not in fields:
            set_labeled(ef)
            fields.setdefault(ef, _make_not_reported(did))

    kf_txt = str(fields["key_finding"].get("value", "")) if fields["key_finding"].get("cell_status") == "reported" else ""
    pv_c = fields.get("performance_value", {})
    pv_txt = str(pv_c.get("value", "")) if isinstance(pv_c, dict) and pv_c.get("cell_status") == "reported" else ""
    combined = f"{kf_txt} {pv_txt}".strip()
    neg_hit = bool(re.match(r"^\s*-\d+(?:\.\d+)?\s*%?$", pv_txt)) or bool(NEGATIVE_CUES.search(combined))
    pos_hit = bool(re.match(r"^\s*\+\d+(?:\.\d+)?\s*%?$", pv_txt)) or bool(POSITIVE_CUES.search(re.sub(r"\b(?:no|not|without|lack\s+of)\s+(?:\w+\s+){0,2}(?:improv\w+|gain\w*|enhanc\w+|increas\w+|effect\w*)", " ", combined, flags=re.I)))
    if neg_hit and not pos_hit:
        cdir = "negative"
    elif pos_hit and not neg_hit:
        cdir = "positive"
    elif pos_hit and neg_hit:
        cdir = "negative" if (re.match(r"^\s*-\d+(?:\.\d+)?\s*%?$", pv_txt) or re.search(r"\bno\s+(?:net\s+|significant\s+)?improv\w*|\bdrop\w*|\bdecreas\w*|\bnegative|\binhibit\w*", combined, re.I)) else "mixed"
    else:
        cdir = "neutral_or_unreported"

    pid0, pg0, ex0 = (paras[0]["paragraph_id"], int(paras[0].get("page", 1)), paras[0]["text"]) if paras else ("P001", 1, did)
    head_txt = did + " " + " ".join(p["text"] for p in paras[:2])
    if "year" not in fields and (my := re.search(r"\b(20[0-2]\d|199\d)\b", head_txt)):
        fields["year"] = _make_cell(did, pid0, pg0, my.group(1), ex0)
    if "version" not in fields and (mv := re.search(r"\b(v\d+(?:\.\d+)?)\b", head_txt, re.I)):
        fields["version"] = _make_cell(did, pid0, pg0, mv.group(1).lower(), ex0)
    return {"source_document_id": did, "claim_direction": cdir, "fields": fields}


def _cell_val(row: dict[str, Any], fname: str) -> str:
    cell = row["fields"].get(fname, {})
    if not isinstance(cell, dict) or cell.get("cell_status") == "not_reported":
        return "not_reported"
    v = norm_cmp(str(cell.get("value", "")))
    return "not_reported" if v in NOT_REPORTED_TOKENS else v


def _assess_comparability_and_synthesize(matrix: list[dict[str, Any]]) -> dict[str, Any]:
    checks, noncomp_pairs, noncomp_conditions, unrep_conditions = [], set(), [], []
    synthesis_relations, conflict_attributions, noncomp_doc_axes = [], [], {}

    for row in matrix:
        did = row["source_document_id"]
        for fname, cell in row["fields"].items():
            if isinstance(cell, dict) and (cell.get("cell_status") == "not_reported" or str(cell.get("value", "")).lower() in NOT_REPORTED_TOKENS):
                unrep_conditions.append({"source_document_id": did, "field": fname, "description": f"Field '{fname}' was not reported in {did}."})

    def prov_for(row: dict[str, Any]) -> dict[str, Any]:
        for pf in ("key_finding", "primary_metric", "method", "task"):
            c = row["fields"].get(pf)
            if isinstance(c, dict) and c.get("paragraph_id"):
                return {"source_document_id": row["source_document_id"], "paragraph_id": str(c["paragraph_id"]), "page": int(c.get("page", 1)), "locator": str(c.get("locator", "")), "verbatim_excerpt": str(c.get("verbatim_excerpt", ""))}
        return {"source_document_id": row["source_document_id"], "paragraph_id": "P001", "page": 1, "locator": f"{row['source_document_id']} | p.1 | P001", "verbatim_excerpt": ""}

    for i in range(len(matrix)):
        for j in range(i + 1, len(matrix)):
            r1, r2 = matrix[i], matrix[j]
            d1, d2 = r1["source_document_id"], r2["source_document_id"]
            axis_status, diff_axes, unrep_axes, extra_guard_diffs = {}, [], [], []
            for ax in MANDATORY_AXES:
                v1, v2 = _cell_val(r1, ax), _cell_val(r2, ax)
                if v1 == "not_reported" or v2 == "not_reported":
                    axis_status[ax] = "unreported"
                    unrep_axes.append(ax)
                elif v1 == v2:
                    axis_status[ax] = "comparable"
                else:
                    axis_status[ax] = "noncomparable"
                    diff_axes.append(ax)
            for gx in ("dataset_or_population", "assay"):
                g1, g2 = _cell_val(r1, gx), _cell_val(r2, gx)
                if g1 != "not_reported" and g2 != "not_reported" and g1 != g2:
                    extra_guard_diffs.append(gx)

            all_diffs = diff_axes + extra_guard_diffs
            overall_comp = (not all_diffs and not unrep_axes)
            if not overall_comp:
                noncomp_pairs.add(frozenset((d1, d2)))
                for ax in all_diffs:
                    noncomp_doc_axes.setdefault(d1, set()).add(ax)
                    noncomp_doc_axes.setdefault(d2, set()).add(ax)
            rationale = "; ".join(([f"Differs on {all_diffs}"] if all_diffs else []) + ([f"Unreported on {unrep_axes}"] if unrep_axes else [])) or "All comparability axes, dataset, and assay align."
            checks.append({"group": [d1, d2], "axis_status": axis_status, "overall_comparable": overall_comp, "rationale": rationale})

            ver1, ver2, yr1, yr2 = _cell_val(r1, "version"), _cell_val(r2, "version"), _cell_val(r1, "year"), _cell_val(r2, "year")
            mat1, mat2, pol1, pol2, task1, task2 = _cell_val(r1, "material"), _cell_val(r2, "material"), _cell_val(r1, "pollutant"), _cell_val(r2, "pollutant"), _cell_val(r1, "task"), _cell_val(r2, "task")
            p1, p2 = prov_for(r1), prov_for(r2)
            base1 = re.sub(r"[_-]?(?:v\d+|20\d{2}|revised|preprint)", "", Path(d1).stem.lower())
            base2 = re.sub(r"[_-]?(?:v\d+|20\d{2}|revised|preprint)", "", Path(d2).stem.lower())
            has_v1, has_v2 = ver1 not in ("", "not_reported", "not_reported_in_doc"), ver2 not in ("", "not_reported", "not_reported_in_doc")
            has_y1, has_y2 = yr1 not in ("", "not_reported", "not_reported_in_doc"), yr2 not in ("", "not_reported", "not_reported_in_doc")
            is_ver = (has_v1 and has_v2 and ver1 != ver2 and (base1 == base2 or (mat1 == mat2 and pol1 == pol2 and mat1 not in ("", "not_reported")))) or (base1 == base2 and base1 != "" and ((has_y1 and has_y2 and yr1 != yr2) or (ver1 != ver2)))

            dir1, dir2 = r1["claim_direction"], r2["claim_direction"]
            pv1_c, pv2_c = r1["fields"].get("performance_value", {}), r2["fields"].get("performance_value", {})
            pv1 = float(pv1_c["value"]) if isinstance(pv1_c, dict) and re.match(r"^[-+]?\d+(?:\.\d+)?$", str(pv1_c.get("value", ""))) else None
            pv2 = float(pv2_c["value"]) if isinstance(pv2_c, dict) and re.match(r"^[-+]?\d+(?:\.\d+)?$", str(pv2_c.get("value", ""))) else None
            same_scope = (task1 == task2 and (mat1 == mat2 or (mat1 == "not_reported" and mat2 == "not_reported")) and (pol1 == pol2 or (pol1 == "not_reported" and pol2 == "not_reported")))
            num_conflict = same_scope and pv1 is not None and pv2 is not None and _cell_val(r1, "metric") == _cell_val(r2, "metric") and _cell_val(r1, "units") == _cell_val(r2, "units") and ((pv1 * pv2 < 0) or (abs(pv1 - pv2) / max(abs(pv1), abs(pv2), 1e-9) > 0.25))

            if is_ver:
                rel_type, summary = "version_time_evolution", f"{d1} ({ver1 if ver1 != 'not_reported' else yr1}) -> {d2} ({ver2 if ver2 != 'not_reported' else yr2}) documents protocol/version evolution."
            elif (same_scope and ({dir1, dir2} == {"positive", "negative"})) or num_conflict:
                rel_type, summary = "direct_contradiction", f"Direct claim/numerical contradiction between {d1} ({dir1}) and {d2} ({dir2}) on shared scope."
                conflict_attributions.append({"conflict_id": f"CONF-{len(conflict_attributions)+1}", "relation_type": "direct_contradiction", "documents_involved": [d1, d2], "consistency_label": "contradictory", "attributed_factors": all_diffs or ["experimental_condition_or_sample_regime"], "explanation": summary, "provenance": [p1, p2]})
            elif overall_comp and dir1 == dir2 and dir1 != "neutral_or_unreported":
                rel_type, summary = "corroborated_agreement", f"{d1} and {d2} corroborate {dir1} outcomes under matched comparability conditions."
                if pv1 is not None and pv2 is not None and abs(pv1 - pv2) > 1e-6:
                    conflict_attributions.append({"conflict_id": f"CONF-{len(conflict_attributions)+1}", "relation_type": "corroborated_agreement", "documents_involved": [d1, d2], "consistency_label": "consistent" if abs(pv1 - pv2) / max(abs(pv1), abs(pv2), 1e-9) <= 0.1 else "partially_consistent", "attributed_factors": ["batch_or_surface_state_variance"], "explanation": f"Both report {dir1} results ({pv1} vs {pv2} {_cell_val(r1, 'units')}).", "provenance": [p1, p2]})
            else:
                rel_type, summary = "complementary_scope", f"{d1} and {d2} address complementary scopes ({all_diffs or unrep_axes})."
            synthesis_relations.append({"relation_id": f"REL-{len(synthesis_relations)+1}", "relation_type": rel_type, "documents": [d1, d2], "summary": summary, "sides": [{"side": "A", "claim_direction": dir1, **p1}, {"side": "B", "claim_direction": dir2, **p2}]})

    visited, comparable_subsets, row_by_id = set(), [], {r["source_document_id"]: r for r in matrix}
    for row in matrix:
        did = row["source_document_id"]
        if did in visited:
            continue
        grp = [did]
        for other in matrix:
            od = other["source_document_id"]
            if od != did and od not in visited and all(frozenset((od, m)) not in noncomp_pairs for m in grp):
                grp.append(od)
        if len(grp) >= 2:
            visited.update(grp)
            shared = {ax: row_by_id[grp[0]]["fields"][ax]["value"] for ax in MANDATORY_AXES}
            pvals = [float(pvc["value"]) for m in grp if isinstance((pvc := row_by_id[m]["fields"].get("performance_value", {})), dict) and re.match(r"^[-+]?\d+(?:\.\d+)?$", str(pvc.get("value", "")))]
            qtxt = f"Pooled {shared['metric']} ({shared['units']}) across {len(grp)} comparable docs gives mean={round(sum(pvals)/len(pvals), 4)}, range=[{min(pvals)}, {max(pvals)}]." if len(pvals) >= 2 else f"Comparable across all axes for {grp}; qualitative synthesis."
            comparable_subsets.append({"subset_id": f"SUBSET-{len(comparable_subsets)+1}", "documents": grp, "shared_conditions": shared, "quantitative_synthesis": qtxt})

    pooled_docs = {d for sub in comparable_subsets for d in sub["documents"]}
    for row in matrix:
        did = row["source_document_id"]
        if did not in pooled_docs and noncomp_doc_axes.get(did):
            noncomp_conditions.append({"source_document_id": did, "noncomparable_axes": sorted(noncomp_doc_axes[did]), "reason": f"Excluded from pooled quantitative synthesis due to noncomparable {sorted(noncomp_doc_axes[did])}."})
    if not noncomp_conditions and noncomp_pairs:
        for pair in sorted(tuple(sorted(p)) for p in noncomp_pairs):
            noncomp_conditions.append({"source_document_id": pair[1], "noncomparable_axes": sorted(noncomp_doc_axes.get(pair[1], {"comparability_mismatch"})), "reason": f"Pair {pair[0]} vs {pair[1]} is not comparable across all guards."})

    dir_counts: dict[str, list[dict[str, Any]]] = {}
    for row in matrix:
        if row["claim_direction"] in ("positive", "negative"):
            dir_counts.setdefault(row["claim_direction"], []).append(row)
    minority_findings = []
    if "positive" in dir_counts and "negative" in dir_counts:
        maj_dir = "positive" if len(dir_counts["positive"]) >= len(dir_counts["negative"]) else "negative"
        min_dir = "negative" if maj_dir == "positive" else "positive"
        for mrow in dir_counts[min_dir]:
            kf, lim = mrow["fields"].get("key_finding", {}), mrow["fields"].get("assumptions_or_limitations", {})
            minority_findings.append({"source_document_id": mrow["source_document_id"], "paragraph_id": kf.get("paragraph_id") or "P001", "page": int(kf.get("page", 1)), "locator": kf.get("locator", ""), "verbatim_excerpt": kf.get("verbatim_excerpt") or str(kf.get("value", "")), "minority_direction": min_dir, "majority_direction": maj_dir, "explanation": f"Preserved {min_dir} finding contrary to {maj_dir} majority; boundary/limitation: {lim.get('value', 'see doc')}."})

    return {
        "comparability_assessment": {"axes_tested": list(MANDATORY_AXES), "pairwise_or_group_checks": checks},
        "comparable_subsets": comparable_subsets, "noncomparable_conditions": noncomp_conditions,
        "unreported_conditions": unrep_conditions, "synthesis_relations": synthesis_relations,
        "conflict_attributions": conflict_attributions, "minority_findings_preserved": minority_findings,
    }


def analyze_corpus(input_dir: Path, case_path: Path | None = None, workorder_path: Path | None = None) -> dict[str, Any]:
    case_p = case_path or (input_dir / "case.json")
    wo_p = workorder_path or (input_dir / "comparison-workorder.json")
    case_data = json.loads(case_p.read_text(encoding="utf-8-sig")) if case_p.exists() else {}
    workorder = json.loads(wo_p.read_text(encoding="utf-8-sig")) if wo_p.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    skip_names = {"case.json", "task.md", "comparison-workorder.json"}
    corpus_files = sorted(p for p in input_dir.rglob("*") if p.is_file() and not p.name.startswith(".") and p.name not in skip_names and p.suffix.lower() in {".txt", ".md", ".json", ".pdf", ".docx", ".csv", ".tsv"})
    documents, excluded_or_unreadable, document_inventory, seen_hashes, duplicates = [], [], [], {}, []

    def add_doc(did: str, path_str: str, paras: list[dict[str, Any]], read_status: str) -> None:
        document_inventory.append({"source_document_id": did, "read_status": read_status, "paragraph_count": len(paras)})
        if read_status != "ok" or not paras:
            excluded_or_unreadable.append({"source_document_id": did, "read_status": read_status, "reason": f"Document could not be read ({read_status})"})
            return
        digest = hashlib.sha256(" ".join(p["text"] for p in paras).encode("utf-8")).hexdigest()
        if digest in seen_hashes:
            duplicates.append({"duplicate": did, "matches": seen_hashes[digest]})
        else:
            seen_hashes[digest] = did
        documents.append({"source_document_id": did, "path": path_str, "read_status": "ok", "paragraph_count": len(paras), "paragraphs": paras, "comparability_cues": extract_cues(paras), "sha256": digest})

    for inline in workorder.get("documents", []) if isinstance(workorder.get("documents"), list) else []:
        if isinstance(inline, dict) and inline.get("source_document_id") and inline.get("paragraphs"):
            did = str(inline["source_document_id"])
            paras = [{"paragraph_id": str(p.get("paragraph_id") or f"P{i+1:03d}"), "page": int(p.get("page", 1)), "text": norm_ws(str(p.get("text") or p.get("content") or ""))} for i, p in enumerate(inline["paragraphs"]) if isinstance(p, dict) and norm_ws(str(p.get("text") or p.get("content") or ""))]
            add_doc(did, f"inline:{did}", paras, "ok" if paras else "empty")

    existing_ids = {d["source_document_id"] for d in document_inventory}
    for fpath in corpus_files:
        did = fpath.name if sum(1 for p in corpus_files if p.name == fpath.name) == 1 else fpath.relative_to(input_dir).as_posix()
        if did not in existing_ids:
            paras, read_status = extract_document_paragraphs(fpath)
            add_doc(did, str(fpath), paras, read_status)

    extra_fields = [str(f) for f in (workorder.get("common_fields") or []) if str(f) not in CANONICAL_MATRIX_FIELDS]
    matrix = [_extract_doc_matrix_row(d, extra_fields) for d in documents]
    synth = _assess_comparability_and_synthesize(matrix)

    status = "cannot_determine" if not documents else ("partial" if (excluded_or_unreadable or len(documents) < 2) else "success")
    uncertainties: list[dict[str, Any]] = []
    if status != "success":
        uncertainties.extend({"issue_type": ex.get("read_status", "unreadable_document"), "source_document_id": ex["source_document_id"], "description": ex["reason"]} for ex in excluded_or_unreadable)
        uncertainties.extend({"issue_type": "unreported_condition", "source_document_id": u["source_document_id"], "description": u["description"]} for u in synth["unreported_conditions"] if u["field"] in MANDATORY_AXES or u["field"] == "primary_metric")
    evidence = [
        {"claim_id": f"EV-{i}", "source_document_id": row["source_document_id"], "paragraph_id": c["paragraph_id"], "page": int(c.get("page", 1)), "locator": c.get("locator", ""), "verbatim_excerpt": c["verbatim_excerpt"]}
        for i, (row, c) in enumerate(((r, next((r["fields"].get(f) for f in ("key_finding", "primary_metric", "method", "task") if isinstance(r["fields"].get(f), dict) and r["fields"][f].get("paragraph_id") and r["fields"][f].get("verbatim_excerpt")), None)) for r in matrix), 1) if c is not None
    ]

    return {
        "case_id": str(case_data.get("case_id") or workorder.get("case_id") or "UNKNOWN_CASE"),
        "output_contract": case_data.get("output_contract") or workorder.get("output_contract") or {},
        "workorder_present": wo_p.exists(), "workorder": workorder,
        "mandatory_comparability_axes": list(MANDATORY_AXES), "canonical_matrix_fields": list(CANONICAL_MATRIX_FIELDS),
        "document_count": len(documents) + len(excluded_or_unreadable), "readable_document_count": len(documents),
        "document_inventory": document_inventory, "duplicate_documents": duplicates,
        "excluded_or_unreadable_documents": excluded_or_unreadable, "documents": documents,
        "status": status,
        "status_reason": f"Indexed {len(documents)} readable corpus document(s) and {len(excluded_or_unreadable)} unreadable/empty document(s); classified {len(synth['synthesis_relations'])} synthesis relation(s), {len(synth['comparable_subsets'])} comparable subset(s), and preserved {len(synth['minority_findings_preserved'])} minority finding(s).",
        "comparison_matrix": matrix, "documents_covered": [d["source_document_id"] for d in documents],
        **synth, "evidence": evidence, "uncertainties": uncertainties, "task_excerpt": task_md[:1500],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Index comparison-workorder.json and corpus documents.")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--workorder-json", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=Path("/app/work/corpus_index.json"))
    parser.add_argument("--md-out", type=Path, default=None)
    args = parser.parse_args()

    in_dir = discover_input_dir(args.input_dir or None, args.case_json)
    index_payload = analyze_corpus(in_dir, args.case_json, args.workorder_json)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(index_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md = [f"# Corpus Index & Synthesis `{index_payload['case_id']}` ({index_payload['readable_document_count']}/{index_payload['document_count']})", f"- Status: `{index_payload['status']}`", ""]
        for d in index_payload["documents"]:
            md.append(f"## `{d['source_document_id']}` ({d['paragraph_count']} paragraphs)")
            md.extend(f"- **[{d['source_document_id']} | {p['paragraph_id']} | p.{p['page']}]** {p['text']}" for p in d["paragraphs"])
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps({"case_id": index_payload["case_id"], "documents": index_payload["document_count"], "readable": index_payload["readable_document_count"], "status": index_payload["status"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
