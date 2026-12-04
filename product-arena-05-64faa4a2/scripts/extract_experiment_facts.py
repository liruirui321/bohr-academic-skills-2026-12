#!/usr/bin/env python3
"""
Deterministic experiment-fact extractor, Methods completeness checklist builder,
and cross-source conflict detector for product-arena-05-64faa4a2 (V2).

Zero third-party Python dependencies (Python 3.9+ stdlib).
Auto-discovers /input, /app/input, ./input, or cwd; tolerates missing case.json.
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
    "random_seed": "random_seed",
    "random_state": "random_seed",
    "weight_decay": "weight_decay",
    "dropout": "dropout",
    "warmup_steps": "warmup_steps",
    "max_length": "max_length",
    "optimizer": "optimizer",
    "loss": "loss_function",
    "temperature": "temperature",
    "top_k": "top_k",
    "n_folds": "n_folds",
    "cv_folds": "n_folds",
    "repeats": "repeat_count",
    "n_runs": "repeat_count",
    "num_runs": "repeat_count",
}

SPLIT_PATTERNS = [
    re.compile(r"\b(\d+(?:\.\d+)?)\s*[:/]\s*(\d+(?:\.\d+)?)\s*[:/]\s*(\d+(?:\.\d+)?)\b"),
    re.compile(r"\btrain(?:ing)?\s*[=:]\s*(\d+)\b.*?\bval(?:idation)?\s*[=:]\s*(\d+)\b.*?\btest\s*[=:]\s*(\d+)\b", re.I),
]

KV_LINE_RE = re.compile(r"^\s*[-*]?\s*([A-Za-z_][A-Za-z0-9_.-]{1,48})\s*[:=]\s*([^#\n]+?)\s*(?:#.*)?$")
PY_ARG_RE = re.compile(r"add_argument\([^\)]*?--([A-Za-z0-9_-]+)[^\)]*?default\s*=\s*([^,\)]+)", re.DOTALL)
PROSE_PARAM_RE = re.compile(
    r"\b(learning[_\s]rate|lr|batch[_\s]size|epochs?|seed|weight[_\s]decay|dropout|warmup[_\s]steps)\b"
    r"\s*(?:=|of|is|was|set to|:)?\s*([0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)",
    re.I,
)
VERSION_RE = re.compile(
    r"\b(Python|PyTorch|torch|TensorFlow|JAX|scikit-learn|sklearn|CUDA|cuDNN|numpy|scipy|pandas)\s*"
    r"(?:==|>=|v|:)?\s*([0-9]+\.[0-9]+(?:\.[0-9]+)?)",
    re.I,
)
HARDWARE_RE = re.compile(
    r"\b(\d+\s*[x×]?\s*(?:NVIDIA\s+)?(?:A100|H100|V100|RTX\s*\d{4}(?:\s*Ti)?|T4|L40S?|CPU|TPU)(?:\s*\d+\s*GB)?)\b",
    re.I,
)
BASELINE_METRIC_RE = re.compile(
    r"\b(baseline|ablation|control|benchmark|accuracy|f1|auc|rmse|mae|bleu|rouge|loss|p\s*[<≤=]\s*0\.\d+)\b",
    re.I,
)
NUM_TOKEN_RE = re.compile(r"\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b")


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
    for p in sorted(input_dir.glob("*case*.json")):
        if p.is_file():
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


def values_equivalent(a: str, b: str) -> bool:
    if a.lower() == b.lower():
        return True
    try:
        fa, fb = float(a), float(b)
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
            if isinstance(v, (str, int, float, bool)) and v is not None:
                norm_k = norm_param_name(str(k))
                if norm_k in KEY_PARAM_ALIASES.values() or any(
                    tok in str(k).lower() for tok in ("rate", "size", "epoch", "seed", "decay", "dim", "layers", "heads", "steps", "threshold")
                ):
                    out.append(
                        {
                            "raw_name": str(k),
                            "name": norm_k,
                            "value": clean_val(v),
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
    splits: list[dict[str, str]] = []
    baselines_metrics: list[dict[str, str]] = []
    numeric_tokens: set[str] = set(NUM_TOKEN_RE.findall(text))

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
                params.append(
                    {
                        "raw_name": raw_k,
                        "name": norm_param_name(raw_k),
                        "value": clean_val(raw_v),
                        "source_file": rel_name,
                        "locator": f"L{line_no}",
                        "source_kind": "code_default",
                    }
                )

    for idx, line in enumerate(lines, start=1):
        m_kv = KV_LINE_RE.match(line)
        if m_kv and ext != ".json":
            raw_k, raw_v = m_kv.group(1), m_kv.group(2)
            norm_k = norm_param_name(raw_k)
            if norm_k in KEY_PARAM_ALIASES.values() or (
                len(raw_v) <= 40 and not raw_v.startswith(("{", "[")) and any(t in raw_k.lower() for t in ("lr", "seed", "epoch", "batch", "split", "decay", "dropout"))
            ):
                params.append(
                    {
                        "raw_name": raw_k,
                        "name": norm_k,
                        "value": clean_val(raw_v),
                        "source_file": rel_name,
                        "locator": f"L{idx}",
                        "source_kind": source_kind,
                    }
                )
        for mp in PROSE_PARAM_RE.finditer(line):
            params.append(
                {
                    "raw_name": mp.group(1),
                    "name": norm_param_name(mp.group(1)),
                    "value": clean_val(mp.group(2)),
                    "source_file": rel_name,
                    "locator": f"L{idx}",
                    "source_kind": source_kind,
                }
            )
        for mv in VERSION_RE.finditer(line):
            versions.append({"software": mv.group(1), "version": mv.group(2), "source_file": rel_name, "locator": f"L{idx}"})
        for mh in HARDWARE_RE.finditer(line):
            hardware.append({"hardware": mh.group(1).strip(), "source_file": rel_name, "locator": f"L{idx}"})
        for sp in SPLIT_PATTERNS:
            ms = sp.search(line)
            if ms:
                splits.append({"split_spec": ms.group(0), "source_file": rel_name, "locator": f"L{idx}"})
        for bm in BASELINE_METRIC_RE.finditer(line):
            baselines_metrics.append({"signal": bm.group(1), "source_file": rel_name, "locator": f"L{idx}"})

    return {
        "rel_path": rel_name,
        "line_count": len(lines),
        "params": params,
        "versions": versions,
        "hardware": hardware,
        "splits": splits,
        "baselines_metrics": baselines_metrics,
        "numeric_tokens": sorted(numeric_tokens),
    }


def build_completeness_checklist(
    params: list[dict[str, Any]],
    conflicts: list[dict[str, Any]],
    versions: list[dict[str, str]],
    hardware: list[dict[str, str]],
    splits: list[dict[str, str]],
    baselines: list[dict[str, str]],
    file_inventory: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    has_code_or_draft = any(f["kind"] in ("py", "md", "tex", "txt", "sh") for f in file_inventory)
    has_seed = any(p["name"] == "random_seed" for p in params)
    has_repeats = any(p["name"] == "repeat_count" for p in params)
    return [
        {
            "element": "method_steps",
            "status": "present" if has_code_or_draft else "missing",
            "detail": f"Workflow files detected: {sum(1 for f in file_inventory if f['kind'] in ('py', 'md', 'tex', 'txt', 'sh'))}",
        },
        {
            "element": "experimental_setup",
            "status": "present" if (versions or hardware) else "missing",
            "detail": f"Software versions={len(versions)}, hardware specs={len(hardware)}",
        },
        {
            "element": "parameters",
            "status": "conflict" if conflicts else ("present" if params else "missing"),
            "detail": f"Parameters={len(params)}, conflicts={len(conflicts)}",
        },
        {
            "element": "datasets_and_splits",
            "status": "present" if splits else "missing",
            "detail": f"Explicit split declarations={len(splits)}",
        },
        {
            "element": "baselines_and_controls",
            "status": "present" if baselines else "missing",
            "detail": f"Baseline/metric signals={len(baselines)}",
        },
        {
            "element": "reproducibility_and_seeds",
            "status": "present" if (has_seed and has_repeats) else ("partial" if (has_seed or has_repeats) else "missing"),
            "detail": f"random_seed={has_seed}, repeat_count={has_repeats}",
        },
    ]


def analyze_input_dir(input_dir: Path, allow_recursive: bool = True) -> dict[str, Any]:
    case_data, case_file = load_case_data(input_dir)
    task_path = input_dir / "task.md"

    file_inventory: list[dict[str, Any]] = []
    all_params: list[dict[str, Any]] = []
    all_versions: list[dict[str, str]] = []
    all_hardware: list[dict[str, str]] = []
    all_splits: list[dict[str, str]] = []
    all_baselines: list[dict[str, str]] = []
    all_numeric_tokens: set[str] = set()
    unreadable_files: list[dict[str, str]] = []

    text_exts = {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".py", ".sh", ".log", ".txt", ".md", ".tex", ".csv", ".tsv"}
    if input_dir.exists():
        iterator = sorted(input_dir.rglob("*")) if allow_recursive else sorted(input_dir.iterdir())
        for p in iterator:
            if not p.is_file() or any(part in SKIP_DIRS for part in p.parts):
                continue
            rel = p.relative_to(input_dir).as_posix()
            ext = p.suffix.lower()
            if ext in text_exts:
                txt = p.read_text(encoding="utf-8", errors="replace")
                scan = scan_text_content(txt, rel, ext)
                file_inventory.append({"path": rel, "kind": ext.lstrip("."), "bytes": p.stat().st_size, "lines": scan["line_count"]})
                all_params.extend(scan["params"])
                all_versions.extend(scan["versions"])
                all_hardware.extend(scan["hardware"])
                all_splits.extend(scan["splits"])
                all_baselines.extend(scan["baselines_metrics"])
                all_numeric_tokens.update(scan["numeric_tokens"])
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
                    all_splits.extend(scan["splits"])
                    all_baselines.extend(scan["baselines_metrics"])
                    all_numeric_tokens.update(scan["numeric_tokens"])
            else:
                file_inventory.append({"path": rel, "kind": ext.lstrip(".") or "binary", "bytes": p.stat().st_size})

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in all_params:
        grouped[item["name"]].append(item)

    parameter_candidates: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    for pname in sorted(grouped.keys()):
        occ = grouped[pname]
        distinct_vals: list[str] = []
        for o in occ:
            if not any(values_equivalent(o["value"], dv) for dv in distinct_vals):
                distinct_vals.append(o["value"])
        if len(distinct_vals) > 1:
            conflicts.append(
                {
                    "conflict_type": "cross_file_value_conflict",
                    "parameter": pname,
                    "observed_values": distinct_vals,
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
                "unit": "",
                "target_component": "unspecified_in_auto_scan",
                "source_file": first["source_file"],
                "locator": first["locator"],
                "verification_status": status,
                "all_occurrences": occ,
            }
        )

    found_param_names = set(grouped.keys())
    missing_repro: list[dict[str, str]] = []
    if "random_seed" not in found_param_names:
        missing_repro.append({"gap_category": "missing_random_seed_or_repeats", "field": "random_seed", "detail": "No random seed observed in local configs, code, or logs."})
    if "repeat_count" not in found_param_names:
        missing_repro.append({"gap_category": "missing_random_seed_or_repeats", "field": "repeat_count", "detail": "No explicit repeat/run count observed."})
    if not all_versions:
        missing_repro.append({"gap_category": "missing_hardware_or_software_env", "field": "software_versions", "detail": "No software/package version declarations detected."})
    if not all_hardware:
        missing_repro.append({"gap_category": "missing_hardware_or_software_env", "field": "hardware", "detail": "No hardware device specifications detected."})
    if not all_splits:
        missing_repro.append({"gap_category": "train_val_test_ambiguity", "field": "dataset_split_ratios", "detail": "No explicit train/val/test split ratio or counts detected."})

    checklist = build_completeness_checklist(
        parameter_candidates, conflicts, all_versions, all_hardware, all_splits, all_baselines, file_inventory
    )

    return {
        "input_dir": str(input_dir),
        "case_file": case_file or None,
        "case_id": str(case_data.get("case_id", "")),
        "has_task_md": task_path.exists(),
        "output_contract": case_data.get("output_contract", {}),
        "file_inventory": file_inventory,
        "completeness_checklist": checklist,
        "parameter_candidates": parameter_candidates,
        "conflicts": conflicts,
        "versions_detected": all_versions,
        "hardware_detected": all_hardware,
        "splits_detected": all_splits,
        "baselines_metrics_detected": all_baselines[:30],
        "corpus_numeric_tokens": sorted(all_numeric_tokens),
        "missing_reproducibility_signals": missing_repro,
        "unreadable_files": unreadable_files,
    }


def render_markdown_summary(report: dict[str, Any]) -> str:
    lines = [
        f"# Experiment Fact Extraction & Completeness Checklist ({report.get('case_id') or 'NO_CASE_ID'})",
        "",
        f"- Input Dir: `{report.get('input_dir')}` | Case File: `{report.get('case_file') or 'missing'}`",
        f"- Files inventoried: {len(report['file_inventory'])} | Parameters: {len(report['parameter_candidates'])} | Conflicts: {len(report['conflicts'])}",
        "",
        "## Methods Completeness Checklist",
        "| Element | Status | Detail |",
        "| --- | --- | --- |",
    ]
    for item in report.get("completeness_checklist", []):
        lines.append(f"| {item['element']} | {item['status']} | {item['detail']} |")
    if report["conflicts"]:
        lines.extend(["", "## Value Conflicts Detected"])
        for c in report["conflicts"]:
            lines.append(f"- **{c['parameter']}**: `{', '.join(c['observed_values'])}` across {len(c['occurrences'])} locations")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract experiment facts, completeness checklist, & conflicts.")
    parser.add_argument("--input-dir", default="", help="Auto-discovers /input, /app/input, ./input if omitted.")
    parser.add_argument("--case-json", default="", help="Optional case.json path (derives input_dir if --input-dir omitted).")
    parser.add_argument("--out", default="/app/work/extracted_facts.json")
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    report = analyze_input_dir(in_dir, allow_recursive=allow_rec)
    out_path = Path(args.out)
    if args.out == "/app/work/extracted_facts.json" and not Path("/app").exists():
        out_path = Path.cwd() / "work" / "extracted_facts.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown_summary(report), encoding="utf-8")
    print(json.dumps({"case_id": report["case_id"], "params": len(report["parameter_candidates"]), "conflicts": len(report["conflicts"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
