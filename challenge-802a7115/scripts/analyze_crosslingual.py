#!/usr/bin/env python3
"""Zero-dependency (Python 3.9+ stdlib) cross-language literature analyzer for challenge-802a7115."""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
WS_RE = re.compile(r"\s+")
LANG_PATTERNS = {
    "pt": (re.compile(r"[ãõ]", re.I), re.compile(r"\b(?:para|com|uma|dos|das|não|são|em|entre|sobre|método|estudo|análise|população|pesquisa|células|ativação)\b|ção\b|ções\b", re.I)),
    "de": (re.compile(r"[äöüß]", re.I), re.compile(r"\b(?:und|der|die|das|mit|für|bei|untersuchung|analyse|toxizität|wirkung)\b", re.I)),
    "fr": (re.compile(r"[éèêëàâùûôîïçœ]", re.I), re.compile(r"\b(?:les|des|dans|pour|avec|sur|étude|analyse|cellules|contrôle|chez|montrent)\b", re.I)),
    "es": (re.compile(r"[ñ¿¡]", re.I), re.compile(r"\b(?:para|con|una|los|las|sobre|estudio|análisis)\b", re.I)),
    "en": (None, re.compile(r"\b(?:the|and|with|for|from|study|analysis|method|results|using|based|cells|between)\b", re.I)),
}
LANG_ALIASES = {
    "en": "en", "english": "en", "pt": "pt", "portuguese": "pt", "pt-br": "pt", "pt_br": "pt",
    "zh": "zh", "zh-cn": "zh", "zh-tw": "zh", "chinese": "zh",
    "ja": "ja", "japanese": "ja", "jp": "ja", "de": "de", "german": "de",
    "es": "es", "spanish": "es", "fr": "fr", "french": "fr",
}
ALLOWED_VIEW_TYPES = {
    "original_body", "publisher_full_translation", "english_abstract_only", "non_english_abstract_only",
    "de_abstract_only", "fr_abstract_only", "zh_abstract_only", "ja_abstract_only",
    "pt_abstract_only", "es_abstract_only", "bilingual_edition", "exact_duplicate", "unknown_view",
}
CONCEPT_LEXICON: list[dict[str, Any]] = [
    {"concept": "pyroptosis", "equivalents": {"en": ["pyroptosis"], "zh": ["细胞焦亡", "焦亡"], "ja": ["パイロトーシス", "細胞焦死"], "de": ["Pyroptose"], "fr": ["pyroptose"], "pt": ["piroptose"]}},
    {"concept": "inflammasome", "equivalents": {"en": ["inflammasome", "NLRP3 inflammasome"], "zh": ["炎症小体", "炎性小体", "NLRP3炎症小体"], "ja": ["インフラマソーム", "NLRP3インフラマソーム"], "de": ["Inflammasom", "NLRP3-Inflammasom"], "fr": ["inflammasome"], "pt": ["inflamassoma"]}},
    {"concept": "ferroptosis", "equivalents": {"en": ["ferroptosis"], "zh": ["铁死亡"], "ja": ["フェロトーシス"], "de": ["Ferroptose"], "fr": ["ferroptose"], "pt": ["ferroptose"]}},
    {"concept": "autophagy", "equivalents": {"en": ["autophagy"], "zh": ["自噬", "细胞自噬"], "ja": ["オートファジー", "自食作用"], "de": ["Autophagie"], "fr": ["autophagie"], "pt": ["autofagia"]}},
    {"concept": "endothelial cells", "equivalents": {"en": ["endothelial cells", "vascular endothelial"], "zh": ["内皮细胞", "血管内皮细胞"], "ja": ["内皮細胞", "血管内皮細胞"], "de": ["Endothelzellen", "vaskuläre Endothelzellen"], "fr": ["cellules endothéliales"], "pt": ["células endoteliais"]}},
    {"concept": "solid-state electrolyte", "equivalents": {"en": ["solid-state electrolyte", "solid electrolyte"], "zh": ["固态电解质", "固体电解质"], "ja": ["固体電解質"], "de": ["Festkörperelektrolyt"], "fr": ["électrolyte solide"], "pt": ["eletrólito sólido"]}},
    {"concept": "perovskite", "equivalents": {"en": ["perovskite"], "zh": ["钙钛矿"], "ja": ["ペロブスカイト"], "de": ["Perowskit"], "fr": ["pérovskite"], "pt": ["perovskita"]}},
]
FALSE_COGNATES: dict[str, dict[str, str]] = {
    "gift": {"pattern": r"(?<![a-z])gift(?:e|es|en|ig[a-z]*)?(?![a-z])", "source_language": "de", "target_language": "en", "true_meaning": "poison / toxin", "warning": "German 'Gift' means poison/toxin, NOT English 'gift/present'."},
    "aktuell": {"pattern": r"(?<![a-z])aktuell(?:e|en|er|es|em)?(?![a-z])", "source_language": "de", "target_language": "en", "true_meaning": "current / present", "warning": "German 'aktuell' (incl. 'aktuelle') means current/up-to-date, NOT English 'actual'."},
    "actuel": {"pattern": r"(?<![a-z])actuel(?:le|les|s)?(?![a-z])", "source_language": "fr", "target_language": "en", "true_meaning": "current / present", "warning": "French 'actuel' (incl. 'actuelle') means current/present, NOT English 'actual'."},
    "atual": {"pattern": r"(?<![a-z])atual(?:is)?(?![a-z])", "source_language": "pt", "target_language": "en", "true_meaning": "current / present", "warning": "Portuguese 'atual' means current/present, NOT English 'actual'."},
    "contrôle": {"pattern": r"(?<![a-z])contr[oô]le(?:s|r)?(?![a-z])", "source_language": "fr", "target_language": "en", "true_meaning": "monitoring / inspection", "warning": "French 'contrôle' often denotes monitoring/inspection rather than randomized control arm."},
    "cell scorched death": {"pattern": r"(?<![a-z])cell\s+scorched\s+death(?![a-z])", "source_language": "zh", "target_language": "en", "true_meaning": "pyroptosis", "warning": "Literal calque of 细胞焦亡; controlled term is 'pyroptosis'."},
    "iron death": {"pattern": r"(?<![a-z])iron\s+death(?![a-z])", "source_language": "zh", "target_language": "en", "true_meaning": "ferroptosis", "warning": "Literal calque of 铁死亡; controlled term is 'ferroptosis'."},
}
ADVERSE_OUTCOME_RE = re.compile(r"(?:\b(?:schwere\s+zytotoxizit[aä]t|zytotoxizit[aä]t|toxicit[eé]\s+s[eé]v[eè]re|toxicit[eé]|contrairement|severe\s+toxicity|cytotoxicity|adverse|negativ|gift[- ]wirkung)\b|显著毒性|严重毒性|毒性损伤|未改善)", re.I)
BENIGN_OUTCOME_RE = re.compile(r"(?:\b(?:no\s+net\s+clinical\s+toxicity|no\s+toxicity|no\s+adverse|well[- ]tolerated|benign|keine\s+toxizit[aä]t|aucune\s+toxicit[eé])\b|未导致明显临床毒性|无明显毒性|未见毒性)", re.I)


