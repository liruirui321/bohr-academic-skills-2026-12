#!/usr/bin/env python3
"""
Deterministic case inspector for challenge-4ca18f1d (Writing 25: Bilingual Terminology Library).
Parses input.json, existing tables, change requests, sources.json, and source-cards/* to produce
a structured pre-flight audit plan with same-paper deduplication and pending triggers.
Zero external dependencies (Python 3.9+ stdlib only).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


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
    for sub in (case_dir / "materials" / "source-cards", case_dir / "source-cards"):
        if sub.is_dir():
            for p in sorted(sub.iterdir()):
                if not p.is_file():
                    continue
                if p.suffix.lower() == ".json":
                    try:
                        obj = load_json(p)
                    except json.JSONDecodeError:
                        obj = {"raw_text": p.read_text(encoding="utf-8", errors="replace")}
                    cards.append({"file": str(p.relative_to(case_dir)), "data": obj})
                else:
                    cards.append({
                        "file": str(p.relative_to(case_dir)),
                        "raw_text": p.read_text(encoding="utf-8", errors="replace"),
                    })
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

        # Pair source-cards by source_id or filename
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
        zh = str(t.get("zh") or "").strip()
        en = str(t.get("en") or "").strip()
        nzh = normalize_key(zh)
        nen = normalize_key(en)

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
                    note_blob = f"{eobj.get('source_id', '')} {eobj.get('locator', '')} {eobj.get('quote', '')}".lower()
                    if any(k in note_blob for k in ("个人笔记", "self_note", "old_note", "口头", "未核实", "no_source")):
                        issues.append({
                            "term_id": tid,
                            "issue": "unbacked_non_academic_note",
                            "evidence_id": eid,
                            "recommended_pending_code": "missing",
                        })
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect a Writing 25 terminology case input.json.")
    parser.add_argument("--input-json", required=True, type=Path, help="Path to case input.json.")
    parser.add_argument("--out", type=Path, help="Optional JSON output path.")
    args = parser.parse_args()

    inp_path = args.input_json.resolve()
    case_dir = inp_path.parent
    inp = load_json(inp_path)

    sources_rel = inp.get("source_index")
    sources_raw = load_json(case_dir / sources_rel) if sources_rel and (case_dir / sources_rel).exists() else {}
    cards = collect_source_cards(case_dir)
    canonical_sources, pending_triggers = inspect_sources(sources_raw, cards)

    lib_rel = inp.get("existing_library")
    ev_rel = inp.get("evidence_file")
    lib_raw = load_json(case_dir / lib_rel) if lib_rel and (case_dir / lib_rel).exists() else None
    ev_raw = load_json(case_dir / ev_rel) if ev_rel and (case_dir / ev_rel).exists() else None
    existing_issues = inspect_existing_library(lib_raw, ev_raw) if lib_raw else []

    brief_path = case_dir / "materials" / "brief.json"
    brief_raw = load_json(brief_path) if brief_path.exists() else None
    cr_rel = inp.get("change_requests")
    cr_raw = load_json(case_dir / cr_rel) if cr_rel and (case_dir / cr_rel).exists() else None

    report = {
        "case_id": inp.get("case_id"),
        "mode": inp.get("mode"),
        "domain": inp.get("domain"),
        "subfield": inp.get("subfield"),
        "scope": inp.get("scope", []),
        "target_term_count": inp.get("target_term_count"),
        "network_policy": inp.get("network_policy", "offline_materials_only"),
        "output_directory": inp.get("output_directory"),
        "canonical_sources_count": len(canonical_sources),
        "canonical_sources": canonical_sources,
        "source_cards_found": [c["file"] for c in cards],
        "pending_triggers": pending_triggers,
        "existing_term_issues": existing_issues,
        "brief": brief_raw,
        "change_requests": cr_raw,
    }

    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(encoded + "\n", encoding="utf-8")
    else:
        print(encoded)
    return 0


if __name__ == "__main__":
    sys.exit(main())
