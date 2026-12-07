#!/usr/bin/env python3
"""
Deterministic pre-flight inspector, sentence-level indexer, methodological
defect/guard detector, and pure-stdlib programmatic statistical recalculation
engine for Research Methodology & Statistical Review (challenge-9e7302fd, V2).
Python 3.9+ stdlib-only (optional PyMuPDF `fitz` / `pdftotext` fallback).
"""

from __future__ import annotations

import argparse
import csv
import importlib
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

SECTION_RE = re.compile(
    r"^(?:#{1,4}\s+.+|(?:\d+(?:\.\d+)*\.?\s+)?(?:Abstract|Introduction|Background|Methods?|Materials and Methods|"
    r"Study Design|Statistical Analysis|Participants|Variables|Results?|Discussion|Conclusion|Conclusions|Limitations?|"
    r"References|Ethics|Data Availability|摘要|引言|背景|研究设计|对象与方法|材料与方法|统计分析|统计学方法|结果|讨论|局限性|结论|参考文献)(?:\s*[:：]?.*)?)$",
    re.IGNORECASE,
)
SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+|(?<=[。！？])(?=[^\s])")
HYPHEN_BREAK_RE = re.compile(r"([A-Za-z]{2,})-\s*\n\s*([a-z]{2,})")

DESIGN_RE = re.compile(
    r"\b(randomized|randomised|RCT|double-blind|single-blind|open-label|placebo|cohort|case-control|"
    r"cross-sectional|retrospective|prospective|quasi-experimental|observational|longitudinal|benchmark|"
    r"allocation\s+concealment|random\s+number|block\s+randomization|historical\s+control)\b|"
    r"(随机对照|双盲|单盲|随机数字表|分配隐藏|队列研究|病例对照|横断面|回顾性|前瞻性|观察性|历史对照)",
    re.IGNORECASE,
)
CAUSAL_VERB_RE = re.compile(
    r"\b(causes?|caused|causing|drives?|drove|leads?\s+to|proves?|proved|demonstrates?\s+causality|"
    r"determines?|triggers?|induces?|confirms?\s+that\s+.+\s+causes?)\b|(导致了?|证明了?.*因果|引发了?|决定了?)",
    re.IGNORECASE,
)
OBSERVATIONAL_RE = re.compile(
    r"\b(cross-sectional|observational|correlational|retrospective|survey)\b|(横断面|观察性|相关性|回顾性|问卷调查)",
    re.IGNORECASE,
)
LEAKAGE_BATCH_RE = re.compile(
    r"\b(before\s+(?:splitting|train[- ]test|cross[- ]validation)|prior\s+to\s+(?:splitting|5-fold|cross[- ]validation)|"
    r"entire\s+dataset|whole\s+dataset|combined\s+dataset\s+prior|full\s+cohort\s+before|"
    r"SMOTE|oversampling[^\n.]{0,60}(?:combined|entire|whole|all|prior)|z-score\s+standardization[^\n.]{0,60}prior|"
    r"slice[- ]level\s+split|patch[- ]level\s+split|data\s+leakage|batch\s+effect|processed\s+in\s+separate\s+(?:batches|plates|runs)|"
    r"assayed\s+on\s+Plate[_\s-]*[AB]|tuned\s+on\s+the\s+test\s+set|feature\s+selection\s+on\s+all\s+samples|ComBat)\b|"
    r"(划分前|全数据集(?:标准化|归一化|特征选择|过采样)|测试集调参|数据泄露|批次效应|分批检测)",
    re.IGNORECASE,
)
PSEUDOREP_MULTIPLICITY_RE = re.compile(
    r"\b(technical\s+replicates?|(?:replicates?|repeated\s+measurements?)\s+(?:were\s+)?treated\s+as\s+independent|per\s+(?:cell|ROI|slice|eye|tooth)|"
    r"repeated\s+measures?|paired|pre-?\s*and\s*post-?(?:treatment|intervention)|same\s+\d*\s*(?:patients|subjects|animals|mice)|"
    r"multiple\s+(?:endpoints?|outcomes?|subgroups?|pairwise|t-tests?|comparisons?)|without\s+multiplicity\s+adjustment|"
    r"Bonferroni|FDR|Benjamini-Hochberg|Holm|trend\s+toward\s+significance|marginally\s+significant|approached\s+significance)\b|"
    r"(技术重复|独立样本t检验.*(?:配对|前后|同一批)|多重比较|多重检验|边缘显著|趋于显著)",
    re.IGNORECASE,
)
VAR_MISSING_RE = re.compile(
    r"\b(exposure|outcome|covariate|confounder|cutoff|threshold|dichotomiz|missing\s+data|imputation|LOCF|"
    r"complete-case|sensitivity\s+analysis|linear\s+regression\s+for\s+binary|OLS)\b|"
    r"(暴露|结局|协变量|混杂|截断值|缺失值|多重插补|敏感性分析)",
    re.IGNORECASE,
)
STAT_TEST_RE = re.compile(
    r"\b(t-test|ANOVA|Mann-Whitney|Wilcoxon|Kruskal-Wallis|chi-square|Fisher|logistic\s+regression|"
    r"linear\s+regression|OLS|Cox|Kaplan-Meier|mixed-effects|GEE|Bland-Altman|ICC|"
    r"Shapiro-Wilk|Kolmogorov-Smirnov)\b|"
    r"(t检验|方差分析|秩和检验|卡方检验|Logistic回归|线性回归|Cox回归|混合效应)",
    re.IGNORECASE,
)
POWER_RE = re.compile(
    r"\b(sample\s+size|power|alpha|type\s+I\s+error|effect\s+size|attrition|dropout|lost\s+to\s+follow-up|"
    r"intention-to-treat|ITT|per-protocol|G\*Power)\b|(样本量|检验效能|把握度|效应量|失访|脱落|意向性治疗)",
    re.IGNORECASE,
)
THIRD_PARTY_RE = re.compile(
    r"\b(et\s+al\.|according\s+to|previous\s+stud(?:y|ies)|prior\s+(?:work|stud(?:y|ies))|literature\s+(?:suggests?|reports?)|"
    r"[A-Z][A-Za-z\-]+\s*\(\s*(?:19|20)\d{2}[a-z]?\s*\)\s*(?:argued|claimed|suggested|reported|found))\b|"
    r"(前人(?:认为|提出)|既往研究(?:表明|认为)|文献报道)",
    re.IGNORECASE,
)
LIMITATION_RE = re.compile(
    r"\b(limitation(?:s)?|caveat|future\s+(?:work|stud(?:y|ies))|interpret(?:ed)?\s+with\s+caution|exploratory|hypothesis-generating)\b|"
    r"(局限性|不足之处|探索性|有待进一步)",
    re.IGNORECASE,
)
CONTROL_RE = re.compile(
    r"\b(negative\s+control|positive\s+control|vehicle\s+control|sham(?:\s+group|\s+control)?|"
    r"placebo(?:\s+group|\s+control)?|control\s+group|saline\s+vehicle)\b|(阴性对照|阳性对照|安慰剂组?|假手术组?|对照组中?)",
    re.IGNORECASE,
)

