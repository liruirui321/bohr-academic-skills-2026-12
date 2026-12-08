#!/usr/bin/env python3
"""
V2.2.0 Lean Results & Discussion JSON contract packager for challenge-caca73b2 (Writing 10).
Delegates extraction, conservation diff, and symmetric contract assembly to extract_data_and_figures.py.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from extract_data_and_figures import (  # noqa: E402
    discover_case_json,
    discover_input_dir,
    emit_rd_contract,
    resolve_default_path,
    resolve_existing,
)


def split_combined_draft(text: str) -> tuple[str, str]:
    m = re.search(r"(?im)^##\s*(?:Discussion|讨论)\b.*$", text)
    if not m:
        return text.strip(), ""
    res_part = re.sub(r"(?im)^##\s*(?:Results|结果)\s*\n+", "", text[: m.start()].strip()).strip()
    return res_part, text[m.end() :].strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="Package Results & Discussion prose into result.json (challenge-caca73b2)")
    for flag in ("--case-json", "--extracted", "--results-md", "--discussion-md", "--draft-md", "--meta", "--out-dir"):
        parser.add_argument(flag, default="")
    args = parser.parse_args()

    in_dir = discover_input_dir("", args.case_json)
    case_p = discover_case_json(args.case_json, in_dir)
    ext_p = resolve_existing([Path(args.extracted)] if args.extracted else [Path("/app/work/extracted_data.json"), Path.cwd() / "work/extracted_data.json"])
    res_p = resolve_existing([Path(args.results_md)] if args.results_md else [Path("/app/work/results_section.md"), Path.cwd() / "work/results_section.md"])
    disc_p = resolve_existing([Path(args.discussion_md)] if args.discussion_md else [Path("/app/work/discussion_section.md"), Path.cwd() / "work/discussion_section.md"])
    draft_p = resolve_existing([Path(args.draft_md)] if args.draft_md else [Path("/app/work/draft_rd.md"), Path.cwd() / "work/draft_rd.md"])
    meta_p = resolve_existing([Path(args.meta)] if args.meta else [Path("/app/work/rd_meta.json"), Path.cwd() / "work/rd_meta.json"])
    out_dir = Path(args.out_dir) if args.out_dir else resolve_default_path("output")

    case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if case_p else {}
    extracted_data = json.loads(ext_p.read_text(encoding="utf-8", errors="replace")) if ext_p else {}
    meta_data = json.loads(meta_p.read_text(encoding="utf-8", errors="replace")) if meta_p else {}

    results_text = res_p.read_text(encoding="utf-8", errors="replace") if res_p else ""
    discussion_text = disc_p.read_text(encoding="utf-8", errors="replace") if disc_p else ""
    if (not results_text or not discussion_text) and draft_p:
        r_split, d_split = split_combined_draft(draft_p.read_text(encoding="utf-8", errors="replace"))
        results_text = results_text or r_split
        discussion_text = discussion_text or d_split

    res = emit_rd_contract(case_data, extracted_data, results_text, discussion_text, meta_data, out_dir)
    print(f"[OK] Built R&D result.json (status={res['status']['code']}) -> {out_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