def is_abstract_only_view(view_type: str) -> bool:
    return view_type == "english_abstract_only" or view_type.endswith("_abstract_only")


def norm_doi(val: Any) -> str:
    return DOI_PREFIX_RE.sub("", str(val or "").strip()).lower().strip()


def norm_text(val: Any) -> str:
    if not val:
        return ""
    s = re.sub(r"[^\w\s]", " ", unicodedata.normalize("NFKC", str(val)).lower(), flags=re.UNICODE)
    return WS_RE.sub(" ", s).strip()


def detect_script(text: str) -> str:
    t = text or ""
    if any("\u3040" <= c <= "\u30ff" for c in t):
        return "Japanese_Kana_Kanji"
    has_han = any("\u4e00" <= c <= "\u9fff" for c in t)
    has_lat = any("a" <= c.lower() <= "z" for c in t)
    if has_han and has_lat:
        return "Mixed_CJK_Latin"
    return "Han" if has_han else ("Latin" if has_lat else "Other")


def detect_language(text: str, hint: str = "") -> str:
    if (h := (hint or "").strip().lower()) in LANG_ALIASES:
        return LANG_ALIASES[h]
    t = (text or "").strip()
    if not t:
        return "unknown"
    if sum(1 for c in t if "\u3040" <= c <= "\u30ff") >= 2:
        return "ja"
    if sum(1 for c in t if "\u4e00" <= c <= "\u9fff") >= 3:
        return "zh"
    scores = {
        lang: (len(dia.findall(t)) if dia else 0) + (2 if lang == "pt" else 1) * len(stop.findall(t))
        for lang, (dia, stop) in LANG_PATTERNS.items()
    }
    best_lang, best_score = max(scores.items(), key=lambda kv: kv[1])
    return best_lang if best_score > 0 else ("en" if re.search(r"[a-zA-Z]{3,}", t) else "unknown")


def title_jaccard(t1: str, t2: str) -> float:
    s1, s2 = set(norm_text(t1).split()), set(norm_text(t2).split())
    return len(s1 & s2) / len(s1 | s2) if (s1 and s2) else 0.0


def extract_concepts(text: str) -> set[str]:
    tl = (text or "").lower()
    return {e["concept"] for e in CONCEPT_LEXICON if any(t.lower() in tl for ts in e["equivalents"].values() for t in ts)}


def first_author_info(attribution: str) -> tuple[str, frozenset[str]]:
    if not attribution:
        return "", frozenset()
    first = attribution.split(";")[0].strip()
    surname = norm_text(first.split(",")[0]) if "," in first else (norm_text(first).split()[-1:] or [""])[0]
    tokens = frozenset(t for t in norm_text(first).split() if len(t) >= 2)
    return surname, tokens


def infer_outcome_direction(raw_dir: str, text_blob: str) -> str:
    if raw_dir.strip():
        return raw_dir.strip()
    if BENIGN_OUTCOME_RE.search(text_blob):
        return "benign_or_null"
    return "adverse_or_contradictory" if ADVERSE_OUTCOME_RE.search(text_blob) else ""


def reconstruct_openalex_abstract(inv_idx: Any) -> str:
    if not isinstance(inv_idx, dict):
        return ""
    pairs = sorted((p, str(w)) for w, ps in inv_idx.items() if isinstance(ps, list) for p in ps if isinstance(p, int))
    return " ".join(w for _, w in pairs)


