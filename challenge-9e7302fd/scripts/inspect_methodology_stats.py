#!/usr/bin/env python3
"""
Deterministic pre-flight inspector and statistical math checker for
Research Methodology & Statistical Review (challenge-9e7302fd).
Python 3.9+ stdlib-only.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

SECTION_RE = re.compile(
    r"^(?:#{1,4}\s+.+|(?:\d+(?:\.\d+)*\.?\s+)?(?:Abstract|Introduction|Background|Methods?|Materials and Methods|"
    r"Study Design|Statistical Analysis|Participants|Variables|Results?|Discussion|Conclusion|Conclusions|"
    r"References|Ethics|Data Availability|摘要|引言|背景|研究设计|对象与方法|材料与方法|统计分析|统计学方法|结果|讨论|结论|参考文献).*)$",
    re.IGNORECASE,
)

DESIGN_RE = re.compile(
    r"\b(randomized|randomised|RCT|double-blind|single-blind|open-label|placebo|cohort|case-control|"
    r"cross-sectional|retrospective|prospective|quasi-experimental|observational|longitudinal)\b|"
    r"(随机对照|双盲|单盲|队列研究|病例对照|横断面|回顾性|前瞻性|观察性)",
    re.IGNORECASE,
)
VAR_MISSING_RE = re.compile(
    r"\b(exposure|outcome|covariate|confounder|cutoff|threshold|dichotomiz|missing\s+data|imputation|LOCF|"
    r"complete-case|sensitivity\s+analysis)\b|(暴露|结局|协变量|混杂|截断值|缺失值|多重插补|敏感性分析)",
    re.IGNORECASE,
)
STAT_TEST_RE = re.compile(
    r"\b(t-test|ANOVA|Mann-Whitney|Wilcoxon|Kruskal-Wallis|chi-square|Fisher|logistic\s+regression|"
    r"linear\s+regression|OLS|Cox|Kaplan-Meier|mixed-effects|GEE|Bonferroni|FDR|Benjamini-Hochberg|Holm|"
    r"repeated\s+measures|interaction|Shapiro-Wilk|Kolmogorov-Smirnov)\b|"
    r"(t检验|方差分析|秩和检验|卡方检验|Logistic回归|线性回归|Cox回归|混合效应|多重比较|Bonferroni|重复测量|交互作用)",
    re.IGNORECASE,
)
POWER_RE = re.compile(
    r"\b(sample\s+size|power|alpha|type\s+I\s+error|effect\s+size|attrition|dropout|lost\s+to\s+follow-up|"
    r"intention-to-treat|ITT|per-protocol|G\*Power)\b|(样本量|检验效能|把握度|效应量|失访|脱落|意向性治疗)",
    re.IGNORECASE,
)

EST_CI_RE = re.compile(
    r"\b(?P<metric>OR|aOR|HR|aHR|RR|aRR|MD|SMD|beta)\s*=\s*(?P<est>[-+]?\d+(?:\.\d+)?)\s*"
    r"(?:\(|,)?\s*(?:95%\s*CI\s*[:=]?\s*)[\[(]?\s*(?P<lo>[-+]?\d+(?:\.\d+)?)\s*(?:[-–,]|\bto\b)\s*(?P<hi>[-+]?\d+(?:\.\d+)?)\s*[\])]?"
    r"(?:[^.;\n]{0,40}\bp\s*(?P<pop>[<=])\s*(?P<pval>0?\.\d+))?",
    re.IGNORECASE,
)
PCT_RATIO_RE = re.compile(r"\b(?P<k>\d+)\s*/\s*(?P<n>\d+)\s*\(\s*(?P<pct>\d+(?:\.\d+)?)\s*%\s*\)")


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


def extract_pdf_pages(path: Path) -> tuple[list[dict[str, Any]], int, list[int], str]:
    pdftotext_bin = shutil.which("pdftotext")
    pdfinfo_bin = shutil.which("pdfinfo")
    declared_pages = 0
    if pdfinfo_bin:
        info = subprocess.run([pdfinfo_bin, str(path)], capture_output=True, text=True, check=False)
        if info.returncode == 0:
            m = re.search(r"Pages:\s+(\d+)", info.stdout)
            if m:
                declared_pages = int(m.group(1))
    if not pdftotext_bin:
        return [], declared_pages, list(range(1, declared_pages + 1)) if declared_pages else [1], "pdf_extractor_missing"
    proc = subprocess.run([pdftotext_bin, "-layout", str(path), "-"], capture_output=True, text=True, errors="replace", check=False)
    if proc.returncode != 0:
        return [], declared_pages, list(range(1, declared_pages + 1)) if declared_pages else [1], f"pdftotext_error:{proc.returncode}"

    raw_pages = proc.stdout.split("\f")
    if raw_pages and not raw_pages[-1].strip():
        raw_pages = raw_pages[:-1]
    if declared_pages == 0:
        declared_pages = len(raw_pages)

    records: list[dict[str, Any]] = []
    scanned_pages: list[int] = []
    for pno, page_txt in enumerate(raw_pages, start=1):
        cleaned = re.sub(r"\s+", " ", page_txt).strip()
        if len(cleaned) < 30:
            scanned_pages.append(pno)
        blocks = [b.strip() for b in re.split(r"\n\s*\n", page_txt) if b.strip()]
        for b_idx, blk in enumerate(blocks, start=1):
            records.append({"page": pno, "kind": "paragraph", "index": b_idx, "text": blk})

    if declared_pages > 0 and len(scanned_pages) >= declared_pages:
        status = "scanned_or_empty"
    elif scanned_pages:
        status = "partial_scanned"
    else:
        status = "ok"
    return records, declared_pages, scanned_pages, status


def extract_plain_records(path: Path) -> list[dict[str, Any]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".csv":
        rows: list[dict[str, Any]] = []
        for idx, row in enumerate(csv.reader(raw.splitlines()), start=1):
            line = " | ".join(c.strip() for c in row)
            if line.strip():
                rows.append({"page": None, "kind": "csv_row", "index": idx, "text": line})
        return rows
    blocks = [b.strip() for b in re.split(r"\n\s*\n", raw) if b.strip()]
    return [{"page": None, "kind": "paragraph", "index": i, "text": b} for i, b in enumerate(blocks, start=1)]


def discover_materials(case_data: dict[str, Any], input_dir: Path) -> list[Path]:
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

    skip_names = {"case.json", "task.md"}
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.name not in skip_names and not p.name.startswith("."):
            add_candidate(p)
    return discovered


def check_math_consistency(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    for ch in chunks:
        txt = ch["text"]
        for m in EST_CI_RE.finditer(txt):
            metric = m.group("metric").upper()
            est = float(m.group("est"))
            lo = float(m.group("lo"))
            hi = float(m.group("hi"))
            if lo <= hi and (est < lo - 1e-6 or est > hi + 1e-6):
                alerts.append(
                    {
                        "alert_type": "ESTIMATE_OUTSIDE_CI",
                        "locator": ch["locator"],
                        "excerpt": m.group(0),
                        "detail": f"{metric}={est} lies outside 95% CI [{lo}, {hi}]",
                    }
                )
            if metric in {"OR", "AOR", "HR", "AHR", "RR", "ARR"} and lo <= 1.0 <= hi and m.group("pval"):
                pval = float(m.group("pval"))
                if pval < 0.05:
                    alerts.append(
                        {
                            "alert_type": "CI_CROSSES_NULL_WITH_SIG_P",
                            "locator": ch["locator"],
                            "excerpt": m.group(0),
                            "detail": f"Ratio {metric} 95% CI [{lo}, {hi}] includes 1.0 yet p{m.group('pop')}{pval}",
                        }
                    )
        for m in PCT_RATIO_RE.finditer(txt):
            k = int(m.group("k"))
            n = int(m.group("n"))
            pct = float(m.group("pct"))
            if n > 0:
                calc = (k / n) * 100.0
                if abs(calc - pct) > 1.5:
                    alerts.append(
                        {
                            "alert_type": "PERCENTAGE_ARITHMETIC_MISMATCH",
                            "locator": ch["locator"],
                            "excerpt": m.group(0),
                            "detail": f"{k}/{n} = {calc:.2f}%, reported {pct}%",
                        }
                    )
    return alerts


def inspect_case(case_json_path: Path, task_md_path: Path | None, input_dir: Path | None) -> tuple[dict[str, Any], dict[str, Any]]:
    case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
    base_dir = input_dir or case_json_path.parent
    if task_md_path is None and (base_dir / "task.md").exists():
        task_md_path = base_dir / "task.md"
    task_text = task_md_path.read_text(encoding="utf-8", errors="replace") if task_md_path and task_md_path.exists() else ""

    materials = discover_materials(case_data, base_dir)
    files_meta: list[dict[str, Any]] = []
    chunks: list[dict[str, Any]] = []
    warnings: list[str] = []

    for mpath in materials:
        rel = str(mpath.relative_to(base_dir)) if mpath.is_relative_to(base_dir) else mpath.name
        suf = mpath.suffix.lower()
        max_pages = None
        scanned_pages: list[int] = []
        ext_status = "ok"
        if suf == ".pdf":
            recs, max_pages, scanned_pages, ext_status = extract_pdf_pages(mpath)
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
            first_line = rec["text"].splitlines()[0].strip() if rec["text"] else ""
            if len(first_line) <= 120 and SECTION_RE.match(first_line):
                current_section = re.sub(r"^#{1,4}\s*", "", first_line).strip()
            page_tag = f"P{rec['page']}" if rec["page"] is not None else "P-"
            loc = f"{rel}#{page_tag}:Sec:{current_section}:{rec['kind']}{rec['index']}"
            chunks.append(
                {
                    "locator": loc,
                    "file": rel,
                    "page": rec["page"],
                    "section": current_section,
                    "kind": rec["kind"],
                    "index": rec["index"],
                    "text": rec["text"],
                }
            )
        files_meta.append(
            {
                "file": rel,
                "suffix": suf,
                "bytes": mpath.stat().st_size,
                "max_pages": max_pages,
                "scanned_pages": scanned_pages,
                "extraction_status": ext_status,
                "chunk_count": sum(1 for c in chunks if c["file"] == rel),
            }
        )

    design_cues: list[dict[str, str]] = []
    var_cues: list[dict[str, str]] = []
    stat_cues: list[dict[str, str]] = []
    power_cues: list[dict[str, str]] = []

    for ch in chunks:
        txt = ch["text"]
        if DESIGN_RE.search(txt):
            design_cues.append({"locator": ch["locator"], "matches": ", ".join(sorted(set(m.group(0) for m in DESIGN_RE.finditer(txt))))})
        if VAR_MISSING_RE.search(txt):
            var_cues.append({"locator": ch["locator"], "matches": ", ".join(sorted(set(m.group(0) for m in VAR_MISSING_RE.finditer(txt))))})
        if STAT_TEST_RE.search(txt):
            stat_cues.append({"locator": ch["locator"], "matches": ", ".join(sorted(set(m.group(0) for m in STAT_TEST_RE.finditer(txt))))})
        if POWER_RE.search(txt):
            power_cues.append({"locator": ch["locator"], "matches": ", ".join(sorted(set(m.group(0) for m in POWER_RE.finditer(txt))))})

    math_alerts = check_math_consistency(chunks)

    inspection = {
        "case_id": case_data.get("case_id", ""),
        "task_excerpt": task_text[:1000],
        "output_contract": case_data.get("output_contract", {}),
        "review_facets": case_data.get("review_facets", []),
        "materials_count": len(files_meta),
        "files": files_meta,
        "extraction_warnings": warnings,
        "has_incomplete_extraction": bool(warnings) or len(files_meta) == 0,
        "design_cues": design_cues[:30],
        "variable_and_missing_cues": var_cues[:30],
        "stat_method_cues": stat_cues[:30],
        "power_sample_cues": power_cues[:30],
        "math_consistency_alerts": math_alerts,
    }
    source_index = {
        "case_id": case_data.get("case_id", ""),
        "files": files_meta,
        "chunks": chunks,
    }
    return inspection, source_index


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-flight inspector for methodology & statistical review cases.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--task-md", type=Path, default=None)
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=Path("/app/work/inspection.json"))
    parser.add_argument("--index-out", type=Path, default=None)
    args = parser.parse_args()

    if not args.case_json.exists():
        print(f"ERROR: case.json not found: {args.case_json}", file=sys.stderr)
        return 1

    inspection, source_index = inspect_case(args.case_json, args.task_md, args.input_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(inspection, ensure_ascii=False, indent=2), encoding="utf-8")
    idx_path = args.index_out or (args.out.parent / "source_index.json")
    idx_path.write_text(json.dumps(source_index, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[INSPECT_OK] case_id={inspection['case_id']} files={inspection['materials_count']} math_alerts={len(inspection['math_consistency_alerts'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
