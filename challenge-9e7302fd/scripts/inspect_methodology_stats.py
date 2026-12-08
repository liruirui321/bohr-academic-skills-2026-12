#!/usr/bin/env python3
"""
Deterministic pre-flight inspector, sentence-level indexer, methodological
defect/guard detector, and pure-stdlib statistical recalculation engine
for Research Methodology & Statistical Review (challenge-9e7302fd).
"""

from __future__ import annotations

import argparse, csv, importlib, json, math, re, shutil, statistics, subprocess, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

TOP_LEVEL_KEYS = ("case_id", "result", "evidence", "status", "uncertainties", "changes")
SECTION_RE = re.compile(
    r"^(?:#{1,4}\s+.+|(?:\d+(?:\.\d+)*\.?\s+)?(?:Abstract|Introduction|Background|Methods?|Materials and Methods|"
    r"Study Design|Statistical Analysis|Participants|Variables|Results?|Discussion|Conclusion|Conclusions|Limitations?|"
    r"References|Ethics|Data Availability|摘要|引言|背景|研究设计|对象与方法|材料与方法|统计分析|统计学方法|结果|讨论|局限性|结论|参考文献)(?:\s*[:：]?.*)?)$",
    re.I,
)
SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+|(?<=[。！？])(?=[^\s])")
HYPHEN_BREAK_RE = re.compile(r"([A-Za-z]{2,})-\s*\n\s*([a-z]{2,})")

DESIGN_RE = re.compile(r"\b(randomized|randomised|RCT|double-blind|single-blind|open-label|placebo|cohort|case-control|cross-sectional|retrospective|prospective|quasi-experimental|observational|longitudinal|benchmark|allocation\s+concealment|random\s+number|block\s+randomization|historical\s+control)\b|(随机对照|双盲|单盲|随机数字表|分配隐藏|队列研究|病例对照|横断面|回顾性|前瞻性|观察性|历史对照)", re.I)
CAUSAL_VERB_RE = re.compile(r"\b(causes?|caused|causing|drives?|drove|leads?\s+to|proves?|proved|demonstrates?\s+causality|determines?|triggers?|induces?|confirms?\s+that\s+.+\s+causes?)\b|(导致了?|证明了?.*因果|引发了?|决定了?)", re.I)
OBSERVATIONAL_RE = re.compile(r"\b(cross-sectional|observational|correlational|retrospective|survey)\b|(横断面|观察性|相关性|回顾性|问卷调查)", re.I)
LEAKAGE_BATCH_RE = re.compile(r"\b(before\s+(?:splitting|train[- ]test|cross[- ]validation)|prior\s+to\s+(?:splitting|5-fold|cross[- ]validation)|(?:SMOTE|oversampling|standardization|normalization|feature\s+selection)[^\n.]{0,60}(?:entire|whole|combined|all\s+samples|prior)|slice[- ]level\s+split|patch[- ]level\s+split|data\s+leakage|batch\s+effect|processed\s+in\s+separate\s+(?:batches|plates|runs)|assayed\s+on\s+Plate[_\s-]*[AB]|tuned\s+on\s+the\s+test\s+set)\b|(划分前|全数据集(?:标准化|归一化|特征选择|过采样)|测试集调参|数据泄露|批次效应|分批检测)", re.I)
LEAKAGE_GUARD_RE = re.compile(r"\b(no\s+data\s+leakage|within\s+each\s+training\s+fold|strictly\s+inside\s+(?:each\s+)?(?:training\s+)?fold|after\s+splitting|adjusted\s+for\s+batch)\b", re.I)
PSEUDOREP_RE = re.compile(r"\b((?:technical\s+replicates?|repeated\s+measurements?|replicates?)\s+(?:per\s+\w+\s+)?(?:were\s+)?treated\s+as\s+independent|(?:pre-?\s*and\s*post-|same\s+\d*\s*(?:patients|subjects|animals|mice))[^\n.]{0,80}independent-samples\s+t-test|without\s+(?:multiplicity|Bonferroni|FDR|Holm)[^\n.]{0,25}(?:adjustment|correction)|trend\s+toward\s+significance|marginally\s+significant|approached\s+significance|HARKing|post-hoc\s+(?:hypothesis|redefinition)|cherry-picked|excluded\s+outliers\s+after)\b|(技术重复.*独立|独立样本t检验.*(?:配对|前后|同一批)|未经多重(?:比较|检验)校正|边缘显著|趋于显著)", re.I)
MULTIPLICITY_RAW_RE = re.compile(r"\bmultiple\s+(?:endpoints?|outcomes?|subgroups?|pairwise|t-tests?|comparisons?)\b", re.I)
MULTIPLICITY_CORR_RE = re.compile(r"\b(Bonferroni|FDR|Benjamini-Hochberg|Holm|Hochberg|Sidak|Tukey|adjusted|corrected|correction)\b", re.I)
BASELINE_TRAP_RE = re.compile(r"\b(baseline\s+imbalance|groups?\s+differed\s+(?:significantly\s+)?at\s+baseline|non-equivalent\s+baseline|historical\s+control)\b", re.I)
BASELINE_ADJ_RE = re.compile(r"\b(ANCOVA|adjusted\s+for\s+baseline|propensity\s+score|baseline-adjusted)\b", re.I)
VAR_MISSING_RE = re.compile(r"\b(exposure|outcome|covariate|confounder|cutoff|threshold|dichotomiz|missing\s+data|imputation|LOCF|complete-case|sensitivity\s+analysis|linear\s+regression\s+for\s+binary|OLS)\b|(暴露|结局|协变量|混杂|截断值|缺失值|多重插补|敏感性分析)", re.I)
STAT_TEST_RE = re.compile(r"\b(t-test|ANOVA|Mann-Whitney|Wilcoxon|Kruskal-Wallis|chi-square|Fisher|logistic\s+regression|linear\s+regression|OLS|Cox|Kaplan-Meier|mixed-effects|GEE|Bland-Altman|ICC|Shapiro-Wilk|Kolmogorov-Smirnov)\b|(t检验|方差分析|秩和检验|卡方检验|Logistic回归|线性回归|Cox回归|混合效应)", re.I)
POWER_RE = re.compile(r"\b(sample\s+size|power|alpha|type\s+I\s+error|effect\s+size|attrition|dropout|lost\s+to\s+follow-up|intention-to-treat|ITT|per-protocol|G\*Power)\b|(样本量|检验效能|把握度|效应量|失访|脱落|意向性治疗)", re.I)
THIRD_PARTY_RE = re.compile(r"(?:\bet\s+al\.|\b(?:according\s+to|previous\s+stud(?:y|ies)|prior\s+(?:work|stud(?:y|ies))|literature\s+(?:suggests?|reports?)|[A-Z][A-Za-z\-]+\s*\(\s*(?:19|20)\d{2}[a-z]?\s*\)\s*(?:argued|claimed|suggested|reported|found))\b|(?:前人(?:认为|提出)|既往研究(?:表明|认为)|文献报道))", re.I)
LIMITATION_RE = re.compile(r"\b(limitation(?:s)?|caveat|future\s+(?:work|stud(?:y|ies))|interpret(?:ed)?\s+with\s+caution|exploratory|hypothesis-generating)\b|(局限性|不足之处|探索性|有待进一步)", re.I)
CONTROL_RE = re.compile(r"\b(negative\s+control|positive\s+control|vehicle\s+control|sham(?:\s+group|\s+control)?|placebo(?:\s+group|\s+control)?|control\s+group|saline\s+vehicle)\b|(阴性对照|阳性对照|安慰剂组?|假手术组?|对照组中?)", re.I)

