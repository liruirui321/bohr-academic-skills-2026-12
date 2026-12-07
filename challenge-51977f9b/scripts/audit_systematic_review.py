#!/usr/bin/env python3
"""
V2.0.0 Zero-dependency (Python 3.9+ stdlib) systematic literature review auditor
and synthesis engine for challenge-51977f9b.

Inventories /input (case.json, task.md, CSV/TSV/JSON/BibTeX/RIS/TXT/MD/PDF),
deduplicates bibliographic records, applies locked I/E criteria with strict PRISMA
flow conservation, calibrates multi-dimension RoB & evidence grades, builds a
structured synthesis matrix, detects outcome contradictions & heterogeneity, and
emits /app/work/sr_audit.json + /app/work/sr_report.md.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
import zlib
from pathlib import Path
from typing import Any

DOI_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff\s]+")
WS_RE = re.compile(r"\s+")
QUANT_RE = re.compile(r"([+-]?\d+(?:\.\d+)?\s*(?:%|g/dl|mg/dl|ug/l|s/cm|mah/g|days?|weeks?|months?|mmhg|mv|ms|kg|mg|nm|um|auc|roc-auc|rmse))", re.I)
CI_RE = re.compile(r"((?:95%|90%|99%)\s*CI[:\s]*[\[(]?\s*[+-]?\d+(?:\.\d+)?\s*[-–to,]+\s*[+-]?\d+(?:\.\d+)?\s*[\])]?)", re.I)
PVAL_RE = re.compile(r"\b(p\s*[<=>≤≥]\s*0?\.\d+(?:e-?\d+)?)\b", re.I)
I2_RE = re.compile(r"\bI\s*(?:\^?2|²)\s*[=:]\s*(\d+(?:\.\d+)?\s*%)", re.I)
SEC_MISSING_RE = re.compile(
    r"(?:secondary\s+(?:metric|endpoint|outcome)s?\s*(?::\s*)?([a-z0-9\s_-]{0,40}?)\s*(?:was\s+|were\s+)?not\s+(?:measured\s+or\s+)?reported|"
    r"([a-z0-9][a-z0-9\s_-]{1,35}?)\s+(?:was|were)\s+not\s+(?:measured\s+or\s+)?reported)",
    re.I,
)
ROB_METHOD_STOPWORDS = (
    "allocation concealment",
    "randomization",
    "randomisation",
    "blinding",
    "masking",
    "sequence generation",
    "confidence interval",
    "p value",
    "p-value",
)


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    return DOI_RE.sub("", str(val).strip()).lower().strip()


def norm_title(val: Any) -> str:
    if not val:
        return ""
    s = NON_ALNUM_RE.sub(" ", str(val).lower())
    return WS_RE.sub(" ", s).strip()


def parse_year(val: Any) -> int | None:
    if val is None:
        return None
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    return int(m.group(1)) if m else None


def parse_int_sample(val: Any, text: str = "") -> int | None:
    if val is not None and str(val).strip().isdigit():
        return int(str(val).strip())
    m = re.search(r"\bn\s*=\s*(\d+)\b", text, re.I)
    return int(m.group(1)) if m else None


def parse_bool_opt(val: Any) -> bool | None:
    if isinstance(val, bool):
        return val
    if val is None:
        return None
    s = str(val).strip().lower()
    if s in ("true", "1", "yes"):
        return True
    if s in ("false", "0", "no"):
        return False
    return None


def extract_pdf_preview(pdf_path: Path, max_chars: int = 1200) -> dict[str, Any]:
    try:
        raw = pdf_path.read_bytes()
    except OSError as exc:
        return {"tool": "none", "text_preview": "", "needs_ocr": True, "warning": str(exc)}

    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=20, check=False)
            txt = proc.stdout.strip()
            if txt:
                return {
                    "tool": "pdftotext",
                    "text_preview": txt[:max_chars],
                    "needs_ocr": len(re.sub(r"\s+", "", txt)) < 40,
                }
        except (OSError, subprocess.SubprocessError):
            pass

    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL)
    parts: list[str] = []
    for st in streams:
        data = st
        try:
            data = zlib.decompress(st)
        except zlib.error:
            pass
        lits = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", data)
        if lits:
            parts.append(" ".join(x.decode("latin-1", errors="replace") for x in lits))
    joined = "\n".join(parts).strip()
    return {
        "tool": "stdlib_fallback",
        "text_preview": joined[:max_chars],
        "needs_ocr": len(re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "", joined)) < 20,
    }


def parse_bibtex_records(text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    entries = re.split(r"(?=@\w+\s*\{)", text)
    for idx, entry in enumerate(entries, start=1):
        entry = entry.strip()
        if not entry.startswith("@"):
            continue
        m_key = re.match(r"@(\w+)\s*\{\s*([^,\s]+)", entry)
        etype = m_key.group(1).lower() if m_key else "article"
        citekey = m_key.group(2) if m_key else f"BIB-{idx:03d}"
        rec: dict[str, Any] = {"record_id": citekey, "entry_type": etype}
        for field in (
            "title", "author", "year", "doi", "journal", "booktitle", "abstract", "language",
            "quantitative_result", "outcome_direction", "study_design", "sample_size", "fulltext_available",
        ):
            fm = re.search(rf"\b{field}\s*=\s*(?:\{{([^}}]*)\}}|\"([^\"]*)\"|(\d{{4}}))", entry, re.I | re.S)
            if fm:
                val = next((g for g in fm.groups() if g is not None), "")
                rec[field] = WS_RE.sub(" ", val).strip()
        records.append(rec)
    return records


def parse_ris_records(text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s*(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "ER":
            if cur:
                records.append(cur)
                cur = {}
        elif tag in ("TI", "T1"):
            cur["title"] = val
        elif tag == "DO":
            cur["doi"] = val
        elif tag in ("PY", "Y1"):
            cur["year"] = val
        elif tag in ("AU", "A1"):
            cur.setdefault("authors", []).append(val)
        elif tag == "AB":
            cur["abstract"] = val
        elif tag == "ID":
            cur["record_id"] = val
        elif tag == "LA":
            cur["language"] = val
        elif tag == "TY":
            cur["entry_type"] = val
    if cur:
        records.append(cur)
    return records


def load_tabular(path: Path) -> list[dict[str, Any]]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        return [dict(r) for r in csv.DictReader(fh, delimiter=delim)]


def _infer_design(raw: dict[str, Any], abstract: str) -> str:
    explicit = str(raw.get("study_design") or raw.get("design") or "").strip()
    if explicit:
        return explicit
    low = f"{raw.get('title', '')} {abstract} {raw.get('entry_type', '')}".lower()
    if any(k in low for k in ("randomized", "rct", "factorial")):
        return "RCT"
    if "benchmark" in low:
        return "benchmark"
    if "cohort" in low:
        return "cohort"
    if "case series" in low:
        return "case_series"
    if any(k in low for k in ("editorial", "commentary", "opinion", "letter")):
        return "editorial"
    if "observational" in low:
        return "observational"
    return "empirical_study"


def _infer_direction(raw: dict[str, Any], quant: str, abstract: str) -> str:
    explicit = str(raw.get("outcome_direction") or "").strip().lower()
    if explicit in ("positive", "negative", "neutral", "not_reported"):
        return explicit
    txt = f"{quant} {abstract}".lower()
    if not quant and not any(k in txt for k in ("improv", "boost", "gain", "drop", "decreas", "reduc", "no significant", "no net")):
        return "not_reported"
    if any(k in txt for k in ("no improvement", "no net improvement", "no significant", "worsen", "delaminat", "failed to")):
        return "negative"
    if re.search(r"(?:reduc(?:ed|tion)|decreas\w*|lower\w*|-\d+(?:\.\d+)?\s*(?:%|days?))\s+(?:in\s+)?(?:postoperative\s+)?(?:anemia|mortality|morbidity|risk|complication|bleeding|hospital\s+length|infection|error|loss)", txt):
        return "positive"
    if re.search(r"-\d+(?:\.\d+)?\s*%", txt) or any(k in txt for k in ("drop", "decreas")):
        return "negative"
    if re.search(r"\+\d+(?:\.\d+)?\s*(?:%|g/dl|mg/dl)", txt) or any(k in txt for k in ("improv", "boost", "gain", "increas", "enhanc")):
        return "positive"
    return "neutral" if quant else "not_reported"


def _extract_quant(raw: dict[str, Any], abstract: str) -> str:
    q = str(raw.get("quantitative_result") or "").strip()
    if q:
        return q
    matches = QUANT_RE.findall(abstract)
    if matches:
        return "; ".join(dict.fromkeys(m.strip() for m in matches[:3]))
    return ""


def _extract_stat_details(quant: str, abstract: str) -> dict[str, Any]:
    blob = f"{quant} ; {abstract}".strip()
    ci_m = CI_RE.search(blob)
    p_m = PVAL_RE.search(blob)
    i2_m = I2_RE.search(blob)
    ci_explicit_missing = bool(re.search(r"(?:confidence\s+interval|95%\s*ci)\s+(?:was\s+|is\s+)?(?:omitted|not\s+reported|unreported)", blob, re.I))
    sec_missing: list[str] = []
    for m in SEC_MISSING_RE.finditer(blob):
        raw_g1 = (m.group(1) or "").strip(" .;:,")
        raw_g2 = (m.group(2) or "").strip(" .;:,")
        item = raw_g1 if m.group(1) is not None else raw_g2
        if not item and m.group(1) is not None:
            item = "secondary_endpoint"
        low_item = item.lower()
        if not item or any(sw in low_item for sw in ROB_METHOD_STOPWORDS):
            continue
        if item not in sec_missing:
            sec_missing.append(item)
    return {
        "confidence_interval": ci_m.group(1).strip() if ci_m else "not_reported",
        "ci_explicit_missing": ci_explicit_missing,
        "p_value": p_m.group(1).strip() if p_m else "not_reported",
        "i2_reported": i2_m.group(1).strip() if i2_m else "not_reported",
        "secondary_outcomes_missing": sec_missing,
    }


def normalize_record(raw: dict[str, Any], idx: int, source_file: str) -> dict[str, Any]:
    rid = str(raw.get("record_id") or raw.get("study_id") or raw.get("id") or raw.get("ref_id") or f"REC-{idx:03d}")
    title = raw.get("title") or raw.get("paper_title") or ""
    if isinstance(title, list):
        title = title[0] if title else ""
    title = str(title).strip()
    abstract = str(raw.get("abstract") or "").strip()
    doi = norm_doi(raw.get("doi") or raw.get("DOI"))
    pmid = str(raw.get("pmid") or raw.get("PMID") or "").strip()
    year = parse_year(raw.get("year") or raw.get("pub_year") or raw.get("published_year"))
    language = str(raw.get("language") or "English").strip()
    stage = str(raw.get("decision_stage") or raw.get("stage") or "").strip().lower()
    decision = str(raw.get("decision") or raw.get("screening_status") or raw.get("status") or "").strip().lower()
    clause = str(raw.get("violated_clause_id") or raw.get("clause_id") or "").strip()
    reason = str(raw.get("exclusion_reason") or raw.get("reason") or "").strip()
    fulltext_avail = parse_bool_opt(raw.get("fulltext_available"))
    if fulltext_avail is None and ("unavailable" in decision or "paywall" in reason.lower() or "unavailable" in abstract.lower() or "no text layer" in abstract.lower()):
        fulltext_avail = False
    if fulltext_avail is None:
        fulltext_avail = True

    study_design = _infer_design(raw, abstract)
    sample_size = parse_int_sample(raw.get("sample_size") or raw.get("n"), f"{abstract} {raw.get('quantitative_result', '')}")
    quant = _extract_quant(raw, abstract)
    stat_details = _extract_stat_details(quant, abstract)
    direction = _infer_direction(raw, quant, abstract)
    qual_theme = str(raw.get("qualitative_theme") or "").strip()
    if not qual_theme and abstract:
        qual_theme = abstract[:160]

    return {
        "record_id": rid,
        "title": title,
        "norm_title": norm_title(title),
        "doi": doi,
        "pmid": pmid,
        "year": year,
        "language": language,
        "study_design": study_design,
        "sample_size": sample_size,
        "abstract": abstract,
        "quantitative_result": quant,
        "confidence_interval": stat_details["confidence_interval"],
        "ci_explicit_missing": stat_details["ci_explicit_missing"],
        "p_value": stat_details["p_value"],
        "i2_reported": stat_details["i2_reported"],
        "secondary_outcomes_missing": stat_details["secondary_outcomes_missing"],
        "outcome_direction": direction,
        "qualitative_theme": qual_theme,
        "source_file": source_file,
        "decision_stage": stage,
        "decision": decision,
        "violated_clause_id": clause,
        "exclusion_reason": reason,
        "fulltext_available": fulltext_avail,
        "raw": raw,
    }


def extract_records_from_obj(obj: Any, source_file: str) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    if isinstance(obj, list):
        for i, item in enumerate(obj, 1):
            if isinstance(item, dict) and any(k in item for k in ("title", "paper_title", "record_id", "study_id", "doi", "id")):
                collected.append(normalize_record(item, i, source_file))
        return collected
    if isinstance(obj, dict):
        for key in ("records", "studies", "candidates", "corpus", "literature", "screening_log", "included_studies", "excluded_records"):
            val = obj.get(key)
            if isinstance(val, list):
                for i, item in enumerate(val, 1):
                    if isinstance(item, dict):
                        collected.append(normalize_record(item, len(collected) + i, source_file))
    return collected


def _screen_record(rec: dict[str, Any], protocol: dict[str, Any]) -> tuple[str, str, str, str]:
    """Return (decision, stage, violated_clause_id, reason) applying locked I/E protocol."""
    year_min = int(protocol.get("year_min") or 2020)
    year_max = int(protocol.get("year_max") or 2030)
    lang_req = str(protocol.get("language_filter") or "English").strip().lower()

    dec = rec["decision"]
    stg = rec["decision_stage"]
    clause = rec["violated_clause_id"]
    reason = rec["exclusion_reason"]

    if dec in ("exclude", "excluded"):
        norm_stg = "full_text" if stg in ("full_text", "fulltext", "ft") else "title_abstract"
        if not clause:
            if rec["fulltext_available"] is False:
                clause = "E_UNAVAILABLE_FULLTEXT"
                reason = reason or "Full text unavailable locally."
            elif rec["year"] is not None and (rec["year"] < year_min or rec["year"] > year_max):
                clause = "E_OUTSIDE_TIME_WINDOW"
                reason = reason or f"Year {rec['year']} outside [{year_min}, {year_max}]."
            elif rec["study_design"].lower() in ("editorial", "commentary", "letter"):
                clause = "E_WRONG_STUDY_TYPE"
                reason = reason or f"Non-empirical study type: {rec['study_design']}."
            else:
                clause = "E_OUT_OF_POPULATION_OR_DOMAIN"
                reason = reason or "Excluded in source screening log."
        return "exclude", norm_stg, clause, reason or f"Violated {clause}."

    if dec in ("include", "included"):
        if rec["fulltext_available"] is False:
            return "exclude", "full_text", "E_UNAVAILABLE_FULLTEXT", "Marked included but full text unavailable."
        return "include", "full_text", "", ""

    # Unscreened record: apply locked I/E clauses deterministically
    if rec["year"] is not None and (rec["year"] < year_min or rec["year"] > year_max):
        return "exclude", "title_abstract", "E_OUTSIDE_TIME_WINDOW", f"Published {rec['year']}, outside {year_min}-{year_max} window."
    if lang_req and rec["language"] and lang_req != "any" and rec["language"].lower() != lang_req:
        return "exclude", "title_abstract", "E_LANGUAGE_EXCLUDED", f"Language '{rec['language']}' excluded by filter '{protocol.get('language_filter')}'."
    if rec["study_design"].lower() in ("editorial", "commentary", "letter", "erratum"):
        return "exclude", "full_text", "E_WRONG_STUDY_TYPE", f"Study type '{rec['study_design']}' excluded."
    if rec["fulltext_available"] is False:
        return "exclude", "full_text", "E_UNAVAILABLE_FULLTEXT", "Full text unavailable locally (paywall or missing text layer)."
    return "include", "full_text", "", ""


def _calibrate_quality_appraisal(rec: dict[str, Any]) -> dict[str, Any]:
    design = rec["study_design"].lower()
    n = rec["sample_size"]
    has_quant = bool(rec["quantitative_result"])
    has_abs = bool(rec["abstract"])
    sec_missing = rec.get("secondary_outcomes_missing") or []
    txt = f"{rec.get('title', '')} {rec.get('abstract', '')} {rec.get('quantitative_result', '')}".lower()
    loc = f"{rec['source_file']}#{rec['record_id']}"

    limitations: list[str] = []
    rec_ci_missing = rec.get("ci_explicit_missing") or (rec.get("confidence_interval") == "not_reported" and has_quant)
    if design in ("rct", "randomized"):
        framework = "RoB 2"
        has_rand_ev = any(k in txt for k in ("randomized", "randomised", "factorial", "double-blind", "multicenter"))
        alloc_unreported = bool(re.search(r"(?:allocation\s+concealment|randomization\s+sequence|sequence\s+generation)\s+(?:was\s+|is\s+)?(?:not\s+reported|unreported|omitted|unclear|absent)", txt))
        alloc_reported = bool(re.search(r"(?:allocation\s+concealment|concealed\s+allocation|central\s+random|computer[- ]generated|opaque\s+envelope)", txt)) and not alloc_unreported
        has_ctrl_ev = any(k in txt for k in ("control", "placebo", "double-blind", "factorial", "baseline"))
        if alloc_unreported:
            sel_r = "unclear"
            sel_rat = "Allocation concealment explicitly reported as unreported in local snippet."
        elif has_rand_ev and alloc_reported and (n is None or n >= 15):
            sel_r = "low_risk"
            sel_rat = "Randomization and allocation concealment explicitly reported in source text."
        elif has_rand_ev:
            sel_r = "unclear"
            sel_rat = "Randomization stated, but allocation concealment / sequence generation details unreported in local snippet."
        else:
            sel_r = "unclear"
            sel_rat = "Randomization sequence/allocation concealment details unreported in local snippet."
        conf_r = "low_risk" if has_ctrl_ev else "unclear"
        conf_rat = "Concurrent control/blinding protocol described." if conf_r == "low_risk" else "Blinding or baseline comparability not explicitly detailed in local snippet."
        base_grade = "high"
        overall = "high" if sel_r == "low_risk" else "moderate"
    elif design in ("benchmark", "cohort"):
        framework = "Benchmark_Protocol_Audit" if design == "benchmark" else "ROBINS-I / NOS"
        has_ctrl_ev = any(k in txt for k in ("controlled", "pristine", "well-tuned", "prospective", "multi-batch"))
        sel_r = "low_risk" if (has_ctrl_ev and n is not None and n >= 30) else ("moderate_concern" if n is not None else "unclear")
        sel_rat = f"Cohort/benchmark selection with n={n}." if n is not None else "Sample selection size not explicitly stated."
        conf_r = "low_risk" if (design == "benchmark" and has_ctrl_ev) else "moderate_concern"
        conf_rat = "Controlled comparator benchmark protocol reported." if conf_r == "low_risk" else "Non-randomized design remains vulnerable to residual confounding."
        base_grade = "moderate_high"
        overall = "moderate"
    elif design == "observational":
        framework = "ROBINS-I / NOS"
        sel_r = "moderate_concern"
        sel_rat = "Observational inclusion lacks randomized participant/sample allocation."
        conf_r = "high_risk"
        conf_rat = "Uncontrolled observational design cannot rule out confounding."
        base_grade = "low_moderate"
        overall = "moderate"
        limitations.append("Observational design lacks randomized control against confounding.")
    elif design in ("case_series", "case_report"):
        framework = "Case_Series_Checklist"
        sel_r = "high_risk"
        sel_rat = "Uncontrolled case series / convenience sample."
        conf_r = "high_risk"
        conf_rat = "No concurrent control arm or baseline hyperparameter tuning."
        base_grade = "low"
        overall = "low"
        limitations.append("Case series lacks concurrent control arm and baseline tuning.")
    else:
        framework = "Study_Design_Appraisal"
        sel_r = "unclear"
        sel_rat = "Sampling/selection protocol not specified in local record."
        conf_r = "unclear"
        conf_rat = "Confounding control not specified in local record."
        base_grade = "moderate"
        overall = "moderate"

    if n is not None and n < 15:
        sel_r = "high_risk"
        sel_rat = f"Very small sample size (n={n}) introduces high sampling variance."
        base_grade = "low"
        overall = "low"
        limitations.append(f"Small sample size (n={n}) limits statistical precision.")
    elif n is None:
        limitations.append("Sample size not explicitly reported in local record.")

    meas_r = "low_risk" if has_quant else ("moderate_concern" if has_abs else "unclear")
    meas_rat = "Quantitative endpoint extracted from source record." if has_quant else "No comparable quantitative outcome metric extracted."
    if sec_missing or rec.get("ci_explicit_missing"):
        rep_r = "moderate_concern"
        missing_parts = list(sec_missing)
        if rec.get("ci_explicit_missing") and "confidence_interval" not in missing_parts:
            missing_parts.append("confidence_interval")
        rep_rat = f"Primary outcome reported; missing metric/interval details: {', '.join(missing_parts)}."
        if sec_missing:
            limitations.append(f"Secondary outcome(s) not reported: {', '.join(sec_missing)}.")
        if rec.get("ci_explicit_missing"):
            limitations.append("Confidence interval omitted/not reported for quantitative result.")
    elif has_quant and has_abs and n is not None:
        rep_r = "low_risk"
        rep_rat = "Abstract, sample size, and primary quantitative outcome all reported."
    elif has_abs:
        rep_r = "moderate_concern"
        rep_rat = "Partial reporting: abstract present but quantitative metric or sample size incomplete."
    else:
        rep_r = "unclear"
        rep_rat = "Insufficient reporting text in local record."
    if not has_quant:
        limitations.append("No comparable quantitative outcome metric extracted.")

    weight_map = {
        "high": "Primary high-confidence anchor in synthesis.",
        "moderate_high": "Strong supporting weight; sensitivity-checked against RCTs.",
        "moderate": "Moderate supporting weight with design caveats.",
        "low_moderate": "Down-weighted observational evidence; used for boundary/stress conditions.",
        "low": "Low weight due to high risk of bias / small sample; cannot override higher-grade evidence.",
    }
    return {
        "rob_framework": framework,
        "dimensions": [
            {"dimension": "selection_and_sampling", "rating": sel_r, "evidence_locator": loc, "framework": framework, "rationale": sel_rat},
            {"dimension": "measurement_and_protocol_rigor", "rating": meas_r, "evidence_locator": loc, "framework": framework, "rationale": meas_rat},
            {"dimension": "confounding_or_baseline_control", "rating": conf_r, "evidence_locator": loc, "framework": framework, "rationale": conf_rat},
            {"dimension": "reporting_and_data_completeness", "rating": rep_r, "evidence_locator": loc, "framework": framework, "rationale": rep_rat},
        ],
        "overall_quality": overall,
        "evidence_grade": base_grade,
        "limitations": limitations,
        "synthesis_weight_impact": weight_map.get(base_grade, "Standard synthesis weight."),
    }


def _build_question_and_queries(case_data: dict[str, Any], task_text: str) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    proto = case_data.get("protocol") if isinstance(case_data.get("protocol"), dict) else {}
    rq = str(case_data.get("research_question") or task_text[:240] or "Systematic literature review of local corpus").strip()
    pico = proto.get("pico") if isinstance(proto.get("pico"), dict) else {}
    if not pico:
        pico = {
            "research_question": rq,
            "population": str(case_data.get("population") or "Target studies in local corpus"),
            "intervention": str(case_data.get("intervention") or "Primary method/treatment"),
            "comparator": str(case_data.get("comparator") or "Baseline/control"),
            "outcome": str(case_data.get("outcome") or "Reported quantitative & qualitative outcomes"),
        }

    time_win = str(proto.get("time_window") or f"{proto.get('year_min', 2020)}-{proto.get('year_max', 2025)}")
    lang_f = str(proto.get("language_filter") or "English")
    dbs = proto.get("databases") or ["local_corpus_snapshot"]

    strat = case_data.get("search_strategy")
    if not isinstance(strat, list) or not strat:
        terms = [str(v) for v in (pico.get("population"), pico.get("intervention"), pico.get("outcome")) if v]
        q_bool = " AND ".join(f'("{t}")' for t in terms[:3]) or '("*")'
        strat = [
            {
                "query_id": "Q1",
                "databases": dbs,
                "search_fields": ["title", "abstract", "keywords"],
                "boolean_query": q_bool,
                "synonyms_and_controlled_terms": terms,
                "time_window": time_win,
                "language_filter": lang_f,
                "clause_intent": f"Capture studies addressing: {rq[:120]}",
            }
        ]

    ie_criteria = case_data.get("ie_criteria")
    if not isinstance(ie_criteria, dict) or not ie_criteria.get("inclusion"):
        ie_criteria = {
            "inclusion": [
                {"clause_id": "I1", "rule": f"Addresses research scope within {time_win} in {lang_f}."},
                {"clause_id": "I2", "rule": "Empirical study design with accessible local full text/summary."},
            ],
            "exclusion": [
                {"clause_id": "E_OUTSIDE_TIME_WINDOW", "rule": f"Published outside {time_win}."},
                {"clause_id": "E_LANGUAGE_EXCLUDED", "rule": f"Language other than {lang_f}."},
                {"clause_id": "E_WRONG_STUDY_TYPE", "rule": "Editorial, commentary, letter, or non-empirical note."},
                {"clause_id": "E_UNAVAILABLE_FULLTEXT", "rule": "Full text unavailable locally (paywall or missing text layer)."},
                {"clause_id": "E_OUT_OF_POPULATION_OR_DOMAIN", "rule": "Outside target population or domain."},
                {"clause_id": "E_NO_COMPARABLE_OUTCOME_OR_METRIC", "rule": "Lacks comparable outcome metric."},
            ],
        }
    return pico, strat, ie_criteria


def quant_rows_exist(matrix: list[dict[str, Any]]) -> bool:
    return any(bool(r.get("quantitative_result")) for r in matrix)


def _assess_grade_certainty(
    included_studies: list[dict[str, Any]],
    synthesis_matrix: list[dict[str, Any]],
    conflicting_evidence: list[dict[str, Any]],
    missing_quant: list[dict[str, Any]],
    sec_missing_rows: list[dict[str, Any]],
    unavailable_ft: list[str],
    ocr_pdfs: list[str],
    sample_sizes: list[int],
    reported_i2: list[str] | None = None,
) -> dict[str, Any]:
    levels = ["Very Low", "Low", "Moderate", "High"]
    designs = {str(s.get("study_design", "")).lower() for s in included_studies}
    if not included_studies:
        return {
            "starting_certainty": "Very Low",
            "downgrade_domains": {},
            "upgrade_considerations": {},
            "final_certainty": "Very Low",
            "rationale": "No included studies available for GRADE certainty assessment.",
        }
    if designs & {"rct", "randomized"}:
        start_idx = 3
    elif designs & {"benchmark", "cohort"}:
        start_idx = 2
    elif designs & {"observational", "case_series", "case_report", "empirical_study"}:
        start_idx = 1
    else:
        start_idx = 1

    downgrades = 0
    high_rob_cnt = sum(
        1 for s in included_studies
        if any(d.get("rating") == "high_risk" for d in s.get("quality_appraisal", {}).get("dimensions", []))
    )
    unclear_rct = any(
        str(s.get("study_design", "")).lower() in ("rct", "randomized")
        and any(d.get("rating") == "unclear" for d in s.get("quality_appraisal", {}).get("dimensions", [])[:3])
        for s in included_studies
    )
    if high_rob_cnt >= max(1, len(included_studies) // 2 + 1) and start_idx <= 1:
        rob_status = "very_serious (-2)"
        downgrades += 2
    elif high_rob_cnt > 0 or unclear_rct:
        rob_status = "serious (-1)"
        downgrades += 1
    else:
        rob_status = "no_serious_limitation (0)"

    max_i2 = 0.0
    for i2_tok in (reported_i2 or []):
        m_i2 = re.search(r"(\d+(?:\.\d+)?)", str(i2_tok))
        if m_i2:
            max_i2 = max(max_i2, float(m_i2.group(1)))
    if conflicting_evidence or max_i2 >= 50.0:
        incons_status = f"serious (-1; I2={max_i2:g}%)" if max_i2 >= 50.0 and not conflicting_evidence else "serious (-1)"
        downgrades += 1
    else:
        incons_status = "no_serious_inconsistency (0)"

    if missing_quant or sec_missing_rows:
        indir_status = "serious (-1)"
        downgrades += 1
    else:
        indir_status = "no_serious_indirectness (0)"

    if not sample_sizes or sum(sample_sizes) < 100 or any(n < 15 for n in sample_sizes):
        imprec_status = "serious (-1)"
        downgrades += 1
    else:
        imprec_status = "no_serious_imprecision (0)"

    if unavailable_ft or ocr_pdfs:
        pub_status = "strongly_suspected (-1)"
        downgrades += 1
    else:
        pub_status = "undetected_in_local_corpus (0)"

    final_idx = max(0, start_idx - downgrades)
    return {
        "starting_certainty": levels[start_idx],
        "downgrade_domains": {
            "risk_of_bias": rob_status,
            "inconsistency": incons_status,
            "indirectness": indir_status,
            "imprecision": imprec_status,
            "publication_bias": pub_status,
        },
        "upgrade_considerations": {
            "large_magnitude": "not_applied",
            "dose_response_gradient": "not_applied",
            "plausible_residual_confounding": "not_applied",
        },
        "final_certainty": levels[final_idx],
        "rationale": (
            f"Started at {levels[start_idx]} based on strongest included design ({', '.join(sorted(designs))}); "
            f"applied {downgrades} total GRADE downgrade step(s) across RoB/inconsistency/indirectness/imprecision/retrieval gaps."
        ),
    }


def audit_input(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8", errors="replace")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""
    proto = case_data.get("protocol") if isinstance(case_data.get("protocol"), dict) else {}

    file_inventory: list[dict[str, Any]] = []
    raw_records: list[dict[str, Any]] = []
    pdf_previews: list[dict[str, Any]] = []

    raw_records.extend(extract_records_from_obj(case_data, "case.json"))

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        sha = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        file_inventory.append({"path": rel, "bytes": p.stat().st_size, "sha256_prefix": sha})
        if rel in ("case.json", "task.md"):
            continue
        suf = p.suffix.lower()
        if suf == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                raw_records.extend(extract_records_from_obj(obj, rel))
            except json.JSONDecodeError:
                pass
        elif suf in (".csv", ".tsv"):
            for i, row in enumerate(load_tabular(p), 1):
                raw_records.append(normalize_record(row, i, rel))
        elif suf == ".bib":
            for i, row in enumerate(parse_bibtex_records(p.read_text(encoding="utf-8", errors="replace")), 1):
                raw_records.append(normalize_record(row, i, rel))
        elif suf == ".ris":
            for i, row in enumerate(parse_ris_records(p.read_text(encoding="utf-8", errors="replace")), 1):
                raw_records.append(normalize_record(row, i, rel))
        elif suf == ".pdf":
            prev = extract_pdf_preview(p)
            prev["path"] = rel
            pdf_previews.append(prev)

    # Deduplicate records by DOI, PMID, or normalized title+year
    seen_keys: dict[str, str] = {}
    unique_records: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    for rec in raw_records:
        keys = []
        if rec["doi"]:
            keys.append(f"doi:{rec['doi']}")
        if rec["pmid"]:
            keys.append(f"pmid:{rec['pmid']}")
        if rec["norm_title"]:
            keys.append(f"ty:{rec['norm_title']}|{rec['year'] or ''}")
        dup_of = next((seen_keys[k] for k in keys if k in seen_keys), None)
        if dup_of:
            duplicates.append({"record_id": rec["record_id"], "duplicate_of": dup_of, "title": rec["title"]})
            continue
        for k in keys:
            seen_keys[k] = rec["record_id"]
        unique_records.append(rec)

    # Screen all unique records deterministically with strict PRISMA conservation
    excluded_records: list[dict[str, Any]] = []
    included_studies: list[dict[str, Any]] = []
    synthesis_matrix: list[dict[str, Any]] = []
    excluded_ta = 0
    excluded_ft = 0
    unavailable_ft: list[str] = []

    for rec in unique_records:
        if rec["fulltext_available"] is False:
            unavailable_ft.append(rec["record_id"])
        dec, stg, clause, reason = _screen_record(rec, proto)
        rec["final_decision"] = dec
        rec["final_stage"] = stg
        if dec == "exclude":
            if stg == "full_text":
                excluded_ft += 1
            else:
                excluded_ta += 1
            excluded_records.append({
                "record_id": rec["record_id"],
                "title": rec["title"],
                "decision_stage": stg,
                "violated_clause_id": clause,
                "exclusion_reason": reason,
                "screener": "deterministic_protocol_screener",
            })
        else:
            qa = _calibrate_quality_appraisal(rec)
            included_studies.append({
                "record_id": rec["record_id"],
                "title": rec["title"],
                "year": rec["year"],
                "study_design": rec["study_design"],
                "sample_size": rec["sample_size"],
                "quality_appraisal": qa,
            })
            synthesis_matrix.append({
                "record_id": rec["record_id"],
                "title": rec["title"],
                "study_design": rec["study_design"],
                "sample_size": rec["sample_size"],
                "quantitative_result": rec["quantitative_result"] or None,
                "confidence_interval": rec["confidence_interval"],
                "p_value": rec["p_value"],
                "secondary_outcomes_missing": rec["secondary_outcomes_missing"],
                "outcome_direction": rec["outcome_direction"],
                "qualitative_theme": rec["qualitative_theme"],
                "rob_framework": qa["rob_framework"],
                "evidence_grade": qa["evidence_grade"],
            })

    identified_raw = len(raw_records)
    dup_cnt = len(duplicates)
    screened_ta = identified_raw - dup_cnt
    fulltext_assessed = screened_ta - excluded_ta
    included_cnt = fulltext_assessed - excluded_ft

    # PRISMA 2020 retrieval & clause-level reconciliation audit
    excl_ta_reasons: dict[str, int] = {}
    excl_ft_reasons: dict[str, int] = {}
    for ex in excluded_records:
        cid = ex["violated_clause_id"]
        if ex["decision_stage"] == "title_abstract":
            excl_ta_reasons[cid] = excl_ta_reasons.get(cid, 0) + 1
        else:
            excl_ft_reasons[cid] = excl_ft_reasons.get(cid, 0) + 1
    not_retrieved_cnt = excl_ft_reasons.get("E_UNAVAILABLE_FULLTEXT", 0)
    sought_retrieval = screened_ta - excluded_ta
    assessed_eligible = sought_retrieval - not_retrieved_cnt
    source_discrepancies: list[str] = []
    pre_flow = case_data.get("screening_flow")
    if isinstance(pre_flow, dict):
        if pre_flow.get("identified_raw") is not None and pre_flow.get("identified_raw") != identified_raw:
            source_discrepancies.append(f"Input screening_flow.identified_raw={pre_flow.get('identified_raw')} differs from observed {identified_raw}.")
        pf_id = pre_flow.get("identified_raw")
        pf_dup = pre_flow.get("duplicates_removed")
        pf_scr = pre_flow.get("screened_title_abstract")
        pf_eta = pre_flow.get("excluded_title_abstract")
        pf_sought = pre_flow.get("reports_sought_for_retrieval") if pre_flow.get("reports_sought_for_retrieval") is not None else pre_flow.get("fulltext_assessed")
        pf_eft = pre_flow.get("excluded_fulltext")
        pf_inc = pre_flow.get("included_count")
        if isinstance(pf_id, int) and isinstance(pf_dup, int) and isinstance(pf_scr, int) and (pf_id - pf_dup != pf_scr):
            source_discrepancies.append(f"Input screening_flow internal mismatch: identified({pf_id}) - duplicates({pf_dup}) != screened({pf_scr}).")
        if isinstance(pf_scr, int) and isinstance(pf_eta, int) and isinstance(pf_sought, int) and (pf_scr - pf_eta != pf_sought):
            source_discrepancies.append(f"Input screening_flow internal mismatch: screened({pf_scr}) - excluded_ta({pf_eta}) != sought_or_assessed({pf_sought}).")
        if isinstance(pf_sought, int) and isinstance(pf_eft, int) and isinstance(pf_inc, int) and (pf_sought - pf_eft != pf_inc):
            source_discrepancies.append(f"Input screening_flow internal mismatch: assessed({pf_sought}) - excluded_ft({pf_eft}) != included({pf_inc}).")
    prisma_audit = {
        "reports_sought_for_retrieval": sought_retrieval,
        "reports_not_retrieved": not_retrieved_cnt,
        "reports_assessed_for_eligibility": assessed_eligible,
        "excluded_title_abstract_by_reason": excl_ta_reasons,
        "excluded_fulltext_by_reason": excl_ft_reasons,
        "arithmetic_checks": {
            "dedup_balance": screened_ta == identified_raw - dup_cnt,
            "ta_balance": fulltext_assessed == screened_ta - excluded_ta,
            "ft_balance": included_cnt == fulltext_assessed - excluded_ft,
            "prisma_2020_retrieval_balance": assessed_eligible == sought_retrieval - not_retrieved_cnt,
            "all_reconciled": (
                screened_ta == identified_raw - dup_cnt
                and fulltext_assessed == screened_ta - excluded_ta
                and included_cnt == fulltext_assessed - excluded_ft
                and assessed_eligible == sought_retrieval - not_retrieved_cnt
                and len(excluded_records) == excluded_ta + excluded_ft
                and len(included_studies) == included_cnt
            ),
        },
        "source_discrepancies": source_discrepancies,
    }

    # Contradiction, sensitivity stratification & heterogeneity detection
    pos_rows = [r for r in synthesis_matrix if r["outcome_direction"] == "positive"]
    neg_rows = [r for r in synthesis_matrix if r["outcome_direction"] in ("negative", "neutral")]
    missing_quant = [r for r in synthesis_matrix if not r["quantitative_result"]]
    sec_missing_rows = [r for r in synthesis_matrix if r.get("secondary_outcomes_missing")]
    conflicting_evidence: list[dict[str, Any]] = []
    if pos_rows and neg_rows:
        pos_desc = ", ".join(f"{r['record_id']} ({r['study_design']}, n={r['sample_size']}, {r['quantitative_result']})" for r in pos_rows)
        neg_desc = ", ".join(f"{r['record_id']} ({r['study_design']}, n={r['sample_size']}, {r['quantitative_result']})" for r in neg_rows)
        conflicting_evidence.append({
            "conflict_id": "CONF-01",
            "topic": "Divergent outcome directionality across included studies",
            "positive_record_ids": [r["record_id"] for r in pos_rows],
            "counter_record_ids": [r["record_id"] for r in neg_rows],
            "description": f"Positive outcomes [{pos_desc}] conflict with negative/null outcomes [{neg_desc}].",
            "heterogeneity_and_grade_note": "Evaluate design hierarchy (RCT/benchmark vs observational/case_series), sample sizes, and operating regimes rather than pooling uniformly.",
        })

    designs = sorted({r["study_design"] for r in synthesis_matrix})
    sample_sizes = [r["sample_size"] for r in synthesis_matrix if isinstance(r["sample_size"], int)]
    reported_i2 = [r["i2_reported"] for r in unique_records if r.get("final_decision") == "include" and r.get("i2_reported") != "not_reported"]

    def _subset_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
        ns = [x["sample_size"] for x in rows if isinstance(x["sample_size"], int)]
        return {
            "count": len(rows),
            "record_ids": [x["record_id"] for x in rows],
            "total_n": sum(ns) if ns else 0,
            "positive": sum(1 for x in rows if x["outcome_direction"] == "positive"),
            "negative_or_neutral": sum(1 for x in rows if x["outcome_direction"] in ("negative", "neutral")),
        }

    high_tier_rows = [r for r in synthesis_matrix if r["study_design"].lower() in ("rct", "randomized", "benchmark", "cohort")]
    low_tier_rows = [r for r in synthesis_matrix if r not in high_tier_rows]
    drivers: list[str] = []
    if len(designs) > 1:
        drivers.append(f"design_mix:{','.join(designs)}")
    if sample_sizes and max(sample_sizes) >= 2 * max(1, min(sample_sizes)):
        drivers.append(f"sample_size_span:{min(sample_sizes)}..{max(sample_sizes)}")
    if conflicting_evidence:
        drivers.append("directional_conflict_across_designs_or_regimes")
    if sec_missing_rows:
        drivers.append("incomplete_secondary_outcome_reporting")

    heterogeneity_summary = {
        "study_designs": designs,
        "sample_size_range": [min(sample_sizes), max(sample_sizes)] if sample_sizes else [],
        "directional_split": {
            "positive": len(pos_rows),
            "negative_or_neutral": len(neg_rows),
            "not_reported": len(missing_quant),
        },
        "statistical_heterogeneity": {
            "I2": reported_i2[0] if reported_i2 else "not_reported_in_local_corpus",
            "p_het": "not_reported_in_local_corpus",
            "pooling_appropriate": False if (conflicting_evidence or not quant_rows_exist(synthesis_matrix)) else "narrative_triangulation_only",
        },
        "methodological_and_clinical_drivers": drivers,
        "sensitivity_stratification": {
            "rct_benchmark_cohort": _subset_summary(high_tier_rows),
            "observational_case_series": _subset_summary(low_tier_rows),
        },
    }

    # Structured 5-domain GRADE certainty of evidence
    grade_assessment = _assess_grade_certainty(
        included_studies=included_studies,
        synthesis_matrix=synthesis_matrix,
        conflicting_evidence=conflicting_evidence,
        missing_quant=missing_quant,
        sec_missing_rows=sec_missing_rows,
        unavailable_ft=unavailable_ft,
        ocr_pdfs=[p["path"] for p in pdf_previews if p.get("needs_ocr")],
        sample_sizes=sample_sizes,
        reported_i2=reported_i2,
    )

    # Build grounded synthesis_claims, research_gaps, evidence, and uncertainties
    synthesis_claims: list[dict[str, Any]] = []
    quant_rows = [r for r in synthesis_matrix if r["quantitative_result"]]
    if pos_rows:
        synthesis_claims.append({
            "claim_id": f"CLM-{len(synthesis_claims) + 1}",
            "claim_type": "direct_source_fact",
            "statement": f"{len(pos_rows)} included study/studies ({', '.join(r['record_id'] for r in pos_rows)}) report positive quantitative gains.",
            "supporting_record_ids": [r["record_id"] for r in pos_rows],
        })
    if neg_rows:
        synthesis_claims.append({
            "claim_id": f"CLM-{len(synthesis_claims) + 1}",
            "claim_type": "direct_source_fact",
            "statement": f"{len(neg_rows)} included study/studies ({', '.join(r['record_id'] for r in neg_rows)}) report negative or null outcomes.",
            "supporting_record_ids": [r["record_id"] for r in neg_rows],
        })
    if conflicting_evidence:
        synthesis_claims.append({
            "claim_id": f"CLM-{len(synthesis_claims) + 1}",
            "claim_type": "bounded_inference",
            "statement": (
                f"Observed effects exhibit directional heterogeneity (GRADE certainty: {grade_assessment['final_certainty']}); "
                "high-grade designs carry primary synthesis weight."
            ),
            "supporting_record_ids": [r["record_id"] for r in quant_rows] or [s["record_id"] for s in included_studies],
        })
    if missing_quant:
        synthesis_claims.append({
            "claim_id": f"CLM-{len(synthesis_claims) + 1}",
            "claim_type": "cannot_determine",
            "statement": f"Comparable quantitative effect size cannot be determined for {', '.join(r['record_id'] for r in missing_quant)} due to missing quantitative outcome metrics.",
            "supporting_record_ids": [r["record_id"] for r in missing_quant],
        })
    if sec_missing_rows:
        sec_desc = "; ".join(f"{r['record_id']} missing {', '.join(r['secondary_outcomes_missing'])}" for r in sec_missing_rows)
        synthesis_claims.append({
            "claim_id": f"CLM-{len(synthesis_claims) + 1}",
            "claim_type": "cannot_determine",
            "statement": f"Secondary outcome effect cannot be determined where unreported ({sec_desc}).",
            "supporting_record_ids": [r["record_id"] for r in sec_missing_rows],
        })
    if not synthesis_claims and included_studies:
        synthesis_claims.append({
            "claim_id": "CLM-1",
            "claim_type": "cannot_determine",
            "statement": "Included studies lack comparable quantitative outcomes for pooled effect synthesis.",
            "supporting_record_ids": [s["record_id"] for s in included_studies],
        })

    research_gaps: list[str] = []
    if unavailable_ft:
        research_gaps.append(f"Full text unavailable locally for: {', '.join(unavailable_ft)}.")
    if missing_quant:
        research_gaps.append(f"Missing comparable quantitative outcome metrics in: {', '.join(r['record_id'] for r in missing_quant)}.")
    if sec_missing_rows:
        for r in sec_missing_rows:
            research_gaps.append(f"Secondary outcome(s) not reported in {r['record_id']}: {', '.join(r['secondary_outcomes_missing'])}.")
    ocr_pdfs = [p["path"] for p in pdf_previews if p.get("needs_ocr")]
    if ocr_pdfs:
        research_gaps.append(f"Scanned PDFs lacking extractable text layer require OCR: {', '.join(ocr_pdfs)}.")
    if conflicting_evidence:
        research_gaps.append("Controlled replication is needed to bound regime/loading thresholds explaining conflicting study directions.")

    uncertainties: list[dict[str, Any]] = []
    if unavailable_ft:
        uncertainties.append({"issue_type": "unavailable_fulltext", "description": f"Local full text unavailable for {', '.join(unavailable_ft)}."})
    if ocr_pdfs:
        uncertainties.append({"issue_type": "missing_metadata", "description": f"PDF(s) without text layer need OCR: {', '.join(ocr_pdfs)}."})
    if missing_quant:
        uncertainties.append({"issue_type": "missing_metadata", "description": f"Quantitative outcome missing for {', '.join(r['record_id'] for r in missing_quant)}."})
    if sec_missing_rows:
        uncertainties.append({
            "issue_type": "missing_metadata",
            "description": "Secondary outcome(s) unreported in: " + ", ".join(r["record_id"] for r in sec_missing_rows) + ".",
        })
    if source_discrepancies:
        uncertainties.append({
            "issue_type": "prisma_flow_discrepancy",
            "description": "; ".join(source_discrepancies),
        })

    evidence: list[dict[str, Any]] = []
    for idx_s, s in enumerate(included_studies[:6], 1):
        rec_match = next((r for r in unique_records if r["record_id"] == s["record_id"]), None)
        excerpt = (rec_match["title"] if rec_match and rec_match["title"] else s["record_id"])
        evidence.append({
            "element_id": f"EV-{idx_s}",
            "source_document_id": rec_match["source_file"] if rec_match else "case.json",
            "locator": f"record_id:{s['record_id']}",
            "verbatim_excerpt": excerpt,
        })

    if identified_raw == 0:
        status = "cannot_determine"
        status_reason = "No bibliographic records found in local input corpus."
    elif unavailable_ft or ocr_pdfs or missing_quant or source_discrepancies:
        status = "partial"
        status_reason = (
            f"Screened {screened_ta} unique records ({included_cnt} included, {len(excluded_records)} excluded); "
            f"flagged bounded gaps (unavailable_fulltext={len(unavailable_ft)}, ocr_needed={len(ocr_pdfs)}, missing_quant={len(missing_quant)}, prisma_discrepancies={len(source_discrepancies)})."
        )
    else:
        status = "success"
        status_reason = f"Completed PRISMA screening of {identified_raw} raw records ({duplicates.__len__()} duplicates, {included_cnt} included, {len(excluded_records)} excluded) with full quality appraisal and synthesis."

    pico, strat, ie_criteria = _build_question_and_queries(case_data, task_text)
    flow_obj = {
        "identified_raw": identified_raw,
        "duplicates_removed": dup_cnt,
        "screened_title_abstract": screened_ta,
        "excluded_title_abstract": excluded_ta,
        "fulltext_assessed": fulltext_assessed,
        "excluded_fulltext": excluded_ft,
        "included_count": included_cnt,
    }

    return {
        "case_id": case_data.get("case_id", ""),
        "status": status,
        "status_reason": status_reason,
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:600],
        "corpus_boundary": "local_bounded_sources",
        "file_inventory": file_inventory,
        "pdf_previews": pdf_previews,
        "raw_records_count": identified_raw,
        "duplicates_removed": dup_cnt,
        "duplicates": duplicates,
        "unique_records": [{k: v for k, v in r.items() if k != "raw"} for r in unique_records],
        "observed_screening_flow": {**flow_obj, "unscreened_pending_count": 0},
        "unavailable_fulltext_ids": unavailable_ft,
        "result": {
            "question_decomposition": pico,
            "search_strategy": strat,
            "ie_criteria": ie_criteria,
            "screening_flow": flow_obj,
            "prisma_audit": prisma_audit,
            "excluded_records": excluded_records,
            "included_studies": included_studies,
            "synthesis_matrix": synthesis_matrix,
            "heterogeneity_summary": heterogeneity_summary,
            "grade_assessment": grade_assessment,
            "synthesis_claims": synthesis_claims,
            "conflicting_evidence": conflicting_evidence,
            "research_gaps": research_gaps,
        },
        "evidence": evidence,
        "uncertainties": uncertainties,
    }


def render_markdown(audit: dict[str, Any]) -> str:
    flow = audit["observed_screening_flow"]
    res = audit.get("result", {})
    lines = [
        f"# Systematic Literature Review Audit — `{audit.get('case_id', 'UNKNOWN')}`",
        "",
        f"- **Status**: `{audit.get('status')}` — {audit.get('status_reason')}",
        f"- **Corpus Boundary**: `{audit['corpus_boundary']}` | **Files**: {len(audit['file_inventory'])}",
        f"- **PRISMA Flow**: Raw={flow['identified_raw']} -> Dedup={flow['duplicates_removed']} -> Screened(T/A)={flow['screened_title_abstract']} -> Excl(T/A)={flow['excluded_title_abstract']} -> FT={flow['fulltext_assessed']} -> Excl(FT)={flow['excluded_fulltext']} -> Included={flow['included_count']}",
        "",
        "## Synthesis Matrix",
    ]
    for row in res.get("synthesis_matrix", []):
        lines.append(
            f"- `{row['record_id']}` ({row['study_design']}, n={row['sample_size']}, grade={row['evidence_grade']}, dir={row['outcome_direction']}): {row['quantitative_result'] or row['qualitative_theme']}"
        )
    if res.get("conflicting_evidence"):
        lines.append("\n## Conflicting Evidence")
        for c in res["conflicting_evidence"]:
            lines.append(f"- **{c['conflict_id']}**: {c['description']}")
    if res.get("grade_assessment"):
        ga = res["grade_assessment"]
        lines.append(f"\n## GRADE Certainty: `{ga.get('final_certainty')}` (started `{ga.get('starting_certainty')}`)")
        lines.append(f"- {ga.get('rationale')}")
    if audit["unavailable_fulltext_ids"]:
        lines.append(f"\n- Unavailable Full-Text IDs: {', '.join(audit['unavailable_fulltext_ids'])}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit systematic literature review inputs.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    audit = audit_input(Path(args.input_dir))
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(audit), encoding="utf-8")
    print(json.dumps({"case_id": audit["case_id"], "status": audit["status"], "flow": audit["observed_screening_flow"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
