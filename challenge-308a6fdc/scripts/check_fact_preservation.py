#!/usr/bin/env python3
"""
Shared fact-preservation, citation/DOI, cross-section consistency, and resilient
path-discovery engine for challenge-308a6fdc (Writing 01, V2.2).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

NUM_UNIT_RE = re.compile(
    r"(?:(?:HR|OR|RR|SD|SEM|IQR|CI|AUC|AUROC|F1|ACC|RMSE|MAE|n|N|r|R2|R²|P|p|t|F|U)\s*[=<>≤≥:]\s*-?\d+(?:\.\d+)?(?:\s*(?:±|\+/-)\s*\d+(?:\.\d+)?|\s*[-–~]\s*\d+(?:\.\d+)?)?%?|"
    r"(?<![A-Za-z0-9_.])[+-]?\d+(?:\.\d+)?(?:\s*(?:±|\+/-)\s*\d+(?:\.\d+)?)?\s*(?:%|‰|例|名|人|组|个|项|岁|天|周|月|年|mg|g|kg|µg|ug|mL|L|mm|cm|m|nm|µm|um|dB|Hz|°C|K|h|min|s|ms|M|mM|µM|mol|kcal|kJ|V|mV|W|patients|cases|samples|runs|replicates|centers|months|years|hours))",
    re.I,
)
STAT_CLAIM_NUM_RE = re.compile(
    r"(?:(?:P|p|n|N|OR|HR|RR|CI|AUC|AUROC|F1|ACC|RMSE|MAE|r|R2|R²)\s*[=<>≤≥:]\s*(?<![A-Za-z0-9_.])(-?\d+(?:\.\d+)?)|"
    r"(?<![A-Za-z0-9_.])(-?\d+(?:\.\d+)?)\s*(?:%|‰|mg|g|kg|µg|ug|mL|L|mm|cm|nm|µm|°C|h|min|patients|cases|samples|例|名))",
    re.I,
)
LABELED_METRIC_RE = re.compile(
    r"\b(accuracy|acc|f1(?:-score)?|auc|auroc|sensitivity|specificity|precision|recall|rmse|mae|r2|r²|"
    r"recovery\s+rate|response\s+rate|survival\s+rate|mortality\s+rate|overall\s+rate|pass\s+rate|"
    r"mean|median|p(?:-value)?)\b\s*(?:of|was|were|is|reached|=|:)?\s*(-?\d+(?:\.\d+)?)\s*(%?)",
    re.I,
)
CASE_METRIC_RE = re.compile(r"\b(OR|HR|RR)\b\s*(?:of|was|were|is|reached|=|:)?\s*(-?\d+(?:\.\d+)?)\s*(%?)")
SECTION_HDR_RE = re.compile(r"^(?:#{1,6}\s*|\\(?:sub)*section\*?\{)([^\n}]+)", re.M)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
CITE_NUMERIC_RE = re.compile(r"\[\s*(\d+(?:\s*[-–,，]\s*\d+)*)\s*\]")
CITE_AY_RE = re.compile(r"\(([A-Z][A-Za-z\-']+(?:\s+(?:et\s+al\.|&|and)\s+[A-Z][A-Za-z\-']+)?,\s*\d{4}[a-z]?(?:;\s*[A-Z][A-Za-z\-']+(?:\s+(?:et\s+al\.|&|and)\s+[A-Z][A-Za-z\-']+)?,\s*\d{4}[a-z]?)*)\)")
CITE_TEX_RE = re.compile(r"\\cite[a-z]*\{([^}]+)\}")
FIG_TABLE_RE = re.compile(r"(?:(?:Fig(?:ure)?|Table|Tab\.|Scheme|图|表)\s*\.?\s*S?\d+[A-Za-z]?)", re.I)
LOCKED_CUE_RE = re.compile(r"(?:【\s*锁定\s*】|\[LOCKED\]|\[READ-ONLY\]|只读段|锁定段|不得修改)", re.I)
CAUSAL_OVERCLAIM_RE = re.compile(
    r"(?:直接证明了[^。；\n]{0,20}因果|确证了[^。；\n]{0,20}导致|definitively\s+proves?\s+causation|proves?\s+that\s+.{1,40}\s+directly\s+causes)",
    re.I,
)
PLUS_MINUS_RE = re.compile(r"(-?\d+(?:\.\d+)?\s*(?:±|\+/-)\s*\d+(?:\.\d+)?)")


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Resilient path discovery preferring non-empty dirs; never rglob('*') over arbitrary cwd."""
    cands: list[tuple[Path, bool]] = []
    if explicit and Path(explicit).is_dir():
        cands.append((Path(explicit), True))
    if case_json and Path(case_json).is_file():
        cands.append((Path(case_json).resolve().parent, True))
    for p in (Path("/input"), Path("/app/input"), Path.cwd() / "input", Path.cwd() / "materials"):
        if p.is_dir():
            cands.append((p, True))
    cands.append((Path.cwd(), False))
    for p, rec in cands:
        if any(p.iterdir()):
            return p, rec
    return Path.cwd(), False


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands = [Path(explicit)] if explicit else []
    if input_dir:
        cands.extend([input_dir / "case.json", input_dir / "input.json"])
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input" / "case.json", Path.cwd() / "case.json"])
    return next((c for c in cands if c.is_file()), None)


