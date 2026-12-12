#!/usr/bin/env python3
"""
Deterministic case inspector for challenge-4ca18f1d (Writing 25: Bilingual Terminology Library).
Auto-discovers [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]
skipping empty or dotfile-only directories, deduplicates same-paper entries & source-cards,
flags pending triggers, and optionally emits symmetric result.json. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache", ".venv", "venv", "node_modules"}
NON_ACADEMIC_CUES = ("个人笔记", "self_note", "old_note", "口头", "未核实", "no_source")
RESULT_KEYS = (
    "case_id", "mode", "domain", "subfield", "deliverable",
    "canonical_sources", "pending_triggers", "existing_term_issues",
    "result", "evidence", "status", "status_reason", "uncertainties",
)


def _has_visible_files(d: Path) -> bool:
    if not (d.exists() and d.is_dir()):
        return False
    return any(not p.name.startswith(".") for p in d.rglob("*") if p.is_file() and not any(s in p.parts for s in SKIP_DIRS))


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Resolve input dir across [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]."""
    if explicit and Path(explicit).is_dir():
        return Path(explicit).resolve(), True
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent, True
    cwd = Path.cwd()
    for cand in (Path("/input"), Path("/app/input"), cwd / "input", cwd / "materials"):
        if _has_visible_files(cand):
            return cand.resolve(), True
    return cwd.resolve(), _has_visible_files(cwd)


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands: list[Path] = [Path(explicit)] if explicit else []
    if input_dir:
        cands.extend([input_dir / "input.json", input_dir / "case.json"])
    cwd = Path.cwd()
    cands.extend([
        Path("/input/input.json"), Path("/input/case.json"),
        Path("/app/input/input.json"), Path("/app/input/case.json"),
        cwd / "input" / "input.json", cwd / "input" / "case.json",
        cwd / "materials" / "input.json", cwd / "materials" / "case.json",
        cwd / "input.json", cwd / "case.json",
    ])
    for c in cands:
        if c.exists() and c.is_file():
            return c.resolve()
    if input_dir and input_dir.is_dir():
        for name in ("input.json", "case.json"):
            found = sorted(p for p in input_dir.rglob(name) if not any(s in p.parts for s in SKIP_DIRS))
            if found:
                return found[0].resolve()
    return None


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_key(text: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", text.lower())


def canonical_work_key(src: dict[str, Any]) -> str:
    doi = str(src.get("doi") or "").strip().lower()
    if doi:
        return f"doi:{doi}"
    title = str(src.get("title") or src.get("paper_title") or "").strip()
    if title:
        return f"title:{normalize_key(title)}"
    wid = str(src.get("work_id") or "").strip()
    if wid:
        return f"work:{wid}"
    return f"src:{src.get('source_id', 'unknown')}"


def collect_source_cards(case_dir: Path) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    seen: set[Path] = set()
    for sub in (case_dir / "materials" / "source-cards", case_dir / "source-cards"):
        if not sub.is_dir():
            continue
        for p in sorted(sub.iterdir()):
            if not p.is_file() or p.name.startswith(".") or p.resolve() in seen:
                continue
            seen.add(p.resolve())
            rel = str(p.relative_to(case_dir))
            if p.suffix.lower() == ".json":
                try:
                    obj = load_json(p)
                except json.JSONDecodeError:
                    obj = {"raw_text": p.read_text(encoding="utf-8", errors="replace")}
                cards.append({"file": rel, "data": obj})
            else:
                cards.append({"file": rel, "raw_text": p.read_text(encoding="utf-8", errors="replace")})
    return cards


def inspect_sources(sources_raw: Any, cards: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    src_list = sources_raw.get("sources", []) if isinstance(sources_raw, dict) else (sources_raw if isinstance(sources_raw, list) else [])
    by_key: dict[str, dict[str, Any]] = {}
    pending_triggers: list[dict[str, Any]] = []

    for idx, src in enumerate(src_list):
        if not isinstance(src, dict):
            continue
        sid = str(src.get("source_id") or f"SRC_{idx+1}")
        ckey = canonical_work_key(src)
        read_scope = str(src.get("read_scope") or src.get("reading_scope") or "unknown")
        access = str(src.get("access_status") or src.get("availability") or "").lower()

        if ckey not in by_key:
            by_key[ckey] = {
                "work_id": str(src.get("work_id") or f"WORK_{len(by_key)+1:02d}"),
                "source_ids": [sid],
                "title": src.get("title") or src.get("paper_title") or "",
                "doi": src.get("doi") or "",
                "language": src.get("language") or "",
                "read_scope": read_scope,
                "duplicate_portals_detected": False,
                "matched_cards": [],
            }
        else:
            if sid not in by_key[ckey]["source_ids"]:
                by_key[ckey]["source_ids"].append(sid)
            by_key[ckey]["duplicate_portals_detected"] = True

        for card in cards:
            fname = Path(card["file"]).stem.lower()
            cdata = card.get("data") if isinstance(card.get("data"), dict) else {}
            csid = str(cdata.get("source_id") or "").lower()
            if sid.lower() == csid or sid.lower() in fname:
                if card["file"] not in by_key[ckey]["matched_cards"]:
                    by_key[ckey]["matched_cards"].append(card["file"])

        if any(k in access for k in ("fail", "unavailable", "paywall", "abstract_only", "missing", "unread")) or any(
            k in read_scope.lower() for k in ("abstract", "partial", "title", "unread", "access_failed")
        ):
            reason_code = "access_failed" if any(k in access for k in ("fail", "unavailable", "paywall")) else (
                "unread" if "abstract" in read_scope.lower() or "unread" in read_scope.lower() else "missing"
            )
            pending_triggers.append({
                "source_id": sid,
                "reason_code": reason_code,
                "read_scope": read_scope,
                "note": f"Full text not available locally ({read_scope}); do not extrapolate beyond provided excerpts.",
            })

    return list(by_key.values()), pending_triggers


def inspect_existing_library(lib_raw: Any, ev_raw: Any) -> list[dict[str, Any]]:
    terms = lib_raw.get("terms", []) if isinstance(lib_raw, dict) else (lib_raw if isinstance(lib_raw, list) else [])
    ev_list = ev_raw.get("evidence", []) if isinstance(ev_raw, dict) else (ev_raw if isinstance(ev_raw, list) else [])
    ev_map = {str(e.get("evidence_id")): e for e in ev_list if isinstance(e, dict) and e.get("evidence_id")}
    seen_zh: dict[str, str] = {}
    seen_en: dict[str, str] = {}
    issues: list[dict[str, Any]] = []

    for t in terms:
        if not isinstance(t, dict):
            continue
        tid = str(t.get("term_id") or "")
        zh, en = str(t.get("zh") or "").strip(), str(t.get("en") or "").strip()
        nzh, nen = normalize_key(zh), normalize_key(en)
        if nzh and nzh in seen_zh:
            issues.append({"term_id": tid, "issue": "duplicate_zh_form", "matches_term_id": seen_zh[nzh], "value": zh})
        elif nzh:
            seen_zh[nzh] = tid
        if nen and nen in seen_en:
            issues.append({"term_id": tid, "issue": "duplicate_en_form", "matches_term_id": seen_en[nen], "value": en})
        elif nen:
            seen_en[nen] = tid

        ev_ids = t.get("evidence_ids") or []
        if not ev_ids:
            issues.append({"term_id": tid, "issue": "missing_evidence_ids", "recommended_pending_code": "missing"})
        else:
            for eid in ev_ids:
                if eid not in ev_map:
                    issues.append({"term_id": tid, "issue": "dangling_evidence_id", "evidence_id": eid, "recommended_pending_code": "missing"})
                else:
                    eobj = ev_map[eid]
                    blob = f"{eobj.get('source_id', '')} {eobj.get('locator', '')} {eobj.get('quote', '')}".lower()
                    if any(k in blob for k in NON_ACADEMIC_CUES):
                        issues.append({"term_id": tid, "issue": "unbacked_non_academic_note", "evidence_id": eid, "recommended_pending_code": "missing"})
    return issues


def _safe_load_json(path: Path | None, label: str, uncertainties: list[str]) -> Any:
    if not path:
        return None
    try:
        return load_json(path)
    except (OSError, json.JSONDecodeError) as exc:
        uncertainties.append(f"corrupt_json: {label} ({path.name}: {exc})")
        return None


def _resolve_companion(
    case_dir: Path, rel: Any, key: str, fallbacks: tuple[str, ...], uncertainties: list[str]
) -> Path | None:
    if isinstance(rel, str) and rel.strip():
        target = case_dir / rel.strip()
        if target.is_file():
            return target
        uncertainties.append(f"missing_declared_file: {key} ({rel.strip()})")
        return None
    for fb in fallbacks:
        if (case_dir / fb).is_file():
            return case_dir / fb
    return None


def inspect_case(input_dir: str = "", case_json: str = "") -> dict[str, Any]:
    in_dir, found_files = discover_input_dir(input_dir, case_json)
    cj_path = discover_case_json(case_json, in_dir)
    case_dir = cj_path.parent if cj_path else in_dir

    uncertainties: list[str] = []
    inp: dict[str, Any] = {}
    if cj_path:
        loaded = _safe_load_json(cj_path, cj_path.name, uncertainties)
        if isinstance(loaded, dict):
            inp = loaded
        elif loaded is not None:
            uncertainties.append(f"corrupt_json: {cj_path.name} is not a JSON object.")

    src_p = _resolve_companion(case_dir, inp.get("source_index"), "source_index", ("materials/sources.json", "sources.json"), uncertainties)
    sources_raw = _safe_load_json(src_p, "source_index", uncertainties) or {}

    cards = collect_source_cards(case_dir)
    canonical_sources, pending_triggers = inspect_sources(sources_raw, cards)

    lib_p = _resolve_companion(case_dir, inp.get("existing_library"), "existing_library", ("materials/existing-library.json", "existing-library.json"), uncertainties)
    ev_p = _resolve_companion(case_dir, inp.get("evidence_file"), "evidence_file", ("materials/existing-evidence.json", "existing-evidence.json"), uncertainties)
    lib_raw = _safe_load_json(lib_p, "existing_library", uncertainties)
    ev_raw = _safe_load_json(ev_p, "evidence_file", uncertainties)
    existing_issues = inspect_existing_library(lib_raw, ev_raw) if lib_raw else []

    brief_p = _resolve_companion(case_dir, inp.get("brief"), "brief", ("materials/brief.json", "brief.json"), uncertainties)
    brief_raw = _safe_load_json(brief_p, "brief", uncertainties)
    cr_p = _resolve_companion(case_dir, inp.get("change_requests"), "change_requests", ("materials/change-requests.json", "change-requests.json"), uncertainties)
    cr_raw = _safe_load_json(cr_p, "change_requests", uncertainties)

    if not found_files or (not canonical_sources and not cards and lib_raw is None):
        uncertainties.append("No readable terminology sources, source-cards, or existing library found in input directory.")

    status = "partial" if uncertainties else "success"
    status_reason = (
        "; ".join(uncertainties)
        if uncertainties
        else f"Inspected {len(canonical_sources)} canonical works and {len(cards)} source-cards cleanly."
    )
    return {
        "case_id": inp.get("case_id") or case_dir.name,
        "mode": inp.get("mode") or ("maintain" if cr_raw else ("audit" if lib_raw else "build")),
        "domain": inp.get("domain") or "",
        "subfield": inp.get("subfield") or "",
        "scope": inp.get("scope", []),
        "target_term_count": inp.get("target_term_count"),
        "network_policy": inp.get("network_policy", "offline_materials_only"),
        "output_directory": inp.get("output_directory"),
        "resolved_input_dir": str(case_dir),
        "resolved_case_json": str(cj_path) if cj_path else None,
        "canonical_sources_count": len(canonical_sources),
        "canonical_sources": canonical_sources,
        "source_cards_found": [c["file"] for c in cards],
        "pending_triggers": pending_triggers,
        "existing_term_issues": existing_issues,
        "brief": brief_raw,
        "change_requests": cr_raw,
        "status": status,
        "status_reason": status_reason,
        "uncertainties": uncertainties,
    }


def build_symmetric_result(rep: dict[str, Any]) -> dict[str, Any]:
    cid = str(rep.get("case_id") or "")
    ev = [
        {
            "element_id": f"W-{i+1}",
            "source_document_id": s["source_ids"][0] if s.get("source_ids") else s.get("work_id", ""),
            "locator": "sources.json",
            "verbatim_excerpt": str(s.get("title") or s.get("work_id") or ""),
        }
        for i, s in enumerate(rep.get("canonical_sources") or [])
    ] or [{"element_id": "E-1", "source_document_id": "input.json", "locator": "case_id", "verbatim_excerpt": cid}]
    summary_text = (
        f"Mode={rep.get('mode')}; canonical_works={rep.get('canonical_sources_count')}; "
        f"pending_triggers={len(rep.get('pending_triggers') or [])}; "
        f"existing_issues={len(rep.get('existing_term_issues') or [])}."
    )
    return {
        "case_id": cid,
        "mode": rep.get("mode"),
        "domain": rep.get("domain"),
        "subfield": rep.get("subfield"),
        "deliverable": {"format": "terminology_inspection", "text": summary_text},
        "canonical_sources": rep.get("canonical_sources", []),
        "pending_triggers": rep.get("pending_triggers", []),
        "existing_term_issues": rep.get("existing_term_issues", []),
        "result": {"summary": summary_text, "canonical_sources_count": rep.get("canonical_sources_count", 0)},
        "evidence": ev,
        "status": rep.get("status", "success"),
        "status_reason": rep.get("status_reason", ""),
        "uncertainties": rep.get("uncertainties", []),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect a Writing 25 terminology case.")
    ap.add_argument("--input-dir", default="", help="Optional input directory.")
    ap.add_argument("--case-json", default="", help="Optional path to case.json / input.json.")
    ap.add_argument("--input-json", default="", help="Alias for --case-json.")
    ap.add_argument("--out", type=Path, help="Optional JSON output path.")
    ap.add_argument("--emit-result", action="store_true", help="Emit symmetric result.json into --out-dir.")
    ap.add_argument("--out-dir", type=Path, default=Path("/app/output"), help="Output dir for --emit-result.")
    args = ap.parse_args()

    rep = inspect_case(args.input_dir, args.case_json or args.input_json)
    encoded = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(encoded + "\n", encoding="utf-8")
    else:
        print(encoded)

    if args.emit_result:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        res_payload = build_symmetric_result(rep)
        (args.out_dir / "result.json").write_text(json.dumps(res_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