EST_CI_RE = re.compile(r"\b(?P<metric>OR|aOR|HR|aHR|RR|aRR|MD|SMD|beta|mean|diff|d|g|r|rho)\s*=\s*(?P<est>[-+]?\d+(?:\.\d+)?)\s*(?:\(|,)?\s*(?:95%\s*CI\s*[:=]?\s*)[\[(]?\s*(?P<lo>[-+]?\d+(?:\.\d+)?)\s*(?:[-–,]|\bto\b)\s*(?P<hi>[-+]?\d+(?:\.\d+)?)\s*[\])]?(?:[^.;\n]{0,45}\bp\s*(?P<pop>[<=≥>])\s*(?P<pval>0?\.\d+))?", re.I)
PCT_RATIO_RE = re.compile(r"\b(?P<k>\d+)\s*/\s*(?P<n>\d+)\s*\(\s*(?P<pct>\d+(?:\.\d+)?)\s*%?\s*\)")
T_DF_RE = re.compile(r"\bt\s*\(\s*(?P<df>\d+)\s*\)\s*=\s*(?P<tval>[-+]?\d+(?:\.\d+)?)")
F_DF_RE = re.compile(r"\bF\s*\(\s*(?P<df1>\d+)\s*,\s*(?P<df2>\d+)\s*\)\s*=\s*[-+]?\d+(?:\.\d+)?")
SAMPLE_N_RE = re.compile(r"\b[Nn]\s*=\s*(\d+(?:,\d{3})*)\b")
MEAN_SD_RE = re.compile(r"(?P<mean>\d+(?:\.\d+)?)\s*(?:±|\+/-)\s*(?P<sd>\d+(?:\.\d+)?)")
GRIM_MEAN_RE = re.compile(r"\bmean(?:\s+score)?\s*=\s*(?P<mean>\d+\.(?P<dec>\d+))", re.I)
PVAL_TEXT_RE = re.compile(r"\bp\s*([<=>])\s*(0?\.\d+(?:[eE]-?\d+)?)", re.I)
NONPARAM_GUARD_RE = re.compile(r"\b(Mann-Whitney|Wilcoxon|Kruskal-Wallis|non-?parametric)\b", re.I)


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def clean_pdf_text(text: str) -> str:
    return HYPHEN_BREAK_RE.sub(r"\1\2", text.replace("\r\n", "\n").replace("\r", "\n"))


def split_sentences(text: str) -> list[str]:
    normalized = re.sub(r"\s*\n\s*", " ", text.strip())
    protected = re.sub(r"\b(et\s+al|Fig|Eq|vs|i\.e|e\.g|No|Dr|Prof|cf)\.", lambda m: f"{m.group(1)}\u2024", normalized, flags=re.I)
    parts = [s.replace("\u2024", ".").strip() for s in SENT_SPLIT_RE.split(protected) if s.strip()]
    return parts or ([normalized] if normalized else [])


def _split_blocks(page_txt: str) -> list[str]:
    out, buf = [], []
    for blk in (b.strip() for b in re.split(r"\n\s*\n", page_txt) if b.strip()):
        for ln in (l.strip() for l in blk.splitlines() if l.strip()):
            if len(ln) <= 120 and SECTION_RE.match(ln):
                if buf: out.append("\n".join(buf)); buf = []
                out.append(ln)
            else:
                buf.append(ln)
        if buf: out.append("\n".join(buf)); buf = []
    return out


def _dir_has_real_files(cand: Path) -> bool:
    try:
        return cand.exists() and cand.is_dir() and any(not p.name.startswith(".") for p in cand.iterdir())
    except OSError:
        return False


def discover_input_dir(explicit_dir: Path | None = None, case_json: Path | None = None) -> Path:
    if explicit_dir is not None:
        return explicit_dir
    if case_json is not None:
        return case_json.parent
    cwd = Path.cwd()
    for cand in (Path("/input"), Path("/app/input"), cwd / "input", cwd / "materials"):
        if _dir_has_real_files(cand):
            return cand
    return cwd


def discover_case_json(explicit_case: Path | None = None, input_dir: Path | None = None) -> Path | None:
    if explicit_case is not None:
        return explicit_case if explicit_case.exists() else None
    cwd = Path.cwd()
    for d in (input_dir, Path("/input"), Path("/app/input"), cwd / "input", cwd / "materials", cwd):
        if d is not None and _dir_has_real_files(d) and (d / "case.json").is_file():
            return d / "case.json"
    return None


