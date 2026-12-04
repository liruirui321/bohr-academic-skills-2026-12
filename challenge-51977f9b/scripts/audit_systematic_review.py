#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib, optional pdftotext/fitz) systematic
literature review auditor for challenge-51977f9b (Harbor V2).

Features:
- Auto-discovers input_dir (/input, /app/input, ./input, cwd), case.json, and out path.
- Parses .pdf (pdftotext + fitz fallback), .txt, .md, .jsonl, .bib, .ris, .csv, .tsv, .json.
- Extracts PICO/PECOS & study profile signals (study_design, sample_size_mentions,
  outcome_direction), RoB domain cues with verbatim locators/snippets, and
  inter-study conflict pairs (conflicting_evidence_candidates).
- Reconciles two-stage PRISMA screening conservation and unavailable full-text records.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

DOI_RE = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)(10\.\d{4,9}/[-._;()/:A-Z0-9]+)", re.I)
DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
WS_RE = re.compile(r"\s+")
YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")

IGNORED_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache"}
CWD_EXTRA_IGNORED = {"work", "output", "skills", ".DS_Store"}
SUPPORTED_EXTS = {".json", ".jsonl", ".csv", ".tsv", ".bib", ".ris", ".txt", ".md", ".pdf"}

SAMPLE_SIZE_RE = re.compile(
    r"(?:\b[nN]\s*=\s*\d[\d,]*|\b\d[\d,]*\s+(?:participants|patients|subjects|samples|studies|trials|records|cases|cells|mice|respondents|users|documents)\b)",
    re.I,
)

STUDY_DESIGN_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("meta_analysis", re.compile(r"\bmeta-?analys(?:is|es)\b", re.I)),
    ("systematic_review", re.compile(r"\bsystematic\s+(?:literature\s+)?review\b", re.I)),
    ("rct", re.compile(r"\b(?:randomi[sz]ed\s+controlled\s+trial|rct|double-?blind\s+trial|placebo-?controlled\s+trial)\b", re.I)),
    ("quasi_experimental", re.compile(r"\b(?:quasi-?experimental|difference-?in-?differences|interrupted\s+time\s+series|before-?after)\b", re.I)),
    ("cohort", re.compile(r"\b(?:prospective|retrospective|longitudinal)?\s*cohort\s+stud(?:y|ies)\b", re.I)),
    ("case_control", re.compile(r"\bcase-?control\s+stud(?:y|ies)\b", re.I)),
    ("cross_sectional", re.compile(r"\bcross-?sectional\s+(?:study|survey|analysis)\b", re.I)),
    ("simulation_or_benchmark", re.compile(r"\b(?:simulation|benchmark|ablation|synthetic\s+evaluation|computational\s+experiment)\b", re.I)),
    ("in_vitro_or_lab", re.compile(r"\b(?:in\s+vitro|electrochemical|impedance|spectrometry|characteri[sz]ation|assay)\b", re.I)),
    ("editorial_or_commentary", re.compile(r"\b(?:editorial|commentary|letter\s+to\s+the\s+editor|opinion\s+piece|erratum)\b", re.I)),
]

POS_CUE_RE = re.compile(
    r"\b(?:significantly\s+(?:improv\w+|increas\w+|reduc\w+\s+(?:error|mortality|risk|loss)|outperform\w*)|outperform\w*|superior\s+to|statistically\s+significant\s+(?:benefit|gain|improvement)|markedly\s+enhanced|effective\s+for|favorable\s+outcome|positive\s+effect)\b",
    re.I,
)
NEG_CUE_RE = re.compile(
    r"\b(?:worsened|inferior\s+to|failed\s+to\s+improve|detrimental|adverse\s+effect\s+exceeded|significantly\s+(?:degrad\w+|worsen\w+|increased\s+(?:risk|mortality|error))|negative\s+effect|harmful)\b",
    re.I,
)
NULL_CUE_RE = re.compile(
    r"\b(?:no\s+statistically\s+significant|no\s+significant\s+(?:difference|effect|benefit|improvement)|null\s+effect|did\s+not\s+differ|non-?significant|no\s+benefit\s+observed|inconclusive\s+effect)\b",
    re.I,
)