def extract_pdf_preview(pdf_path: Path, max_chars: int = 2000) -> dict[str, Any]:
    pdftotext, text, method = shutil.which("pdftotext"), "", "none"
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0:
                text, method = proc.stdout[:max_chars], "pdftotext"
        except (OSError, subprocess.TimeoutExpired):
            pass
    cleaned = text.strip()
    return {
        "filename": pdf_path.name, "size_bytes": pdf_path.stat().st_size, "extraction_method": method,
        "needs_ocr": pdf_path.stat().st_size > 0 and len(cleaned) < 15,
        "detected_language": detect_language(cleaned) if cleaned else "unknown", "preview": cleaned,
    }


def _parse_ris_or_bib(path: Path) -> list[dict[str, Any]]:
    txt = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".bib":
        out: list[dict[str, Any]] = []
        for blk in re.split(r"@\w+\s*\{", txt)[1:]:
            rec: dict[str, Any] = {"source_file": path.name}
            if km := re.match(r"([^,\s]+)\s*,", blk):
                rec["view_id"] = km.group(1).strip()
            for f in ("title", "english_title", "abstract", "doi", "year", "author", "language", "source"):
                if fm := re.search(rf"\b{f}\s*=\s*[\{{\"]([^}}\"]+)[\}}\"]", blk, re.I):
                    v = fm.group(1).strip()
                    if f == "year" and v.isdigit():
                        rec["year"] = int(v)
                    elif f == "author":
                        rec["authors"] = [a.strip() for a in v.split(" and ") if a.strip()]
                    elif f == "language":
                        rec["body_language"] = v
                    else:
                        rec[f] = v
            if rec.get("title") or rec.get("doi"):
                out.append(rec)
        return out

    ris_map = {"ID": "view_id", "AN": "view_id", "TI": "title", "T1": "title", "TT": "english_title", "AB": "abstract", "N2": "abstract", "DO": "doi", "DI": "doi", "LA": "body_language", "DB": "source"}
    records: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    authors: list[str] = []
    for line in (ln.strip() for ln in txt.splitlines() if ln.strip()):
        if line.startswith("ER  -"):
            if cur:
                if authors:
                    cur["authors"] = authors
                cur.setdefault("source_file", path.name)
                records.append(cur)
                cur, authors = {}, []
            continue
        if m := re.match(r"^([A-Z0-9]{2})\s+-\s+(.*)$", line):
            tag, val = m.group(1), m.group(2).strip()
            if tag in ris_map:
                cur[ris_map[tag]] = val
            elif tag in ("PY", "Y1") and (ym := re.search(r"\d{4}", val)):
                cur["year"] = int(ym.group(0))
            elif tag in ("AU", "A1"):
                authors.append(val)
    if cur:
        if authors:
            cur["authors"] = authors
        cur.setdefault("source_file", path.name)
        records.append(cur)
    return records


def _parse_bool(val: Any, default: bool) -> bool:
    if val is None or val == "":
        return default
    if isinstance(val, bool):
        return val
    s = str(val).strip().lower()
    return False if s in ("false", "0", "no", "off") else (True if s in ("true", "1", "yes", "on") else default)


def classify_view(raw: dict[str, Any], body_text: str, abstract_text: str) -> tuple[str, bool, str]:
    explicit = str(raw.get("view_type") or raw.get("edition_type") or raw.get("version_type") or "").strip().lower()
    raw_fba = raw.get("full_body_accessible")
    abs_lang = detect_language(abstract_text, str(raw.get("abstract_language") or ""))
    if explicit in ALLOWED_VIEW_TYPES:
        def_fba = not is_abstract_only_view(explicit) and explicit not in ("exact_duplicate", "unknown_view")
        full_acc = False if (is_abstract_only_view(explicit) or explicit == "exact_duplicate") else _parse_bool(raw_fba, def_fba)
        return explicit, full_acc, ("en" if explicit == "english_abstract_only" else abs_lang)
    if _parse_bool(raw.get("is_exact_duplicate"), False):
        return "exact_duplicate", False, abs_lang
    if _parse_bool(raw.get("is_translation"), False) or raw.get("translation_of") or raw.get("translated_from_doi"):
        return "publisher_full_translation", bool(body_text) or _parse_bool(raw_fba, True), abs_lang
    if _parse_bool(raw.get("abstract_only"), False) or (abstract_text and not body_text):
        if raw.get("original_body_language") or abs_lang == "en":
            return "english_abstract_only", False, "en"
        return (f"{abs_lang}_abstract_only" if abs_lang != "unknown" else "non_english_abstract_only"), False, abs_lang
    return ("original_body", True, abs_lang) if body_text else ("unknown_view", _parse_bool(raw_fba, False), abs_lang)