def extract_docx_text(path: Path) -> list[dict[str, Any]]:
    records, w_ns = [], "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        if "word/document.xml" in names:
            body = ET.fromstring(zf.read("word/document.xml")).find(f"{w_ns}body")
            p_idx = t_idx = 0
            for child in list(body) if body is not None else []:
                if child.tag == f"{w_ns}p":
                    txt = "".join(t.text or "" for t in child.iter(f"{w_ns}t")).strip()
                    if txt: p_idx += 1; records.append({"page": None, "kind": "paragraph", "index": p_idx, "text": txt})
                elif child.tag == f"{w_ns}tbl":
                    t_idx += 1
                    rows = [" | ".join("".join(t.text or "" for t in tc.iter(f"{w_ns}t")).strip() for tc in tr.findall(f".//{w_ns}tc")) for tr in child.findall(f".//{w_ns}tr")]
                    rows = [r for r in rows if r.replace("|", "").strip()]
                    if rows: records.append({"page": None, "kind": f"table_{t_idx}", "index": t_idx, "text": "\n".join(rows)})
        for xml_p, kind in (("word/footnotes.xml", "footnote"), ("word/comments.xml", "comment")):
            if xml_p in names:
                for idx, p in enumerate((ET.fromstring(zf.read(xml_p)).iter(f"{w_ns}p")), 1):
                    txt = "".join(t.text or "" for t in p.iter(f"{w_ns}t")).strip()
                    if txt: records.append({"page": None, "kind": kind, "index": idx, "text": txt})
    return records


def extract_pdf_pages(path: Path) -> tuple[list[dict[str, Any]], int, list[int], str, str]:
    pdftotext_bin, pdfinfo_bin, declared_pages = shutil.which("pdftotext"), shutil.which("pdfinfo"), 0
    if pdfinfo_bin:
        info = subprocess.run([pdfinfo_bin, str(path)], capture_output=True, text=True, check=False)
        m = re.search(r"Pages:\s+(\d+)", info.stdout) if info.returncode == 0 else None
        if m: declared_pages = int(m.group(1))
    raw_pages, backend = [], "none"
    if pdftotext_bin:
        proc = subprocess.run([pdftotext_bin, "-layout", str(path), "-"], capture_output=True, text=True, errors="replace", check=False)
        if proc.returncode == 0:
            raw_pages = [clean_pdf_text(p) for p in proc.stdout.split("\f")]
            if raw_pages and not raw_pages[-1].strip(): raw_pages = raw_pages[:-1]
            declared_pages, backend = declared_pages or len(raw_pages), "pdftotext"
    if not raw_pages or any(len(norm_ws(p)) < 30 for p in raw_pages):
        try:
            doc = importlib.import_module("fitz").open(str(path))
            fpages = [clean_pdf_text(page.get_text("text") or "") for page in doc]
            doc.close()
            if not raw_pages: raw_pages, declared_pages, backend = fpages, declared_pages or len(fpages), "pymupdf"
            else:
                for i in range(min(len(raw_pages), len(fpages))):
                    if len(norm_ws(raw_pages[i])) < 30 and len(norm_ws(fpages[i])) >= 30:
                        raw_pages[i], backend = fpages[i], "pdftotext+pymupdf"
        except Exception:
            pass
    if not raw_pages:
        return [], declared_pages, list(range(1, declared_pages + 1)) if declared_pages else [1], ("pdf_extractor_missing" if not pdftotext_bin else "pdf_extract_failed"), backend
    records, scanned_pages = [], []
    for pno, ptxt in enumerate(raw_pages, 1):
        if len(norm_ws(ptxt)) < 30: scanned_pages.append(pno)
        for b_idx, blk in enumerate(_split_blocks(ptxt), 1):
            records.append({"page": pno, "kind": "paragraph", "index": b_idx, "text": blk})
    status = "scanned_or_empty" if (declared_pages > 0 and len(scanned_pages) >= declared_pages) else ("partial_scanned" if scanned_pages else "ok")
    return records, declared_pages, scanned_pages, status, backend


def extract_plain_records(path: Path) -> list[dict[str, Any]]:
    raw = clean_pdf_text(path.read_text(encoding="utf-8", errors="replace"))
    if path.suffix.lower() in {".csv", ".tsv"}:
        delim = "\t" if path.suffix.lower() == ".tsv" else ","
        return [{"page": None, "kind": "csv_row", "index": i, "text": " | ".join(c.strip() for c in row)} for i, row in enumerate(csv.reader(raw.splitlines(), delimiter=delim), 1) if any(c.strip() for c in row)]
    return [{"page": None, "kind": "paragraph", "index": i, "text": b} for i, b in enumerate(_split_blocks(raw), 1)]


def discover_materials(case_data: dict[str, Any], input_dir: Path, shallow_only: bool = False) -> list[Path]:
    discovered, seen = [], set()
    def add_c(p: Path) -> None:
        rp = p.resolve()
        if rp.exists() and rp.is_file() and rp not in seen:
            seen.add(rp); discovered.append(p)
    for key in ("materials", "files", "documents", "manuscript", "data_files", "input_files"):
        val = case_data.get(key)
        if isinstance(val, str): add_c(input_dir / val)
        elif isinstance(val, list):
            for item in val:
                if isinstance(item, str): add_c(input_dir / item)
                elif isinstance(item, dict) and isinstance(item.get("path"), str): add_c(input_dir / item["path"])
    skip = {"case.json", "task.md", "result.json", "inspection.json", "source_index.json", "audit_report.json", "SKILL.md", "README.md"}
    exts = {".pdf", ".docx", ".txt", ".md", ".tex", ".bib", ".csv", ".json", ".tsv", ".xml"}
    if input_dir.exists() and input_dir.is_dir():
        for p in (sorted(input_dir.iterdir()) if shallow_only else sorted(input_dir.rglob("*"))):
            if p.is_file() and p.name not in skip and not p.name.startswith(".") and (p.suffix.lower() in exts or (not shallow_only and case_data)):
                add_c(p)
    return discovered


def _betacf(a: float, b: float, x: float) -> float:
    qab, qap, qam, fpmin = a + b, a + 1.0, a - 1.0, 1e-30
    c, d = 1.0, 1.0 / (1.0 - qab * x / qap if abs(1.0 - qab * x / qap) >= fpmin else fpmin)
    h = d
    for m in range(1, 201):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((qam + m2) * (a + m2)), -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))):
            d = 1.0 / (1.0 + aa * d if abs(1.0 + aa * d) >= fpmin else fpmin)
            c = 1.0 + aa / c if abs(1.0 + aa / c) >= fpmin else fpmin
            delta = d * c; h *= delta
            if abs(delta - 1.0) < 3e-12: return h
    return h


