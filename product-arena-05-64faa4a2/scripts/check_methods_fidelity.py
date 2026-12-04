#!/usr/bin/env python3
"""
Deterministic <2s Numeric Parameter Fidelity & Contract Packager
for product-arena-05-64faa4a2 (Methods & Experiments Section Writing, V2).

Compares drafted Methods text or result.json against extracted_facts.json to flag
ungrounded numeric parameter values, cross-file conflict omissions, and missing
completeness checklist elements; optionally builds /app/output/result.json.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

PROSE_PARAM_RE = re.compile(
    r"\b(learning[_\s]rate|lr|batch[_\s]size|epochs?|seed|weight[_\s]decay|dropout|warmup[_\s]steps)\b"
    r"\s*(?:=|of|is|was|set to|:)?\s*([0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)",
    re.I,
)

KEY_MAP = {
    "lr": "learning_rate",
    "learning_rate": "learning_rate",
    "batch_size": "batch_size",
    "epoch": "epochs",
    "epochs": "epochs",
    "seed": "random_seed",
    "weight_decay": "weight_decay",
    "dropout": "dropout",
    "warmup_steps": "warmup_steps",
}


def norm_param(raw: str) -> str:
    k = re.sub(r"[\s-]+", "_", raw.strip().lower())
    return KEY_MAP.get(k, k)


def values_equiv(a: str, b: str) -> bool:
    if a.lower() == b.lower():
        return True
    try:
        fa, fb = float(a), float(b)
        return abs(fa - fb) <= 1e-12 * max(1.0, abs(fa), abs(fb))
    except ValueError:
        return False


def check_fidelity(extracted: dict[str, Any], draft_text: str) -> dict[str, Any]:
    corpus_tokens = set(extracted.get("corpus_numeric_tokens") or [])
    known_params: dict[str, list[str]] = {}
    for p in extracted.get("parameter_candidates", []):
        vals = [str(o.get("value", "")) for o in p.get("all_occurrences", [])] or [str(p.get("value", ""))]
        known_params[p["name"]] = [v for v in vals if v]

    param_mismatches: list[dict[str, Any]] = []
    ungrounded_param_values: list[dict[str, Any]] = []
    verified_matches: list[dict[str, Any]] = []

    for m in PROSE_PARAM_RE.finditer(draft_text or ""):
        pname = norm_param(m.group(1))
        pval = m.group(2)
        if pname in known_params:
            if any(values_equiv(pval, kv) for kv in known_params[pname]):
                verified_matches.append({"parameter": pname, "value": pval, "status": "matched_source"})
            else:
                param_mismatches.append(
                    {"parameter": pname, "draft_value": pval, "source_values": known_params[pname]}
                )
        elif pval not in corpus_tokens:
            ungrounded_param_values.append({"parameter": pname, "draft_value": pval})

    missing_conflicts = []
    for c in extracted.get("conflicts", []):
        pname = c.get("parameter", "")
        if pname and pname.lower() not in (draft_text or "").lower():
            missing_conflicts.append(pname)

    return {
        "verified_param_matches": verified_matches,
        "param_value_drifts": param_mismatches,
        "ungrounded_param_values": ungrounded_param_values,
        "undisclosed_conflicts": missing_conflicts,
        "checklist_summary": extracted.get("completeness_checklist", []),
        "fidelity_ok": not param_mismatches and not ungrounded_param_values,
    }


def apply_output_contract(payload: dict[str, Any], contract: Any, out_dir: Path, draft_text: str) -> dict[str, Any]:
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if fname == "case_id":
                continue
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                rel = str(spec["value"])
                if rel != "result.json":
                    tf = out_dir / rel
                    tf.parent.mkdir(parents=True, exist_ok=True)
                    if rel.endswith(".json"):
                        tf.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                    else:
                        tf.write_text(draft_text, encoding="utf-8")
            elif fname not in payload:
                if fname == "deliverable":
                    payload[fname] = draft_text
                elif fname in payload.get("result", {}):
                    payload[fname] = payload["result"][fname]
                else:
                    payload[fname] = payload.get("result", {}).get(fname, payload.get("status_reason", ""))
    elif isinstance(contract, list):
        for fname in contract:
            if isinstance(fname, str) and fname not in payload:
                payload[fname] = payload.get("result", {}).get(fname, draft_text if fname == "deliverable" else payload.get("result"))
    return payload


def build_result_json(extracted: dict[str, Any], draft_text: str, out_dir: Path) -> dict[str, Any]:
    conflicts = extracted.get("conflicts", [])
    missing_signals = extracted.get("missing_reproducibility_signals", [])
    params = extracted.get("parameter_candidates", [])

    if not draft_text.strip():
        lines = ["## Methods & Experimental Setup", ""]
        if params:
            lines.append("### Hyperparameters & Experimental Controls")
            for p in params:
                lines.append(f"- `{p['name']}` = `{p['value']}` ({p['verification_status']}, source: `{p['source_file']}#{p['locator']}`)")
            lines.append("")
        if extracted.get("splits_detected"):
            lines.append("### Datasets & Splits")
            for s in extracted["splits_detected"]:
                lines.append(f"- Split `{s['split_spec']}` (`{s['source_file']}#{s['locator']}`)")
            lines.append("")
        if conflicts:
            lines.append("### Cross-Source Conflicts Requiring Confirmation")
            for c in conflicts:
                lines.append(f"- `{c['parameter']}` varies across files: {', '.join(c['observed_values'])}")
            lines.append("")
        if missing_signals:
            lines.append("### Unreported Reproducibility Items")
            for m in missing_signals:
                lines.append(f"- `{m['field']}`: {m['detail']}")
        draft_text = "\n".join(lines).strip() + "\n"

    evidence = [
        {
            "element_id": f"E-PARAM-{i}",
            "source_document_id": p["source_file"],
            "locator": p["locator"],
            "verbatim_excerpt": f"{p['raw_name']}={p['value']}" if p.get("raw_name") else f"{p['name']}={p['value']}",
        }
        for i, p in enumerate(params[:12], 1)
    ]
    if not evidence and extracted.get("file_inventory"):
        f0 = extracted["file_inventory"][0]
        evidence.append(
            {
                "element_id": "E-FILE-1",
                "source_document_id": f0["path"],
                "locator": "file_inventory[0]",
                "verbatim_excerpt": f0["path"],
            }
        )

    uncertainties = [
        {"issue_type": "cross_file_value_conflict", "description": f"{c['parameter']}: {c['observed_values']}"}
        for c in conflicts
    ] + [
        {"issue_type": m["gap_category"], "description": m["detail"]}
        for m in missing_signals
    ]

    status = "partial" if (conflicts or missing_signals) else ("success" if params or draft_text.strip() else "cannot_determine")
    status_reason = (
        f"Extracted {len(params)} parameter(s), {len(conflicts)} conflict(s), "
        f"and {len(missing_signals)} missing reproducibility signal(s)."
    )

    payload: dict[str, Any] = {
        "case_id": extracted.get("case_id", ""),
        "status": status,
        "status_reason": status_reason,
        "result": {
            "draft_section": {"format": "markdown", "text": draft_text, "output_file": "methods_section.md"},
            "method_steps": [
                {
                    "step_id": "S1",
                    "operation": "Extract and reconcile experimental configuration and source parameters",
                    "inputs": ", ".join(f["path"] for f in extracted.get("file_inventory", [])[:6]) or "workspace",
                    "outputs": "methods_section.md + parameter provenance table",
                    "stop_or_decision_condition": "Flag any cross-file parameter conflict or missing seed/split",
                    "source_locator": extracted.get("case_file") or "input",
                }
            ],
            "experimental_setup": {
                "train": str([s["split_spec"] for s in extracted.get("splits_detected", [])] or "unreported"),
                "validation": "See split specification or unreported if absent",
                "test": "See split specification or unreported if absent",
                "environment": extracted.get("versions_detected", []) or [{"note": "unreported"}],
                "seeds_and_repeats": [p for p in params if p["name"] in ("random_seed", "repeat_count")] or [{"note": "unreported"}],
            },
            "parameters": [
                {
                    "name": p["name"],
                    "value": p["value"],
                    "unit": p.get("unit", ""),
                    "target_component": p.get("target_component", "model_or_training"),
                    "source_file": p["source_file"],
                    "locator": p["locator"],
                    "verification_status": p["verification_status"],
                }
                for p in params
            ],
            "datasets_and_splits": extracted.get("splits_detected", []),
            "baselines_and_controls": extracted.get("baselines_metrics_detected", []),
            "reproducibility_and_limitations": {
                "completeness_checklist": extracted.get("completeness_checklist", []),
                "limitations": [
                    {
                        "failure_scenario": m["detail"],
                        "impact": m["gap_category"],
                    }
                    for m in missing_signals
                ]
                or [{"failure_scenario": "Bounded to supplied local configs/logs without live cluster re-execution.", "impact": "environment_scope"}],
            },
            "conflicts_and_gaps": conflicts + missing_signals,
            "author_confirmation_items": [
                f"Confirm canonical value for '{c['parameter']}': observed {c['observed_values']}" for c in conflicts
            ],
        },
        "evidence": evidence,
        "uncertainties": uncertainties,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "methods_section.md").write_text(draft_text, encoding="utf-8")
    payload = apply_output_contract(payload, extracted.get("output_contract", {}), out_dir, draft_text)
    (out_dir / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Check numeric parameter fidelity & optionally build result.json.")
    parser.add_argument("--extracted-json", default="/app/work/extracted_facts.json")
    parser.add_argument("--draft", default="", help="Optional drafted .md/.tex file to verify.")
    parser.add_argument("--out", default="/app/work/fidelity_report.json")
    parser.add_argument("--build-result", action="store_true")
    parser.add_argument("--out-dir", default="/app/output")
    args = parser.parse_args()

    ext_path = Path(args.extracted_json)
    if args.extracted_json == "/app/work/extracted_facts.json" and not ext_path.exists():
        ext_path = Path.cwd() / "work" / "extracted_facts.json"
    extracted = json.loads(ext_path.read_text(encoding="utf-8"))

    draft_text = Path(args.draft).read_text(encoding="utf-8") if args.draft and Path(args.draft).exists() else ""
    rep = check_fidelity(extracted, draft_text)

    out_path = Path(args.out)
    if args.out == "/app/work/fidelity_report.json" and not Path("/app").exists():
        out_path = Path.cwd() / "work" / "fidelity_report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.build_result:
        res_dir = Path(args.out_dir)
        if args.out_dir == "/app/output" and not Path("/app").exists():
            res_dir = Path.cwd() / "output"
        build_result_json(extracted, draft_text, res_dir)

    print(json.dumps({"fidelity_ok": rep["fidelity_ok"], "drifts": len(rep["param_value_drifts"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