def normalize_view(raw: dict[str, Any], idx: int) -> dict[str, Any]:
    vid = str(raw.get("view_id") or raw.get("id") or raw.get("record_id") or f"VIEW-{idx:03d}")
    title = raw.get("title") or ""
    title = str(title[0] if isinstance(title, list) and title else title).strip()
    en_title = str(raw.get("english_title") or raw.get("translated_title") or raw.get("title_en") or "").strip()
    abstract = str(raw.get("abstract") or raw.get("english_abstract") or reconstruct_openalex_abstract(raw.get("abstract_inverted_index")) or "").strip()
    body = str(raw.get("body") or raw.get("full_text") or raw.get("body_excerpt") or "").strip()
    doi = norm_doi(raw.get("doi") or raw.get("DOI")) or "missing"
    source = str(raw.get("source") or raw.get("source_db") or raw.get("publisher") or "unspecified").strip()
    if isinstance(raw.get("authors"), list):
        attribution = "; ".join(str(a.get("name") or a.get("family") or a) if isinstance(a, dict) else str(a) for a in raw["authors"]) or source
    else:
        attribution = str(raw.get("attribution") or raw.get("authors") or raw.get("author") or source).strip()

    vtype, full_access, abs_lang = classify_view(raw, body, abstract)
    body_lang = detect_language(body or abstract or title, str(raw.get("body_language") or raw.get("language") or ""))
    if vtype == "english_abstract_only" and not body and raw.get("original_body_language"):
        body_lang = detect_language("", str(raw["original_body_language"]))
    meta_lang = detect_language(f"{title} {abstract}", str(raw.get("metadata_language") or ""))
    explicit_en = en_title or (title if body_lang == "en" else "")
    display_en = explicit_en or " / ".join(sorted(extract_concepts(f"{title} {abstract}")))
    raw_year = raw.get("year") or raw.get("pub_year")
    year_int = int(raw_year) if raw_year is not None and str(raw_year).strip().isdigit() else raw_year
    surname, atoks = first_author_info(attribution)

    return {
        "view_id": vid, "work_hint": str(raw.get("work_id") or raw.get("canonical_work_id") or "").strip(),
        "translation_of_doi": norm_doi(raw.get("translation_of") or raw.get("translated_from_doi")),
        "title": title, "title_original": title, "title_en_normalized": display_en or title,
        "original_script": detect_script(title), "norm_title": norm_text(title), "norm_en_title": norm_text(explicit_en),
        "doi": doi, "pmid": str(raw.get("pmid") or "").strip(), "source": source,
        "source_file": str(raw.get("source_file") or "case.json"), "attribution": attribution,
        "first_author_surname": surname, "first_author_tokens": atoks,
        "view_type": vtype, "abstract_language": abs_lang, "body_language": body_lang, "metadata_language": meta_lang,
        "full_body_accessible": full_access, "abstract_preview": abstract[:300], "body_preview": body[:300],
        "outcome_direction": infer_outcome_direction(str(raw.get("outcome_direction") or ""), f"{title} {abstract} {body}"),
        "supports_questions": [str(x) for x in (raw.get("supports_questions") or [])],
        "concepts": sorted(extract_concepts(f"{title} {display_en} {abstract} {body}")), "year": year_int,
    }


def discover_inputs(input_dir: Path) -> dict[str, Any]:
    case_path, task_path = input_dir / "case.json", input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""
    files_inventory, raw_views, questions, term_entries, pdf_previews = [], [], [], [], []

    def add_views(items: list[Any], prefix: str, extra: dict[str, Any] | None = None) -> None:
        for idx, x in enumerate(items):
            if isinstance(x, dict):
                cp = {**(extra or {}), **x}
                cp.setdefault("source_file", f"{prefix}[{idx}]")
                raw_views.append(cp)

    for k in ("views", "works", "documents", "records", "corpus", "candidates"):
        if isinstance(case_data.get(k), list):
            add_views(case_data[k], f"case.json:{k}")
    for k in ("questions", "research_questions", "queries"):
        if isinstance(case_data.get(k), list):
            questions.extend(x for x in case_data[k] if isinstance(x, dict))
    if isinstance(case_data.get("glossary"), list):
        term_entries.extend(x for x in case_data["glossary"] if isinstance(x, dict))

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        files_inventory.append({"path": rel, "bytes": p.stat().st_size, "ext": p.suffix.lower()})
        if rel in ("case.json", "task.md"):
            continue
        ext = p.suffix.lower()
        if ext == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if isinstance(obj, list):
                add_views(obj, rel)
            elif isinstance(obj, dict):
                if isinstance(obj.get("message"), dict) and isinstance(obj["message"].get("items"), list):
                    add_views(obj["message"]["items"], f"{rel}:items", {"source": "crossref_local"})
                elif isinstance(obj.get("resultList"), dict) and isinstance(obj["resultList"].get("result"), list):
                    add_views(obj["resultList"]["result"], f"{rel}:result", {"source": "europepmc_local"})
                else:
                    for k in ("records", "views"):
                        if isinstance(obj.get(k), list):
                            add_views(obj[k], f"{rel}:{k}")
        elif ext == ".jsonl":
            for idx, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines()):
                if ln.strip():
                    try:
                        if isinstance(obj := json.loads(ln), dict):
                            add_views([obj], f"{rel}:line{idx}")
                    except json.JSONDecodeError:
                        pass
        elif ext in (".csv", ".tsv"):
            with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                for idx, row in enumerate(csv.DictReader(fh, delimiter="\t" if ext == ".tsv" else ",")):
                    cp = dict(row)
                    cp.setdefault("source_file", f"{p.name}:row[{idx}]")
                    raw_views.append(cp)
        elif ext in (".ris", ".bib"):
            raw_views.extend(_parse_ris_or_bib(p))
        elif ext == ".pdf":
            pdf_previews.append(extract_pdf_preview(p))

    return {
        "case_id": str(case_data.get("case_id", "")), "output_contract": case_data.get("output_contract", {}),
        "declared_languages": list(case_data.get("declared_languages") or []), "task_excerpt": task_text[:1000],
        "files_inventory": files_inventory, "raw_views": raw_views, "questions": questions,
        "term_entries": term_entries, "pdf_previews": pdf_previews,
    }