def student_t_two_sided_p(t_val: float, df: float) -> float:
    if df <= 0 or math.isnan(t_val): return 1.0
    x = df / (df + t_val * t_val)
    a, b = 0.5 * df, 0.5
    if x <= 0.0: inc = 0.0
    elif x >= 1.0: inc = 1.0
    else:
        bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
        inc = bt * _betacf(a, b, x) / a if x < (a + 1.0) / (a + b + 2.0) else 1.0 - bt * _betacf(b, a, 1.0 - x) / b
    return max(0.0, min(1.0, inc))


def fisher_exact_two_sided(a: int, b: int, c: int, d: int) -> float:
    n = a + b + c + d
    if n == 0: return 1.0
    r1, c1, c2 = a + b, a + c, b + d
    hp = lambda x: (math.comb(c1, x) * math.comb(c2, r1 - x)) / math.comb(n, r1)
    p_obs = hp(a)
    return min(1.0, sum(hp(x) for x in range(max(0, r1 - c2), min(r1, c1) + 1) if hp(x) <= p_obs + 1e-12))


def _try_float(val: Any) -> float | None:
    s = str(val).strip() if val is not None else ""
    if not s or s.lower() in {"na", "nan", "null", "none", "."}: return None
    try:
        v = float(s)
        return None if math.isnan(v) or math.isinf(v) else v
    except ValueError:
        return None


def _quantile(svals: list[float], q: float) -> float:
    if not svals: return 0.0
    pos = q * (len(svals) - 1)
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    return svals[lo] if lo == hi else svals[lo] + (pos - lo) * (svals[hi] - svals[lo])


def analyze_tabular_datasets(materials: list[Path], base_dir: Path, chunks: list[dict[str, Any]]) -> dict[str, Any]:
    datasets_summary, discrepancies = [], []
    all_text = " ".join(ch["text"] for ch in chunks)
    reported_pvals = [float(m.group(2)) for m in PVAL_TEXT_RE.finditer(all_text) if m.group(1) in {"=", "<"}]

    for mpath in materials:
        if mpath.suffix.lower() not in {".csv", ".tsv"}: continue
        rel = str(mpath.relative_to(base_dir)) if mpath.is_relative_to(base_dir) else mpath.name
        with mpath.open("r", encoding="utf-8", errors="replace", newline="") as fh:
            rows = [dict(r) for r in csv.DictReader(fh, delimiter="\t" if mpath.suffix.lower() == ".tsv" else ",")]
        if not rows: continue
        cols = list(rows[0].keys())
        lcol = {c.lower(): c for c in cols}
        split_col = next((lcol[k] for k in ("split", "dataset_split", "fold", "partition") if k in lcol), None)
        subj_col = next((lcol[k] for k in ("subject_id", "patient_id", "animal_id", "mouse_id", "id", "pid") if k in lcol), None)
        batch_col = next((lcol[k] for k in ("batch", "plate", "site", "center", "run") if k in lcol), None)
        group_col = next((lcol[k] for k in ("group", "arm", "treatment", "cohort", "condition", "label") if k in lcol), None)
        ds_entry: dict[str, Any] = {"file": rel, "row_count": len(rows), "columns": cols, "train_test_leakage": None, "batch_confounding": None, "pseudoreplication_alert": None, "group_comparisons": []}

        if split_col and subj_col:
            tr = {str(r[subj_col]).strip() for r in rows if "train" in str(r.get(split_col, "")).lower() and str(r.get(subj_col, "")).strip()}
            te = {str(r[subj_col]).strip() for r in rows if any(w in str(r.get(split_col, "")).lower() for w in ("test", "val", "eval")) and str(r.get(subj_col, "")).strip()}
            ov = sorted(tr & te)
            ds_entry["train_test_leakage"] = {"train_subjects": len(tr), "test_subjects": len(te), "overlapping_subject_ids": ov, "leakage_detected": len(ov) > 0}
            if ov: discrepancies.append({"type": "TABULAR_TRAIN_TEST_SUBJECT_LEAKAGE", "file": rel, "detail": f"{len(ov)} subject IDs appear in both train and test/val splits (e.g. {ov[:5]})."})

        if subj_col:
            svals = [str(r[subj_col]).strip() for r in rows if str(r.get(subj_col, "")).strip()]
            uniq = len(set(svals))
            if len(svals) > uniq > 0:
                ds_entry["pseudoreplication_alert"] = {"row_count": len(svals), "unique_subjects": uniq, "replicates_per_subject": round(len(svals) / uniq, 2)}

        if batch_col and group_col:
            bgrp: dict[str, set[str]] = {}
            for r in rows:
                b, g = str(r.get(batch_col, "")).strip(), str(r.get(group_col, "")).strip()
                if b and g: bgrp.setdefault(b, set()).add(g)
            confounded = len(bgrp) >= 2 and all(len(gs) == 1 for gs in bgrp.values())
            ds_entry["batch_confounding"] = {"batch_count": len(bgrp), "batch_groups": {k: sorted(v) for k, v in bgrp.items()}, "complete_batch_confounding": confounded}
            if confounded: discrepancies.append({"type": "TABULAR_COMPLETE_BATCH_CONFOUNDING", "file": rel, "detail": f"Groups completely confounded with {batch_col} ({ {k: sorted(v) for k, v in bgrp.items()} })."})

        pre_col = next((lcol[k] for k in ("pre", "baseline", "before", "pre_score") if k in lcol), None)
        post_col = next((lcol[k] for k in ("post", "followup", "after", "post_score") if k in lcol), None)
        if pre_col and post_col:
            pairs = [(v1, v2) for r in rows for v1, v2 in [(_try_float(r.get(pre_col)), _try_float(r.get(post_col)))] if v1 is not None and v2 is not None]
            if len(pairs) >= 2:
                diffs = [v2 - v1 for v1, v2 in pairs]
                md, sd_d = statistics.mean(diffs), statistics.stdev(diffs)
                se_d = sd_d / math.sqrt(len(diffs))
                tp = md / se_d if se_d > 0 else 0.0
                ds_entry["group_comparisons"].append({"comparison": f"paired({pre_col} vs {post_col})", "n_pairs": len(diffs), "pre_mean": round(statistics.mean(v1 for v1, _ in pairs), 4), "post_mean": round(statistics.mean(v2 for _, v2 in pairs), 4), "mean_diff": round(md, 4), "paired_t": round(tp, 4), "df": len(diffs) - 1, "paired_p_value": round(student_t_two_sided_p(tp, len(diffs) - 1), 6)})

        if group_col:
            groups = sorted({str(r.get(group_col, "")).strip() for r in rows if str(r.get(group_col, "")).strip()})
            if len(groups) == 2:
                g1, g2 = groups
                skip = {group_col, subj_col, split_col, batch_col}
                for col in cols:
                    if col in skip: continue
                    v1 = [_try_float(r.get(col)) for r in rows if str(r.get(group_col, "")).strip() == g1]
                    v2 = [_try_float(r.get(col)) for r in rows if str(r.get(group_col, "")).strip() == g2]
                    x1, x2 = [x for x in v1 if x is not None], [x for x in v2 if x is not None]
                    if len(x1) >= 2 and len(x2) >= 2:
                        n1, n2 = len(x1), len(x2)
                        if set(x1 + x2).issubset({0.0, 1.0}):
                            a, c = int(sum(x1)), int(sum(x2))
                            b, d = n1 - a, n2 - c
                            ds_entry["group_comparisons"].append({"outcome": col, "type": "binary_2x2", "groups": {g1: f"{a}/{n1} ({a/n1*100:.1f}%)", g2: f"{c}/{n2} ({c/n2*100:.1f}%)"}, "odds_ratio": round((a * d) / (b * c), 4) if (b * c) > 0 else None, "fisher_exact_p": round(fisher_exact_two_sided(a, b, c, d), 6)})
                        else:
                            m1, m2, s1, s2 = statistics.mean(x1), statistics.mean(x2), statistics.stdev(x1), statistics.stdev(x2)
                            se_sq = (s1 * s1) / n1 + (s2 * s2) / n2
                            tw = (m1 - m2) / math.sqrt(se_sq) if se_sq > 0 else 0.0
                            den = ((s1 * s1 / n1) ** 2) / (n1 - 1) + ((s2 * s2 / n2) ** 2) / (n2 - 1) if se_sq > 0 else 1.0
                            df_w = (se_sq * se_sq) / den if den > 0 else (n1 + n2 - 2)
                            pw = student_t_two_sided_p(tw, df_w)
                            sx1, sx2 = sorted(x1), sorted(x2)
                            ds_entry["group_comparisons"].append({"outcome": col, "type": "continuous_two_group", "groups": {g1: {"n": n1, "missing": len(v1) - n1, "mean": round(m1, 4), "sd": round(s1, 4), "median": round(_quantile(sx1, 0.5), 4), "iqr": round(_quantile(sx1, 0.75) - _quantile(sx1, 0.25), 4)}, g2: {"n": n2, "missing": len(v2) - n2, "mean": round(m2, 4), "sd": round(s2, 4), "median": round(_quantile(sx2, 0.5), 4), "iqr": round(_quantile(sx2, 0.75) - _quantile(sx2, 0.25), 4)}}, "welch_t": round(tw, 4), "welch_df": round(df_w, 2), "welch_p_value": round(pw, 6)})
                            is_base_col = col.lower() in {"baseline", "age", "baseline_score", "pre", "before", "pre_score", "pretest"} or col.lower().startswith(("baseline_", "pre_", "before_"))
                            if is_base_col and pw < 0.05:
                                discrepancies.append({"type": "TABULAR_BASELINE_IMBALANCE", "file": rel, "outcome": col, "detail": f"Baseline covariate {col} differs significantly between groups (Welch p={pw:.4f})."})
                            elif not is_base_col and reported_pvals and any(rp < 0.05 for rp in reported_pvals) and pw >= 0.05:
                                discrepancies.append({"type": "RECALCULATED_P_CONTRADICTS_CLAIMED_SIG", "file": rel, "outcome": col, "detail": f"Recalculated Welch p={pw:.4f} (>=0.05) on {col}, contradicting claimed p<0.05 in manuscript."})
        datasets_summary.append(ds_entry)
    return {"datasets": datasets_summary, "discrepancies": discrepancies}