def resolve_app_path(raw: str, fallback_rel: Path) -> Path:
    p = Path(raw)
    return Path.cwd() / fallback_rel if raw.startswith("/app/") and not Path("/app").exists() and not p.exists() else p


def canon_sec(title: str) -> str:
    low = re.sub(r"[#*{}]", "", title).strip().lower()
    for sec, kws in (
        ("abstract", ("abstract", "摘要")),
        ("introduction", ("introduction", "background", "引言", "背景")),
        ("methods", ("methods", "methodology", "materials and methods", "方法", "材料与方法")),
        ("results", ("results", "findings", "结果")),
        ("discussion", ("discussion", "讨论")),
        ("conclusion", ("conclusion", "conclusions", "结论")),
    ):
        if any(k in low for k in kws):
            return sec
    return low or "general"


def norm_lbl(raw: str) -> str:
    k = re.sub(r"[\s_-]+", "_", raw.strip().lower())
    return {"acc": "accuracy", "f1_score": "f1", "auroc": "auc", "p_value": "p", "r²": "r2"}.get(k, k)


def extract_sec_metrics(text: str) -> dict[str, Any]:
    ns = sorted({m.group(1) or m.group(2) for m in re.finditer(r"(?:n|N)\s*=\s*(\d+)|(\d+)\s*(?:例|名|patients|cases|samples|subjects)", text) if (m.group(1) or m.group(2))})
    labeled: dict[str, list[str]] = {}
    add_val = lambda lbl, val: labeled.setdefault(lbl, []).append(val) if lbl and val not in labeled.get(lbl, []) else None
    for m in (*LABELED_METRIC_RE.finditer(text), *CASE_METRIC_RE.finditer(text)):
        add_val(norm_lbl(m.group(1)), m.group(2) + (m.group(3) or ""))
    headers: list[str] = []
    for raw_ln in text.splitlines():
        if "|" not in raw_ln:
            continue
        cells = [c.strip() for c in raw_ln.strip().strip("|").split("|")]
        if len(cells) < 2 or all(set(c) <= set("-: ") for c in cells if c):
            continue
        if not headers and not any(re.search(r"^\s*-?\d+(?:\.\d+)?%?\s*$", c) for c in cells[1:]):
            headers = [norm_lbl(re.sub(r"[^A-Za-z0-9\s_-]+", "", c)) for c in cells]
            continue
        if re.search(r"[A-Za-z\u4e00-\u9fff]", cells[0]):
            rlbl = norm_lbl(re.sub(r"[^A-Za-z0-9\s_-]+", "", cells[0]))
            m2 = re.search(r"(-?\d+(?:\.\d+)?)\s*(%?)", cells[1])
            if m2 and rlbl not in ("", "metric", "measure", "model", "method"):
                add_val(rlbl, m2.group(1) + (m2.group(2) or ""))
            if headers and len(headers) == len(cells):
                for h_lbl, cell in zip(headers[1:], cells[1:]):
                    mc = re.search(r"(-?\d+(?:\.\d+)?)\s*(%?)", cell)
                    if mc and h_lbl not in ("", "value", "score", "result"):
                        add_val(h_lbl, mc.group(1) + (mc.group(2) or ""))
    return {"sample_sizes": ns, "labeled_metrics": labeled}