def build_term_alignment(inv: dict[str, Any], views: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    corpus_blob = " ".join(f"{v['title']} {v['title_en_normalized']} {v['abstract_preview']} {v['body_preview']}" for v in views).lower()
    table: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str, str]] = set()
    flagged_terms: list[str] = []
    flagged_warns: list[str] = []
    unmatched_terms: list[str] = []

    def add_entry(src: str, sl: str, tl: str, ctrl: str, bt: str, risk: str, status: str, variants: list[str] | None = None, warn: str = "") -> None:
        if (k := (src.lower(), sl, tl)) in seen_pairs:
            return
        seen_pairs.add(k)
        entry: dict[str, Any] = {
            "source_term": src, "source_language": sl, "target_language": tl, "controlled_term": ctrl,
            "synonyms_and_variants": variants or [], "back_translation": bt, "false_friend_risk": risk, "alignment_status": status,
        }
        if warn:
            entry["literal_trap_warning"] = warn
        table.append(entry)

    def note_flag(term: str, warn: str) -> None:
        if term.lower() not in [t.lower() for t in flagged_terms]:
            flagged_terms.append(term)
            flagged_warns.append(warn)

    for g in inv.get("term_entries", []):
        src = str(g.get("source_term") or g.get("term") or "").strip()
        if not src:
            continue
        sl = str(g.get("source_language") or detect_language(src)).lower()
        tl = str(g.get("target_language") or "en").lower()
        ctrl = str(g.get("controlled_term") or g.get("target_term") or src).strip()
        bt = str(g.get("back_translation") or src).strip()
        risk = str(g.get("false_friend_risk") or "low").lower()
        fc = FALSE_COGNATES.get(src.lower()) or FALSE_COGNATES.get(ctrl.lower())
        warn = fc["warning"] if fc else ""
        if fc:
            risk = "high"
        if risk == "high":
            st = "mistranslation_risk_flagged"
            note_flag(src, warn or f"High false-cognate/calque risk on '{src}' -> '{ctrl}'.")
        elif ctrl.lower() in corpus_blob or src.lower() in corpus_blob:
            st = "verified_in_corpus"
        else:
            st = "unmatched_in_local_corpus"
            if src not in unmatched_terms:
                unmatched_terms.append(src)
        add_entry(src, sl, tl, ctrl, bt, risk, st, list(g.get("synonyms_and_variants") or []), warn)

    q_blob = " ".join(str(q.get("question_text") or q.get("query") or "") for q in inv.get("questions", [])).lower()
    combined_probe = f"{q_blob} {corpus_blob}"
    for tk, info in FALSE_COGNATES.items():
        if re.search(info["pattern"], combined_probe, re.I):
            add_entry(tk, info["source_language"], info["target_language"], info["true_meaning"], tk, "high", "mistranslation_risk_flagged", [], info["warning"])
            note_flag(tk, info["warning"])

    obs_langs = sorted({v["body_language"] for v in views if v["body_language"] != "unknown"} | set(inv.get("declared_languages") or []))
    for entry in CONCEPT_LEXICON:
        eqs = entry["equivalents"]
        matched = [lang for lang, terms in eqs.items() if any(t.lower() in combined_probe for t in terms)]
        if not matched:
            continue
        src_l, src_t = matched[0], eqs[matched[0]][0]
        for tgt_l in obs_langs:
            if tgt_l != src_l and tgt_l in eqs:
                in_c = any(t.lower() in corpus_blob for t in eqs[tgt_l]) or any(t.lower() in corpus_blob for t in eqs[src_l])
                add_entry(src_t, src_l, tgt_l, eqs[tgt_l][0], src_t, "low", "verified_in_corpus" if in_c else "variant_matched", eqs[tgt_l])

    if not table and views:
        v0 = views[0]
        add_entry(v0["title"][:40] or "query", v0["body_language"], "en", v0["title_en_normalized"][:40] or "query", v0["title"][:40] or "query", "low", "verified_in_corpus")

    by_lang: dict[str, list[str]] = {}
    for r in table:
        if r["alignment_status"] != "mistranslation_risk_flagged":
            by_lang.setdefault(r["target_language"], []).append(r["controlled_term"])
            by_lang.setdefault(r["source_language"], []).append(r["source_term"])
    queries_out = [
        {"query_id": f"XQ-{lang.upper()}-{i}", "language": lang, "query_string": " OR ".join(f'"{t}"' if " " in t else t for t in uniq)}
        for i, (lang, terms) in enumerate(sorted(by_lang.items()), start=1)
        if (uniq := list(dict.fromkeys(t for t in terms if t.strip()))[:6])
    ]
    term_uncs: list[dict[str, Any]] = []
    if flagged_terms:
        term_uncs.append({
            "issue_type": "mistranslation_risk_flagged",
            "terms": flagged_terms,
            "description": f"Flagged {len(flagged_terms)} false-cognate/calque trap(s) ({', '.join(flagged_terms)}): {'; '.join(flagged_warns[:3])}",
            "manual_review_target": f"terms:{','.join(flagged_terms)}",
        })
    if unmatched_terms:
        term_uncs.append({
            "issue_type": "unmatched_term",
            "terms": unmatched_terms,
            "description": f"Glossary term(s) {unmatched_terms} did not match any record in local corpus.",
            "manual_review_target": f"terms:{','.join(unmatched_terms)}",
        })
    return table, queries_out, term_uncs