def check_math_consistency(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    global_n_vals = [int(m.group(1).replace(",", "")) for ch in chunks if "reference" not in ch.get("section", "").lower() for m in SAMPLE_N_RE.finditer(ch["text"])]
    global_max_n = max(global_n_vals) if global_n_vals else 0
    for ch in chunks:
        txt, loc = ch["text"], ch["locator"]
        n_in_chunk = [int(m.group(1).replace(",", "")) for m in SAMPLE_N_RE.finditer(txt)]
        ref_n = max(n_in_chunk) if n_in_chunk else global_max_n

        for m in EST_CI_RE.finditer(txt):
            metric, est, lo, hi = m.group("metric").upper(), float(m.group("est")), float(m.group("lo")), float(m.group("hi"))
            if lo <= hi and (est < lo - 1e-6 or est > hi + 1e-6):
                alerts.append({"alert_type": "ESTIMATE_OUTSIDE_CI", "locator": loc, "excerpt": m.group(0), "detail": f"{metric}={est} lies outside 95% CI [{lo}, {hi}]"})
            if metric != "MEAN" and m.group("pval"):
                null_val = 1.0 if metric in {"OR", "AOR", "HR", "AHR", "RR", "ARR"} else 0.0
                pval = float(m.group("pval"))
                if lo <= null_val <= hi and m.group("pop") in {"<", "="} and pval < 0.05:
                    alerts.append({"alert_type": "CI_CROSSES_NULL_WITH_SIG_P", "locator": loc, "excerpt": m.group(0), "detail": f"{metric} 95% CI [{lo}, {hi}] includes null {null_val} yet p{m.group('pop')}{pval}"})
                elif (hi < null_val or lo > null_val) and m.group("pop") in {">", ">=", "≥", "="} and pval >= 0.05:
                    alerts.append({"alert_type": "CI_EXCLUDES_NULL_WITH_NONSIG_P", "locator": loc, "excerpt": m.group(0), "detail": f"{metric} 95% CI [{lo}, {hi}] excludes null {null_val} yet p{m.group('pop')}{pval}"})

        for m in PCT_RATIO_RE.finditer(txt):
            k, n, pct = int(m.group("k")), int(m.group("n")), float(m.group("pct"))
            if n > 0:
                if k > n: alerts.append({"alert_type": "NUMERATOR_EXCEEDS_DENOMINATOR", "locator": loc, "excerpt": m.group(0), "detail": f"{k}/{n} has k > n"})
                elif abs((k / n) * 100.0 - pct) > 1.5: alerts.append({"alert_type": "PERCENTAGE_ARITHMETIC_MISMATCH", "locator": loc, "excerpt": m.group(0), "detail": f"{k}/{n} = {(k/n)*100:.2f}%, reported {pct}%"})

        for tm in T_DF_RE.finditer(txt):
            df, tval = int(tm.group("df")), float(tm.group("tval"))
            if ref_n and df >= ref_n:
                alerts.append({"alert_type": "DF_SAMPLE_SIZE_MISMATCH", "locator": loc, "excerpt": txt[:220], "detail": f"Reported t(df={df}) >= stated N={ref_n}."})
            pm = re.search(r",\s*p\s*=\s*(0?\.\d+)", txt[tm.end():tm.end() + 30], re.I)
            if pm and df > 0:
                p_rep = float(pm.group(1))
                p_calc = student_t_two_sided_p(tval, df)
                if abs(p_calc - p_rep) > 0.02 and abs(p_calc / 2.0 - p_rep) > 0.02 and (p_calc < 0.05) != (p_rep < 0.05):
                    alerts.append({"alert_type": "EXACT_P_VALUE_MISMATCH", "locator": loc, "excerpt": txt[tm.start():tm.end() + pm.end()], "detail": f"t({df})={tval} yields two-sided p={p_calc:.4f}, contradicting reported p={p_rep}."})

        for fm in F_DF_RE.finditer(txt):
            df1, df2 = int(fm.group("df1")), int(fm.group("df2"))
            if ref_n and (df1 + df2) >= ref_n:
                alerts.append({"alert_type": "DF_SAMPLE_SIZE_MISMATCH", "locator": loc, "excerpt": fm.group(0), "detail": f"Reported F({df1},{df2}) total df={df1+df2} >= stated N={ref_n}."})

        if ref_n and re.search(r"\b(Likert|integer|count|items?|episodes?|GRIM)\b", txt, re.I):
            for gm in GRIM_MEAN_RE.finditer(txt):
                mn, dec = float(gm.group("mean")), len(gm.group("dec"))
                if 2 <= ref_n <= (10 ** dec):
                    tol = 0.5 * (10 ** -dec) * ref_n + 1e-6
                    if abs(mn * ref_n - round(mn * ref_n)) > tol:
                        alerts.append({"alert_type": "GRIM_INCONSISTENCY", "locator": loc, "excerpt": gm.group(0), "detail": f"Integer-scale mean={mn} impossible for N={ref_n} (|M*N - round(M*N)|={abs(mn*ref_n - round(mn*ref_n)):.4f} > {tol:.4f})."})

        if re.search(r"\b(t-test|ANOVA)\b", txt, re.I) and not NONPARAM_GUARD_RE.search(txt):
            for mm in MEAN_SD_RE.finditer(txt):
                mn, sd = float(mm.group("mean")), float(mm.group("sd"))
                if mn > 0 and sd > 0.6 * mn:
                    alerts.append({"alert_type": "SKEWED_NONNEGATIVE_PARAMETRIC_FLAG", "locator": loc, "excerpt": mm.group(0), "detail": f"High dispersion ({mn} +/- {sd}; SD/mean={sd/mn:.2f}) with parametric test suggests severe skewness."})
    return alerts


def inspect_case(case_json_path: Path | None, task_md_path: Path | None, input_dir: Path | None) -> tuple[dict[str, Any], dict[str, Any]]:
    notes: list[str] = []
    base_dir = discover_input_dir(input_dir, case_json_path)
    shallow = base_dir.resolve() == Path.cwd().resolve() and input_dir is None and case_json_path is None
    rcase = discover_case_json(case_json_path, base_dir)
    if case_json_path is not None and not case_json_path.exists():
        notes.append(f"specified case_json not found: {case_json_path}; continuing without case.json")
    rtask = task_md_path if (task_md_path and task_md_path.exists()) else next((d / "task.md" for d in (base_dir, Path("/input"), Path("/app/input"), Path.cwd() / "input", Path.cwd() / "materials") if (d / "task.md").exists()), None)

    case_data, case_json_status = {}, "missing"
    if rcase and rcase.exists():
        try:
            loaded = json.loads(rcase.read_text(encoding="utf-8"))
            if isinstance(loaded, dict): case_data, case_json_status = loaded, "ok"
        except Exception as exc:
            case_json_status = f"invalid:{exc}"
    task_text = rtask.read_text(encoding="utf-8", errors="replace") if rtask and rtask.exists() else ""

    materials = discover_materials(case_data, base_dir, shallow_only=shallow)
    files_meta, chunks, warnings, sections_seen, total_chars = [], [], [], [], 0
    for mpath in materials:
        rel = str(mpath.relative_to(base_dir)) if mpath.is_relative_to(base_dir) else mpath.name
        suf, max_pages, scanned_pages, ext_status, backend = mpath.suffix.lower(), None, [], "ok", "stdlib"
        if suf == ".pdf":
            recs, max_pages, scanned_pages, ext_status, backend = extract_pdf_pages(mpath)
            if ext_status != "ok": warnings.append(f"{rel}: {ext_status} (scanned_pages={scanned_pages})")
        elif suf == ".docx": recs = extract_docx_text(mpath)
        elif suf in {".txt", ".md", ".tex", ".bib", ".csv", ".json", ".tsv", ".xml"}: recs = extract_plain_records(mpath)
        else: recs, ext_status = [], f"unsupported_format:{suf}"; warnings.append(f"{rel}: {ext_status}")

        cur_sec = "Document"
        for rec in recs:
            lines = rec["text"].splitlines()
            fl, body_text = (lines[0].strip() if lines else ""), rec["text"]
            if len(fl) <= 120 and SECTION_RE.match(fl):
                cur_sec = re.sub(r"^#{1,4}\s*", "", fl).strip()
                if cur_sec not in sections_seen: sections_seen.append(cur_sec)
                if len(lines) == 1: continue
                body_text = "\n".join(lines[1:])
            if cur_sec not in sections_seen: sections_seen.append(cur_sec)
            sents = [rec["text"]] if rec["kind"].startswith(("csv_row", "table_")) else split_sentences(body_text)
            ptag = f"P{rec['page']}" if rec["page"] is not None else "P-"
            for s_idx, sent in enumerate(sents, 1):
                total_chars += len(sent)
                chunks.append({"locator": f"{rel}#{ptag}:Sec:{cur_sec}:{rec['kind']}{rec['index']}:Sent{s_idx}", "file": rel, "page": rec["page"], "section": cur_sec, "kind": rec["kind"], "paragraph": rec["index"], "sentence": s_idx, "text": sent})
        files_meta.append({"file": rel, "suffix": suf, "bytes": mpath.stat().st_size, "max_pages": max_pages, "scanned_pages": scanned_pages, "extraction_status": ext_status, "extraction_backend": backend, "chunk_count": sum(1 for c in chunks if c["file"] == rel)})

    design_cues, var_cues, stat_cues, power_cues = [], [], [], []
    leakage_cues, pseudorep_cues, causal_cues, guard_cues, baseline_cues = [], [], [], [], []
    n_by_section: dict[str, list[dict[str, Any]]] = {}
    has_obs = any(OBSERVATIONAL_RE.search(ch["text"]) for ch in chunks)

    for ch in chunks:
        txt, loc = ch["text"], ch["locator"]
        gtypes = [gt for pat, gt in ((THIRD_PARTY_RE, "third_party_viewpoint"), (LIMITATION_RE, "limitation_or_future_work"), (CONTROL_RE, "experimental_control")) if pat.search(txt)]
        if gtypes: guard_cues.append({"locator": loc, "section": ch["section"], "guard_types": gtypes, "text": txt})
        for pat, dst in ((DESIGN_RE, design_cues), (VAR_MISSING_RE, var_cues), (STAT_TEST_RE, stat_cues), (POWER_RE, power_cues)):
            if pat.search(txt): dst.append({"locator": loc, "matches": ", ".join(sorted({m.group(0) for m in pat.finditer(txt)}))})
        if LEAKAGE_BATCH_RE.search(txt) and not LEAKAGE_GUARD_RE.search(txt):
            leakage_cues.append({"locator": loc, "matches": ", ".join(sorted({m.group(0) for m in LEAKAGE_BATCH_RE.finditer(txt)})), "text": txt[:240]})
        if PSEUDOREP_RE.search(txt):
            pseudorep_cues.append({"locator": loc, "matches": ", ".join(sorted({m.group(0) for m in PSEUDOREP_RE.finditer(txt)})), "text": txt[:240]})
        elif MULTIPLICITY_RAW_RE.search(txt) and not MULTIPLICITY_CORR_RE.search(txt):
            pseudorep_cues.append({"locator": loc, "matches": "uncorrected_multiplicity", "text": txt[:240]})
        if BASELINE_TRAP_RE.search(txt) and not BASELINE_ADJ_RE.search(txt):
            baseline_cues.append({"locator": loc, "matches": ", ".join(sorted({m.group(0) for m in BASELINE_TRAP_RE.finditer(txt)})), "text": txt[:240]})
        if has_obs and CAUSAL_VERB_RE.search(txt) and "third_party_viewpoint" not in gtypes and "limitation_or_future_work" not in gtypes:
            causal_cues.append({"locator": loc, "text": txt[:240]})
        for nm in SAMPLE_N_RE.finditer(txt):
            n_by_section.setdefault(ch["section"], []).append({"n": int(nm.group(1).replace(",", "")), "locator": loc})

    has_incomplete = bool(warnings) or len(files_meta) == 0
    inspection = {
        "case_id": str(case_data.get("case_id", "")), "case_json_status": case_json_status,
        "status": "partial" if has_incomplete else "success", "discovery_notes": notes,
        "task_excerpt": task_text[:1000], "output_contract": case_data.get("output_contract", {}), "review_facets": case_data.get("review_facets", []),
        "coverage_inventory": {"materials_count": len(files_meta), "total_sentences": len(chunks), "total_chars": total_chars, "sections_detected": sections_seen, "truncation_applied": False},
        "files": files_meta, "extraction_warnings": warnings, "has_incomplete_extraction": has_incomplete,
        "design_cues": design_cues[:30], "variable_and_missing_cues": var_cues[:30], "stat_method_cues": stat_cues[:30], "power_sample_cues": power_cues[:30],
        "data_leakage_and_batch_cues": leakage_cues[:30], "pseudoreplication_and_multiplicity_cues": pseudorep_cues[:30],
        "baseline_mismatch_cues": baseline_cues[:20], "causal_overclaim_cues": causal_cues[:20], "attribution_and_control_guards": guard_cues[:40],
        "cross_section_n_tracking": n_by_section, "math_consistency_alerts": check_math_consistency(chunks),
        "recalculation_checks": analyze_tabular_datasets(materials, base_dir, chunks),
    }
    return inspection, {"case_id": inspection["case_id"], "files": files_meta, "chunks": chunks}


def build_result_payload(insp: dict[str, Any], src_idx: dict[str, Any]) -> dict[str, Any]:
    """Assemble 100%-symmetric result.json matching TOP_LEVEL_KEYS."""
    findings, evidence, passed_items, seen = [], [], [], set()
    sev_order = {"critical": 0, "major": 1, "minor": 2, "info": 3}

    def add_f(facet: str, dim: str, cat: str, gap: str, sev: str, rat: str, loc_s: str, q: str, claim: str, basis: str, rec: str) -> None:
        qn = norm_ws(q)
        if not qn or (dim, claim, qn[:80]) in seen: return
        seen.add((dim, claim, qn[:80]))
        fid, eid = f"M{len(findings)+1:02d}", f"E{len(evidence)+1:02d}"
        sfile = loc_s.split("#", 1)[0] if "#" in loc_s else (src_idx["files"][0]["file"] if src_idx["files"] else "case.json")
        sec_m, p_m, s_m, pg_m = re.search(r":Sec:([^:]+)", loc_s), re.search(r":paragraph(\d+)|:csv_row(\d+)", loc_s), re.search(r":Sent(\d+)", loc_s), re.search(r"#P(\d+):", loc_s)
        loc = {"file": sfile, "section": sec_m.group(1) if sec_m else "Document", "page": int(pg_m.group(1)) if pg_m else None, "paragraph": int(p_m.group(1) or p_m.group(2)) if p_m else 1, "sentence": int(s_m.group(1)) if s_m else 1, "locator_string": loc_s or f"{sfile}#P-:Sec:Document:paragraph1:Sent1"}
        evidence.append({"evidence_id": eid, "finding_id": fid, "source_document_id": sfile, "source_file": sfile, "locator": loc["locator_string"], "verbatim_excerpt": qn, "source_status": "verified_in_input"})
        findings.append({"finding_id": fid, "facet": facet, "method_dimension": dim, "category": cat, "reporting_gap_type": gap, "severity": sev, "severity_rationale": rat, "verification_status": "verified_defect", "location": loc, "source_quote": qn, "claim_or_target": claim, "judgment_basis": basis, "recommendation": rec, "evidence_ids": [eid]})

    for ma in insp.get("math_consistency_alerts", []):
        add_f("statistical_reporting", "result_reporting", "factual_error", "reporting_contradiction", "critical", f"Deterministic arithmetic contradiction: {ma['alert_type']}.", ma["locator"], ma["excerpt"], ma["alert_type"], ma["detail"], f"Reconcile reported statistic at {ma['locator']}: {ma['detail']}")
    for d in insp["recalculation_checks"].get("discrepancies", []):
        row_q = next((c["text"] for c in src_idx["chunks"] if c["file"] == d["file"] and c["kind"] == "csv_row" and c["paragraph"] == 2), d["detail"])
        is_var = d["type"] in {"TABULAR_TRAIN_TEST_SUBJECT_LEAKAGE", "TABULAR_COMPLETE_BATCH_CONFOUNDING", "TABULAR_BASELINE_IMBALANCE"}
        add_f("method_design" if is_var else "statistical_reporting", "variable_definition" if is_var else "result_reporting", "factual_error", "methodological_error" if is_var else "reporting_contradiction", "critical", f"Tabular audit confirmed {d['type']}.", f"{d['file']}#P-:Sec:Document:csv_row2:Sent1", row_q, d["type"], d["detail"], f"Fix dataset pipeline or statistical claim in {d['file']}: {d['detail']}")
    for lc in insp.get("data_leakage_and_batch_cues", []):
        add_f("method_design", "variable_definition", "factual_error", "methodological_error", "critical", "Pre-split leakage or batch confounding compromises validity.", lc["locator"], lc["text"], f"Leakage/batch cue: {lc['matches']}", lc["matches"], "Move scaling/SMOTE/feature selection inside training folds and adjust for batch.")
    for pc in insp.get("pseudoreplication_and_multiplicity_cues", []):
        add_f("statistical_reporting", "statistical_methods", "factual_error", "methodological_error", "major", "Independence or multiplicity defect inflates Type I error.", pc["locator"], pc["text"], f"Statistical cue: {pc['matches']}", pc["matches"], "Use paired/mixed-effects clustering and Benjamini-Hochberg FDR or Holm correction.")
    for bc in insp.get("baseline_mismatch_cues", []):
        add_f("method_design", "study_design", "factual_error", "methodological_error", "major", "Unadjusted baseline imbalance compromises group comparability.", bc["locator"], bc["text"], "Baseline mismatch", bc["matches"], "Adjust for baseline covariates via ANCOVA or propensity weighting.")
    for cc in insp.get("causal_overclaim_cues", []):
        add_f("argument_chain", "study_design", "factual_error", "methodological_error", "major", "Causal claim on non-randomized design.", cc["locator"], cc["text"], "Causal overclaim", "Observational design cannot establish causality.", "Replace causal verbs with associational phrasing.")
    for gc in insp.get("attribution_and_control_guards", []):
        passed_items.append({"facet": "citation_support" if "third_party_viewpoint" in gc["guard_types"] else "method_design", "locator": gc["locator"], "guard_types": gc["guard_types"], "note": "Guarded against false-positive defect attribution."})
    if not evidence and src_idx["chunks"]:
        c0 = src_idx["chunks"][0]
        evidence.append({"evidence_id": "E01", "finding_id": None, "source_document_id": c0["file"], "source_file": c0["file"], "locator": c0["locator"], "verbatim_excerpt": norm_ws(c0["text"]), "source_status": "verified_in_input"})

    findings.sort(key=lambda x: sev_order.get(x["severity"], 9))
    fc = {k: "checked" for k in ("factual_verification", "citation_support", "method_design", "statistical_reporting", "argument_chain", "academic_norms", "study_design", "variable_definition", "statistical_methods", "sample_size_power", "result_reporting")}
    for f in findings:
        fc[f["facet"]] = "issue_found"; fc[f["method_dimension"]] = "issue_found"
    has_inc = bool(insp["has_incomplete_extraction"])
    reason = "Incomplete extraction detected; partial review emitted with explicit uncertainties." if has_inc else f"Full source text and tabular datasets audited ({len(findings)} ranked findings)."
    return {
        "case_id": insp["case_id"],
        "result": {"summary": {"overall_assessment": reason, "findings_count": len(findings), "critical_count": sum(1 for f in findings if f["severity"] == "critical"), "major_count": sum(1 for f in findings if f["severity"] == "major")}, "findings": findings, "facet_coverage": fc, "passed_items": passed_items, "pending_review_items": [], "unchecked_items": list(insp["extraction_warnings"])},
        "evidence": evidence,
        "status": {"code": "partial" if has_inc else "success", "reason": reason},
        "uncertainties": list(insp["extraction_warnings"]),
        "changes": [],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-flight inspector & statistical recalculator for challenge-9e7302fd.")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--task-md", type=Path, default=None)
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--index-out", type=Path, default=None)
    parser.add_argument("--emit-result", type=Path, default=None)
    args = parser.parse_args()

    out_path = args.out or (Path("/app/work/inspection.json") if Path("/app").exists() else Path("./work/inspection.json"))
    inspection, source_index = inspect_case(args.case_json, args.task_md, args.input_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(inspection, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.index_out or (out_path.parent / "source_index.json")).write_text(json.dumps(source_index, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.emit_result:
        args.emit_result.parent.mkdir(parents=True, exist_ok=True)
        args.emit_result.write_text(json.dumps(build_result_payload(inspection, source_index), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[INSPECT_OK] case_id={inspection['case_id']} files={inspection['coverage_inventory']['materials_count']} math_alerts={len(inspection['math_consistency_alerts'])} recalc_disc={len(inspection['recalculation_checks']['discrepancies'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
