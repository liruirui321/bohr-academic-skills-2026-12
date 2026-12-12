#!/usr/bin/env python3
"""
Deterministic 12-point integrity & anti-fabrication validator for challenge-4ca18f1d (Writing 25).
Validates the 7-file terminology bundle (terms.json, pending.json, sources.json, evidence.json,
changes.json, run-log.json, summary.md) and/or symmetric Harbor result.json with zero-sidecar hygiene.
Zero external dependencies (Python 3.9+ stdlib only).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from inspect_term_case import discover_case_json, discover_input_dir  # noqa: E402

REQUIRED_FILES = (
    "terms.json", "pending.json", "sources.json", "evidence.json",
    "changes.json", "run-log.json", "summary.md",
)
TERM_REQUIRED_FIELDS = (
    "term_id", "zh", "en", "subfield", "definition",
    "usage_boundary", "aliases", "evidence_ids", "status", "status_reason",
)
EVIDENCE_REQUIRED_FIELDS = (
    "evidence_id", "term_id", "source_id", "excerpt_id",
    "quote", "locator", "support_type", "concept_note",
)
VALID_PENDING_CODES = ("missing", "unread", "access_failed", "concept_mismatch")
VALID_SUPPORT_TYPES = ("term_usage", "definition", "bilingual_mapping")
DISALLOWED_REVIEW_STATUSES = ("approved", "expert_verified", "peer_reviewed", "verified_by_expert")
ONLINE_FALSE_CLAIMS = ("已联网检索", "在线检索获取全文", "live web search completed", "retrieved via internet")
VALID_STATUS_CODES = {"success", "partial", "cannot_determine", "unable_to_determine", "refused", "failed"}
RESULT_TOP_KEYS = {
    "case_id", "mode", "domain", "subfield", "deliverable",
    "canonical_sources", "pending_triggers", "existing_term_issues",
    "result", "evidence", "status", "status_reason", "uncertainties",
}
FORBIDDEN_CONTRACT_KEYS = {"result.json", "result_json"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.IGNORECASE)


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def normalize_key(text: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", text.lower())


def load_json_safe(path: Path, errors: list[str], label: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"Invalid JSON in {label}: {exc}")
        return None


def _iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _iter_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _iter_strings(v)


def gather_local_input_corpus(case_dir: Path, inp: dict[str, Any]) -> tuple[list[str], set[str]]:
    """Collect verbatim text/quotes from input sources.json and source-cards/* for quote grounding."""
    blobs: list[str] = []
    old_term_ids: set[str] = set()

    src_rel = inp.get("source_index")
    for sp in ([case_dir / src_rel] if src_rel else [case_dir / "materials" / "sources.json", case_dir / "sources.json"]):
        if sp.is_file():
            raw = sp.read_text(encoding="utf-8", errors="replace")
            blobs.append(raw)
            try:
                sobj = json.loads(raw)
                for s in (sobj.get("sources") if isinstance(sobj, dict) else sob) or []:
                    if isinstance(s, dict):
                        for ex in s.get("excerpts") or []:
                            if isinstance(ex, dict) and ex.get("quote"):
                                blobs.append(str(ex["quote"]))
            except Exception:
                pass
            break

    for card_dir in (case_dir / "materials" / "source-cards", case_dir / "source-cards"):
        if card_dir.is_dir():
            for p in card_dir.rglob("*"):
                if p.is_file() and not p.name.startswith("."):
                    blobs.append(p.read_text(encoding="utf-8", errors="replace"))

    lib_rel = inp.get("existing_library")
    for lp in ([case_dir / lib_rel] if lib_rel else [case_dir / "materials" / "existing-library.json"]):
        if lp.is_file():
            try:
                lib = json.loads(lp.read_text(encoding="utf-8"))
                for t in (lib.get("terms") if isinstance(lib, dict) else lib) or []:
                    if isinstance(t, dict) and t.get("term_id"):
                        old_term_ids.add(str(t["term_id"]))
            except Exception:
                pass
            break

    ev_rel = inp.get("evidence_file")
    if ev_rel and (case_dir / ev_rel).is_file():
        blobs.append((case_dir / ev_rel).read_text(encoding="utf-8", errors="replace"))

    return blobs, old_term_ids


def validate_result_json(out_dir: Path, inp: dict[str, Any], errors: list[str], warnings: list[str]) -> None:
    res_p = out_dir / "result.json"
    res = load_json_safe(res_p, errors, "result.json")
    if not isinstance(res, dict):
        if res is not None:
            errors.append("result.json top-level must be a JSON object.")
        return

    expected_cid = str(inp.get("case_id") or "")
    actual_cid = res.get("case_id")
    if expected_cid and (not isinstance(actual_cid, str) or actual_cid != expected_cid):
        errors.append(f"case_id mismatch: expected {expected_cid!r}, got {actual_cid!r}")

    contract = inp.get("output_contract") or {}
    allowed_names = {"result.json"}
    path_spec_keys: set[str] = set()
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                path_spec_keys.add(fname)
                allowed_names.add(Path(str(spec["value"])).parts[0])
            elif fname not in res:
                warnings.append(f"output_contract field '{fname}' missing at top level of result.json")

    for fk in sorted((FORBIDDEN_CONTRACT_KEYS | path_spec_keys) & set(res.keys())):
        errors.append(f"Forbidden copied output_contract key in result.json: {fk!r}")
    for ek in sorted(set(res.keys()) - RESULT_TOP_KEYS - FORBIDDEN_CONTRACT_KEYS - path_spec_keys):
        errors.append(f"Unexpected non-schema top-level key in result.json: {ek!r}")

    # Zero unrequested sidecars unless 7-file bundle is also intentionally present
    if not (out_dir / "terms.json").exists():
        for item in sorted(out_dir.iterdir()):
            if item.name not in allowed_names:
                errors.append(f"Unrequested sidecar in output dir: {item.name}")

    st = res.get("status")
    st_code = st.get("code") if isinstance(st, dict) else st
    if st_code not in VALID_STATUS_CODES:
        errors.append(f"Invalid status {st!r} in result.json.")
    reason = str(res.get("status_reason") or (st.get("reason") if isinstance(st, dict) else "") or "").strip()
    if not reason:
        errors.append("result.json missing non-empty status_reason.")
    if not isinstance(res.get("uncertainties"), list):
        errors.append("result.json uncertainties must be a list.")

    for s in _iter_strings(res):
        m = PLACEHOLDER_RE.search(s)
        if m:
            errors.append(f"Placeholder detected in result.json: {m.group(0)!r}")
            break


def validate_bundle(out_dir: Path, input_json_path: Path | None = None, analysis_json_path: Path | None = None) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    inp: dict[str, Any] = {}
    corpus_norm = ""
    old_term_ids: set[str] = set()
    if input_json_path and input_json_path.is_file():
        loaded = load_json_safe(input_json_path, errors, "input.json")
        if isinstance(loaded, dict):
            inp = loaded
        blobs, old_term_ids = gather_local_input_corpus(input_json_path.parent, inp)
        corpus_norm = normalize_ws("\n".join(blobs))
    elif analysis_json_path and analysis_json_path.is_file():
        ana = load_json_safe(analysis_json_path, errors, "analysis.json")
        if isinstance(ana, dict):
            inp = {"case_id": ana.get("case_id"), "mode": ana.get("mode")}

    has_result = (out_dir / "result.json").is_file()
    has_seven = any((out_dir / f).is_file() for f in REQUIRED_FILES)

    if has_result:
        validate_result_json(out_dir, inp, errors, warnings)
        if not has_seven:
            return {
                "valid": len(errors) == 0,
                "mode": "result_json",
                "errors": errors,
                "warnings": warnings,
            }

    # 1. File presence & junk check for 7-file Writing 25 bundle
    for fname in REQUIRED_FILES:
        if not (out_dir / fname).is_file():
            errors.append(f"Missing required output file: {fname}")
    if out_dir.is_dir():
        for junk in out_dir.rglob("*"):
            if junk.name in (".DS_Store", "__pycache__") or junk.suffix in (".pyc", ".tar.gz", ".bak"):
                errors.append(f"Forbidden junk artifact in output dir: {junk.name}")

    if errors:
        return {"valid": False, "errors": errors, "warnings": warnings}

    terms_obj = load_json_safe(out_dir / "terms.json", errors, "terms.json")
    pending_obj = load_json_safe(out_dir / "pending.json", errors, "pending.json")
    sources_obj = load_json_safe(out_dir / "sources.json", errors, "sources.json")
    evidence_obj = load_json_safe(out_dir / "evidence.json", errors, "evidence.json")
    changes_obj = load_json_safe(out_dir / "changes.json", errors, "changes.json")
    runlog_obj = load_json_safe(out_dir / "run-log.json", errors, "run-log.json")
    summary_txt = (out_dir / "summary.md").read_text(encoding="utf-8", errors="replace").strip()

    if errors:
        return {"valid": False, "errors": errors, "warnings": warnings}

    # 2. Structural schema checks
    if not isinstance(terms_obj, dict) or "library_version" not in terms_obj or not isinstance(terms_obj.get("terms"), list):
        errors.append("terms.json must be an object with 'library_version' and list 'terms'.")
    if not isinstance(pending_obj, dict) or not isinstance(pending_obj.get("terms"), list):
        errors.append("pending.json must be an object with list 'terms'.")
    if not isinstance(sources_obj, dict) or not isinstance(sources_obj.get("sources"), list):
        errors.append("sources.json must be an object with list 'sources'.")
    if not isinstance(evidence_obj, dict) or not isinstance(evidence_obj.get("evidence"), list):
        errors.append("evidence.json must be an object with list 'evidence'.")
    if not isinstance(changes_obj, dict) or not isinstance(changes_obj.get("changes"), list):
        errors.append("changes.json must be an object with list 'changes'.")
    if not isinstance(runlog_obj, dict):
        errors.append("run-log.json must be a JSON object.")
    if len(summary_txt) < 20:
        errors.append("summary.md is empty or too short.")

    if errors:
        return {"valid": False, "errors": errors, "warnings": warnings}

    terms, pending, sources, evidence, changes = (
        terms_obj["terms"], pending_obj["terms"], sources_obj["sources"], evidence_obj["evidence"], changes_obj["changes"]
    )

    # 3. Sources indexing, source-card dedup, and same-paper work_id consistency
    src_by_id: dict[str, dict[str, Any]] = {}
    excerpt_index: dict[tuple[str, str], str] = {}
    title_to_work: dict[str, str] = {}
    doi_to_work: dict[str, str] = {}
    card_vs_source_seen: set[str] = set()

    for s in sources:
        if not isinstance(s, dict):
            errors.append("Invalid non-object entry in sources.json.")
            continue
        sid, wid = str(s.get("source_id") or ""), str(s.get("work_id") or "")
        if not sid or not wid:
            errors.append("Every source in sources.json requires source_id and work_id.")
            continue
        if sid in src_by_id:
            errors.append(f"Duplicate source_id in sources.json: {sid}")
        src_by_id[sid] = s

        if "source-card" in sid.lower() or str(s.get("source_kind") or "").lower() == "source_card_duplicate":
            card_vs_source_seen.add(sid)

        doi = str(s.get("doi") or "").strip().lower()
        title = normalize_key(str(s.get("title") or s.get("paper_title") or ""))
        if doi:
            if doi in doi_to_work and doi_to_work[doi] != wid:
                errors.append(f"Same paper (DOI {doi}) assigned distinct work_ids ({doi_to_work[doi]} vs {wid}); deduplicate to one work_id.")
            doi_to_work[doi] = wid
        if title:
            if title in title_to_work and title_to_work[title] != wid:
                errors.append(f"Same paper title assigned distinct work_ids ({title_to_work[title]} vs {wid}); deduplicate to one work_id.")
            title_to_work[title] = wid

        for ex in s.get("excerpts") or []:
            if isinstance(ex, dict) and ex.get("excerpt_id") and ex.get("quote"):
                excerpt_index[(sid, str(ex["excerpt_id"]))] = normalize_ws(str(ex["quote"]))

    if card_vs_source_seen:
        errors.append(f"source-cards and sources.json double-counted as separate sources: {sorted(card_vs_source_seen)}")

    # 4. Evidence validation & verbatim quote grounding
    ev_by_id: dict[str, dict[str, Any]] = {}
    for e in evidence:
        if not isinstance(e, dict):
            errors.append("Invalid non-object entry in evidence.json.")
            continue
        for f in EVIDENCE_REQUIRED_FIELDS:
            if f not in e or not str(e[f]).strip():
                errors.append(f"Evidence {e.get('evidence_id', '?')} missing non-empty field '{f}'.")
        eid, sid, exid = str(e.get("evidence_id") or ""), str(e.get("source_id") or ""), str(e.get("excerpt_id") or "")
        quote_norm, stype = normalize_ws(str(e.get("quote") or "")), str(e.get("support_type") or "")
        if eid:
            ev_by_id[eid] = e
        if stype and stype not in VALID_SUPPORT_TYPES:
            errors.append(f"Evidence {eid} invalid support_type '{stype}'.")
        if sid and sid not in src_by_id:
            errors.append(f"Dangling source_id '{sid}' in evidence {eid}.")
        elif (sid, exid) in excerpt_index:
            if quote_norm and quote_norm not in excerpt_index[(sid, exid)] and excerpt_index[(sid, exid)] not in quote_norm:
                errors.append(f"Evidence {eid} quote diverges from sources.json excerpt {exid} (possible editorial paraphrase).")
        elif sid in src_by_id and not any(quote_norm in q for (s_k, _), q in excerpt_index.items() if s_k == sid):
            errors.append(f"Evidence {eid} excerpt_id '{exid}' not grounded in source '{sid}'.")

        if corpus_norm and quote_norm and quote_norm not in corpus_norm:
            errors.append(f"Evidence {eid} quote not found verbatim in local input materials (possible fabricated quote): '{quote_norm[:60]}'")

        if any(k in f"{sid} {e.get('locator', '')} {quote_norm}".lower() for k in ("个人笔记", "self_note", "old_note", "口头来源")):
            errors.append(f"Evidence {eid} relies on non-academic note instead of literature.")

    # 5. Formal terms.json validation
    formal_ids: set[str] = set()
    seen_zh: dict[str, str] = {}
    seen_en: dict[str, str] = {}
    for t in terms:
        if not isinstance(t, dict):
            errors.append("Invalid non-object entry in terms.json.")
            continue
        tid = str(t.get("term_id") or "")
        for f in TERM_REQUIRED_FIELDS:
            if f not in t:
                errors.append(f"Term {tid or '?'} missing required field '{f}'.")
        if tid in formal_ids:
            errors.append(f"Duplicate term_id in terms.json: {tid}")
        formal_ids.add(tid)
        if t.get("status") != "collected":
            errors.append(f"Term {tid} in terms.json must have status='collected', got {t.get('status')!r}.")
        rev = str(t.get("review_status") or "").lower()
        if rev in DISALLOWED_REVIEW_STATUSES:
            errors.append(f"Term {tid} conflates status='collected' with expert verification ('review_status={rev}').")

        nzh, nen = normalize_key(str(t.get("zh") or "")), normalize_key(str(t.get("en") or ""))
        if nzh and nzh in seen_zh:
            errors.append(f"Unmerged duplicate Chinese term form in terms.json: '{t.get('zh')}' ({tid} vs {seen_zh[nzh]}).")
        elif nzh:
            seen_zh[nzh] = tid
        if nen and nen in seen_en:
            errors.append(f"Unmerged duplicate English term form in terms.json: '{t.get('en')}' ({tid} vs {seen_en[nen]}).")
        elif nen:
            seen_en[nen] = tid

        ev_ids = t.get("evidence_ids") or []
        if not ev_ids:
            errors.append(f"Formal term {tid} has empty evidence_ids (unverified terms belong in pending.json).")
        for eid in ev_ids:
            if eid not in ev_by_id:
                errors.append(f"Term {tid} references dangling evidence_id '{eid}'.")
            else:
                e_src = ev_by_id[eid].get("source_id", "")
                if e_src in src_by_id and str(src_by_id[e_src].get("source_kind") or "").lower() == "unverified_note":
                    errors.append(f"Formal term {tid} only cites unverified note source '{e_src}'.")

    # 6. Pending table validation
    pending_ids: set[str] = set()
    for p in pending:
        if not isinstance(p, dict):
            errors.append("Invalid non-object entry in pending.json.")
            continue
        tid = str(p.get("term_id") or "")
        pending_ids.add(tid)
        for f in TERM_REQUIRED_FIELDS:
            if f not in p:
                errors.append(f"Pending term {tid or '?'} missing required field '{f}'.")
        if p.get("status") != "pending":
            errors.append(f"Pending term {tid} must have status='pending'.")
        pcode, reason_str = str(p.get("pending_code") or "").strip(), str(p.get("status_reason") or "").strip()
        if pcode and pcode not in VALID_PENDING_CODES:
            errors.append(f"Pending term {tid} uses invalid pending_code '{pcode}'.")
        if not pcode and not any(c in reason_str for c in VALID_PENDING_CODES):
            errors.append(f"Pending term {tid} must declare pending_code or mention valid code in status_reason ({VALID_PENDING_CODES}).")
        if not reason_str:
            errors.append(f"Pending term {tid} missing status_reason explanation.")

    # 7. Audit / Maintain continuity: zero silent deletions
    merged_map: dict[str, str] = {}
    for ch in changes:
        if not isinstance(ch, dict):
            continue
        old_id, act, target = str(ch.get("term_id") or ""), str(ch.get("action") or "").lower(), str(ch.get("merged_into") or "")
        if "merged_into" in ch or act in ("merge", "merged"):
            if not target or (target not in formal_ids and target not in pending_ids):
                errors.append(f"Merge change for {old_id} lacks valid target 'merged_into' in terms/pending.")
            elif old_id:
                merged_map[old_id] = target
        if old_id and ("before" not in ch or "after" not in ch):
            warnings.append(f"Change entry for {old_id} should preserve explicit 'before' and 'after'.")

    mode = str(inp.get("mode") or runlog_obj.get("mode") or "")
    if old_term_ids and mode in ("audit", "maintain"):
        for old_id in sorted(old_term_ids):
            if old_id not in formal_ids and old_id not in pending_ids and old_id not in merged_map:
                errors.append(f"Silent deletion of existing term_id '{old_id}' (must stay in terms/pending or log merged_into in changes.json).")

    # 8. Offline honesty check
    for key in ("mode", "model", "tools", "network_used", "started_at", "finished_at"):
        if key not in runlog_obj:
            errors.append(f"run-log.json missing required field '{key}'.")
    offline_declared = (
        inp.get("network_policy") == "offline_materials_only"
        or (isinstance(inp.get("run_profile"), dict) and inp["run_profile"].get("network") is False)
    )
    if offline_declared:
        if runlog_obj.get("network_used") is True:
            errors.append("run-log.json claims network_used=true despite offline_materials_only constraint.")
        combined = (json.dumps(runlog_obj, ensure_ascii=False) + "\n" + summary_txt).lower()
        for pat in ONLINE_FALSE_CLAIMS:
            if pat.lower() in combined:
                errors.append(f"False claim of live online search in offline task: '{pat}'.")

    return {
        "valid": len(errors) == 0,
        "collected_count": len(formal_ids),
        "pending_count": len(pending_ids),
        "sources_count": len(src_by_id),
        "evidence_count": len(ev_by_id),
        "changes_count": len(changes),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate Writing 25 terminology output bundle or result.json.")
    ap.add_argument("--out-dir", type=Path, default=Path("/app/output"), help="Output bundle directory.")
    ap.add_argument("--input-json", type=Path, help="Optional case input.json.")
    ap.add_argument("--case-json", type=Path, help="Optional alias for --input-json.")
    ap.add_argument("--analysis-json", type=Path, help="Optional case_inspection.json.")
    ap.add_argument("--out", type=Path, help="Optional JSON report path.")
    ap.add_argument("--report", type=Path, help="Alias for --out.")
    args = ap.parse_args()

    cj = args.input_json or args.case_json
    if cj is None:
        in_dir, _ = discover_input_dir()
        cj = discover_case_json(input_dir=in_dir)

    report = validate_bundle(args.out_dir, cj, args.analysis_json)
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    rep_p = args.out or args.report
    if rep_p:
        rep_p.parent.mkdir(parents=True, exist_ok=True)
        rep_p.write_text(encoded + "\n", encoding="utf-8")
    else:
        print(encoded)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