def _merge_work(cw: dict[str, Any], v: dict[str, Any], dedup_method: str) -> bool:
    is_xscript = v["view_type"] != "exact_duplicate" and (
        v["original_script"] not in cw["scripts_observed"]
        or v["body_language"] not in cw["body_languages_observed"]
        or dedup_method in ("translated_title", "cross_script_author_year_concept")
    )
    cw["view_ids"].append(v["view_id"])
    if v["doi"] != "missing" and v["doi"] not in cw["dois"]:
        cw["dois"].append(v["doi"])
    cw["languages_observed"] = sorted(set(cw["languages_observed"]) | {v["body_language"], v["metadata_language"]})
    if v["body_language"] != "unknown" and v["body_language"] not in cw["body_languages_observed"]:
        cw["body_languages_observed"].append(v["body_language"])
    if v["original_script"] not in cw["scripts_observed"]:
        cw["scripts_observed"].append(v["original_script"])
    cw["has_accessible_full_body"] = cw["has_accessible_full_body"] or v["full_body_accessible"]
    cw["has_english_full_body"] = cw["has_english_full_body"] or (v["full_body_accessible"] and v["body_language"] == "en")
    if v["outcome_direction"] and v["outcome_direction"] not in cw["outcome_directions"]:
        cw["outcome_directions"].append(v["outcome_direction"])
    return is_xscript