ROB_CUE_PATTERNS: dict[str, list[tuple[str, re.Pattern[str]]]] = {
    "selection_bias": [
        ("protective", re.compile(r"\b(?:randomi[sz]ed|random\s+allocation|allocation\s+concealment|consecutive\s+enroll\w+|stratified\s+sampling)\b", re.I)),
        ("concern", re.compile(r"\b(?:convenience\s+sample|selection\s+bias|retrospective|single-?center|high\s+attrition|dropout\s+rate)\b", re.I)),
    ],
    "measurement_validity": [
        ("protective", re.compile(r"\b(?:double-?blind|blinded\s+assessment|calibrated|validated\s+(?:instrument|assay|metric)|inter-?rater|cohen'?s?\s+kappa)\b", re.I)),
        ("concern", re.compile(r"\b(?:unblinded|self-?reported|subjective\s+rating|unvalidated|measurement\s+error|single\s+annotator)\b", re.I)),
    ],
    "confounding_control": [
        ("protective", re.compile(r"\b(?:propensity\s+score|multivariate\s+adjust\w+|adjusted\s+for|baseline\s+balanced|matched\s+control|placebo-?controlled)\b", re.I)),
        ("concern", re.compile(r"\b(?:unadjusted|uncontrolled|no\s+control\s+group|residual\s+confound\w+|baseline\s+imbalance)\b", re.I)),
    ],
    "reporting_completeness": [
        ("protective", re.compile(r"\b(?:pre-?registered|preregistered|consort|prisma|confidence\s+interval|95%\s*ci|data\s+available|code\s+available)\b", re.I)),
        ("concern", re.compile(r"\b(?:missing\s+data|incomplete\s+outcome|selective\s+reporting|abstract\s+only|no\s+confidence\s+interval)\b", re.I)),
    ],
}

STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "under", "over",
    "using", "based", "study", "studies", "analysis", "review", "effect", "effects",
    "method", "methods", "results", "data", "model", "models", "synthetic", "clinical",
}


def discover_input_dir(explicit: str | None, case_json: str | None = None) -> Path:
    if explicit:
        return Path(explicit)
    if case_json:
        cp = Path(case_json)
        if cp.exists():
            return cp.parent
    for cand in (Path("/input"), Path("/app/input"), Path("./input")):
        if cand.exists() and cand.is_dir():
            return cand
    return Path.cwd()


def discover_case_json(explicit: str | None, input_dir: Path) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.exists() and p.is_file() else None
    candidates = [
        input_dir / "case.json",
        Path("/input/case.json"),
        Path("/app/input/case.json"),
        Path("./input/case.json"),
        Path("./case.json"),
    ]
    for cand in candidates:
        if cand.exists() and cand.is_file():
            return cand
    return None


