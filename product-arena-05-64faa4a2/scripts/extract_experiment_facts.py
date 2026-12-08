#!/usr/bin/env python3
"""
Reproducibility-grade 6-axis experiment fact extractor, numeric/unit/± parity
auditor, and cross-source conflict detector for product-arena-05-64faa4a2
(Methods & Experiments Section Writing).

Zero third-party Python dependencies (Python 3.9+ stdlib).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Any

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}

KEY_PARAM_ALIASES: dict[str, str] = {
    "lr": "learning_rate",
    "learning_rate": "learning_rate",
    "batch_size": "batch_size",
    "bs": "batch_size",
    "epochs": "epochs",
    "num_epochs": "epochs",
    "max_epochs": "epochs",
    "seed": "random_seed",
    "seeds": "random_seed",
    "random_seed": "random_seed",
    "random_seeds": "random_seed",
    "random_state": "random_seed",
    "weight_decay": "weight_decay",
    "dropout": "dropout",
    "warmup_steps": "warmup_steps",
    "max_length": "max_length",
    "optimizer": "optimizer",
    "loss": "loss_function",
    "loss_function": "loss_function",
    "temperature": "temperature",
    "top_k": "top_k",
    "n_folds": "n_folds",
    "cv_folds": "n_folds",
    "repeats": "repeat_count",
    "repeat_count": "repeat_count",
    "n_runs": "repeat_count",
    "num_runs": "repeat_count",
}

SPLIT_PATTERNS = [
    re.compile(r"\b(\d+(?:\.\d+)?)\s*[:/]\s*(\d+(?:\.\d+)?)\s*[:/]\s*(\d+(?:\.\d+)?)\b"),
    re.compile(r"\btrain(?:ing)?\s*[=:]\s*(\d+)\b.*?\bval(?:idation)?\s*[=:]\s*(\d+)\b.*?\btest\s*[=:]\s*(\d+)\b", re.I),
    re.compile(r"\b(\d+)-fold\s+(?:cross-validation|cv)\b", re.I),
]

KV_LINE_RE = re.compile(r"^\s*[-*]?\s*([A-Za-z_][A-Za-z0-9_.-]{1,48})\s*[:=]\s*([^#\n]+?)\s*(?:#.*)?$")
PY_ARG_RE = re.compile(r"add_argument\([^\)]*?--([A-Za-z0-9_-]+)[^\)]*?default\s*=\s*([^,\)]+)", re.DOTALL)
PROSE_PARAM_RE = re.compile(
    r"\b(learning[_\s]rate|lr|batch[_\s]size|epochs?|random[_\s]seeds?|seeds?|weight[_\s]decay|dropout|warmup[_\s]steps|temperature)\b"
    r"\s*(?:=|of|is|was|were|set to|:)?\s*(\[[^\]]+\]|[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)"
    r"(?:\s*(°C|K|ms|s|min|h|GB|MB|mg/mL|mg/kg|mg|g|kg|mL|L|µM|mM|M|rpm|%))?"
    r"(?:\s*(?:±|\+/-)\s*([0-9]+(?:\.[0-9]+)?)(?:\s*(°C|K|ms|s|min|h|GB|MB|mg/mL|mg/kg|mg|g|kg|mL|L|µM|mM|M|rpm|%))?)?",
    re.I,
)
VERSION_RE = re.compile(
    r"\b(Python|PyTorch|torch|TensorFlow|JAX|scikit-learn|sklearn|CUDA|cuDNN|numpy|scipy|pandas|transformers)\s*"
    r"(?:==|>=|v|:)?\s*([0-9]+\.[0-9]+(?:\.[0-9]+)?)",
    re.I,
)
HARDWARE_RE = re.compile(
    r"\b(\d+\s*[x×]?\s*(?:NVIDIA\s+)?(?:A100|H100|V100|RTX\s*\d{4}(?:\s*Ti)?|T4|L40S?|CPU|TPU)(?:\s*\d+\s*GB)?)\b",
    re.I,
)
APPARATUS_RE = re.compile(
    r"\b(HPLC|LC-MS|spectrometer|spectrophotometer|centrifuge|incubator|microscope|NMR|PCR|cryostat|potentiostat)\b",
    re.I,
)
PREPROC_RE = re.compile(
    r"\b(normaliz\w*|standardiz\w*|tokeniz\w*|augment\w*|filter\w*|deduplicat\w*|resampl\w*|imput\w*|preprocess\w*|z-score)\b",
    re.I,
)
BASELINE_RE = re.compile(
    r"\b(baseline|control\s+group|comparator|benchmark|equal\s+budget|matched\s+budget|same\s+budget|ablation)\b",
    re.I,
)
METRIC_STAT_RE = re.compile(
    r"\b(accuracy|f1(?:-score)?|auc|auroc|rmse|mae|bleu|rouge|loss|p\s*[<≤=>]\s*0\.\d+|95%\s*ci|t-test|wilcoxon|anova|mann-whitney)\b",
    re.I,
)
PLUS_MINUS_RE = re.compile(
    r"(-?\d+(?:\.\d+)?)\s*(°C|K|ms|s|min|h|GB|MB|mg/mL|mg/kg|mg|g|kg|mL|L|µM|mM|M|rpm|%)?\s*"
    r"(?:±|\+/-)\s*(\d+(?:\.\d+)?)\s*(°C|K|ms|s|min|h|GB|MB|mg/mL|mg/kg|mg|g|kg|mL|L|µM|mM|M|rpm|%)?"
)
UNIT_VAL_RE = re.compile(
    r"(-?\d+(?:\.\d+)?(?:[eE][+-]?[0-9]+)?)\s*(°C|K|ms|s|min|h|GB|MB|mg/mL|mg/kg|mg|g|kg|mL|L|µM|mM|M|rpm)\b"
)
COMPUTE_RE = re.compile(
    r"\b(ablation|w/o\b|without\b|gpu[-\s]hours?|wall[-\s]clock|flops|compute\s+budget|training\s+time|parameters?\s+count)\b",
    re.I,
)
REPEAT_PROSE_RE = re.compile(
    r"\b(?:(\d+)\s*(?:independent\s+)?(?:runs|repeats|replicates|trials|seeds)|triplicate|duplicate)\b",
    re.I,
)
VAL_UNIT_RE = re.compile(
    r"^\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?[0-9]+)?)\s*(?:([A-Za-z°%µ/]+)\s*)?(?:(?:±|\+/-)\s*([0-9]+(?:\.[0-9]+)?))?\s*([A-Za-z°%µ/]+)?\s*$"
)
NEG_EXAMPLE_PRE_RE = re.compile(
    r"(?:\b(?:no|not|without|neither|nor|never|absent|missing|unreported|unspecified|omitted|excluded|lacks?|lacking|none|n/a|"
    r"not_reported(?:_in_source)?|such\s+as|for\s+example|for\s+instance|unlike|instead\s+of|rather\s+than|"
    r"do\s+not\s+(?:use|invent|assume|fabricate|mention)|avoid)\b|\b(?:e\.g|i\.e)\.?(?=\s|,|$))",
    re.I,
)
NEG_EXAMPLE_POST_RE = re.compile(
    r"^\s*(?:[:=]\s*(?:none|n/?a|absent|missing|not[_\s]+reported(?:_in_source)?|unknown)\b|"
    r"(?:was|were|is|are)\s+not\s+(?:used|reported|specified|available|performed|applicable)\b|"
    r"not\s+(?:used|reported|specified|available)\b|(?:hours?|time|memory|budget)\b)",
    re.I,
)
ABSENT_VALS = {"not_reported_in_source", "not_reported", "none", "n/a", "na", "unknown", "unspecified", "null", ""}


def _is_negated_or_example_span(line: str, start: int, end: int) -> bool:
    """Reject apparatus/hardware tokens appearing in negated, example, or non-apparatus clauses."""
    if start >= 4 and line[start - 4 : start].lower() == "non-":
        return True
    clause_start = 0
    for m in re.finditer(r"(?<!\be\.g)(?<!\bi\.e)(?<!\bfig)(?<!\bno)(?<!\bvs)\.\s+|;", line[:start], re.I):
        clause_start = m.end()
    pre = line[max(clause_start, start - 90) : start]
    post = line[end : min(len(line), end + 50)]
    return bool(NEG_EXAMPLE_PRE_RE.search(pre) or NEG_EXAMPLE_POST_RE.search(post))


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Return (input_dir, allow_recursive). Never rglob('*') over Path.cwd()."""
    if explicit and Path(explicit).exists() and Path(explicit).is_dir():
        return Path(explicit), True
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent, True
    for c in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if c.exists() and c.is_dir():
            return c, True
    return Path.cwd(), False