def analyze(input_dir: Path, title_threshold: float = 0.85) -> dict[str, Any]:
    inv = discover_inputs(input_dir)
    views = [normalize_view(rv, i) for i, rv in enumerate(inv["raw_views"], start=1)]
    uncertainties: list[dict[str, Any]] = [
        {"issue_type": "scanned_pdf_needs_ocr", "description": f"PDF '{p['filename']}' yielded negligible embedded text; OCR required.", "manual_review_target": f"pdf:{p['filename']}"}
        for p in inv["pdf_previews"] if p.get("needs_ocr")
    ]

    canonical_works: list[dict[str, Any]] = []
    work_by_doi: dict[str, str] = {}
    work_by_hint: dict[str, str] = {}
    seen_exact_sig: dict[tuple[str, str, str], str] = {}
    exact_dup_count = abstract_only_count = non_en_abstract_only_count = cross_script_merged_count = 0
    abs_only_vids: list[str] = []
    missing_doi_vids: list[str] = []

    for v in views:
        sig = (v["doi"], v["norm_title"], v["body_language"])
        if v["view_type"] == "exact_duplicate" or (v["doi"] != "missing" and sig in seen_exact_sig):
            if v["view_type"] != "exact_duplicate":
                v["view_type"], v["full_body_accessible"] = "exact_duplicate", False
            exact_dup_count += 1
        elif v["doi"] != "missing":
            seen_exact_sig[sig] = v["view_id"]

        if is_abstract_only_view(v["view_type"]):
            if v["view_type"] == "english_abstract_only":
                abstract_only_count += 1
            else:
                non_en_abstract_only_count += 1
            abs_only_vids.append(f"{v['view_id']}({v['view_type']})")
        if v["doi"] == "missing":
            missing_doi_vids.append(v["view_id"])

        assigned_wid: str | None = None
        dedup_method, doi_conflict = "new_canonical_work", False
        if v["work_hint"] and v["work_hint"] in work_by_hint:
            assigned_wid, dedup_method = work_by_hint[v["work_hint"]], "work_hint"
        elif v["translation_of_doi"] and v["translation_of_doi"] in work_by_doi:
            assigned_wid, dedup_method = work_by_doi[v["translation_of_doi"]], "translation_of_doi"
        elif v["doi"] != "missing" and v["doi"] in work_by_doi:
            cand_wid = work_by_doi[v["doi"]]
            cand_cw = next(c for c in canonical_works if c["canonical_work_id"] == cand_wid)
            same_lang = v["body_language"] in cand_cw["languages_observed"]
            if same_lang and max(title_jaccard(v["norm_title"], cand_cw["norm_title"]), title_jaccard(v["norm_en_title"], cand_cw["norm_en_title"])) < 0.35 and v["view_type"] != "exact_duplicate":
                doi_conflict = True
                uncertainties.append({"issue_type": "identifier_conflict", "view_id": v["view_id"], "description": f"View {v['view_id']} shares DOI {v['doi']} with {cand_wid} but has incompatible title; kept separate.", "manual_review_target": f"view:{v['view_id']}"})
            else:
                assigned_wid, dedup_method = cand_wid, "exact_doi"

        if assigned_wid is None and not doi_conflict:
            for cw in canonical_works:
                if v["norm_title"] and cw["norm_title"] and title_jaccard(v["norm_title"], cw["norm_title"]) >= title_threshold:
                    assigned_wid, dedup_method = cw["canonical_work_id"], "same_script_title"
                    break
                if v["norm_en_title"] and cw["norm_en_title"] and title_jaccard(v["norm_en_title"], cw["norm_en_title"]) >= title_threshold:
                    assigned_wid, dedup_method = cw["canonical_work_id"], "translated_title"
                    break
                auth_ok = (bool(v["first_author_surname"]) and v["first_author_surname"] == cw["first_author_surname"]) or (len(v["first_author_tokens"]) >= 2 and v["first_author_tokens"] == cw["first_author_tokens"])
                if auth_ok and v["year"] is not None and v["year"] == cw["year"] and (title_jaccard(v["norm_en_title"], cw["norm_en_title"]) >= 0.60 or len(set(v["concepts"]) & set(cw["concepts"])) >= 2):
                    assigned_wid, dedup_method = cw["canonical_work_id"], "cross_script_author_year_concept"
                    break

        if assigned_wid is None:
            assigned_wid = v["work_hint"] or f"WORK-{len(canonical_works) + 1:03d}"
            canonical_works.append({
                "canonical_work_id": assigned_wid, "primary_title": v["title"], "english_normalized_title": v["title_en_normalized"],
                "norm_title": v["norm_title"], "norm_en_title": v["norm_en_title"],
                "first_author_surname": v["first_author_surname"], "first_author_tokens": v["first_author_tokens"],
                "year": v["year"], "concepts": list(v["concepts"]), "dois": [v["doi"]] if v["doi"] != "missing" else [],
                "view_ids": [v["view_id"]], "languages_observed": sorted({v["body_language"], v["metadata_language"]}),
                "body_languages_observed": [v["body_language"]] if v["body_language"] != "unknown" else [],
                "scripts_observed": [v["original_script"]], "has_accessible_full_body": v["full_body_accessible"],
                "has_english_full_body": v["full_body_accessible"] and v["body_language"] == "en",
                "outcome_directions": [v["outcome_direction"]] if v["outcome_direction"] else [],
            })
        else:
            cw = next(c for c in canonical_works if c["canonical_work_id"] == assigned_wid)
            if _merge_work(cw, v, dedup_method):
                cross_script_merged_count += 1

        v["canonical_work_id"], v["dedup_method"] = assigned_wid, dedup_method
        if v["work_hint"] and not doi_conflict:
            work_by_hint[v["work_hint"]] = assigned_wid
        if v["doi"] != "missing" and not doi_conflict:
            work_by_doi[v["doi"]] = assigned_wid

    for cw in canonical_works:
        for k in ("norm_title", "norm_en_title", "first_author_surname", "first_author_tokens"):
            cw.pop(k, None)
    for v in views:
        v.pop("first_author_tokens", None)

    if abs_only_vids:
        uncertainties.append({"issue_type": "abstract_only_boundary", "view_ids": abs_only_vids, "description": f"{len(abs_only_vids)} view(s) provide abstract only without accessible full body: {', '.join(abs_only_vids)}.", "manual_review_target": ",".join(abs_only_vids)})
    if missing_doi_vids:
        uncertainties.append({"issue_type": "missing_doi", "view_ids": missing_doi_vids, "description": f"{len(missing_doi_vids)} view(s) lack a normalized DOI and rely on cross-script title/author/year attribution: {', '.join(missing_doi_vids)}.", "manual_review_target": ",".join(missing_doi_vids)})

    term_table, cross_queries, term_uncs = build_term_alignment(inv, views)
    uncertainties.extend(term_uncs)

    lang_stats: dict[str, dict[str, Any]] = {}
    for v in views:
        st = lang_stats.setdefault(v["body_language"], {"language": v["body_language"], "raw_view_count": 0, "exact_duplicate_count": 0, "work_ids": set(), "full_body_work_ids": set(), "abstract_only_work_ids": set()})
        st["raw_view_count"] += 1
        st["exact_duplicate_count"] += int(v["view_type"] == "exact_duplicate")
        st["work_ids"].add(v["canonical_work_id"])
        if v["full_body_accessible"]:
            st["full_body_work_ids"].add(v["canonical_work_id"])
        elif is_abstract_only_view(v["view_type"]):
            st["abstract_only_work_ids"].add(v["canonical_work_id"])

    n_works = len(canonical_works)
    language_coverage_summary = [
        {"language": bl, "raw_view_count": st["raw_view_count"], "unique_work_count": len(st["work_ids"]), "exact_duplicate_count": st["exact_duplicate_count"], "full_body_work_count": len(st["full_body_work_ids"]), "abstract_only_work_count": len(st["abstract_only_work_ids"]), "share_of_unique_works": round(len(st["work_ids"]) / n_works, 4) if n_works else 0.0}
        for bl, st in sorted(lang_stats.items())
    ]

    en_works = [cw for cw in canonical_works if cw["has_english_full_body"]]
    non_en_only = [cw for cw in canonical_works if not cw["has_english_full_body"]]
    en_dirs = {d for cw in en_works for d in cw["outcome_directions"]}
    non_en_dirs = {d for cw in non_en_only for d in cw["outcome_directions"]}
    conclusion_shift = bool(en_dirs and non_en_dirs and non_en_dirs - en_dirs)
    bias_warnings = [f"{len(non_en_only)}/{n_works} canonical works lack an accessible English full body ({[c['canonical_work_id'] for c in non_en_only]})."] if non_en_only else []
    if conclusion_shift:
        msg = f"Language-bias conclusion shift detected: non-English works report outcome direction(s) {sorted(non_en_dirs)} differing from English full-body works {sorted(en_dirs)}."
        bias_warnings.append(msg)
        uncertainties.append({"issue_type": "language_bias_gap", "description": msg, "manual_review_target": "language_bias_analysis"})

    language_bias_analysis = {
        "english_accessible_work_count": len(en_works), "non_english_only_work_count": len(non_en_only),
        "non_english_only_work_ids": [c["canonical_work_id"] for c in non_en_only],
        "english_only_recall_rate": round(len(en_works) / n_works, 4) if n_works else 0.0,
        "conclusion_shift_detected": conclusion_shift, "bias_warnings": bias_warnings,
    }

    question_alignments: list[dict[str, Any]] = []
    for q_idx, q in enumerate(inv["questions"], start=1):
        qid = str(q.get("question_id") or q.get("id") or f"Q{q_idx}")
        q_concepts = extract_concepts(str(q.get("question_text") or q.get("query") or ""))
        q_kws = [str(k).lower() for k in (q.get("keywords") or []) if str(k).strip()]
        full_wids, abs_wids = [], []
        for cw in canonical_works:
            cw_views = [v for v in views if v["canonical_work_id"] == cw["canonical_work_id"]]
            hit = any(qid in v["supports_questions"] for v in cw_views) or bool(q_concepts & set(cw["concepts"]))
            if not hit and q_kws:
                blob = " ".join(f"{v['title']} {v['title_en_normalized']} {v['abstract_preview']} {v['body_preview']}" for v in cw_views).lower()
                hit = any(kw in blob for kw in q_kws)
            if hit:
                (full_wids if cw["has_accessible_full_body"] else abs_wids).append(cw["canonical_work_id"])
        question_alignments.append({"question_id": qid, "matched_work_ids": full_wids, "abstract_only_work_ids": abs_wids})

    evidence_candidates = [
        {"element_id": f"EV-{i+1}", "view_id": v["view_id"], "evidence_scope": "full_body" if v["full_body_accessible"] else "abstract_only", "body_language": v["body_language"], "original_script": v["original_script"], "source_document_id": v["source_file"].split(":")[0], "locator": v["source_file"], "verbatim_excerpt": (v["body_preview"] or v["abstract_preview"] or v["title_original"])}
        for i, v in enumerate([x for x in views if x["view_type"] != "exact_duplicate" and (x["body_preview"] or x["abstract_preview"] or x["title_original"])][:6])
    ]
    corpus_summary = {
        "raw_view_count": len(views), "unique_work_count": n_works, "exact_duplicate_count": exact_dup_count,
        "english_abstract_only_count": abstract_only_count, "non_english_abstract_only_count": non_en_abstract_only_count,
        "cross_script_merged_count": cross_script_merged_count,
    }
    return {
        "case_id": inv["case_id"], "status": "partial" if uncertainties else "success", "output_contract": inv["output_contract"],
        "boundary_declaration": {"mode": "local_source_bound", "live_remote_coverage": "not_checked_offline", "unseen_language_claim": False, "new_study_claim": False},
        "files_inventory": inv["files_inventory"], "pdf_previews": inv["pdf_previews"], "corpus_summary": corpus_summary,
        "term_alignment_table": term_table, "cross_language_queries": cross_queries, "view_inventory": views,
        "canonical_works": canonical_works, "language_coverage_summary": language_coverage_summary,
        "language_bias_analysis": language_bias_analysis, "question_alignments": question_alignments,
        "questions": inv["questions"], "term_entries": inv["term_entries"],
        "evidence_candidates": evidence_candidates, "uncertainties": uncertainties,
    }