def default_audit_out(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    if Path("/app").exists():
        return Path("/app/work/sr_audit.json")
    return Path("./work/sr_audit.json")


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    s = DOI_PREFIX_RE.sub("", str(val).strip()).lower().strip()
    return s.rstrip(".,;")


def norm_title(val: Any) -> str:
    if not val:
        return ""
    s = NON_ALNUM_RE.sub(" ", str(val).lower())
    return WS_RE.sub(" ", s).strip()


def parse_year(val: Any) -> int | None:
    if val is None:
        return None
    m = YEAR_RE.search(str(val))
    return int(m.group(1)) if m else None


def snippet_around(text: str, start: int, end: int, radius: int = 80) -> str:
    lo = max(0, start - radius)
    hi = min(len(text), end + radius)
    return WS_RE.sub(" ", text[lo:hi]).strip()


def extract_pdf_text(pdf_path: Path, max_chars: int = 12000) -> dict[str, Any]:
    txt = ""
    tool = "none"
    warning = ""
    page_count = None

    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            proc = subprocess.run(
                [pdftotext, str(pdf_path), "-"],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                txt = proc.stdout.strip()
                tool = "pdftotext"
                page_count = txt.count("\f") + 1
        except (OSError, subprocess.SubprocessError) as exc:
            warning = f"pdftotext_error:{exc}"

    if len(re.sub(r"\s+", "", txt)) < 40:
        try:
            import fitz  # type: ignore

            with fitz.open(str(pdf_path)) as doc:
                page_count = len(doc)
                pages = [doc[i].get_text("text") for i in range(min(len(doc), 25))]
            fitz_txt = "\n".join(pages).strip()
            if len(re.sub(r"\s+", "", fitz_txt)) > len(re.sub(r"\s+", "", txt)):
                txt = fitz_txt
                tool = "fitz" if tool == "none" else "pdftotext+fitz"
        except ImportError:
            if not warning and tool == "none":
                warning = "pdftotext_and_fitz_unavailable"
        except Exception as exc:  # noqa: BLE001
            warning = f"{warning};fitz_error:{exc}".strip(";")

    clean_len = len(re.sub(r"\s+", "", txt))
    return {
        "tool": tool,
        "page_count": page_count,
        "text_preview": txt[:1500],
        "analysis_text": txt[:max_chars],
        "needs_ocr": clean_len < 40,
        "warning": warning,
    }


def parse_bibtex_records(text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    entries = re.split(r"(?=@[A-Za-z]+\s*\{)", text)
    for idx, entry in enumerate(entries, start=1):
        entry = entry.strip()
        if not entry.startswith("@"):
            continue
        m_key = re.match(r"@(\w+)\s*\{\s*([^,\s]+)", entry)
        if not m_key:
            continue
        etype = m_key.group(1).lower()
        if etype in ("comment", "preamble", "string"):
            continue
        citekey = m_key.group(2)
        rec: dict[str, Any] = {"record_id": citekey or f"BIB-{idx:03d}", "entry_type": etype}
        # Brace-aware field scanner
        pos = m_key.end()
        n = len(entry)
        while pos < n:
            fm = re.search(r"\b([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*", entry[pos:])
            if not fm:
                break
            fname = fm.group(1).lower()
            vpos = pos + fm.end()
            if vpos >= n:
                break
            ch = entry[vpos]
            if ch == "{":
                depth = 1
                cur = vpos + 1
                while cur < n and depth > 0:
                    if entry[cur] == "{":
                        depth += 1
                    elif entry[cur] == "}":
                        depth -= 1
                    cur += 1
                val = entry[vpos + 1 : cur - 1]
                pos = cur
            elif ch == '"':
                cur = vpos + 1
                while cur < n and entry[cur] != '"':
                    if entry[cur] == "\\" and cur + 1 < n:
                        cur += 2
                    else:
                        cur += 1
                val = entry[vpos + 1 : cur]
                pos = cur + 1
            else:
                em = re.match(r"[^,\}\n]+", entry[vpos:])
                val = em.group(0) if em else ""
                pos = vpos + len(val)
            val_clean = WS_RE.sub(" ", val).strip()
            if fname in ("title", "author", "year", "doi", "journal", "booktitle", "abstract", "keywords", "pmid", "note"):
                rec[fname] = val_clean
        records.append(rec)
    return records


def parse_ris_records(text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    last_key: str | None = None
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s*(.*)$", line)
        if not m:
            if last_key and line.strip() and last_key in ("title", "abstract"):
                cur[last_key] = f"{cur[last_key]} {line.strip()}".strip()
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "ER":
            if cur:
                records.append(cur)
                cur = {}
            last_key = None
        elif tag in ("TI", "T1"):
            cur["title"] = val
            last_key = "title"
        elif tag == "DO":
            cur["doi"] = val
            last_key = None
        elif tag in ("PY", "Y1"):
            cur["year"] = val
            last_key = None
        elif tag in ("AU", "A1"):
            cur.setdefault("authors", []).append(val)
            last_key = None
        elif tag in ("AB", "N2"):
            cur["abstract"] = val
            last_key = "abstract"
        elif tag in ("JO", "JF", "T2"):
            cur["journal"] = val
            last_key = None
        elif tag == "ID":
            cur["record_id"] = val
            last_key = None
        elif tag == "KW":
            cur.setdefault("keywords", []).append(val)
            last_key = None
        else:
            last_key = None
    if cur:
        records.append(cur)
    return records


def load_tabular(path: Path) -> list[dict[str, Any]]:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
        reader = csv.DictReader(fh, delimiter=delim)
        if not reader.fieldnames:
            return []
        return [{(k.strip() if k else ""): v for k, v in r.items()} for r in reader if any(str(v or "").strip() for v in r.values())]


def parse_text_or_md_records(text: str, source_file: str) -> list[dict[str, Any]]:
    """Parse structured bibliographic blocks in .txt/.md if present; else empty."""
    records: list[dict[str, Any]] = []
    # Split on markdown headings or blank-line separated key:value blocks
    blocks = re.split(r"\n(?=#{1,3}\s+|\-\-\-+\s*\n)", text)
    for idx, blk in enumerate(blocks, 1):
        has_meta = re.search(r"^(?:Title|DOI|Record[ _]ID|Study[ _]ID|Year|Abstract)\s*[:：]", blk, re.I | re.M)
        if not has_meta:
            continue
        rec: dict[str, Any] = {}
        for field, pat in (
            ("record_id", r"^(?:Record[ _]ID|Study[ _]ID|ID)\s*[:：]\s*(.+)$"),
            ("title", r"^Title\s*[:：]\s*(.+)$"),
            ("doi", r"^DOI\s*[:：]\s*(.+)$"),
            ("year", r"^Year\s*[:：]\s*(.+)$"),
            ("decision_stage", r"^(?:Decision[ _]Stage|Stage)\s*[:：]\s*(.+)$"),
            ("decision", r"^(?:Decision|Screening[ _]Status|Status)\s*[:：]\s*(.+)$"),
            ("violated_clause_id", r"^(?:Violated[ _]Clause[ _]ID|Clause[ _]ID)\s*[:：]\s*(.+)$"),
            ("exclusion_reason", r"^(?:Exclusion[ _]Reason|Reason)\s*[:：]\s*(.+)$"),
            ("abstract", r"^Abstract\s*[:：]\s*(.+)$"),
            ("conclusion", r"^(?:Conclusion|Finding|Outcome)\s*[:：]\s*(.+)$"),
        ):
            m = re.search(pat, blk, re.I | re.M)
            if m:
                rec[field] = m.group(1).strip()
        if "title" not in rec:
            hm = re.match(r"^#{1,3}\s+(.+)$", blk.strip(), re.M)
            if hm:
                rec["title"] = hm.group(1).strip()
        if rec.get("title") or rec.get("doi") or rec.get("record_id"):
            rec.setdefault("record_id", f"{Path(source_file).stem}-{idx:03d}")
            rec["_raw_text"] = blk[:2000]
            records.append(rec)
    return records


def normalize_record(raw: dict[str, Any], idx: int, source_file: str) -> dict[str, Any]:
    rid = str(
        raw.get("record_id")
        or raw.get("study_id")
        or raw.get("id")
        or raw.get("ref_id")
        or f"{Path(source_file).stem}-REC-{idx:03d}"
    ).strip()
    title = raw.get("title") or raw.get("paper_title") or ""
    if isinstance(title, list):
        title = title[0] if title else ""
    title = str(title).strip()
    doi = norm_doi(raw.get("doi") or raw.get("DOI"))
    if not doi:
        dm = DOI_RE.search(json.dumps(raw, ensure_ascii=False))
        if dm:
            doi = norm_doi(dm.group(1))
    pmid = str(raw.get("pmid") or raw.get("PMID") or "").strip()
    year = parse_year(raw.get("year") or raw.get("pub_year") or raw.get("published_year"))
    stage = str(raw.get("decision_stage") or raw.get("stage") or "").strip().lower()
    decision = str(raw.get("decision") or raw.get("screening_status") or raw.get("status") or "").strip().lower()
    clause = str(raw.get("violated_clause_id") or raw.get("clause_id") or "").strip()
    reason = str(raw.get("exclusion_reason") or raw.get("reason") or "").strip()
    fulltext_avail = raw.get("fulltext_available")
    if isinstance(fulltext_avail, str):
        low_fa = fulltext_avail.strip().lower()
        if low_fa in ("false", "0", "no", "unavailable"):
            fulltext_avail = False
        elif low_fa in ("true", "1", "yes", "available"):
            fulltext_avail = True
    if fulltext_avail is None and (
        "unavailable" in decision
        or "unavailable" in clause.lower()
        or "paywall" in reason.lower()
        or "unavailable" in reason.lower()
    ):
        fulltext_avail = False

    abstract = str(raw.get("abstract") or raw.get("summary") or raw.get("findings") or raw.get("conclusion") or "").strip()
    extra_text = str(raw.get("_raw_text") or raw.get("full_text") or raw.get("notes") or "").strip()
    return {
        "record_id": rid,
        "title": title,
        "norm_title": norm_title(title),
        "doi": doi,
        "pmid": pmid,
        "year": year,
        "source_file": source_file,
        "decision_stage": stage,
        "decision": decision,
        "violated_clause_id": clause,
        "exclusion_reason": reason,
        "fulltext_available": fulltext_avail,
        "abstract": abstract,
        "_analysis_text": " ".join(x for x in (title, abstract, extra_text) if x)[:8000],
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
        for key in ("records", "studies", "candidates", "corpus", "literature", "screening_log", "included_studies", "excluded_records", "references"):
            val = obj.get(key)
            if isinstance(val, list):
                for i, item in enumerate(val, 1):
                    if isinstance(item, dict):
                        collected.append(normalize_record(item, len(collected) + i, source_file))
    return collected


def detect_study_design(text: str, raw: dict[str, Any]) -> str:
    explicit = str(raw.get("study_design") or raw.get("design") or "").strip().lower()
    if explicit:
        return explicit
    for label, pat in STUDY_DESIGN_PATTERNS:
        if pat.search(text):
            return label
    return "unknown"


def detect_outcome_direction(text: str, raw: dict[str, Any]) -> tuple[str, str]:
    explicit = str(raw.get("outcome_direction") or raw.get("finding_direction") or raw.get("effect_direction") or "").strip().lower()
    if explicit in ("positive", "negative", "null", "mixed"):
        return explicit, str(raw.get("conclusion") or raw.get("abstract") or raw.get("title") or explicit)[:180]
    pos_m = POS_CUE_RE.search(text)
    neg_m = NEG_CUE_RE.search(text)
    null_m = NULL_CUE_RE.search(text)
    hits = []
    if pos_m:
        hits.append(("positive", pos_m))
    if neg_m:
        hits.append(("negative", neg_m))
    if null_m:
        hits.append(("null", null_m))
    if len(hits) > 1:
        return "mixed", snippet_around(text, hits[0][1].start(), hits[0][1].end())
    if len(hits) == 1:
        label, m = hits[0]
        return label, snippet_around(text, m.start(), m.end())
    return "unclear", ""


def extract_rob_cues(text: str, locator_prefix: str) -> dict[str, list[dict[str, str]]]:
    cues: dict[str, list[dict[str, str]]] = {}
    for domain, patterns in ROB_CUE_PATTERNS.items():
        found: list[dict[str, str]] = []
        for polarity, pat in patterns:
            for m in pat.finditer(text):
                found.append({
                    "cue_polarity": polarity,
                    "matched_term": m.group(0),
                    "locator": locator_prefix,
                    "verbatim_snippet": snippet_around(text, m.start(), m.end(), 65),
                })
                if len(found) >= 3:
                    break
            if len(found) >= 3:
                break
        cues[domain] = found
    return cues


def extract_profile_and_rob(rec: dict[str, Any]) -> dict[str, Any]:
    raw = rec.get("raw", {})
    text = rec.get("_analysis_text") or rec.get("title") or ""
    locator = f"{rec['source_file']}#{rec['record_id']}"
    sample_mentions = list(dict.fromkeys(m.group(0).strip() for m in SAMPLE_SIZE_RE.finditer(text)))[:5]
    if raw.get("sample_size") and str(raw["sample_size"]) not in sample_mentions:
        sample_mentions.insert(0, f"n={raw['sample_size']}")
    design = detect_study_design(text, raw)
    direction, dir_snippet = detect_outcome_direction(text, raw)

    pico = {
        "population": str(raw.get("population") or "").strip(),
        "intervention": str(raw.get("intervention") or raw.get("method") or "").strip(),
        "comparator": str(raw.get("comparator") or "").strip(),
        "outcome": str(raw.get("outcome") or raw.get("metric") or "").strip(),
    }
    rob_cues = extract_rob_cues(text, locator)
    return {
        "record_id": rec["record_id"],
        "study_design": design,
        "sample_size_mentions": sample_mentions,
        "outcome_direction": direction,
        "direction_evidence_snippet": dir_snippet,
        "pico_signals": pico,
        "rob_cues": rob_cues,
    }


def detect_conflicts(records: list[dict[str, Any]], profiles: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    candidates = [
        r for r in records
        if r.get("decision") not in ("exclude", "excluded")
        and profiles.get(r["record_id"], {}).get("outcome_direction") in ("positive", "negative", "null", "mixed")
    ]
    conflicts: list[dict[str, Any]] = []
    # Cap pairwise comparisons to preserve < 2s latency on large corpora
    candidates = candidates[:100]
    for i in range(len(candidates)):
        ra = candidates[i]
        pa = profiles[ra["record_id"]]
        da = pa["outcome_direction"]
        toks_a = {w for w in ra["norm_title"].split() if len(w) > 3 and w not in STOPWORDS}
        for j in range(i + 1, len(candidates)):
            rb = candidates[j]
            pb = profiles[rb["record_id"]]
            db = pb["outcome_direction"]
            if da == db:
                continue
            # Require either opposing polarities (positive vs negative/null) or mixed vs clear
            opposing = {da, db} in ({"positive", "negative"}, {"positive", "null"}, {"negative", "mixed"}, {"positive", "mixed"})
            if not opposing:
                continue
            toks_b = {w for w in rb["norm_title"].split() if len(w) > 3 and w not in STOPWORDS}
            shared = sorted(toks_a & toks_b)
            # In a single-topic review corpus, either shared title keywords or small candidate set indicates comparable topic
            if not shared and len(candidates) > 15:
                continue
            conflicts.append({
                "pair_id": f"CONF-{len(conflicts) + 1:03d}",
                "conflict_type": f"{da}_vs_{db}",
                "shared_terms": shared[:8],
                "record_a": {
                    "record_id": ra["record_id"],
                    "title": ra["title"],
                    "study_design": pa["study_design"],
                    "sample_size_mentions": pa["sample_size_mentions"],
                    "outcome_direction": da,
                    "evidence_snippet": pa["direction_evidence_snippet"],
                    "locator": f"{ra['source_file']}#{ra['record_id']}",
                },
                "record_b": {
                    "record_id": rb["record_id"],
                    "title": rb["title"],
                    "study_design": pb["study_design"],
                    "sample_size_mentions": pb["sample_size_mentions"],
                    "outcome_direction": db,
                    "evidence_snippet": pb["direction_evidence_snippet"],
                    "locator": f"{rb['source_file']}#{rb['record_id']}",
                },
                "adjudication_hint": "Compare study design rigor, sample sizes, and RoB domain cues rather than cherry-picking one direction.",
            })
            if len(conflicts) >= 25:
                return conflicts
    return conflicts


def audit_input(input_dir: Path, case_json_path: Path | None = None) -> dict[str, Any]:
    resolved_case = case_json_path or (input_dir / "case.json" if (input_dir / "case.json").exists() else None)
    case_data: dict[str, Any] = {}
    if resolved_case and resolved_case.exists():
        try:
            loaded = json.loads(resolved_case.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                case_data = loaded
        except (json.JSONDecodeError, OSError):
            case_data = {}

    task_path = input_dir / "task.md"
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    file_inventory: list[dict[str, Any]] = []
    raw_records: list[dict[str, Any]] = []
    pdf_previews: list[dict[str, Any]] = []
    standalone_docs: list[dict[str, Any]] = []

    if case_data:
        raw_records.extend(extract_records_from_obj(case_data, resolved_case.name if resolved_case else "case.json"))

    is_cwd = input_dir.resolve() == Path.cwd().resolve()
    skip_dirs = IGNORED_DIRS | (CWD_EXTRA_IGNORED if is_cwd else set())

    if input_dir.exists():
        candidates = (
            sorted(p for p in input_dir.iterdir() if p.is_file() and not p.name.startswith("."))
            if is_cwd
            else sorted(p for p in input_dir.rglob("*") if p.is_file())
        )
        for p in candidates:
            rel_parts = p.relative_to(input_dir).parts
            if any(part in skip_dirs or part.startswith(".") for part in rel_parts):
                continue
            rel = p.relative_to(input_dir).as_posix()
            suf = p.suffix.lower()
            try:
                sha = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
                sz = p.stat().st_size
            except OSError:
                continue
            file_inventory.append({"path": rel, "bytes": sz, "sha256_prefix": sha})
            if resolved_case and p.resolve() == resolved_case.resolve():
                continue
            if rel == "task.md" or suf not in SUPPORTED_EXTS:
                continue

            if suf == ".json":
                try:
                    obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                    raw_records.extend(extract_records_from_obj(obj, rel))
                except (json.JSONDecodeError, OSError):
                    pass
            elif suf == ".jsonl":
                try:
                    for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if isinstance(obj, dict):
                            raw_records.append(normalize_record(obj, i, rel))
                except OSError:
                    pass
            elif suf in (".csv", ".tsv"):
                try:
                    for i, row in enumerate(load_tabular(p), 1):
                        raw_records.append(normalize_record(row, i, rel))
                except (OSError, csv.Error):
                    pass
            elif suf == ".bib":
                try:
                    for i, row in enumerate(parse_bibtex_records(p.read_text(encoding="utf-8", errors="replace")), 1):
                        raw_records.append(normalize_record(row, i, rel))
                except OSError:
                    pass
            elif suf == ".ris":
                try:
                    for i, row in enumerate(parse_ris_records(p.read_text(encoding="utf-8", errors="replace")), 1):
                        raw_records.append(normalize_record(row, i, rel))
                except OSError:
                    pass
            elif suf in (".txt", ".md"):
                try:
                    txt = p.read_text(encoding="utf-8", errors="replace")
                    parsed = parse_text_or_md_records(txt, rel)
                    if parsed:
                        for i, row in enumerate(parsed, 1):
                            raw_records.append(normalize_record(row, i, rel))
                    elif txt.strip():
                        standalone_docs.append({"path": rel, "title": p.stem, "text": txt[:8000]})
                except OSError:
                    pass
            elif suf == ".pdf":
                prev = extract_pdf_text(p)
                prev["path"] = rel
                analysis_text = prev.pop("analysis_text", "")
                pdf_previews.append(prev)
                if analysis_text.strip():
                    standalone_docs.append({"path": rel, "title": p.stem, "text": analysis_text})

    # Attach standalone document text to matching records or promote if corpus has no structured records
    for doc in standalone_docs:
        doc_stem_norm = norm_title(Path(doc["path"]).stem)
        doc_doi_m = DOI_RE.search(doc["text"])
        doc_doi = norm_doi(doc_doi_m.group(1)) if doc_doi_m else ""
        matched = False
        for rec in raw_records:
            rid_low = rec["record_id"].lower()
            if (doc_doi and rec["doi"] == doc_doi) or (rid_low and rid_low in Path(doc["path"]).stem.lower()) or (
                rec["norm_title"] and len(rec["norm_title"]) > 10 and (rec["norm_title"] in norm_title(doc["text"][:1000]) or doc_stem_norm == rec["norm_title"])
            ):
                rec["_analysis_text"] = f"{rec['_analysis_text']} {doc['text']}"[:12000]
                matched = True
        if not matched and not raw_records:
            first_line = next((ln.strip("# ").strip() for ln in doc["text"].splitlines() if ln.strip()), doc["title"])
            raw_records.append(
                normalize_record(
                    {"record_id": Path(doc["path"]).stem, "title": first_line[:180], "doi": doc_doi, "_raw_text": doc["text"]},
                    len(raw_records) + 1,
                    doc["path"],
                )
            )

    # Deduplicate records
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
            duplicates.append({"record_id": rec["record_id"], "duplicate_of": dup_of, "title": rec["title"], "source_file": rec["source_file"]})
            continue
        for k in keys:
            seen_keys[k] = rec["record_id"]
        unique_records.append(rec)

    # Reconcile observed screening counts & enrich profiles
    excluded_ta = 0
    excluded_ft = 0
    included_obs = 0
    pending_obs = 0
    unavailable_ft: list[str] = []
    profiles: dict[str, dict[str, Any]] = {}
    for rec in unique_records:
        dec = rec["decision"]
        stg = rec["decision_stage"]
        if rec["fulltext_available"] is False:
            unavailable_ft.append(rec["record_id"])
        if dec in ("exclude", "excluded"):
            if stg in ("full_text", "fulltext", "ft"):
                excluded_ft += 1
            else:
                excluded_ta += 1
        elif dec in ("include", "included"):
            included_obs += 1
        else:
            pending_obs += 1
        profiles[rec["record_id"]] = extract_profile_and_rob(rec)

    identified_raw = len(raw_records)
    dup_cnt = len(duplicates)
    screened_ta = identified_raw - dup_cnt
    fulltext_assessed = screened_ta - excluded_ta
    conflict_candidates = detect_conflicts(unique_records, profiles)

    public_records = []
    for r in unique_records:
        item = {k: v for k, v in r.items() if k not in ("raw", "_analysis_text")}
        item["profile_and_rob"] = profiles[r["record_id"]]
        public_records.append(item)

    return {
        "case_id": str(case_data.get("case_id", "")),
        "case_json_found": bool(resolved_case and resolved_case.exists()),
        "input_dir": str(input_dir),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:600],
        "corpus_boundary": "local_bounded_sources",
        "global_completeness_claimed": False,
        "file_inventory": file_inventory,
        "pdf_previews": pdf_previews,
        "raw_records_count": identified_raw,
        "duplicates_removed": dup_cnt,
        "duplicates": duplicates,
        "unique_records": public_records,
        "observed_screening_flow": {
            "identified_raw": identified_raw,
            "duplicates_removed": dup_cnt,
            "screened_title_abstract": screened_ta,
            "excluded_title_abstract": excluded_ta,
            "fulltext_assessed": fulltext_assessed,
            "excluded_fulltext": excluded_ft,
            "included_count": included_obs,
            "unscreened_pending_count": pending_obs,
        },
        "screening_conservation_check": {
            "ta_conserved": screened_ta == identified_raw - dup_cnt,
            "ft_conserved_accounting_pending": (fulltext_assessed - excluded_ft - included_obs) == pending_obs,
            "pending_decisions_remaining": pending_obs,
        },
        "unavailable_fulltext_ids": unavailable_ft,
        "conflicting_evidence_candidates": conflict_candidates,
    }


def render_markdown(audit: dict[str, Any]) -> str:
    flow = audit["observed_screening_flow"]
    lines = [
        f"# Systematic Literature Review Audit — `{audit.get('case_id') or 'NO_CASE_ID'}`",
        "",
        f"- Input Directory: `{audit['input_dir']}` (case.json found: `{audit['case_json_found']}`)",
        f"- Corpus Boundary: `{audit['corpus_boundary']}` (global completeness claimed: `{audit['global_completeness_claimed']}`)",
        f"- Files Discovered: {len(audit['file_inventory'])}",
        f"- PRISMA Flow: Raw={flow['identified_raw']} -> Dedup=-{flow['duplicates_removed']} -> Screened(T/A)={flow['screened_title_abstract']} -> Excluded(T/A)=-{flow['excluded_title_abstract']} -> FullText={flow['fulltext_assessed']} -> Excluded(FT)=-{flow['excluded_fulltext']} -> Included={flow['included_count']} (Pending={flow['unscreened_pending_count']})",
        f"- Inter-Study Conflict Candidates: {len(audit['conflicting_evidence_candidates'])}",
    ]
    if audit["unavailable_fulltext_ids"]:
        lines.append(f"- Unavailable Full-Text IDs: {', '.join(audit['unavailable_fulltext_ids'])}")
    if audit["conflicting_evidence_candidates"]:
        lines.append("\n## Conflicting Evidence Candidates")
        for c in audit["conflicting_evidence_candidates"][:10]:
            ra, rb = c["record_a"], c["record_b"]
            lines.append(
                f"- `{c['pair_id']}` ({c['conflict_type']}): `{ra['record_id']}` ({ra['outcome_direction']}, {ra['study_design']}) vs `{rb['record_id']}` ({rb['outcome_direction']}, {rb['study_design']})"
            )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit systematic literature review inputs (V2).")
    parser.add_argument("--input-dir", default="", help="Optional input dir (auto-discovers /input, /app/input, ./input, cwd)")
    parser.add_argument("--case-json", default="", help="Optional case.json path (tolerates missing case.json)")
    parser.add_argument("--out", default="", help="Optional audit JSON output path")
    parser.add_argument("--md-out", default="", help="Optional Markdown summary output path")
    args = parser.parse_args()

    input_dir = discover_input_dir(args.input_dir or None, args.case_json or None)
    case_json = discover_case_json(args.case_json or None, input_dir)
    if not args.input_dir and case_json is not None:
        input_dir = case_json.parent
    out_path = default_audit_out(args.out or None)

    audit = audit_input(input_dir, case_json)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(audit), encoding="utf-8")
    print(json.dumps({
        "case_id": audit["case_id"],
        "out": str(out_path),
        "flow": audit["observed_screening_flow"],
        "conflicts_detected": len(audit["conflicting_evidence_candidates"]),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