def load_case_data(input_dir: Path) -> tuple[dict[str, Any], str]:
    for name in ("case.json", "input.json"):
        p = input_dir / name
        if p.exists() and p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(data, dict):
                    return data, p.relative_to(input_dir).as_posix()
            except json.JSONDecodeError:
                pass
    return {}, ""


def norm_param_name(raw_name: str) -> str:
    k = re.sub(r"[\s-]+", "_", raw_name.strip().lower())
    return KEY_PARAM_ALIASES.get(k, k)


def clean_val(val: Any) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    return str(val).strip().strip("'\"")


def split_value_unit(raw: str) -> tuple[str, str, str]:
    """Return (core_value, tolerance, unit)."""
    m = VAL_UNIT_RE.match(raw or "")
    if not m:
        return (raw or "").strip(), "", ""
    return m.group(1), m.group(3) or "", (m.group(2) or m.group(4) or "").strip()


def values_equivalent(a: str, b: str, unit_a: str = "", unit_b: str = "") -> bool:
    if unit_a and unit_b and unit_a.lower() != unit_b.lower():
        return False
    if a.lower() == b.lower():
        return True
    ca, ta, ua = split_value_unit(a)
    cb, tb, ub = split_value_unit(b)
    if (ua or unit_a) and (ub or unit_b) and (ua or unit_a).lower() != (ub or unit_b).lower():
        return False
    if ta != tb:
        return False
    try:
        fa, fb = float(ca), float(cb)
        return abs(fa - fb) <= 1e-12 * max(1.0, abs(fa), abs(fb))
    except ValueError:
        return False