def render_markdown(report: dict[str, Any]) -> str:
    cs = report["corpus_summary"]
    lines = [
        f"# Cross-Language Literature Analysis (`{report['case_id']}`)", "",
        f"- Status: `{report['status']}` | Raw views: **{cs['raw_view_count']}** | Unique works: **{cs['unique_work_count']}** | Exact dups: **{cs['exact_duplicate_count']}** | Cross-script merges: **{cs.get('cross_script_merged_count', 0)}**",
        f"- Boundary: `live_remote_coverage={report['boundary_declaration']['live_remote_coverage']}`", "",
        "## Per-Language Corpus Coverage", "| Language | Raw Views | Unique Works | Full Body | Abstract Only | Share |", "| --- | --- | --- | --- | --- | --- |",
    ]
    for lc in report.get("language_coverage_summary", []):
        lines.append(f"| {lc['language']} | {lc['raw_view_count']} | {lc['unique_work_count']} | {lc['full_body_work_count']} | {lc['abstract_only_work_count']} | {lc['share_of_unique_works']} |")
    lines.extend(["", "## View Inventory", "| View ID | Canonical Work | View Type | Body Lang | Full Body? | Dedup Method | Source | DOI |", "| --- | --- | --- | --- | --- | --- | --- | --- |"])
    for v in report["view_inventory"]:
        lines.append(f"| {v['view_id']} | {v['canonical_work_id']} | {v['view_type']} | {v['body_language']} | {v['full_body_accessible']} | {v.get('dedup_method', '')} | {v['source']} | {v['doi']} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze cross-language views and canonical works from local sources.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    parser.add_argument("--title-threshold", type=float, default=0.85)
    args = parser.parse_args()

    res = analyze(Path(args.input_dir), title_threshold=args.title_threshold)
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(res), encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "status": res["status"], "corpus_summary": res["corpus_summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
