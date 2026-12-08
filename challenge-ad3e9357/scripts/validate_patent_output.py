#!/usr/bin/env python3
"""
V3.0.0 Non-deadlocking patent & technical literature output validator for challenge-ad3e9357.
- Auto-discovers --case-json, --corpus-index, --out-dir, and --input-dir
- Tolerates missing case.json or corpus_index cleanly and reads UTF-8/latin-1 safely
- Separates critical_errors (missing/invalid result.json, empty deliverable/result,
  case_id mismatch, missing required contract path files, placeholders) from advisory
  warnings (pub/grant role mismatch, false exhaustive family/equal scope, unverified live
  legal status, FTO/infringement ban, OCR boundary drop, ungrounded excerpt).
- Exits 0 whenever critical_errors is empty so agents never deadlock.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "unable_to_determine", "failed"}
ALLOWED_ROLES = {"application", "publication", "grant", "priority", "unknown"}
ALLOWED_CLAIM_VERSIONS = {"application", "granted", "amended", "unverified_ocr"}
ALLOWED_TIERS = {"green", "yellow", "red"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FTO_BANNED_RE = re.compile(
    r"\b(?:freedom[- ]to[- ]operate\s+(?:is\s+)?cleared|does\s+not\s+infringe|will\s+infringe|patent\s+is\s+(?:valid|invalid)\s+under\s+law|legal\s+clearance\s+granted)\b",
    re.I,
)
KIND_MISMATCH_GRANT_RE = re.compile(r"^(?:US|WO|EP|CN|JP|KR)\d+(?:A\d?|U1)$", re.I)
KIND_MISMATCH_PUB_RE = re.compile(r"^(?:US|EP|CN|JP|KR)\d+(?:B\d?|C\d?)$", re.I)


def read_text_safe(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def resolve_existing(candidates: list[Path]) -> Path | None:
    for c in candidates:
        if c and c.exists():
            return c
    return None


def resolve_default_dir(subpath: str) -> Path:
    if Path("/app").exists():
        return Path("/app") / subpath
    return Path.cwd() / subpath


def collect_corpus_norm(input_dir: Path | None, corpus_index: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if corpus_index:
        chunks.append(json.dumps(corpus_index, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file():
                continue
            if p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xml", ".bib", ".ris"):
                try:
                    chunks.append(read_text_safe(p))
                except OSError:
                    pass
            elif p.suffix.lower() == ".pdf" and not corpus_index:
                import shutil, subprocess
                pdftotext = shutil.which("pdftotext")
                if pdftotext:
                    try:
                        pr = subprocess.run([pdftotext, str(p), "-"], capture_output=True, text=True, timeout=20, check=False)
                        if pr.returncode == 0:
                            chunks.append(pr.stdout)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_data: dict[str, Any],
    corpus_idx: dict[str, Any] | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    expected_case_id = str(case_data.get("case_id") or "")
    contract = case_data.get("output_contract") or {}

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "strict_fidelity_passed": False, "critical_errors": [f"Missing required {result_path}"], "errors": [f"Missing required {result_path}"], "warnings": []}

    try:
        res = json.loads(read_text_safe(result_path))
    except json.JSONDecodeError as exc:
        msg = f"Invalid JSON in result.json: {exc}"
        return {"valid": False, "strict_fidelity_passed": False, "critical_errors": [msg], "errors": [msg], "warnings": []}

    if not isinstance(res, dict):
        msg = "result.json must be a JSON object"
        return {"valid": False, "strict_fidelity_passed": False, "critical_errors": [msg], "errors": [msg], "warnings": []}

    if expected_case_id and res.get("case_id") != expected_case_id:
        critical_errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    if isinstance(contract, dict):
        for field_name, spec in contract.items():
            if not isinstance(spec, dict):
                if field_name not in res:
                    warnings.append(f"output_contract field '{field_name}' missing at top level")
                continue
            if spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    critical_errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif spec.get("required", False) and field_name not in res and field_name not in (res.get("result") or {}):
                warnings.append(f"output_contract missing required field: {field_name}")

    for req in ("result", "evidence", "status", "uncertainties"):
        if req not in res:
            warnings.append(f"Recommended top-level field '{req}' missing")

    raw_status = res.get("status")
    status = str(raw_status.get("code") if isinstance(raw_status, dict) else (raw_status or ""))
    if status and status not in ALLOWED_STATUS:
        warnings.append(f"Non-standard status {status!r}")

    body = res.get("result")
    deliv = res.get("deliverable")
    if status in ("", "success", "partial"):
        if not body and not deliv:
            critical_errors.append("Empty deliverable: both result and deliverable are empty")

    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        critical_errors.append("Output contains forbidden placeholder text")
    if FTO_BANNED_RE.search(raw_dump):
        warnings.append("Output contains forbidden FTO/infringement/validity legal conclusion")

    body_dict = body if isinstance(body, dict) else {}

    norm_pats = body_dict.get("normalized_patents", [])
    if isinstance(norm_pats, list):
        for idx, np in enumerate(norm_pats):
            if not isinstance(np, dict):
                continue
            role = np.get("number_role")
            cid = str(np.get("canonical_id", ""))
            if np.get("valid_format") is False:
                warnings.append(f"normalized_patents[{idx}] has valid_format=False for {cid!r}")
            if role not in ALLOWED_ROLES:
                warnings.append(f"normalized_patents[{idx}] invalid number_role {role!r}")
            if role == "grant" and (KIND_MISMATCH_GRANT_RE.match(cid) or str(np.get("kind_code", "")).upper().startswith("A")):
                warnings.append(f"normalized_patents[{idx}] conflated publication number {cid!r} as role 'grant'")
            if role == "publication" and (KIND_MISMATCH_PUB_RE.match(cid) or str(np.get("kind_code", "")).upper().startswith(("B", "C"))):
                warnings.append(f"normalized_patents[{idx}] conflated grant number {cid!r} as role 'publication'")

    tech_lit = body_dict.get("technical_literature", [])
    if isinstance(tech_lit, list):
        for idx, tp in enumerate(tech_lit):
            if not isinstance(tp, dict):
                continue
            has_title = bool(str(tp.get("title") or "").strip())
            has_id = any(bool(str(tp.get(k) or "").strip()) for k in ("doi", "pmid", "pmcid", "arxiv_id"))
            if not has_title and not has_id:
                warnings.append(f"technical_literature[{idx}] has empty title and missing identifier (doi/pmid/arxiv_id)")

    fam = body_dict.get("family_analysis", {})
    if isinstance(fam, dict):
        if fam.get("is_exhaustive_family") is True and (corpus_idx is None or not corpus_idx.get("corpus_boundary", {}).get("observed_links_exhaustive_family")):
            warnings.append("family_analysis.is_exhaustive_family cannot be True on finite local corpus")
        if fam.get("equal_claim_scope_assumed") is True:
            warnings.append("family_analysis.equal_claim_scope_assumed cannot be True")

    ls_list = body_dict.get("legal_status_records", [])
    live_ok = bool(corpus_idx and corpus_idx.get("corpus_boundary", {}).get("current_official_legal_status_live_checked"))
    if isinstance(ls_list, list):
        for idx, ls in enumerate(ls_list):
            if not isinstance(ls, dict):
                continue
            cur_st = str(ls.get("current_official_legal_status", "")).lower()
            if not live_ok and cur_st not in ("unknown", "not_verified_live", ""):
                warnings.append(f"legal_status_records[{idx}] claims current_official_legal_status={cur_st!r} without live official registry verification")

    claims = body_dict.get("claims_analysis", [])
    if isinstance(claims, list):
        for idx, cl in enumerate(claims):
            if not isinstance(cl, dict):
                continue
            if cl.get("claim_version") not in ALLOWED_CLAIM_VERSIONS:
                warnings.append(f"claims_analysis[{idx}] invalid claim_version {cl.get('claim_version')!r}")
            if not str(cl.get("source_document_id", "")).strip():
                warnings.append(f"claims_analysis[{idx}] missing source_document_id")
            pg = cl.get("page")
            if not isinstance(pg, int) or pg < 1:
                warnings.append(f"claims_analysis[{idx}] page must be positive integer")

    auth_bounds = body_dict.get("authorization_boundaries", [])
    if isinstance(auth_bounds, list):
        for idx, ab in enumerate(auth_bounds):
            if isinstance(ab, dict) and ab.get("access_tier") not in ALLOWED_TIERS:
                warnings.append(f"authorization_boundaries[{idx}] invalid access_tier {ab.get('access_tier')!r}")

    unc = res.get("uncertainties", [])
    if corpus_idx:
        has_ocr_boundary = any(d.get("needs_ocr_pages") or d.get("garbled_pages") for d in corpus_idx.get("pdf_documents", []))
        if has_ocr_boundary and not any(isinstance(u, dict) and "ocr" in str(u.get("issue_type", "")).lower() for u in (unc if isinstance(unc, list) else [])):
            warnings.append("PDF documents have needs_ocr/garbled pages, but uncertainties lacks OCR boundary notice")

    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        warnings.append("evidence should be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_norm(input_dir, corpus_idx)
    if isinstance(evidence, list):
        for idx, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                continue
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                warnings.append(f"evidence[{idx}] verbatim_excerpt not found verbatim in local input/corpus index")

    return {
        "valid": len(critical_errors) == 0,
        "strict_fidelity_passed": len(critical_errors) == 0 and len(warnings) == 0,
        "critical_errors": critical_errors,
        "errors": critical_errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate patent & technical literature result.json.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--corpus-index", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    case_p = resolve_existing([Path(args.case_json)] if args.case_json else [Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input/case.json", Path.cwd() / "case.json"])
    idx_p = resolve_existing([Path(args.corpus_index)] if args.corpus_index else [Path("/app/work/patent_corpus_index.json"), Path.cwd() / "work/patent_corpus_index.json"])
    out_dir = Path(args.out_dir) if args.out_dir else resolve_default_dir("output")
    in_dir = resolve_existing([Path(args.input_dir)] if args.input_dir else ([case_p.parent] if case_p else []) + [Path("/input"), Path("/app/input"), Path.cwd() / "input"])

    case_data: dict[str, Any] = {}
    if case_p:
        try:
            loaded = json.loads(read_text_safe(case_p))
            if isinstance(loaded, dict):
                case_data = loaded
        except json.JSONDecodeError:
            case_data = {}

    corpus_idx: dict[str, Any] | None = None
    if idx_p:
        try:
            loaded_idx = json.loads(read_text_safe(idx_p))
            if isinstance(loaded_idx, dict):
                corpus_idx = loaded_idx
        except json.JSONDecodeError:
            corpus_idx = None

    rep = validate(case_data, corpus_idx, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