EST_CI_RE = re.compile(
    r"\b(?P<metric>OR|aOR|HR|aHR|RR|aRR|MD|SMD|beta)\s*=\s*(?P<est>[-+]?\d+(?:\.\d+)?)\s*"
    r"(?:\(|,)?\s*(?:95%\s*CI\s*[:=]?\s*)[\[(]?\s*(?P<lo>[-+]?\d+(?:\.\d+)?)\s*(?:[-–,]|\bto\b)\s*(?P<hi>[-+]?\d+(?:\.\d+)?)\s*[\])]?"
    r"(?:[^.;\n]{0,45}\bp\s*(?P<pop>[<=≥>])\s*(?P<pval>0?\.\d+))?",
    re.IGNORECASE,
)
PCT_RATIO_RE = re.compile(r"\b(?P<k>\d+)\s*/\s*(?P<n>\d+)\s*\(\s*(?P<pct>\d+(?:\.\d+)?)\s*%?\s*\)")
T_DF_RE = re.compile(r"\bt\s*\(\s*(?P<df>\d+)\s*\)\s*=\s*[-+]?\d+(?:\.\d+)?")
SAMPLE_N_RE = re.compile(r"\b[Nn]\s*=\s*(\d+(?:,\d{3})*)\b")
MEAN_SD_RE = re.compile(r"(?P<mean>\d+(?:\.\d+)?)\s*(?:±|\+/-)\s*(?P<sd>\d+(?:\.\d+)?)")
PVAL_TEXT_RE = re.compile(r"\bp\s*([<=>])\s*(0?\.\d+(?:[eE]-?\d+)?)", re.I)


def clean_pdf_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return HYPHEN_BREAK_RE.sub(r"\1\2", text)


def split_sentences(text: str) -> list[str]:
    normalized = re.sub(r"\s*\n\s*", " ", text.strip())
    protected = re.sub(r"\b(et\s+al|Fig|Eq|vs|i\.e|e\.g|No|Dr|Prof|cf)\.", lambda m: f"{m.group(1)}\u2024", normalized, flags=re.I)
    parts = [s.replace("\u2024", ".").strip() for s in SENT_SPLIT_RE.split(protected) if s.strip()]
    return parts if parts else ([normalized] if normalized else [])


def _split_heading_and_body_blocks(page_txt: str) -> list[str]:
    raw_blocks = [b.strip() for b in re.split(r"\n\s*\n", page_txt) if b.strip()]
    out: list[str] = []
    for blk in raw_blocks:
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        buf: list[str] = []
        for ln in lines:
            if len(ln) <= 120 and SECTION_RE.match(ln):
                if buf:
                    out.append("\n".join(buf))
                    buf = []
                out.append(ln)
            else:
                buf.append(ln)
        if buf:
            out.append("\n".join(buf))
    return out


def _try_import_fitz() -> Any:
    try:
        return importlib.import_module("fitz")
    except Exception:
        return None


