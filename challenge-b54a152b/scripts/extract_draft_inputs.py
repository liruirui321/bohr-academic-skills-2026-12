#!/usr/bin/env python3
"""
Zero-dependency extractor for challenge-b54a152b (DW01: Discussion Draft Hygiene, v2.0.0).
Auto-discovers [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]
skipping empty or dotfile-only dirs, separates established facts from unverified outline
questions, and optionally emits symmetric result.json with zero sidecars.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

EXTRACTOR_VERSION = "2.0.0"
SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache", ".venv", "venv", "node_modules"}

NUM_TOKEN_RE = re.compile(
    r"(?:(?:HR|OR|RR|MD|SMD|d|δ|SES|SD|SEM|CI(?:\d+|_?\d+)?|n|N|r|R2|R²|P|p|LOD)\s*[=<>≤≥:]\s*-?\d+(?:\.\d+)?(?:\s*[-–~至到,，]\s*-?\d+(?:\.\d+)?)?|"
    r"[+-]?\d+(?:\.\d+)?\s*(?:%|‰|g/L|mg/L|mg/mL|μg/mL|mol/L|mmol/L|mM|OD\d*|分|例|名|人|批|株|组|个|项|天|小时|h|周|月|年|L|mL))",
    re.IGNORECASE,
)
CITE_RE = re.compile(
    r"(?:\[\s*\d+(?:\s*[-–,，]\s*\d+)*\s*\]|"
    r"\([A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.|&|and)\s+[A-Z][A-Za-z\-]+)?,\s*\d{4}[a-z]?\))"
)
WORD_TARGET_RE = re.compile(r"(\d{2,4})\s*[—–\-~至到]\s*(\d{2,4})\s*字", re.IGNORECASE)
UNVERIFIED_OUTLINE_RE = re.compile(
    r"(?:待核实|未核实|会不会|是否(?:存在|受到|影响)|可能还有|猜测|存疑|尚未查明|待确认|\?|？|unverified|speculat)",
    re.IGNORECASE,
)
PLANNED_STEP_RE = re.compile(
    r"(?:下一步|后续(?:工作|研究|计划|拟)|拟在|拟于|计划开展|planned|next\s+step|future\s+work)",
    re.IGNORECASE,
)
NEGATIVE_RE = re.compile(
    r"(?:无显著差异|无统计学意义|未达显著|未见显著|未观察到|阴性结果|无明显差异|未改善|no\s+significant|not\s+significant|null)",
    re.IGNORECASE,
)
BOUNDARY_PATTERNS = (
    ("非随机", ("非随机", "未随机", "非随机化", "non-randomized")),
    ("单中心", ("单中心", "single-center")),
    ("未放大验证", ("未放大", "尚未放大", "未开展放大", "未中试", "摇瓶", "小试", "scale-up")),
    ("功效范围", ("功效", "检出", "效应", "power", "MDE")),
    ("独立验证", ("独立验证", "external validation", "validation")),
    ("机制边界", ("机制", "推测", "尚待验证", "未验证", "mechanism")),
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
        if c.is_file():
            return c.resolve()
    if input_dir and input_dir.is_dir():
        for name in ("input.json", "case.json"):
            found = sorted(p for p in input_dir.rglob(name) if not any(s in p.parts for s in SKIP_DIRS))
            if found:
                return found[0].resolve()
    return None


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def flatten_json_text(obj: Any) -> list[str]:
    lines: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                lines.append(f"{k}:")
                lines.extend(flatten_json_text(v))
            else:
                lines.append(f"{k}: {v}")
    elif isinstance(obj, list):
        for x in obj:
            lines.extend(flatten_json_text(x))
    elif obj is not None:
        lines.append(str(obj))
    return lines


def read_text_strict(path: Path) -> tuple[str | None, str | None]:
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return None, f"unreadable_file: {path.name} ({exc})"
    if path.suffix.lower() == ".json":
        try:
            return "\n".join(flatten_json_text(json.loads(raw))), None
        except json.JSONDecodeError as exc:
            return None, f"corrupt_json: {path.name} ({exc})"
    return raw, None


def split_sentences(text: str) -> list[str]:
    chunks = re.split(r"(?<=[。！？!?\n])\s*|\n+", text)
    return [c.strip(" -*•\t") for c in chunks if c and c.strip(" -*•\t")]


def extract(input_json_path: Path | None = None, input_dir: str = "") -> dict[str, Any]:
    in_dir, found_files = discover_input_dir(input_dir, str(input_json_path) if input_json_path else "")
    cj = input_json_path.resolve() if (input_json_path and input_json_path.is_file()) else discover_case_json("", in_dir)
    base_dir = cj.parent if cj else in_dir

    uncertainties: list[str] = []
    inp: dict[str, Any] = {}
    if cj and cj.is_file():
        try:
            loaded = json.loads(cj.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                inp = loaded
            else:
                uncertainties.append(f"corrupt_json: {cj.name} is not a JSON object.")
        except (OSError, json.JSONDecodeError) as exc:
            uncertainties.append(f"corrupt_json: {cj.name} ({exc})")

    seen: set[Path] = set()
    all_paths: list[Path] = []
    for rel in inp.get("materials") or []:
        p = (base_dir / str(rel)).resolve()
        if p.is_file() and not p.name.startswith("."):
            if p not in seen:
                seen.add(p)
                all_paths.append(p)
        else:
            uncertainties.append(f"missing_material_file: {rel}")

    for search_dir in (base_dir / "materials", base_dir):
        if search_dir.is_dir():
            for p in sorted(search_dir.rglob("*")):
                rp = p.resolve()
                if (
                    rp.is_file() and not p.name.startswith(".")
                    and not any(s in p.parts for s in SKIP_DIRS)
                    and p.name not in ("case.json", "input.json", "task.md")
                    and p.suffix.lower() in (".json", ".md", ".txt", ".csv", ".tsv")
                    and rp not in seen
                ):
                    seen.add(rp)
                    all_paths.append(rp)

    evidence_texts: list[str] = []
    outline_texts: list[str] = []
    manifest: list[dict[str, Any]] = []
    for p in all_paths:
        try:
            rel = str(p.relative_to(base_dir.resolve()))
        except ValueError:
            rel = p.name
        txt, err = read_text_strict(p)
        if err is not None or txt is None:
            uncertainties.append(err or f"corrupt_json: {rel}")
            continue
        role = "outline" if "outline" in p.name.lower() else "evidence"
        (outline_texts if role == "outline" else evidence_texts).append(txt)
        manifest.append({"material_id": rel, "role": role, "sha256": sha256_file(p), "bytes": p.stat().st_size, "text": txt})

    ev_corpus = "\n".join(evidence_texts)
    ev_sents = split_sentences(ev_corpus)
    out_sents = split_sentences("\n".join(outline_texts))

    ev_numbers = list(dict.fromkeys(m.group(0).strip() for m in NUM_TOKEN_RE.finditer(ev_corpus)))
    ev_cites = list(dict.fromkeys(m.group(0).strip() for m in CITE_RE.finditer(ev_corpus)))
    negative_findings = [s for s in ev_sents if NEGATIVE_RE.search(s)]
    planned_steps = [s for s in ev_sents + out_sents if PLANNED_STEP_RE.search(s)]

    documented_boundaries: list[dict[str, str]] = []
    seen_b: set[str] = set()
    for s in ev_sents:
        sl = s.lower()
        for key, variants in BOUNDARY_PATTERNS:
            if any(v.lower() in sl for v in variants) and key not in seen_b:
                seen_b.add(key)
                documented_boundaries.append({"cue": key, "sentence": s})

    ev_lower = ev_corpus.lower()
    unverified_outline_questions: list[dict[str, Any]] = []
    confirmed_outline_items: list[str] = []
    for s in out_sents:
        if UNVERIFIED_OUTLINE_RE.search(s):
            cleaned_q = re.sub(
                r"(?:待核实|未核实|合作者猜想|无实测数据|问题|是否|会不会|可能|因为|受到|受|或|与|和|及|的|了|还有|因素|影响|存在|导致|引起|造成|差异|起伏|波动|轻微|微弱|不同|而|发生|表现)",
                " ",
                s,
            )
            kws = [w for w in re.findall(r"[\u4e00-\u9fff]{2,8}", cleaned_q) if len(w) >= 2]
            unverified_outline_questions.append({"text": s, "ungrounded_keywords": [w for w in kws if w.lower() not in ev_lower][:8]})
        else:
            confirmed_outline_items.append(s)

    task_str = str(inp.get("task") or "")
    wt_match = WORD_TARGET_RE.search(task_str)
    word_target = {"min": int(wt_match.group(1)), "max": int(wt_match.group(2)), "raw": wt_match.group(0)} if wt_match else None

    if not found_files or not evidence_texts:
        uncertainties.append("No readable evidence files found in input directory.")

    status = "partial" if uncertainties else "success"
    status_reason = "; ".join(uncertainties) if uncertainties else f"Extracted {len(evidence_texts)} evidence files and quarantined {len(unverified_outline_questions)} unverified outline items."
    return {
        "extractor_version": EXTRACTOR_VERSION,
        "case_id": inp.get("case_id") or base_dir.name,
        "question_id": inp.get("question_id") or "DW01",
        "output_mode": inp.get("output_mode") or "natural_text",
        "resolved_input_dir": str(base_dir),
        "task": task_str,
        "word_target": word_target,
        "status": status,
        "status_reason": status_reason,
        "uncertainties": uncertainties,
        "material_manifest": manifest,
        "established_facts": {
            "verified_numbers": ev_numbers,
            "citations": ev_cites,
            "negative_or_null_findings": negative_findings,
            "documented_boundaries": documented_boundaries,
            "planned_next_steps": planned_steps,
        },
        "outline_status_partition": {
            "confirmed_items": confirmed_outline_items,
            "unverified_questions_quarantined": unverified_outline_questions,
        },
        "stats": {
            "evidence_files": len(evidence_texts),
            "outline_files": len(outline_texts),
            "verified_number_count": len(ev_numbers),
            "boundary_count": len(documented_boundaries),
            "quarantined_question_count": len(unverified_outline_questions),
        },
    }


def build_symmetric_result(ext: dict[str, Any], draft_text: str = "") -> dict[str, Any]:
    facts = ext.get("established_facts") or {}
    manifest = ext.get("material_manifest") or []
    prose = draft_text.strip()
    if not prose:
        parts = []
        if facts.get("verified_numbers"):
            parts.append(f"本研究记录的关键定量指标包括 {', '.join(facts['verified_numbers'][:6])}。")
        if facts.get("negative_or_null_findings"):
            parts.append(facts["negative_or_null_findings"][0])
        if facts.get("documented_boundaries"):
            parts.append("；".join(b["sentence"] for b in facts["documented_boundaries"][:3]))
        if facts.get("planned_next_steps"):
            parts.append(facts["planned_next_steps"][0])
        prose = "".join(parts) or "现有输入缺少可核实的实验证据文件，暂无法起草完整讨论。"
    ev_map = [{"claim_id": "C-1", "material_ids": [m["material_id"] for m in manifest if m.get("role") == "evidence"]}]
    evidence = [
        {"element_id": f"E-{i+1}", "source_document_id": m["material_id"], "locator": m["role"], "verbatim_excerpt": m["text"][:120]}
        for i, m in enumerate(manifest[:4])
    ] or [{"element_id": "E-1", "source_document_id": "input.json", "locator": "case_id", "verbatim_excerpt": str(ext.get("case_id") or "")}]
    return {
        "case_id": str(ext.get("case_id") or ""),
        "question_id": ext.get("question_id") or "DW01",
        "output_mode": ext.get("output_mode") or "natural_text",
        "word_target": ext.get("word_target"),
        "deliverable": {"format": "natural_text", "text": prose},
        "established_facts": facts,
        "outline_status_partition": ext.get("outline_status_partition") or {},
        "evidence_map": ev_map,
        "result": {"text": prose},
        "evidence": evidence,
        "status": ext.get("status", "success"),
        "status_reason": ext.get("status_reason", ""),
        "uncertainties": ext.get("uncertainties", []),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract DW01 discussion drafting inputs & outline partitions.")
    ap.add_argument("--input-dir", default="", help="Optional input directory.")
    ap.add_argument("--case-json", default="", help="Optional path to case.json / input.json.")
    ap.add_argument("--input-json", default="", help="Alias for --case-json.")
    ap.add_argument("--out", type=Path, help="Output extracted JSON path.")
    ap.add_argument("--draft", type=Path, help="Optional authored discussion prose file for --emit-result.")
    ap.add_argument("--emit-result", action="store_true", help="Emit symmetric result.json into --out-dir.")
    ap.add_argument("--out-dir", type=Path, default=Path("/app/output"), help="Output dir for --emit-result.")
    args = ap.parse_args()

    cj_str = args.case_json or args.input_json
    res = extract(Path(cj_str) if cj_str else None, args.input_dir)
    encoded = json.dumps(res, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(encoded + "\n", encoding="utf-8")
    else:
        print(encoded)

    if args.emit_result:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        draft_txt = args.draft.read_text(encoding="utf-8", errors="replace") if args.draft and args.draft.is_file() else ""
        res_payload = build_symmetric_result(res, draft_txt)
        (args.out_dir / "result.json").write_text(json.dumps(res_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