def compare_section_metrics(sec_metrics: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    mismatches: list[dict[str, Any]] = []
    anchor_ns = {n for s in ("methods", "results", "table") for n in sec_metrics.get(s, {}).get("sample_sizes", [])}
    if anchor_ns:
        for s in ("abstract", "conclusion"):
            for nval in sec_metrics.get(s, {}).get("sample_sizes", []):
                if nval not in anchor_ns:
                    mismatches.append({"type": "cross_section_sample_size_mismatch", "section": s, "value": nval, "expected_any_of": sorted(anchor_ns), "detail": f"Section '{s}' states n={nval} vs methods/results/table {sorted(anchor_ns)}."})
    target_secs = [s for s in ("abstract", "results", "conclusion", "table") if s in sec_metrics]
    for lbl in sorted({lbl for s in target_secs for lbl in sec_metrics[s]["labeled_metrics"]}):
        obs = {s: sec_metrics[s]["labeled_metrics"][lbl] for s in target_secs if sec_metrics[s]["labeled_metrics"].get(lbl)}
        if len(obs) < 2:
            continue
        obs_sets = {s: {v.rstrip("%") for v in vs} for s, vs in obs.items()}
        r_set, t_set = obs_sets.get("results", set()), obs_sets.get("table", set())
        ref_set = r_set | t_set
        drift = bool(r_set and t_set and not (r_set <= t_set or t_set <= r_set))
        if ref_set:
            drift = drift or any(s in obs_sets and not obs_sets[s].issubset(ref_set) for s in ("abstract", "conclusion"))
        elif obs_sets.get("abstract") and obs_sets.get("conclusion") and obs_sets["abstract"] != obs_sets["conclusion"]:
            drift = True
        if drift:
            mismatches.append({"type": "cross_section_metric_drift", "metric": lbl, "sections": obs, "detail": f"Metric '{lbl}' differs across sections: {obs}"})
    return mismatches


def audit_cross_section_consistency(draft_text: str) -> dict[str, Any]:
    matches = list(SECTION_HDR_RE.finditer(draft_text or ""))
    sec_chunks: dict[str, list[str]] = {}
    tbl: list[str] = []
    for i, m in enumerate(matches):
        body = draft_text[m.end():(matches[i + 1].start() if i + 1 < len(matches) else len(draft_text))].strip()
        prose = "\n".join(ln for ln in body.splitlines() if not ln.strip().startswith("|")).strip()
        if prose:
            sec_chunks.setdefault(canon_sec(m.group(1)), []).append(prose)
        tbl.extend(ln for ln in body.splitlines() if ln.strip().startswith("|"))
    if not matches:
        tbl.extend(ln for ln in (draft_text or "").splitlines() if ln.strip().startswith("|"))
    if len(tbl) >= 2:
        sec_chunks["table"] = ["\n".join(tbl)]
    sec_metrics = {sec: extract_sec_metrics("\n".join(parts)) for sec, parts in sec_chunks.items()}
    mismatches = compare_section_metrics(sec_metrics)
    return {"cross_section_consistent": not mismatches, "cross_section_mismatches": mismatches, "sections_audited": sorted(sec_metrics)}


def check_fact_preservation(index_data: dict[str, Any], draft_text: str) -> dict[str, Any]:
    fact_reg = index_data.get("fact_registry") or {}
    allowed_nums = set(fact_reg.get("raw_numbers") or [])
    allowed_dois = {d.lower() for d in (fact_reg.get("dois") or [])} | {str(b["doi"]).lower() for b in (index_data.get("bib_entries") or []) if b.get("doi")}
    ungrounded_numbers = [m.group(0).strip() for m in STAT_CLAIM_NUM_RE.finditer(draft_text) if allowed_nums and (m.group(1) or m.group(2)) not in allowed_nums]
    unverified_dois = [d for d in DOI_RE.findall(draft_text) if d.lower() not in allowed_dois]
    bib_keys = {str(b.get("key") or "") for b in (index_data.get("bib_entries") or []) if b.get("key")}
    missing_cite_keys = [k.strip() for m in CITE_TEX_RE.finditer(draft_text) for k in m.group(1).split(",") if bib_keys and k.strip() and k.strip() not in bib_keys]
    mat_corpus = " ".join(b.get("text", "") for m in index_data.get("materials", []) for b in m.get("blocks", [])).lower()
    unverified_ay = [m.group(1) for m in CITE_AY_RE.finditer(draft_text) if (ay := re.match(r"([A-Z][A-Za-z\-']+)[^0-9]*(\d{4})", m.group(1))) and mat_corpus and (ay.group(1).lower() not in mat_corpus or ay.group(2) not in mat_corpus)]
    norm_draft = norm_ws(draft_text)
    broken_locked = [i for i, sp in enumerate(index_data.get("locked_spans") or [], 1) if norm_ws(sp) not in norm_draft]
    causal_overclaim = bool(index_data.get("observational_design_detected") and CAUSAL_OVERCLAIM_RE.search(draft_text))
    cs = audit_cross_section_consistency(draft_text)
    ok = not (ungrounded_numbers or unverified_dois or missing_cite_keys or unverified_ay or broken_locked or causal_overclaim or not cs["cross_section_consistent"])
    return {
        "fact_preservation_ok": ok, "ungrounded_numbers": ungrounded_numbers, "unverified_dois": unverified_dois,
        "missing_cite_keys": missing_cite_keys, "unverified_author_years": unverified_ay, "broken_locked_spans": broken_locked,
        "causal_overclaim_detected": causal_overclaim, "cross_section_consistent": cs["cross_section_consistent"],
        "cross_section_mismatches": cs["cross_section_mismatches"], "sections_audited": cs["sections_audited"],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Check fact preservation, citations, & locked spans in draft.")
    ap.add_argument("--index", default="/app/work/material_index.json")
    ap.add_argument("--draft", required=True)
    ap.add_argument("--out", default="/app/work/fact_preservation_report.json")
    args = ap.parse_args()
    idx = json.loads(resolve_app_path(args.index, Path("work/material_index.json")).read_text(encoding="utf-8"))
    rep = check_fact_preservation(idx, Path(args.draft).read_text(encoding="utf-8"))
    out_p = resolve_app_path(args.out, Path("work/fact_preservation_report.json"))
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