def try_pdftotext(pdf_path: Path) -> tuple[str, str]:
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        return "", "pdftotext_not_installed"
    try:
        proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=15, check=False)
        if proc.returncode != 0:
            return "", f"pdftotext_failed_rc_{proc.returncode}"
        return proc.stdout, "ok"
    except (OSError, subprocess.SubprocessError) as exc:
        return "", str(exc)


def flatten_json_params(obj: Any, prefix: str, source_file: str, out: list[dict[str, Any]]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            loc = f"{prefix}.{k}" if prefix else str(k)
            norm_k = norm_param_name(str(k))
            if isinstance(v, list) and norm_k == "random_seed" and v:
                out.append(
                    {
                        "raw_name": str(k),
                        "name": "random_seed",
                        "value": json.dumps(v),
                        "unit": "",
                        "tolerance": "",
                        "source_file": source_file,
                        "locator": loc,
                        "source_kind": "config_json",
                    }
                )
                out.append(
                    {
                        "raw_name": f"{k}_count",
                        "name": "repeat_count",
                        "value": str(len(v)),
                        "unit": "runs",
                        "tolerance": "",
                        "source_file": source_file,
                        "locator": loc,
                        "source_kind": "config_json",
                    }
                )
            elif isinstance(v, (str, int, float, bool)) and v is not None:
                if norm_k in KEY_PARAM_ALIASES.values() or any(
                    tok in str(k).lower() for tok in ("rate", "size", "epoch", "seed", "decay", "dim", "layers", "heads", "steps", "threshold", "temp")
                ):
                    sval = clean_val(v)
                    cval, tol, unit = split_value_unit(sval)
                    out.append(
                        {
                            "raw_name": str(k),
                            "name": norm_k,
                            "value": cval if unit or tol else sval,
                            "unit": unit,
                            "tolerance": tol,
                            "source_file": source_file,
                            "locator": loc,
                            "source_kind": "config_json",
                        }
                    )
            elif isinstance(v, (dict, list)):
                flatten_json_params(v, loc, source_file, out)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            flatten_json_params(item, f"{prefix}[{idx}]", source_file, out)


def scan_text_content(text: str, rel_name: str, ext: str) -> dict[str, Any]:
    lines = text.splitlines()
    params: list[dict[str, Any]] = []
    versions: list[dict[str, str]] = []
    hardware: list[dict[str, str]] = []
    apparatus: list[dict[str, str]] = []
    splits: list[dict[str, str]] = []
    preprocessing: list[dict[str, str]] = []
    baselines: list[dict[str, str]] = []
    metrics_stats: list[dict[str, str]] = []
    plus_minus: list[dict[str, str]] = []
    ablation_compute: list[dict[str, str]] = []
    excerpts: list[dict[str, str]] = []

    is_draft = ext in (".md", ".tex", ".txt") and "log" not in rel_name.lower()
    source_kind = "draft_or_text" if is_draft else ("log" if "log" in rel_name.lower() or ext == ".log" else "code_or_config")

    if ext == ".json":
        try:
            flatten_json_params(json.loads(text), "", rel_name, params)
        except json.JSONDecodeError:
            pass

    if ext == ".py":
        for m in PY_ARG_RE.finditer(text):
            raw_k, raw_v = m.group(1), m.group(2).strip()
            line_no = text[: m.start()].count("\n") + 1
            if not raw_v.startswith(("None", "os.", "Path(")):
                sval = clean_val(raw_v)
                cval, tol, unit = split_value_unit(sval)
                params.append(
                    {
                        "raw_name": raw_k,
                        "name": norm_param_name(raw_k),
                        "value": cval if unit or tol else sval,
                        "unit": unit,
                        "tolerance": tol,
                        "source_file": rel_name,
                        "locator": f"L{line_no}",
                        "source_kind": "code_default",
                    }
                )

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped and len(excerpts) < 4 and rel_name not in ("case.json", "input.json", "task.md"):
            excerpts.append({"source_document_id": rel_name, "locator": f"L{idx}", "verbatim_excerpt": stripped[:180]})

        m_kv = KV_LINE_RE.match(line)
        if m_kv and ext != ".json":
            raw_k, raw_v = m_kv.group(1), m_kv.group(2)
            norm_k = norm_param_name(raw_k)
            if norm_k == "random_seed" and raw_v.strip().startswith("["):
                items = [x.strip() for x in raw_v.strip("[]").split(",") if x.strip()]
                params.append({"raw_name": raw_k, "name": "random_seed", "value": clean_val(raw_v), "unit": "", "tolerance": "", "source_file": rel_name, "locator": f"L{idx}", "source_kind": source_kind})
                if len(items) >= 2:
                    params.append({"raw_name": f"{raw_k}_count", "name": "repeat_count", "value": str(len(items)), "unit": "runs", "tolerance": "", "source_file": rel_name, "locator": f"L{idx}", "source_kind": source_kind})
            elif norm_k in KEY_PARAM_ALIASES.values() or (
                len(raw_v) <= 40 and not raw_v.startswith(("{", "[")) and any(t in raw_k.lower() for t in ("lr", "seed", "epoch", "batch", "split", "decay", "dropout", "temp"))
            ):
                sval = clean_val(raw_v)
                if sval.lower() in ABSENT_VALS:
                    continue
                cval, tol, unit = split_value_unit(sval)
                params.append(
                    {
                        "raw_name": raw_k,
                        "name": norm_k,
                        "value": cval if unit or tol else sval,
                        "unit": unit,
                        "tolerance": tol,
                        "source_file": rel_name,
                        "locator": f"L{idx}",
                        "source_kind": source_kind,
                    }
                )

        for mp in PROSE_PARAM_RE.finditer(line):
            raw_k, raw_v = mp.group(1), mp.group(2)
            unit = (mp.group(3) or mp.group(5) or "").strip()
            tol = mp.group(4) or ""
            norm_k = norm_param_name(raw_k)
            if raw_v.startswith("["):
                items = [x.strip() for x in raw_v.strip("[]").split(",") if x.strip()]
                params.append({"raw_name": raw_k, "name": "random_seed", "value": raw_v, "unit": "", "tolerance": "", "source_file": rel_name, "locator": f"L{idx}", "source_kind": source_kind})
                if len(items) >= 2:
                    params.append({"raw_name": f"{raw_k}_count", "name": "repeat_count", "value": str(len(items)), "unit": "runs", "tolerance": "", "source_file": rel_name, "locator": f"L{idx}", "source_kind": source_kind})
            else:
                params.append({"raw_name": raw_k, "name": norm_k, "value": clean_val(raw_v), "unit": unit, "tolerance": tol, "source_file": rel_name, "locator": f"L{idx}", "source_kind": source_kind})

        for mr in REPEAT_PROSE_RE.finditer(line):
            cnt = mr.group(1) or ("3" if "triplicate" in mr.group(0).lower() else "2")
            params.append({"raw_name": mr.group(0), "name": "repeat_count", "value": cnt, "unit": "runs", "tolerance": "", "source_file": rel_name, "locator": f"L{idx}", "source_kind": source_kind})

        for mv in VERSION_RE.finditer(line):
            versions.append({"software": mv.group(1), "version": mv.group(2), "source_file": rel_name, "locator": f"L{idx}"})
        for mh in HARDWARE_RE.finditer(line):
            hw_tok = mh.group(1).strip()
            if re.match(r"^0(?:\s*[x×]|\s|$)", hw_tok) or _is_negated_or_example_span(line, mh.start(), mh.end()):
                continue
            hardware.append({"hardware": hw_tok, "source_file": rel_name, "locator": f"L{idx}"})
        for ma in APPARATUS_RE.finditer(line):
            if _is_negated_or_example_span(line, ma.start(), ma.end()):
                continue
            apparatus.append({"apparatus": ma.group(1).strip(), "source_file": rel_name, "locator": f"L{idx}"})
        for sp in SPLIT_PATTERNS:
            ms = sp.search(line)
            if ms:
                splits.append({"split_spec": ms.group(0), "source_file": rel_name, "locator": f"L{idx}"})
        for mpr in PREPROC_RE.finditer(line):
            preprocessing.append({"step": mpr.group(1), "source_file": rel_name, "locator": f"L{idx}"})
        for mb in BASELINE_RE.finditer(line):
            baselines.append({"signal": mb.group(1), "source_file": rel_name, "locator": f"L{idx}"})
        for mm in METRIC_STAT_RE.finditer(line):
            metrics_stats.append({"signal": mm.group(1), "source_file": rel_name, "locator": f"L{idx}"})
        for mpm in PLUS_MINUS_RE.finditer(line):
            pm_unit = (mpm.group(2) or mpm.group(4) or "").strip()
            plus_minus.append({"mean": mpm.group(1), "err": mpm.group(3), "unit": pm_unit, "raw": mpm.group(0), "source_file": rel_name, "locator": f"L{idx}"})
        for mc in COMPUTE_RE.finditer(line):
            ablation_compute.append({"signal": mc.group(1), "source_file": rel_name, "locator": f"L{idx}"})

    return {
        "rel_path": rel_name,
        "line_count": len(lines),
        "params": params,
        "versions": versions,
        "hardware": hardware,
        "apparatus": apparatus,
        "splits": splits,
        "preprocessing": preprocessing,
        "baselines": baselines,
        "metrics_stats": metrics_stats,
        "plus_minus": plus_minus,
        "ablation_compute": ablation_compute,
        "excerpts": excerpts,
    }


def analyze_input_dir(input_dir: Path, allow_recursive: bool = True) -> dict[str, Any]:
    case_data, case_file = load_case_data(input_dir)
    task_path = input_dir / "task.md"

    file_inventory: list[dict[str, Any]] = []
    all_params: list[dict[str, Any]] = []
    all_versions: list[dict[str, str]] = []
    all_hardware: list[dict[str, str]] = []
    all_apparatus: list[dict[str, str]] = []
    all_splits: list[dict[str, str]] = []
    all_preproc: list[dict[str, str]] = []
    all_baselines: list[dict[str, str]] = []
    all_metrics: list[dict[str, str]] = []
    all_plus_minus: list[dict[str, str]] = []
    all_ablation_compute: list[dict[str, str]] = []
    all_excerpts: list[dict[str, str]] = []
    unreadable_files: list[dict[str, str]] = []

    text_exts = {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".py", ".sh", ".log", ".txt", ".md", ".tex", ".csv", ".tsv"}
    if input_dir.exists():
        it = sorted(input_dir.rglob("*")) if allow_recursive else sorted(input_dir.iterdir())
        for p in it:
            if not p.is_file() or any(part in SKIP_DIRS for part in p.parts):
                continue
            rel = p.relative_to(input_dir).as_posix()
            ext = p.suffix.lower()
            if ext in text_exts:
                txt = p.read_text(encoding="utf-8", errors="replace")
                if rel in ("case.json", "input.json", "task.md"):
                    file_inventory.append({"path": rel, "kind": ext.lstrip("."), "bytes": p.stat().st_size, "lines": len(txt.splitlines())})
                    continue
                scan = scan_text_content(txt, rel, ext)
                file_inventory.append({"path": rel, "kind": ext.lstrip("."), "bytes": p.stat().st_size, "lines": scan["line_count"]})
                all_params.extend(scan["params"])
                all_versions.extend(scan["versions"])
                all_hardware.extend(scan["hardware"])
                all_apparatus.extend(scan["apparatus"])
                all_splits.extend(scan["splits"])
                all_preproc.extend(scan["preprocessing"])
                all_baselines.extend(scan["baselines"])
                all_metrics.extend(scan["metrics_stats"])
                all_plus_minus.extend(scan["plus_minus"])
                all_ablation_compute.extend(scan["ablation_compute"])
                all_excerpts.extend(scan["excerpts"])
            elif ext == ".pdf":
                txt, pdf_status = try_pdftotext(p)
                file_inventory.append({"path": rel, "kind": "pdf", "bytes": p.stat().st_size, "pdf_text_status": pdf_status})
                if pdf_status != "ok" or not txt.strip():
                    unreadable_files.append({"path": rel, "reason": pdf_status if pdf_status != "ok" else "empty_extracted_text"})
                else:
                    scan = scan_text_content(txt, rel, ".txt")
                    all_params.extend(scan["params"])
                    all_versions.extend(scan["versions"])
                    all_hardware.extend(scan["hardware"])
                    all_apparatus.extend(scan["apparatus"])
                    all_splits.extend(scan["splits"])
                    all_preproc.extend(scan["preprocessing"])
                    all_baselines.extend(scan["baselines"])
                    all_metrics.extend(scan["metrics_stats"])
                    all_plus_minus.extend(scan["plus_minus"])
                    all_ablation_compute.extend(scan["ablation_compute"])
                    all_excerpts.extend(scan["excerpts"])
            else:
                file_inventory.append({"path": rel, "kind": ext.lstrip(".") or "binary", "bytes": p.stat().st_size})

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in all_params:
        grouped[item["name"]].append(item)

    parameter_candidates: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    for pname in sorted(grouped.keys()):
        occ = grouped[pname]
        distinct_reprs: list[tuple[str, str]] = []
        for o in occ:
            v, u = o["value"], o.get("unit", "")
            if not any(values_equivalent(v, dv, u, du) for dv, du in distinct_reprs):
                distinct_reprs.append((v, u))
        if len(distinct_reprs) > 1:
            obs_strs = [f"{v} {u}".strip() for v, u in distinct_reprs]
            conflicts.append(
                {
                    "conflict_type": "cross_file_value_conflict",
                    "parameter": pname,
                    "observed_values": obs_strs,
                    "occurrences": occ,
                }
            )
            status = "conflict_detected"
        else:
            status = "verified_from_source"
        first = occ[0]
        parameter_candidates.append(
            {
                "name": pname,
                "value": first["value"],
                "unit": first.get("unit", ""),
                "tolerance": first.get("tolerance", ""),
                "target_component": "unspecified_in_auto_scan",
                "source_file": first["source_file"],
                "locator": first["locator"],
                "verification_status": status,
                "all_occurrences": occ,
            }
        )

    found_param_names = set(grouped.keys())
    missing_params: list[dict[str, str]] = []
    for req_p in ("random_seed", "repeat_count", "learning_rate", "batch_size"):
        if req_p not in found_param_names:
            missing_params.append(
                {
                    "name": req_p,
                    "value": "not_reported_in_source",
                    "verification_status": "not_reported_in_source",
                    "detail": f"Parameter '{req_p}' not observed in /input; do not invent.",
                }
            )

    uses_ml_compute = any(
        v["software"].lower() in ("pytorch", "torch", "tensorflow", "jax", "cuda", "cudnn", "transformers")
        for v in all_versions
    ) or any("gpu" in c["signal"].lower() or "flops" in c["signal"].lower() for c in all_ablation_compute)

    missing_repro: list[dict[str, str]] = []
    if "random_seed" not in found_param_names and not all_apparatus:
        missing_repro.append({"gap_category": "missing_random_seed_or_repeats", "field": "random_seed", "detail": "No random seed observed in local configs, code, or logs."})
    if "repeat_count" not in found_param_names:
        missing_repro.append({"gap_category": "missing_random_seed_or_repeats", "field": "repeat_count", "detail": "No explicit repeat/run count observed."})
    if not all_versions and not all_apparatus:
        missing_repro.append({"gap_category": "missing_hardware_or_software_env", "field": "software_versions", "detail": "No software/package version declarations detected."})
    if not all_hardware and (uses_ml_compute or not all_apparatus):
        hw_detail = (
            "Computational/ML workflow (PyTorch/GPU hours) detected without explicit GPU/CPU hardware specification."
            if uses_ml_compute
            else "No hardware device or apparatus specifications detected."
        )
        missing_repro.append({"gap_category": "missing_hardware_or_software_env", "field": "hardware", "detail": hw_detail})
    if not all_splits:
        missing_repro.append({"gap_category": "train_val_test_ambiguity", "field": "dataset_split_ratios", "detail": "No explicit train/val/test split ratio or counts detected."})

    # 6-Axis Reproducibility Completeness Audit
    setup_present = (bool(all_hardware) and (bool(all_versions) or bool(all_apparatus))) or (bool(all_apparatus) and not uses_ml_compute)
    setup_any = bool(all_hardware or all_versions or all_apparatus)
    axes_list = [
        {
            "axis": "experimental_setup_apparatus",
            "status": "present" if setup_present else ("partial" if setup_any else "not_reported_in_source"),
            "detail": f"hardware={len(all_hardware)}, apparatus={len(all_apparatus)}, software_versions={len(all_versions)}",
        },
        {
            "axis": "dataset_splits_and_preprocessing",
            "status": "present" if all_splits and all_preproc else ("partial" if (all_splits or all_preproc) else "not_reported_in_source"),
            "detail": f"splits={len(all_splits)}, preprocessing_steps={len(all_preproc)}",
        },
        {
            "axis": "baselines_and_controls",
            "status": "present" if all_baselines else "not_reported_in_source",
            "detail": f"baseline_control_signals={len(all_baselines)}",
        },
        {
            "axis": "hyperparameters_and_seeds",
            "status": "conflict" if conflicts else ("present" if parameter_candidates and ("random_seed" in found_param_names or all_apparatus) and "repeat_count" in found_param_names else ("partial" if parameter_candidates else "not_reported_in_source")),
            "detail": f"params={len(parameter_candidates)}, conflicts={len(conflicts)}, seed={'random_seed' in found_param_names}, repeats={'repeat_count' in found_param_names}",
        },
        {
            "axis": "evaluation_metrics_and_stats",
            "status": "present" if all_metrics else "not_reported_in_source",
            "detail": f"metric_stat_signals={len(all_metrics)}, plus_minus_intervals={len(all_plus_minus)}",
        },
        {
            "axis": "ablation_and_compute_budget",
            "status": "present" if all_ablation_compute else "not_reported_in_source",
            "detail": f"ablation_compute_signals={len(all_ablation_compute)}",
        },
    ]

    evidence_candidates = [
        {"element_id": f"E-{i}", **ex} for i, ex in enumerate(all_excerpts[:12], 1)
    ]
    rec_status = "partial" if (conflicts or unreadable_files or missing_repro) else ("success" if parameter_candidates or all_splits or all_hardware or all_apparatus else "cannot_determine")

    return {
        "input_dir": str(input_dir),
        "case_file": case_file or None,
        "case_id": str(case_data.get("case_id", "")),
        "has_task_md": task_path.exists(),
        "output_contract": case_data.get("output_contract", {}),
        "status": rec_status,
        "file_inventory": file_inventory,
        "reproducibility_axes": axes_list,
        "parameter_candidates": parameter_candidates,
        "missing_parameters": missing_params,
        "conflicts": conflicts,
        "versions_detected": all_versions,
        "hardware_detected": all_hardware,
        "apparatus_detected": all_apparatus,
        "splits_detected": all_splits,
        "preprocessing_detected": all_preproc[:20],
        "baselines_detected": all_baselines[:20],
        "metrics_stats_detected": all_metrics[:20],
        "plus_minus_detected": all_plus_minus[:20],
        "ablation_compute_detected": all_ablation_compute[:20],
        "evidence_candidates": evidence_candidates,
        "missing_reproducibility_signals": missing_repro,
        "unreadable_files": unreadable_files,
    }


def audit_draft_parity(extracted: dict[str, Any], draft_text: str) -> dict[str, Any]:
    """Compare drafted Methods text against extracted_facts.json for numeric/unit/± parity & fabricated missing params."""
    known_params: dict[str, list[tuple[str, str, str]]] = {}
    for p in extracted.get("parameter_candidates", []):
        occs = p.get("all_occurrences") or [p]
        known_params[p["name"]] = [(str(o.get("value", "")), str(o.get("tolerance", "")), str(o.get("unit", ""))) for o in occs if o.get("value") != ""]

    missing_names = {m["name"] for m in extracted.get("missing_parameters", []) if m.get("verification_status") == "not_reported_in_source"}
    param_drifts: list[dict[str, Any]] = []
    fabricated_missing: list[dict[str, str]] = []

    for m in PROSE_PARAM_RE.finditer(draft_text or ""):
        pname = norm_param_name(m.group(1))
        pval = m.group(2)
        punit = (m.group(3) or m.group(5) or "").strip()
        ptol = m.group(4) or ""
        if pname in known_params:
            matched = False
            for kv, ktol, ku in known_params[pname]:
                if values_equivalent(pval, kv, punit, ku) and (not ptol or not ktol or values_equivalent(ptol, ktol)):
                    matched = True
                    break
            if not matched:
                param_drifts.append(
                    {
                        "parameter": pname,
                        "draft_value": f"{pval}{(' ± ' + ptol) if ptol else ''}{(' ' + punit) if punit else ''}".strip(),
                        "source_values": [f"{kv}{(' ± ' + ktol) if ktol else ''}{(' ' + ku) if ku else ''}".strip() for kv, ktol, ku in known_params[pname]],
                    }
                )
        elif pname in missing_names:
            fabricated_missing.append({"parameter": pname, "fabricated_value": pval, "reason": f"'{pname}' was not_reported_in_source"})

    # Check ± intervals in draft vs extracted ± intervals (both err mismatch and keywordless mean drift)
    source_pms = extracted.get("plus_minus_detected") or []
    pm_drifts: list[str] = []
    if source_pms:
        src_pairs = [(pm["mean"], pm["err"], pm.get("unit", "").lower()) for pm in source_pms]
        for mpm in PLUS_MINUS_RE.finditer(draft_text or ""):
            d_mean = mpm.group(1)
            d_err = mpm.group(3)
            d_unit = (mpm.group(2) or mpm.group(4) or "").strip().lower()
            exact_ok = any(
                values_equivalent(d_mean, sm) and values_equivalent(d_err, se) and (not d_unit or not su or d_unit == su)
                for sm, se, su in src_pairs
            )
            if exact_ok:
                continue
            mean_hits = [(sm, se, su) for sm, se, su in src_pairs if values_equivalent(d_mean, sm)]
            if mean_hits:
                sm, se, su = mean_hits[0]
                pm_drifts.append(f"± mismatch for {sm}: draft has {mpm.group(0)} vs source {sm} ± {se} {su}".strip())
            elif d_unit:
                unit_hits = [(sm, se, su) for sm, se, su in src_pairs if su == d_unit]
                if unit_hits and (len(unit_hits) == 1 or any(values_equivalent(d_err, se) for _, se, _ in unit_hits)):
                    sm, se, su = unit_hits[0]
                    pm_drifts.append(f"± mean/interval drift for '{d_unit}': draft has {mpm.group(0)} vs source {sm} ± {se} {su}".strip())

    # Keywordless unit-scoped numeric mean drift (e.g. "annealing at 300 °C" vs source "350 °C")
    src_vals_by_unit: dict[str, list[str]] = {}
    for p in extracted.get("parameter_candidates", []):
        for o in p.get("all_occurrences") or [p]:
            u = str(o.get("unit", "")).strip().lower()
            if u and u != "%":
                src_vals_by_unit.setdefault(u, []).append(str(o.get("value", "")))
    for pm in source_pms:
        u = str(pm.get("unit", "")).strip().lower()
        if u and u != "%":
            src_vals_by_unit.setdefault(u, []).append(str(pm.get("mean", "")))

    for mu in UNIT_VAL_RE.finditer(draft_text or ""):
        if re.search(r"(?:±|\+/-)\s*$", (draft_text or "")[: mu.start()]):
            continue
        dval = mu.group(1)
        dunit = mu.group(2).strip().lower()
        if dunit in src_vals_by_unit:
            allowed_vals = src_vals_by_unit[dunit]
            if not any(values_equivalent(dval, av) for av in allowed_vals):
                param_drifts.append(
                    {
                        "parameter": f"unit:{dunit}",
                        "draft_value": mu.group(0),
                        "source_values": sorted(set(f"{av} {dunit}" for av in allowed_vals)),
                    }
                )

    # Check split parity
    src_splits = {s["split_spec"] for s in extracted.get("splits_detected", [])}
    split_mismatches: list[str] = []
    if src_splits:
        for ms in SPLIT_PATTERNS[0].finditer(draft_text or ""):
            if ms.group(0) not in src_splits:
                split_mismatches.append(f"Draft split '{ms.group(0)}' not in source splits {sorted(src_splits)}")

    return {
        "parity_ok": not (param_drifts or fabricated_missing or pm_drifts or split_mismatches),
        "param_value_drifts": param_drifts,
        "fabricated_not_reported_params": fabricated_missing,
        "plus_minus_drifts": pm_drifts,
        "split_mismatches": split_mismatches,
    }


def render_markdown_summary(report: dict[str, Any]) -> str:
    lines = [
        f"# Experiment Fact Extraction & 6-Axis Audit ({report.get('case_id') or 'NO_CASE_ID'})",
        "",
        f"- Files: {len(report['file_inventory'])} | Parameters: {len(report['parameter_candidates'])} | Conflicts: {len(report['conflicts'])} | Recommended status: `{report.get('status')}`",
        "",
        "## 6-Axis Reproducibility Completeness",
        "| Axis | Status | Detail |",
        "| --- | --- | --- |",
    ]
    for ax in report.get("reproducibility_axes", []):
        lines.append(f"| {ax['axis']} | {ax['status']} | {ax['detail']} |")
    if report["conflicts"]:
        lines.extend(["", "## Value Conflicts Detected"])
        for c in report["conflicts"]:
            lines.append(f"- **{c['parameter']}**: `{', '.join(c['observed_values'])}`")
    if report.get("missing_parameters"):
        lines.extend(["", "## Parameters Not Reported in Source (`not_reported_in_source`)"])
        for m in report["missing_parameters"]:
            lines.append(f"- `{m['name']}`: {m['detail']}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract 6-axis experiment facts & audit numeric/unit/± parity.")
    parser.add_argument("--input-dir", default="", help="Auto-discovers /input, /app/input, ./input if omitted.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--out", default="/app/work/extracted_facts.json")
    parser.add_argument("--md-out", default="")
    parser.add_argument("--draft", default="", help="Optional drafted Methods text to audit for numeric/unit/± parity.")
    args = parser.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    report = analyze_input_dir(in_dir, allow_recursive=allow_rec)
    if args.draft and Path(args.draft).exists():
        report["draft_parity_audit"] = audit_draft_parity(report, Path(args.draft).read_text(encoding="utf-8", errors="replace"))

    out_path = Path(args.out)
    if args.out == "/app/work/extracted_facts.json" and not Path("/app").exists():
        out_path = Path.cwd() / "work" / "extracted_facts.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown_summary(report), encoding="utf-8")
    print(json.dumps({"case_id": report["case_id"], "status": report["status"], "params": len(report["parameter_candidates"]), "conflicts": len(report["conflicts"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