def extract_docx_text(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        if "word/document.xml" in names:
            root = ET.fromstring(zf.read("word/document.xml"))
            body = root.find(f"{w_ns}body")
            para_idx = 0
            table_idx = 0
            if body is not None:
                for child in list(body):
                    if child.tag == f"{w_ns}p":
                        txt = "".join(t.text or "" for t in child.iter(f"{w_ns}t")).strip()
                        if txt:
                            para_idx += 1
                            records.append({"page": None, "kind": "paragraph", "index": para_idx, "text": txt})
                    elif child.tag == f"{w_ns}tbl":
                        table_idx += 1
                        rows: list[str] = []
                        for tr in child.findall(f".//{w_ns}tr"):
                            cells = [
                                "".join(t.text or "" for t in tc.iter(f"{w_ns}t")).strip()
                                for tc in tr.findall(f".//{w_ns}tc")
                            ]
                            if any(cells):
                                rows.append(" | ".join(cells))
                        if rows:
                            records.append({"page": None, "kind": f"table_{table_idx}", "index": table_idx, "text": "\n".join(rows)})
        for extra_xml, kind in [("word/footnotes.xml", "footnote"), ("word/comments.xml", "comment")]:
            if extra_xml in names:
                eroot = ET.fromstring(zf.read(extra_xml))
                idx = 0
                for p in eroot.iter(f"{w_ns}p"):
                    txt = "".join(t.text or "" for t in p.iter(f"{w_ns}t")).strip()
                    if txt:
                        idx += 1
                        records.append({"page": None, "kind": kind, "index": idx, "text": txt})
    return records


def extract_pdf_pages(path: Path) -> tuple[list[dict[str, Any]], int, list[int], str, str]:
    pdftotext_bin = shutil.which("pdftotext")
    pdfinfo_bin = shutil.which("pdfinfo")
    declared_pages = 0
    if pdfinfo_bin:
        info = subprocess.run([pdfinfo_bin, str(path)], capture_output=True, text=True, check=False)
        if info.returncode == 0:
            m = re.search(r"Pages:\s+(\d+)", info.stdout)
            if m:
                declared_pages = int(m.group(1))

    raw_pages: list[str] = []
    backend = "none"
    if pdftotext_bin:
        proc = subprocess.run([pdftotext_bin, "-layout", str(path), "-"], capture_output=True, text=True, errors="replace", check=False)
        if proc.returncode == 0:
            raw_pages = [clean_pdf_text(p) for p in proc.stdout.split("\f")]
            if raw_pages and not raw_pages[-1].strip():
                raw_pages = raw_pages[:-1]
            if declared_pages == 0:
                declared_pages = len(raw_pages)
            backend = "pdftotext"

    if not raw_pages or any(len(re.sub(r"\s+", " ", p).strip()) < 30 for p in raw_pages):
        fitz_mod = _try_import_fitz()
        if fitz_mod is not None:
            try:
                doc = fitz_mod.open(str(path))
                fitz_pages = [clean_pdf_text(page.get_text("text") or "") for page in doc]
                fitz_count = len(fitz_pages)
                doc.close()
                if not raw_pages:
                    raw_pages = fitz_pages
                    declared_pages = declared_pages or fitz_count
                    backend = "pymupdf"
                else:
                    replaced = False
                    for idx in range(min(len(raw_pages), len(fitz_pages))):
                        if len(re.sub(r"\s+", " ", raw_pages[idx]).strip()) < 30 and len(re.sub(r"\s+", " ", fitz_pages[idx]).strip()) >= 30:
                            raw_pages[idx] = fitz_pages[idx]
                            replaced = True
                    if replaced:
                        backend = "pdftotext+pymupdf"
            except Exception:
                pass

    if not raw_pages:
        pages_missing = list(range(1, declared_pages + 1)) if declared_pages else [1]
        status = "pdf_extractor_missing" if not pdftotext_bin else "pdf_extract_failed"
        return [], declared_pages, pages_missing, status, backend

    records: list[dict[str, Any]] = []
    scanned_pages: list[int] = []
    for pno, page_txt in enumerate(raw_pages, start=1):
        cleaned = re.sub(r"\s+", " ", page_txt).strip()
        if len(cleaned) < 30:
            scanned_pages.append(pno)
        blocks = _split_heading_and_body_blocks(page_txt)
        for b_idx, blk in enumerate(blocks, start=1):
            records.append({"page": pno, "kind": "paragraph", "index": b_idx, "text": blk})

    if declared_pages > 0 and len(scanned_pages) >= declared_pages:
        status = "scanned_or_empty"
    elif scanned_pages:
        status = "partial_scanned"
    else:
        status = "ok"
    return records, declared_pages, scanned_pages, status, backend


def extract_plain_records(path: Path) -> list[dict[str, Any]]:
    raw = clean_pdf_text(path.read_text(encoding="utf-8", errors="replace"))
    if path.suffix.lower() in {".csv", ".tsv"}:
        delim = "\t" if path.suffix.lower() == ".tsv" else ","
        rows: list[dict[str, Any]] = []
        for idx, row in enumerate(csv.reader(raw.splitlines(), delimiter=delim), start=1):
            line = " | ".join(c.strip() for c in row)
            if line.strip():
                rows.append({"page": None, "kind": "csv_row", "index": idx, "text": line})
        return rows
    blocks = _split_heading_and_body_blocks(raw)
    return [{"page": None, "kind": "paragraph", "index": i, "text": b} for i, b in enumerate(blocks, start=1)]


def discover_input_dir(input_dir: Path | None, case_json: Path | None) -> tuple[Path, bool]:
    if input_dir is not None:
        return input_dir, False
    if case_json is not None:
        return case_json.parent, False
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir():
            return cand, False
    return Path.cwd(), True


def resolve_inputs(
    case_json: Path | None,
    task_md: Path | None,
    input_dir: Path | None,
) -> tuple[Path | None, Path | None, Path, bool, list[str]]:
    notes: list[str] = []
    resolved_dir, is_cwd_fallback = discover_input_dir(input_dir, case_json)

    resolved_case = case_json
    if resolved_case is None:
        for d in (resolved_dir, Path("/input"), Path("/app/input"), Path.cwd() / "input"):
            cand = d / "case.json"
            if cand.exists():
                resolved_case = cand
                break
    elif not resolved_case.exists():
        notes.append(f"specified case_json not found: {resolved_case}; continuing without case.json")
        resolved_case = None

    resolved_task = task_md
    if resolved_task is None:
        for d in (resolved_dir, Path("/input"), Path("/app/input"), Path.cwd() / "input"):
            cand = d / "task.md"
            if cand.exists():
                resolved_task = cand
                break
    elif not resolved_task.exists():
        resolved_task = None

    return resolved_case, resolved_task, resolved_dir, is_cwd_fallback, notes


def discover_materials(case_data: dict[str, Any], input_dir: Path, shallow_only: bool = False) -> list[Path]:
    discovered: list[Path] = []
    seen: set[Path] = set()

    def add_candidate(p: Path) -> None:
        rp = p.resolve()
        if rp.exists() and rp.is_file() and rp not in seen:
            seen.add(rp)
            discovered.append(p)

    for key in ("materials", "files", "documents", "manuscript", "data_files", "input_files"):
        val = case_data.get(key)
        if isinstance(val, str):
            add_candidate(input_dir / val)
        elif isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    add_candidate(input_dir / item)
                elif isinstance(item, dict) and isinstance(item.get("path"), str):
                    add_candidate(input_dir / item["path"])

    skip_names = {"case.json", "task.md", "result.json", "inspection.json", "source_index.json", "audit_report.json", "SKILL.md", "README.md"}
    supported = {".pdf", ".docx", ".txt", ".md", ".tex", ".bib", ".csv", ".json", ".tsv", ".xml"}
    if input_dir.exists() and input_dir.is_dir():
        it = sorted(input_dir.iterdir()) if shallow_only else sorted(input_dir.rglob("*"))
        for p in it:
            if p.is_file() and p.name not in skip_names and not p.name.startswith("."):
                if p.suffix.lower() in supported or (not shallow_only and case_data):
                    add_candidate(p)
    return discovered


# --- Pure-stdlib Exact Statistical Distribution Functions ---

def _betacf(a: float, b: float, x: float) -> float:
    maxit = 200
    eps = 3e-12
    fpmin = 1e-30
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, maxit + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def student_t_two_sided_p(t_val: float, df: float) -> float:
    if df <= 0 or math.isnan(t_val):
        return 1.0
    x = df / (df + t_val * t_val)
    return max(0.0, min(1.0, _betainc(0.5 * df, 0.5, x)))


def fisher_exact_two_sided(a: int, b: int, c: int, d: int) -> float:
    n = a + b + c + d
    if n == 0:
        return 1.0
    r1 = a + b
    c1 = a + c
    c2 = b + d

    def hyper_p(x: int) -> float:
        return (math.comb(c1, x) * math.comb(c2, r1 - x)) / math.comb(n, r1)

    p_obs = hyper_p(a)
    lo = max(0, r1 - c2)
    hi = min(r1, c1)
    return min(1.0, sum(hyper_p(x) for x in range(lo, hi + 1) if hyper_p(x) <= p_obs + 1e-12))


def _try_float(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in {"na", "nan", "null", "none", "."}:
        return None
    try:
        v = float(s)
        return None if math.isnan(v) or math.isinf(v) else v
    except ValueError:
        return None


def _quantile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    pos = q * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (pos - lo) * (sorted_vals[hi] - sorted_vals[lo])


def analyze_tabular_datasets(materials: list[Path], base_dir: Path, chunks: list[dict[str, Any]]) -> dict[str, Any]:
    datasets_summary: list[dict[str, Any]] = []
    discrepancies: list[dict[str, Any]] = []
    all_text = " ".join(ch["text"] for ch in chunks)
    reported_pvals = [float(m.group(2)) for m in PVAL_TEXT_RE.finditer(all_text) if m.group(1) in {"=", "<"}]

    for mpath in materials:
        if mpath.suffix.lower() not in {".csv", ".tsv"}:
            continue
        rel = str(mpath.relative_to(base_dir)) if mpath.is_relative_to(base_dir) else mpath.name
        delim = "\t" if mpath.suffix.lower() == ".tsv" else ","
        with mpath.open("r", encoding="utf-8", errors="replace", newline="") as fh:
            rows = [dict(r) for r in csv.DictReader(fh, delimiter=delim)]
        if not rows:
            continue

        cols = list(rows[0].keys())
        lower_col = {c.lower(): c for c in cols}

        # Identify structural columns
        split_col = next((lower_col[k] for k in ("split", "dataset_split", "fold", "partition") if k in lower_col), None)
        subj_col = next((lower_col[k] for k in ("subject_id", "patient_id", "animal_id", "mouse_id", "id", "pid") if k in lower_col), None)
        batch_col = next((lower_col[k] for k in ("batch", "plate", "site", "center", "run") if k in lower_col), None)
        group_col = next((lower_col[k] for k in ("group", "arm", "treatment", "cohort", "condition", "label") if k in lower_col), None)

        ds_entry: dict[str, Any] = {
            "file": rel,
            "row_count": len(rows),
            "columns": cols,
            "train_test_leakage": None,
            "batch_confounding": None,
            "pseudoreplication_alert": None,
            "group_comparisons": [],
        }

        # 1. Subject-level train/test leakage check
        if split_col and subj_col:
            train_ids = {str(r[subj_col]).strip() for r in rows if "train" in str(r.get(split_col, "")).lower() and str(r.get(subj_col, "")).strip()}
            test_ids = {str(r[subj_col]).strip() for r in rows if any(w in str(r.get(split_col, "")).lower() for w in ("test", "val", "eval")) and str(r.get(subj_col, "")).strip()}
            overlap = sorted(train_ids & test_ids)
            ds_entry["train_test_leakage"] = {
                "train_subjects": len(train_ids),
                "test_subjects": len(test_ids),
                "overlapping_subject_ids": overlap,
                "leakage_detected": len(overlap) > 0,
            }
            if overlap:
                discrepancies.append({
                    "type": "TABULAR_TRAIN_TEST_SUBJECT_LEAKAGE",
                    "file": rel,
                    "detail": f"{len(overlap)} subject IDs appear in both train and test/val splits (e.g. {overlap[:5]}).",
                })

        # 2. Repeated subjects / pseudoreplication check
        if subj_col:
            subj_vals = [str(r[subj_col]).strip() for r in rows if str(r.get(subj_col, "")).strip()]
            uniq_subj = len(set(subj_vals))
            if len(subj_vals) > uniq_subj and uniq_subj > 0:
                ds_entry["pseudoreplication_alert"] = {
                    "row_count": len(subj_vals),
                    "unique_subjects": uniq_subj,
                    "replicates_per_subject": round(len(subj_vals) / uniq_subj, 2),
                }

        # 3. Batch confounding check
        if batch_col and group_col:
            batch_grp: dict[str, set[str]] = {}
            for r in rows:
                b = str(r.get(batch_col, "")).strip()
                g = str(r.get(group_col, "")).strip()
                if b and g:
                    batch_grp.setdefault(b, set()).add(g)
            pure_batches = [b for b, gs in batch_grp.items() if len(gs) == 1]
            confounded = len(batch_grp) >= 2 and len(pure_batches) == len(batch_grp)
            ds_entry["batch_confounding"] = {
                "batch_count": len(batch_grp),
                "batch_groups": {k: sorted(v) for k, v in batch_grp.items()},
                "complete_batch_confounding": confounded,
            }
            if confounded:
                discrepancies.append({
                    "type": "TABULAR_COMPLETE_BATCH_CONFOUNDING",
                    "file": rel,
                    "detail": f"Groups are completely confounded with {batch_col} ({ {k: sorted(v) for k, v in batch_grp.items()} }).",
                })

        # 4. Paired pre/post check
        pre_col = next((lower_col[k] for k in ("pre", "baseline", "before", "pre_score") if k in lower_col), None)
        post_col = next((lower_col[k] for k in ("post", "followup", "after", "post_score") if k in lower_col), None)
        if pre_col and post_col:
            diffs = []
            pre_vals, post_vals = [], []
            for r in rows:
                v1, v2 = _try_float(r.get(pre_col)), _try_float(r.get(post_col))
                if v1 is not None and v2 is not None:
                    pre_vals.append(v1)
                    post_vals.append(v2)
                    diffs.append(v2 - v1)
            if len(diffs) >= 2:
                m_d = statistics.mean(diffs)
                sd_d = statistics.stdev(diffs)
                se_d = sd_d / math.sqrt(len(diffs))
                t_pair = m_d / se_d if se_d > 0 else 0.0
                p_pair = student_t_two_sided_p(t_pair, len(diffs) - 1)
                ds_entry["group_comparisons"].append({
                    "comparison": f"paired({pre_col} vs {post_col})",
                    "n_pairs": len(diffs),
                    "pre_mean": round(statistics.mean(pre_vals), 4),
                    "post_mean": round(statistics.mean(post_vals), 4),
                    "mean_diff": round(m_d, 4),
                    "paired_t": round(t_pair, 4),
                    "df": len(diffs) - 1,
                    "paired_p_value": round(p_pair, 6),
                })

        # 5. Two-group numeric / binary outcome recalculation
        if group_col:
            groups = sorted({str(r.get(group_col, "")).strip() for r in rows if str(r.get(group_col, "")).strip()})
            if len(groups) == 2:
                g1, g2 = groups
                skip_cols = {group_col, subj_col, split_col, batch_col}
                for col in cols:
                    if col in skip_cols:
                        continue
                    v1 = [_try_float(r.get(col)) for r in rows if str(r.get(group_col, "")).strip() == g1]
                    v2 = [_try_float(r.get(col)) for r in rows if str(r.get(group_col, "")).strip() == g2]
                    x1 = [x for x in v1 if x is not None]
                    x2 = [x for x in v2 if x is not None]
                    if len(x1) >= 2 and len(x2) >= 2:
                        m1, m2 = statistics.mean(x1), statistics.mean(x2)
                        s1, s2 = statistics.stdev(x1), statistics.stdev(x2)
                        n1, n2 = len(x1), len(x2)
                        # Binary 0/1 check -> Fisher exact + OR
                        if set(x1 + x2).issubset({0.0, 1.0}):
                            a, b = int(sum(x1)), n1 - int(sum(x1))
                            c, d = int(sum(x2)), n2 - int(sum(x2))
                            p_fish = fisher_exact_two_sided(a, b, c, d)
                            or_val = (a * d) / (b * c) if (b * c) > 0 else None
                            ds_entry["group_comparisons"].append({
                                "outcome": col,
                                "type": "binary_2x2",
                                "groups": {g1: f"{a}/{n1} ({a/n1*100:.1f}%)", g2: f"{c}/{n2} ({c/n2*100:.1f}%)"},
                                "odds_ratio": round(or_val, 4) if or_val is not None else None,
                                "fisher_exact_p": round(p_fish, 6),
                            })
                        else:
                            se_sq = (s1 * s1) / n1 + (s2 * s2) / n2
                            t_w = (m1 - m2) / math.sqrt(se_sq) if se_sq > 0 else 0.0
                            num = se_sq * se_sq
                            den = ((s1 * s1 / n1) ** 2) / (n1 - 1) + ((s2 * s2 / n2) ** 2) / (n2 - 1) if se_sq > 0 else 1.0
                            df_w = num / den if den > 0 else (n1 + n2 - 2)
                            p_w = student_t_two_sided_p(t_w, df_w)
                            sx1, sx2 = sorted(x1), sorted(x2)
                            ds_entry["group_comparisons"].append({
                                "outcome": col,
                                "type": "continuous_two_group",
                                "groups": {
                                    g1: {"n": n1, "missing": len(v1) - n1, "mean": round(m1, 4), "sd": round(s1, 4), "median": round(_quantile(sx1, 0.5), 4), "iqr": round(_quantile(sx1, 0.75) - _quantile(sx1, 0.25), 4)},
                                    g2: {"n": n2, "missing": len(v2) - n2, "mean": round(m2, 4), "sd": round(s2, 4), "median": round(_quantile(sx2, 0.5), 4), "iqr": round(_quantile(sx2, 0.75) - _quantile(sx2, 0.25), 4)},
                                },
                                "welch_t": round(t_w, 4),
                                "welch_df": round(df_w, 2),
                                "welch_p_value": round(p_w, 6),
                            })
                            if reported_pvals and any(rp < 0.05 for rp in reported_pvals) and p_w >= 0.05:
                                discrepancies.append({
                                    "type": "RECALCULATED_P_CONTRADICTS_CLAIMED_SIG",
                                    "file": rel,
                                    "outcome": col,
                                    "detail": f"Recalculated Welch p={p_w:.4f} (>=0.05) on {col}, contradicting claimed p<0.05 in manuscript.",
                                })

        datasets_summary.append(ds_entry)

    return {"datasets": datasets_summary, "discrepancies": discrepancies}


def check_math_consistency(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    global_n_vals = [
        int(m.group(1).replace(",", ""))
        for ch in chunks
        if "reference" not in ch.get("section", "").lower()
        for m in SAMPLE_N_RE.finditer(ch["text"])
    ]
    global_max_n = max(global_n_vals) if global_n_vals else 0
    for ch in chunks:
        txt = ch["text"]
        n_in_chunk = [int(m.group(1).replace(",", "")) for m in SAMPLE_N_RE.finditer(txt)]
        for m in EST_CI_RE.finditer(txt):
            metric = m.group("metric").upper()
            est = float(m.group("est"))
            lo = float(m.group("lo"))
            hi = float(m.group("hi"))
            if lo <= hi and (est < lo - 1e-6 or est > hi + 1e-6):
                alerts.append({
                    "alert_type": "ESTIMATE_OUTSIDE_CI",
                    "locator": ch["locator"],
                    "excerpt": m.group(0),
                    "detail": f"{metric}={est} lies outside 95% CI [{lo}, {hi}]",
                })
            is_ratio = metric in {"OR", "AOR", "HR", "AHR", "RR", "ARR"}
            null_val = 1.0 if is_ratio else 0.0
            if lo <= null_val <= hi and m.group("pval"):
                pval = float(m.group("pval"))
                if m.group("pop") in {"<", "="} and pval < 0.05:
                    alerts.append({
                        "alert_type": "CI_CROSSES_NULL_WITH_SIG_P",
                        "locator": ch["locator"],
                        "excerpt": m.group(0),
                        "detail": f"{metric} 95% CI [{lo}, {hi}] includes null {null_val} yet p{m.group('pop')}{pval}",
                    })
            elif (hi < null_val or lo > null_val) and m.group("pval"):
                pval = float(m.group("pval"))
                if m.group("pop") in {">", ">=", "≥", "="} and pval >= 0.05:
                    alerts.append({
                        "alert_type": "CI_EXCLUDES_NULL_WITH_NONSIG_P",
                        "locator": ch["locator"],
                        "excerpt": m.group(0),
                        "detail": f"{metric} 95% CI [{lo}, {hi}] excludes null {null_val} yet p{m.group('pop')}{pval}",
                    })

        for m in PCT_RATIO_RE.finditer(txt):
            k, n, pct = int(m.group("k")), int(m.group("n")), float(m.group("pct"))
            if n > 0:
                if k > n:
                    alerts.append({
                        "alert_type": "NUMERATOR_EXCEEDS_DENOMINATOR",
                        "locator": ch["locator"],
                        "excerpt": m.group(0),
                        "detail": f"{k}/{n} has k > n",
                    })
                else:
                    calc = (k / n) * 100.0
                    if abs(calc - pct) > 1.5:
                        alerts.append({
                            "alert_type": "PERCENTAGE_ARITHMETIC_MISMATCH",
                            "locator": ch["locator"],
                            "excerpt": m.group(0),
                            "detail": f"{k}/{n} = {calc:.2f}%, reported {pct}%",
                        })

        for tm in T_DF_RE.finditer(txt):
            df = int(tm.group("df"))
            ref_n = max(n_in_chunk) if n_in_chunk else global_max_n
            if ref_n and df >= ref_n:
                alerts.append({
                    "alert_type": "DF_SAMPLE_SIZE_MISMATCH",
                    "locator": ch["locator"],
                    "excerpt": txt[:220],
                    "detail": f"Reported t(df={df}) is >= stated N={ref_n}.",
                })

        if re.search(r"\b(t-test|ANOVA)\b", txt, re.I):
            for mm in MEAN_SD_RE.finditer(txt):
                mn, sd = float(mm.group("mean")), float(mm.group("sd"))
                if mn > 0 and sd > 0.6 * mn:
                    alerts.append({
                        "alert_type": "SKEWED_NONNEGATIVE_PARAMETRIC_FLAG",
                        "locator": ch["locator"],
                        "excerpt": mm.group(0),
                        "detail": f"High dispersion ({mn} +/- {sd}; SD/mean={sd/mn:.2f}) with parametric test suggests severe skewness.",
                    })
    return alerts


def inspect_case(
    case_json_path: Path | None,
    task_md_path: Path | None,
    input_dir: Path | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    rcase, rtask, base_dir, shallow, disc_notes = resolve_inputs(case_json_path, task_md_path, input_dir)
    case_data: dict[str, Any] = {}
    case_json_status = "missing"
    if rcase and rcase.exists():
        try:
            loaded = json.loads(rcase.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                case_data = loaded
                case_json_status = "ok"
        except Exception as exc:
            case_json_status = f"invalid:{exc}"
    task_text = rtask.read_text(encoding="utf-8", errors="replace") if rtask and rtask.exists() else ""

    materials = discover_materials(case_data, base_dir, shallow_only=shallow)
    files_meta: list[dict[str, Any]] = []
    chunks: list[dict[str, Any]] = []
    warnings: list[str] = []
    sections_seen: list[str] = []
    total_chars = 0

    for mpath in materials:
        rel = str(mpath.relative_to(base_dir)) if mpath.is_relative_to(base_dir) else mpath.name
        suf = mpath.suffix.lower()
        max_pages = None
        scanned_pages: list[int] = []
        ext_status = "ok"
        backend = "stdlib"
        if suf == ".pdf":
            recs, max_pages, scanned_pages, ext_status, backend = extract_pdf_pages(mpath)
            if ext_status != "ok":
                warnings.append(f"{rel}: {ext_status} (scanned_pages={scanned_pages})")
        elif suf == ".docx":
            recs = extract_docx_text(mpath)
        elif suf in {".txt", ".md", ".tex", ".bib", ".csv", ".json", ".tsv", ".xml"}:
            recs = extract_plain_records(mpath)
        else:
            recs = []
            ext_status = f"unsupported_format:{suf}"
            warnings.append(f"{rel}: {ext_status}")

        current_section = "Document"
        for rec in recs:
            lines = rec["text"].splitlines()
            first_line = lines[0].strip() if lines else ""
            body_text = rec["text"]
            if len(first_line) <= 120 and SECTION_RE.match(first_line):
                current_section = re.sub(r"^#{1,4}\s*", "", first_line).strip()
                if current_section not in sections_seen:
                    sections_seen.append(current_section)
                if len(lines) == 1:
                    continue
                body_text = "\n".join(lines[1:])
            if current_section not in sections_seen:
                sections_seen.append(current_section)

            sents = [rec["text"]] if rec["kind"].startswith(("csv_row", "table_")) else split_sentences(body_text)
            page_tag = f"P{rec['page']}" if rec["page"] is not None else "P-"
            for s_idx, sent in enumerate(sents, start=1):
                loc = f"{rel}#{page_tag}:Sec:{current_section}:{rec['kind']}{rec['index']}:Sent{s_idx}"
                total_chars += len(sent)
                chunks.append({
                    "locator": loc,
                    "file": rel,
                    "page": rec["page"],
                    "section": current_section,
                    "kind": rec["kind"],
                    "paragraph": rec["index"],
                    "sentence": s_idx,
                    "text": sent,
                })
        files_meta.append({
            "file": rel,
            "suffix": suf,
            "bytes": mpath.stat().st_size,
            "max_pages": max_pages,
            "scanned_pages": scanned_pages,
            "extraction_status": ext_status,
            "extraction_backend": backend,
            "chunk_count": sum(1 for c in chunks if c["file"] == rel),
        })

    design_cues: list[dict[str, str]] = []
    var_cues: list[dict[str, str]] = []
    stat_cues: list[dict[str, str]] = []
    power_cues: list[dict[str, str]] = []
    leakage_batch_cues: list[dict[str, str]] = []
    pseudorep_multiplicity_cues: list[dict[str, str]] = []
    causal_overclaim_cues: list[dict[str, str]] = []
    guard_cues: list[dict[str, Any]] = []
    n_by_section: dict[str, list[dict[str, Any]]] = {}

    has_observational_study = any(OBSERVATIONAL_RE.search(ch["text"]) for ch in chunks)

    for ch in chunks:
        txt = ch["text"]
        gtypes: list[str] = []
        if THIRD_PARTY_RE.search(txt):
            gtypes.append("third_party_viewpoint")
        if LIMITATION_RE.search(txt):
            gtypes.append("limitation_or_future_work")
        if CONTROL_RE.search(txt):
            gtypes.append("experimental_control")
        if gtypes:
            guard_cues.append({"locator": ch["locator"], "section": ch["section"], "guard_types": gtypes, "text": txt})

        if DESIGN_RE.search(txt):
            design_cues.append({"locator": ch["locator"], "matches": ", ".join(sorted(set(m.group(0) for m in DESIGN_RE.finditer(txt))))})
        if VAR_MISSING_RE.search(txt):
            var_cues.append({"locator": ch["locator"], "matches": ", ".join(sorted(set(m.group(0) for m in VAR_MISSING_RE.finditer(txt))))})
        if STAT_TEST_RE.search(txt):
            stat_cues.append({"locator": ch["locator"], "matches": ", ".join(sorted(set(m.group(0) for m in STAT_TEST_RE.finditer(txt))))})
        if POWER_RE.search(txt):
            power_cues.append({"locator": ch["locator"], "matches": ", ".join(sorted(set(m.group(0) for m in POWER_RE.finditer(txt))))})
        if LEAKAGE_BATCH_RE.search(txt):
            leakage_batch_cues.append({"locator": ch["locator"], "matches": ", ".join(sorted(set(m.group(0) for m in LEAKAGE_BATCH_RE.finditer(txt)))), "text": txt[:240]})
        if PSEUDOREP_MULTIPLICITY_RE.search(txt):
            pseudorep_multiplicity_cues.append({"locator": ch["locator"], "matches": ", ".join(sorted(set(m.group(0) for m in PSEUDOREP_MULTIPLICITY_RE.finditer(txt)))), "text": txt[:240]})
        if has_observational_study and CAUSAL_VERB_RE.search(txt) and "third_party_viewpoint" not in gtypes and "limitation_or_future_work" not in gtypes:
            causal_overclaim_cues.append({"locator": ch["locator"], "text": txt[:240]})
        for nm in SAMPLE_N_RE.finditer(txt):
            n_by_section.setdefault(ch["section"], []).append({"n": int(nm.group(1).replace(",", "")), "locator": ch["locator"]})

    math_alerts = check_math_consistency(chunks)
    recalc = analyze_tabular_datasets(materials, base_dir, chunks)

    has_incomplete = bool(warnings) or len(files_meta) == 0
    inspection = {
        "case_id": str(case_data.get("case_id", "")),
        "case_json_status": case_json_status,
        "status": "partial" if has_incomplete else "success",
        "discovery_notes": disc_notes,
        "task_excerpt": task_text[:1000],
        "output_contract": case_data.get("output_contract", {}),
        "review_facets": case_data.get("review_facets", []),
        "coverage_inventory": {
            "materials_count": len(files_meta),
            "total_sentences": len(chunks),
            "total_chars": total_chars,
            "sections_detected": sections_seen,
            "truncation_applied": False,
        },
        "files": files_meta,
        "extraction_warnings": warnings,
        "has_incomplete_extraction": has_incomplete,
        "design_cues": design_cues[:30],
        "variable_and_missing_cues": var_cues[:30],
        "stat_method_cues": stat_cues[:30],
        "power_sample_cues": power_cues[:30],
        "data_leakage_and_batch_cues": leakage_batch_cues[:30],
        "pseudoreplication_and_multiplicity_cues": pseudorep_multiplicity_cues[:30],
        "causal_overclaim_cues": causal_overclaim_cues[:20],
        "attribution_and_control_guards": guard_cues[:40],
        "cross_section_n_tracking": n_by_section,
        "math_consistency_alerts": math_alerts,
        "recalculation_checks": recalc,
    }
    source_index = {
        "case_id": inspection["case_id"],
        "files": files_meta,
        "chunks": chunks,
    }
    return inspection, source_index


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-flight inspector & statistical recalculator for challenge-9e7302fd.")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--task-md", type=Path, default=None)
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--index-out", type=Path, default=None)
    args = parser.parse_args()

    out_path = args.out or (Path("/app/work/inspection.json") if Path("/app").exists() else Path("./work/inspection.json"))
    inspection, source_index = inspect_case(args.case_json, args.task_md, args.input_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(inspection, ensure_ascii=False, indent=2), encoding="utf-8")
    idx_path = args.index_out or (out_path.parent / "source_index.json")
    idx_path.write_text(json.dumps(source_index, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[INSPECT_OK] case_id={inspection['case_id']} files={inspection['coverage_inventory']['materials_count']} "
        f"math_alerts={len(inspection['math_consistency_alerts'])} recalc_disc={len(inspection['recalculation_checks']['discrepancies'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
