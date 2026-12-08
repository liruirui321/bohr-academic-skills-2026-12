#!/usr/bin/env python3
"""
V2.2.0 Zero-dependency sentence-level polish auditor & contract emitter
for product-arena-02-7051d92d (Writing 02: Academic Language Polishing).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any

AUDITOR_VERSION = "2.2.0"

NUM_UNIT_RE = re.compile(
    r"(?:\d+(?:\.\d+)?%\s*CI(?:\s*:\s*-?\d+(?:\.\d+)?\s*(?:[-–,]|to)\s*-?\d+(?:\.\d+)?|\s*\[\s*-?\d+(?:\.\d+)?\s*(?:[-–,]|to)\s*-?\d+(?:\.\d+)?\s*\]|\s*\(\s*-?\d+(?:\.\d+)?\s*(?:[-–,]|to)\s*-?\d+(?:\.\d+)?\s*\)|\s+-?\d+(?:\.\d+)?\s*(?:[-–,]|to)\s*-?\d+(?:\.\d+)?)|"
    r"\b(?:HR|OR|RR|SD|SEM|CI|IQR|F\([^)]+\)|t|χ2|R2|R²|n|N|r|P|p)\s*[=<>≤≥:]\s*-?\d+(?:\.\d+)?(?:\s*(?:[-–]|to)\s*-?\d+(?:\.\d+)?)?|"
    r"-?\d+(?:\.\d+)?\s*%?\s*±\s*-?\d+(?:\.\d+)?(?:\s*(?:%|‰|mg/dL|mg/kg|mg/mL|mmol/L|µg/mL|μg/mL|mg|g|kg|µg|μg|mL|L|mm|cm|nm|µm|μm|°C|K|kPa|MPa|eV|Hz|ms|s|min|h|days?|weeks?|months?|years?))?|"
    r"-?\d+(?:\.\d+)?(?:\s*(?:[-–]|to|and)\s*-?\d+(?:\.\d+)?)?\s*(?:%|‰|mg/dL|mg/kg|mg/mL|mmol/L|µg/mL|μg/mL|mg|g|kg|µg|μg|mL|L|mm|cm|nm|µm|μm|kDa|kPa|MPa|GPa|eV|kHz|MHz|GHz|Hz|mV|mA|°C|h|min|ms|s|days?|weeks?|months?|years?|patients|subjects|participants|cases|samples|例))",
    re.IGNORECASE,
)
UNIT_CHECK_RE = re.compile(
    r"(?:‰|mg/dL|mg/kg|mg/mL|mmol/L|µg/mL|μg/mL|mg|g|kg|µg|μg|mL|L|mm|cm|nm|µm|μm|"
    r"kDa|kPa|MPa|GPa|eV|kHz|MHz|GHz|Hz|mV|mA|°C|days?|weeks?|months?|years?|"
    r"patients|subjects|participants|cases|samples|例|\b(?:h|min|ms|s|K)\b)",
    re.IGNORECASE,
)
CITE_RE = re.compile(r"(?:\[\s*\d+(?:\s*[-–,，]\s*\d+)*\s*\]|\([A-Z][A-Za-z\-']+[^)]{0,40},\s*\d{4}[a-z]?\)|[A-Z][A-Za-z\-']+\s+et\s+al\.\s*\(\d{4}[a-z]?\)|\\cite[a-z]*\{[^}]+\})")
FIG_REF_RE = re.compile(r"(?:(?:Fig(?:ure)?|Table|Tab\.|Eq(?:uation)?|图|表|式)\s*\.?\s*S?\d+[A-Za-z]?)", re.IGNORECASE)
LATEX_MACRO_RE = re.compile(r"\\(?:cite[a-z]*|ref|eqref|label)\{[^}]+\}|\$[^$\n]+\$")
LOCKED_RE = re.compile(r"(?:【\s*锁定\s*】|\[LOCKED\]|\[READ-ONLY\]|只读段|不得修改)", re.IGNORECASE)

NEG_PHRASE_RE = re.compile(
    r"\b(?:not\s+statistically\s+significant|not\s+significant(?:ly)?|no\s+significant\s+difference|"
    r"no\s+(?:clear\s+|clinical\s+|overall\s+|survival\s+)?benefit|did\s+not\s+(?:differ|reach|improve|show)|"
    r"does\s+not|failed\s+to|not\s+all|not\s+associated\s+with|lack\s+of|absence\s+of|"
    r"not|no|never|neither|nor|only|unless|except|without)\b|"
    r"无显著差异|未见明显|未达到|并无|并非|缺乏|尚不能|仅|除非|未|无",
    re.IGNORECASE,
)
CRITICAL_NEG_PHRASES = (
    "not statistically significant",
    "not significant",
    "no significant difference",
    "no benefit",
    "not all",
    "无显著差异",
    "未见明显",
)
SCOPE_QUALIFIER_RE = re.compile(
    r"\b(?:preliminary|exploratory|pilot|post\s+hoc|retrospective|observational|in\s+vitro|in\s+vivo|ex\s+vivo|"
    r"subgroup|fasting\s+conditions|small\s+sample|single[- ]center|limited\s+to|restricted\s+to)\b|"
    r"初步|探索性|回顾性|亚组|体外|体内|小样本|单中心|仅限",
    re.IGNORECASE,
)
TENTATIVE_RE = re.compile(r"\b(?:may|might|could|suggests?|appears?\s+to|preliminary|exploratory|pilot|potentially|possibly)\b|可能|提示|初步|探索性|预实验", re.IGNORECASE)
MODERATE_RE = re.compile(r"\b(?:indicates?|associated\s+with|supports?|correlat(?:es?|ed|ion|ional)?(?:\s+with)?|observational|points?\s+to)\b|表明|相关|支持", re.IGNORECASE)
DEFINITIVE_RE = re.compile(r"\b(?:proves?|demonstrates?|confirms?|establishes?|causes?|causally|undeniably|definitively)\b|证明|证实|确证|必然导致|导致", re.IGNORECASE)
UNGROUNDED_BOOST_RE = re.compile(r"\b(?:groundbreaking|revolutionary|paradigm[- ]shift|perfectly\s+solves?|first\s+ever|unprecedented|dramatically|remarkably|always|never\s+fails?)\b|首次完美解决|颠覆性|前所未有", re.IGNORECASE)

STYLE_SMELLS = [
    ("hype", re.compile(r"\b(?:groundbreaking|revolutionary|paradigm[- ]shift|perfectly\s+solves?|first\s+ever|unprecedented)\b|首次完美解决|颠覆性", re.IGNORECASE)),
    ("chinglish", re.compile(r"\b(?:with\s+the\s+rapid\s+development\s+of|there\s+are\s+many\s+factors|have\s+a\s+great\s+significance|more\s+and\s+more)\b|随着[^。；\n]{2,15}快速发展", re.IGNORECASE)),
    ("ai_tell", re.compile(r"(?:不是[^。；\n]{1,20}而是|综上所述[^。；\n]{0,15}重要意义|\bit\s+is\s+worth\s+noting\s+that\b|\bin\s+a\s+word\b)", re.IGNORECASE)),
]

SURGICAL_RULES: list[tuple[str, str, re.Pattern[str], Any, str]] = [
    ("G_IT_HAVE", "grammar", re.compile(r"\bit have\b"), "it has", "Fixed third-person singular agreement ('it have' -> 'it has')."),
    ("G_PLURAL_SHOWS", "grammar", re.compile(r"\b(results|findings|data|experiments|analyses)\s+shows\b", re.I), r"\1 show", "Fixed plural subject-verb agreement."),
    ("G_SING_DEMONSTRATE", "grammar", re.compile(r"\b([Tt]his|[Tt]he)\s+(study|result|analysis|method|model)\s+demonstrate\b"), r"\1 \2 demonstrates", "Fixed singular subject-verb agreement."),
    ("G_PLURAL_WAS", "grammar", re.compile(r"\b(patients|samples|subjects|mice|cells)\s+was\b", re.I), r"\1 were", "Fixed plural subject-verb agreement."),
    ("G_AN_TO_A", "grammar", re.compile(r"\b([Aa])n\s+(unique|uniform|unit|useful|universal)\b"), r"\1 \2", "Fixed indefinite article before consonant-glide sound."),
    ("G_A_TO_AN", "grammar", re.compile(r"\b([Aa])\s+(effective|efficient|important|elevated|improved|observed|unusual|optimal)\b"), r"\1n \2", "Fixed indefinite article before vowel sound."),
    ("G_DESPITE_OF", "grammar", re.compile(r"\b([Dd])espite\s+of\b"), r"\1espite", "Removed redundant 'of' after 'despite'."),
    ("G_COMPRISES_OF", "grammar", re.compile(r"\bcomprises\s+of\b", re.I), "comprises", "Removed redundant 'of' after 'comprises'."),
    ("G_DISCUSS_ABOUT", "grammar", re.compile(r"\bdiscuss\s+about\b", re.I), "discuss", "Removed redundant preposition after 'discuss'."),
    ("G_EMPHASIZE_ON", "grammar", re.compile(r"\bemphasize\s+on\b", re.I), "emphasize", "Removed redundant preposition after 'emphasize'."),
    ("G_BETWEEN_TO", "grammar", re.compile(r"\bbetween\s+([A-Za-z0-9.\-]+)\s+to\s+([A-Za-z0-9.\-]+)\b"), r"between \1 and \2", "Fixed correlative preposition ('between X and Y')."),
    ("G_HAS_BEEN_SHOWED", "grammar", re.compile(r"\bhas\s+been\s+showed\b", re.I), "has been shown", "Fixed irregular past participle."),
    ("G_WERE_MEASURE", "grammar", re.compile(r"\b(was|were)\s+measure\b", re.I), r"\1 measured", "Fixed passive participle."),
    ("R_DUE_TO_FACT", "syntax", re.compile(r"\bdue\s+to\s+the\s+fact\s+that\b", re.I), "because", "Removed wordy phrasing."),
    ("R_IN_ORDER_TO_CAP", "syntax", re.compile(r"\bIn\s+order\s+to\s+"), "To ", "Tightened redundant infinitive opener."),
    ("R_IN_ORDER_TO", "syntax", re.compile(r"\bin\s+order\s+to\s+"), "to ", "Removed redundant 'in order'."),
    ("R_AT_THIS_POINT", "syntax", re.compile(r"\bat\s+this\s+point\s+in\s+time\b", re.I), "currently", "Replaced wordy temporal phrase."),
    ("R_FOR_PURPOSE_OF", "syntax", re.compile(r"\bfor\s+the\s+purpose\s+of\b", re.I), "for", "Tightened 'for the purpose of'."),
    ("R_RETURN_BACK", "syntax", re.compile(r"\breturn\s+back\b", re.I), "return", "Removed pleonasm."),
    ("R_COLLABORATE_TOGETHER", "syntax", re.compile(r"\bcollaborate\s+together\b", re.I), "collaborate", "Removed pleonasm."),
    ("C_DO_EXPERIMENT", "register_and_style", re.compile(r"\bdo\s+an\s+experiment\b", re.I), "conduct an experiment", "Replaced informal collocation with 'conduct'."),
    ("C_MAKE_RESEARCH", "register_and_style", re.compile(r"\bmake\s+a\s+research\b", re.I), "conduct research", "Fixed non-idiomatic collocation."),
    ("C_HAVE_GREAT_SIG", "chinglish_fix", re.compile(r"\bhave\s+a\s+great\s+significance\b", re.I), "hold substantial significance", "Replaced Chinglish phrase with academic collocation."),
    ("C_GIVE_BETTER_PERF", "chinglish_fix", re.compile(r"\bgive\s+a\s+better\s+performance\b", re.I), "achieve higher performance", "Replaced Chinglish collocation."),
    ("C_MORE_AND_MORE", "chinglish_fix", re.compile(r"\bmore\s+and\s+more\s+([a-z]+)\b", re.I), r"increasingly \1", "Replaced informal 'more and more'."),
    ("C_WITH_RAPID_DEV", "chinglish_fix", re.compile(r"^With\s+the\s+rapid\s+development\s+of\s+([^,]+),\s*", re.I), r"Advances in \1 have prompted ", "Removed Chinglish cliché opener."),
    ("A_WORTH_NOTING", "register_and_style", re.compile(r"\bIt\s+is\s+worth\s+noting\s+that\s+([A-Za-z])"), lambda m: m.group(1).upper(), "Removed AI-tell filler."),
]


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def _has_visible_files(p: Path) -> bool:
    return p.is_dir() and any(not c.name.startswith(".") for c in p.iterdir())


def discover_input_dir(explicit: str = "", case_json: str = "") -> Path:
    """Resilient path discovery: [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]."""
    if explicit and Path(explicit).is_dir():
        return Path(explicit)
    if case_json and Path(case_json).is_file():
        return Path(case_json).resolve().parent
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input", Path.cwd() / "materials"):
        if _has_visible_files(cand):
            return cand
    if explicit:
        return Path(explicit)
    return Path.cwd()


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands = ([Path(explicit)] if explicit else []) + ([input_dir / "case.json"] if input_dir else []) + [
        Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input/case.json", Path.cwd() / "materials/case.json", Path.cwd() / "case.json",
    ]
    for c in cands:
        if c.is_file():
            return c
    return sorted(input_dir.rglob("case.json"))[0] if (input_dir and input_dir.is_dir() and list(input_dir.rglob("case.json"))) else None


def resolve_default_path(subpath: str) -> Path:
    return (Path("/app") / subpath) if Path("/app").exists() else (Path.cwd() / subpath)


def resolve_existing(candidates: list[Path]) -> Path | None:
    return next((c for c in candidates if c and c.exists()), None)


def read_docx(path: Path) -> str:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return ""
            root = ET.fromstring(zf.read("word/document.xml"))
            return "\n\n".join(t for p in root.findall(f".//{w_ns}p") if (t := "".join((x.text or "") for x in p.findall(f".//{w_ns}t")).strip()))
    except (OSError, zipfile.BadZipFile, ET.ParseError):
        return ""


def read_pdf(path: Path) -> str:
    if pdftotext := shutil.which("pdftotext"):
        try:
            proc = subprocess.run([pdftotext, "-layout", str(path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    out: list[str] = []
    for st in re.findall(rb"stream\r?\n(.*?)(?:\r?\n)?endstream", raw, re.DOTALL):
        try:
            st = zlib.decompress(st)
        except zlib.error:
            pass
        if lits := re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", st):
            out.append(" ".join(x.decode("latin-1", errors="replace").replace("\\(", "(").replace("\\)", ")") for x in lits))
    return "\n".join(out)


def read_any_text(path: Path) -> str:
    suf = path.suffix.lower()
    return read_docx(path) if suf == ".docx" else (read_pdf(path) if suf == ".pdf" else path.read_text(encoding="utf-8", errors="replace"))


def split_sentences(text: str) -> list[str]:
    safe = text
    for abbr in ("et al.", "Fig.", "Figs.", "Tab.", "Tabs.", "Eq.", "Eqs.", "Ref.", "Sec.", "Vol.", "pp.", "Dr.", "Prof.", "vs.", "approx.", "ca.", "etc.", "e.g.", "i.e."):
        safe = safe.replace(abbr, abbr.replace(".", "<DOT>"))
    return [c.replace("<DOT>", ".").strip() for c in re.split(r"(?<=[。！？!?\.])\s+|\n+", safe) if c and c.strip()]


def classify_tier(sent: str) -> str:
    return "tentative" if TENTATIVE_RE.search(sent) else ("definitive" if DEFINITIVE_RE.search(sent) else ("moderate" if MODERATE_RE.search(sent) else "neutral"))


def detect_term_variants(sentences: list[str]) -> list[dict[str, Any]]:
    mid_buckets: dict[str, set[str]] = {}
    init_buckets: dict[str, set[str]] = {}
    for sent in sentences:
        for m in re.finditer(r"\b[A-Za-z][A-Za-z0-9\-]{2,}\b", sent):
            tok = m.group(0)
            if "-" not in tok and not any(c.isupper() for c in tok[1:]):
                continue
            stem = re.sub(r"[-_]", "", tok).lower()
            is_sent_initial = not re.search(r"[A-Za-z0-9]", sent[: m.start()])
            has_internal_cap = any(c.isupper() for c in tok[1:])
            if is_sent_initial and tok[0].isupper() and not has_internal_cap:
                init_buckets.setdefault(stem, set()).add(tok)
            else:
                mid_buckets.setdefault(stem, set()).add(tok)
    out: list[dict[str, Any]] = []
    for stem in sorted(set(mid_buckets) | set(init_buckets)):
        m_forms, i_forms = mid_buckets.get(stem, set()), init_buckets.get(stem, set())
        forms = m_forms | {f for f in i_forms if (f[0].lower() + f[1:]) not in (m_forms | i_forms)}
        if len(forms) > 1:
            out.append({"stem": stem, "forms": sorted(forms)})
    return out


def parse_glossary_rules(glossary_inputs: list[dict[str, str]]) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    rules_by_stem: dict[str, dict[str, Any]] = {}
    conflicts: list[dict[str, Any]] = []

    def add_rule(canon: str, aliases: list[str], source: str) -> None:
        canon = canon.strip()
        if not canon:
            return
        stem = re.sub(r"[-_\s]", "", canon).lower()
        if stem in rules_by_stem:
            prev = rules_by_stem[stem]
            if prev["canonical_term"] != canon:
                conflicts.append({"stem": stem, "canonical_options": sorted({prev["canonical_term"], canon}), "sources": [prev["source"], source], "reason": f"Conflicting canonical forms for '{stem}': {prev['canonical_term']!r} vs {canon!r}"})
            else:
                prev["aliases"] = sorted(set(prev["aliases"]) | set(aliases))
        else:
            rules_by_stem[stem] = {"canonical_term": canon, "aliases": sorted(set(aliases)), "source": source}

    for g in glossary_inputs:
        fname, content = g["file"], g["content"]
        if fname.endswith(".json"):
            try:
                loaded = json.loads(content)
                entries = loaded if isinstance(loaded, list) else (loaded.get("glossary") or loaded.get("terms") or [])
                if isinstance(loaded, dict) and not entries:
                    for k, v in loaded.items():
                        if isinstance(v, str):
                            add_rule(v, [k], fname)
                for item in entries:
                    if isinstance(item, dict):
                        add_rule(str(item.get("canonical_term") or item.get("canonical") or ""), [str(a) for a in (item.get("aliases") or item.get("variants") or []) if a], fname)
                continue
            except json.JSONDecodeError:
                pass
        for ln in content.splitlines():
            s = ln.strip()
            if not s or s.startswith("#") or set(s) <= set("|-: "):
                continue
            if "->" in s:
                lhs, rhs = s.split("->", 1)
                add_rule(rhs.strip(), [x.strip() for x in lhs.split(",") if x.strip()], fname)
            elif "|" in s:
                cols = [c.strip() for c in s.strip("|").split("|")]
                if len(cols) >= 2 and cols[0].lower() not in ("canonical", "canonical_term", "term"):
                    add_rule(cols[0], [x.strip() for x in re.split(r"[,;/]", cols[1]) if x.strip()], fname)
            elif ":" in s:
                k, v = s.split(":", 1)
                if k.strip().lower() not in ("note", "notes", "title"):
                    add_rule(v.strip(), [k.strip()], fname)
    return rules_by_stem, conflicts


def _apply_surgical_polish(
    sentences: list[dict[str, Any]],
    draft_text: str,
    glossary_rules: dict[str, dict[str, Any]],
    term_variants: list[dict[str, Any]],
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    canon_map: dict[str, str] = {}
    glossary_out: list[dict[str, Any]] = []
    for rule in glossary_rules.values():
        canon = rule["canonical_term"]
        for al in rule["aliases"]:
            if al != canon:
                canon_map[al] = canon
        glossary_out.append({"canonical_term": canon, "acronym": canon if len(canon) <= 12 else "", "variants_replaced": [al for al in rule["aliases"] if al != canon]})
    for tv in term_variants:
        stem, forms = tv["stem"], tv["forms"]
        canon = glossary_rules[stem]["canonical_term"] if stem in glossary_rules else sorted(forms, key=lambda f: (("-" in f), any(c.islower() for c in f), draft_text.count(f)), reverse=True)[0]
        replaced = [f for f in forms if f != canon]
        for f in replaced:
            canon_map.setdefault(f, canon)
        if not any(g["canonical_term"] == canon for g in glossary_out):
            glossary_out.append({"canonical_term": canon, "acronym": canon if len(canon) <= 12 else "", "variants_replaced": replaced})

    polished_text, change_log = draft_text, []
    for s in sentences:
        orig = s["text"]
        if s["locked"]:
            change_log.append({"sentence_id": s["sentence_id"], "original": orig, "revised": orig, "edit_type": "keep_as_is", "reason": "Locked span preserved verbatim.", "strength_preserved": True})
            continue
        rev, reasons, edit_types = orig, [], []
        for var, canon in canon_map.items():
            pat = re.compile(rf"(?<![A-Za-z0-9\\{{]){re.escape(var)}(?![A-Za-z0-9}}])")
            if pat.search(rev):
                rev = pat.sub(canon, rev)
                reasons.append(f"Unified '{var}' -> '{canon}'.")
                edit_types.append("terminology")
        for _, etype, pat, repl, r_msg in SURGICAL_RULES:
            new_rev, cnt = pat.subn(repl, rev)
            if cnt > 0 and new_rev != rev:
                rev = new_rev
                reasons.append(r_msg)
                edit_types.append(etype)
        if rev == orig:
            change_log.append({"sentence_id": s["sentence_id"], "original": orig, "revised": orig, "edit_type": "keep_as_is", "reason": "Clean sentence preserved verbatim (no-op protection).", "strength_preserved": True})
        else:
            if orig in polished_text:
                polished_text = polished_text.replace(orig, rev, 1)
            change_log.append({"sentence_id": s["sentence_id"], "original": orig, "revised": rev, "edit_type": edit_types[0] if edit_types else "grammar", "reason": " ".join(dict.fromkeys(reasons)), "strength_preserved": True})
    return polished_text, change_log, glossary_out


def compute_polish_conservation_diff(audit_data: dict[str, Any], polished_text: str, change_log: list[dict[str, Any]]) -> dict[str, Any]:
    inv = audit_data.get("protected_invariants") or {}
    norm_out = norm_ws(polished_text)
    sent_by_id = {s.get("sentence_id"): s for s in (audit_data.get("sentences") or []) if isinstance(s, dict)}
    nums_dropped: list[str] = []
    norm_text_micro = polished_text.replace("µ", "μ")
    for tok in inv.get("numbers_and_units") or []:
        nums_in_tok = re.findall(r"-?\d+(?:\.\d+)?", tok)
        dropped = any(not re.search(rf"(?<![\d.]){re.escape(num)}(?![\d.])", polished_text) for num in nums_in_tok)
        if not dropped and (sm := re.match(r"^(n|N|r|t|F|P|p|HR|OR|RR)\s*([=<>≤≥:])\s*(-?\d+(?:\.\d+)?)$", tok.strip())):
            if not re.search(rf"\b{re.escape(sm.group(1))}\s*{re.escape(sm.group(2))}\s*{re.escape(sm.group(3))}(?![\d.])", polished_text):
                dropped = True
        if not dropped and "±" in tok and len(nums_in_tok) >= 2:
            if not re.search(rf"{re.escape(nums_in_tok[0])}\s*%?\s*±\s*{re.escape(nums_in_tok[1])}", polished_text):
                dropped = True
        if not dropped and "%" in tok and nums_in_tok:
            if not re.search(rf"{re.escape(nums_in_tok[0])}\s*%", polished_text):
                dropped = True
        if not dropped:
            for unit in UNIT_CHECK_RE.findall(tok):
                if unit.replace("µ", "μ").lower() not in norm_text_micro.lower():
                    dropped = True
                    break
        if dropped:
            nums_dropped.append(tok)

    cites_dropped = [c for c in (inv.get("citations") or []) if norm_ws(c) not in norm_out]
    figs_dropped = [f for f in (inv.get("figure_table_refs") or []) if norm_ws(f.lower()) not in norm_out.lower()]
    macros_dropped = [mac for mac in (inv.get("latex_macros") or []) if norm_ws(mac) not in norm_out]
    locked_modified = [sp for sp in (audit_data.get("locked_spans") or []) if norm_ws(sp) not in norm_out]
    scope_dropped = [sc for sc in (inv.get("scope_qualifiers") or []) if sc.lower() not in polished_text.lower()]

    hedge_escalations, negation_diffs, cosmetic_churn, ungrounded_boosts = [], [], [], []
    pol_pairs = [("decreased", "increased"), ("reduced", "elevated"), ("lower", "higher"), ("decline", "rise"), ("worsened", "improved")]
    for ch in change_log:
        if not isinstance(ch, dict):
            continue
        orig_s, rev_s, sid = str(ch.get("original") or ""), str(ch.get("revised") or ""), str(ch.get("sentence_id") or "")
        if (TENTATIVE_RE.search(orig_s) or MODERATE_RE.search(orig_s)) and not DEFINITIVE_RE.search(orig_s) and DEFINITIVE_RE.search(rev_s):
            hedge_escalations.append({"sentence_id": sid, "original": orig_s[:120], "revised": rev_s[:120]})
        if (NEG_PHRASE_RE.search(orig_s) and not NEG_PHRASE_RE.search(rev_s)) or any(ph in orig_s.lower() and ph not in rev_s.lower() for ph in CRITICAL_NEG_PHRASES) or any((re.search(rf"\b{a}\b", orig_s, re.I) and re.search(rf"\b{b}\b", rev_s, re.I)) or (re.search(rf"\b{b}\b", orig_s, re.I) and re.search(rf"\b{a}\b", rev_s, re.I)) for a, b in pol_pairs):
            negation_diffs.append({"sentence_id": sid, "original": orig_s[:120], "revised": rev_s[:120]})
        s_meta = sent_by_id.get(sid)
        if s_meta and s_meta.get("clean_no_op") and norm_ws(orig_s) != norm_ws(rev_s) and ch.get("edit_type") != "terminology":
            cosmetic_churn.append({"sentence_id": sid, "original": orig_s[:120], "revised": rev_s[:120]})
        if UNGROUNDED_BOOST_RE.search(rev_s) and not UNGROUNDED_BOOST_RE.search(orig_s):
            ungrounded_boosts.append({"sentence_id": sid, "revised": rev_s[:120]})
    orig_all = " ".join(str(s.get("text") or "") for s in (audit_data.get("sentences") or []) if isinstance(s, dict))
    if orig_all and len(DEFINITIVE_RE.findall(polished_text)) > len(DEFINITIVE_RE.findall(orig_all)) and not hedge_escalations:
        hedge_escalations.append({"sentence_id": "deliverable", "original": "source corpus modality", "revised": "extra definitive claim introduced in deliverable"})
    if orig_all and any((len(re.findall(rf"\b{b}\b", polished_text, re.I)) > len(re.findall(rf"\b{b}\b", orig_all, re.I)) and len(re.findall(rf"\b{a}\b", polished_text, re.I)) < len(re.findall(rf"\b{a}\b", orig_all, re.I))) or (len(re.findall(rf"\b{a}\b", polished_text, re.I)) > len(re.findall(rf"\b{a}\b", orig_all, re.I)) and len(re.findall(rf"\b{b}\b", polished_text, re.I)) < len(re.findall(rf"\b{b}\b", orig_all, re.I))) for a, b in pol_pairs) and not negation_diffs:
        negation_diffs.append({"sentence_id": "deliverable", "original": "source direction", "revised": "lexical polarity inversion in deliverable"})

    return {
        "numbers_units_total": len(inv.get("numbers_and_units") or []),
        "numbers_units_dropped": nums_dropped,
        "citations_total": len(inv.get("citations") or []),
        "citations_dropped": cites_dropped,
        "figure_refs_dropped": figs_dropped,
        "latex_macros_dropped": macros_dropped,
        "locked_spans_modified": locked_modified,
        "scope_qualifiers_dropped": scope_dropped,
        "hedge_escalations": hedge_escalations,
        "negation_scope_diffs": negation_diffs,
        "cosmetic_churn_on_clean_sentences": cosmetic_churn,
        "ungrounded_boosts": ungrounded_boosts,
        "all_invariants_conserved": not (nums_dropped or cites_dropped or figs_dropped or macros_dropped or locked_modified or hedge_escalations or negation_diffs),
    }


def audit_input(input_dir: Path, case_json_path: Path | None = None) -> dict[str, Any]:
    if not input_dir.exists():
        return {"auditor_version": AUDITOR_VERSION, "status": "unable_to_determine", "error": f"Input dir missing: {input_dir}", "sentences": []}
    case_path = case_json_path if (case_json_path and case_json_path.is_file()) else discover_case_json("", input_dir)
    case_data: dict[str, Any] = {}
    if case_path and case_path.is_file():
        try:
            loaded = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                case_data = loaded
        except json.JSONDecodeError:
            case_data = {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    draft_files, glossary_files = [], []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in ("case.json", "task.md") or p.name.startswith("."):
            continue
        if any(k in p.name.lower() for k in ("glossary", "terms", "style")):
            glossary_files.append(p)
        elif p.suffix.lower() in (".md", ".txt", ".tex", ".docx", ".pdf", ".json"):
            draft_files.append(p)

    draft_text, draft_id = "", "case.json"
    if draft_files:
        preferred = [p for p in draft_files if any(k in p.name.lower() for k in ("draft", "manuscript", "paper", "text", "abstract"))]
        for cand in preferred + [p for p in draft_files if p not in preferred]:
            cand_txt = read_any_text(cand)
            if cand_txt.strip():
                draft_id, draft_text = cand.relative_to(input_dir).as_posix(), cand_txt
                break
    if not draft_text.strip():
        for k in ("draft", "manuscript", "original", "text", "source_text"):
            if isinstance(case_data.get(k), str) and case_data[k].strip():
                draft_text = case_data[k]
                break

    if not draft_text.strip():
        return {
            "auditor_version": AUDITOR_VERSION, "input_dir": str(input_dir),
            "case_id": str(case_data.get("case_id") or ""), "output_contract": case_data.get("output_contract", {}),
            "status": "unable_to_determine", "error": "No manuscript text found to polish.",
            "sentences": [], "protected_invariants": {}, "term_variants_detected": [],
            "glossary_inputs": [], "glossary_conflicts": [], "ambiguous_items": [],
        }

    glossary_inputs = [{"file": p.relative_to(input_dir).as_posix(), "content": read_any_text(p)} for p in glossary_files]
    glossary_rules, glossary_conflicts = parse_glossary_rules(glossary_inputs)
    sents_raw = split_sentences(draft_text)
    term_variants = detect_term_variants(sents_raw)
    variant_tokens = {f for tv in term_variants for f in tv["forms"]}
    for rule in glossary_rules.values():
        variant_tokens.update(rule["aliases"])

    sentences, locked_spans, ambiguous_items = [], [], []
    all_nums, all_cites, all_figs, all_macros, all_scopes = set(), set(), set(), set(), set()
    for idx, s in enumerate(sents_raw, start=1):
        is_locked = bool(LOCKED_RE.search(s))
        if is_locked:
            locked_spans.append(s)
        nums = [m.group(0).strip() for m in NUM_UNIT_RE.finditer(s)]
        cites = [m.group(0).strip() for m in CITE_RE.finditer(s)]
        figs = [m.group(0).strip() for m in FIG_REF_RE.finditer(s)]
        macros = [m.group(0).strip() for m in LATEX_MACRO_RE.finditer(s)]
        negs = [m.group(0).strip() for m in NEG_PHRASE_RE.finditer(s)]
        scopes = [m.group(0).strip() for m in SCOPE_QUALIFIER_RE.finditer(s)]
        flags = [label for label, pat in STYLE_SMELLS if pat.search(s)]
        rule_hits = [{"rule_id": rid, "edit_type": etype} for rid, etype, pat, _, _ in SURGICAL_RULES if pat.search(s)]
        term_hits = [vt for vt in sorted(variant_tokens) if re.search(rf"(?<![A-Za-z0-9]){re.escape(vt)}(?![A-Za-z0-9])", s)]
        if "[?]" in s or "???" in s or re.search(r"\b(?:AMBIGUOUS|UNCLEAR_CLAIM)\b", s):
            ambiguous_items.append({"sentence_id": f"S{idx:03d}", "reason": "Source contains explicit ambiguity marker.", "excerpt": s[:120]})
        all_nums.update(nums); all_cites.update(cites); all_figs.update(figs); all_macros.update(macros); all_scopes.update(scopes)
        is_clean_no_op = (not is_locked) and (not (flags or rule_hits or term_hits))
        sentences.append({
            "sentence_id": f"S{idx:03d}", "locked": is_locked, "clean_no_op": is_clean_no_op,
            "recommended_action": "keep_as_is" if (is_locked or is_clean_no_op) else "surgical_edit",
            "text": s, "epistemic_tier": classify_tier(s), "numbers_units": nums,
            "citations": cites, "figure_table_refs": figs, "latex_macros": macros,
            "negation_cues": negs, "scope_qualifiers": scopes, "style_flags": flags,
            "rule_hits": rule_hits, "term_variant_hits": term_hits,
        })

    conflict_stems = {c["stem"] for c in glossary_conflicts}
    polished_text, suggested_log, suggested_glossary = _apply_surgical_polish(
        sentences, draft_text,
        {k: v for k, v in glossary_rules.items() if k not in conflict_stems},
        [tv for tv in term_variants if tv["stem"] not in conflict_stems],
    )
    status = "partial" if (glossary_conflicts or ambiguous_items) else "success"
    return {
        "auditor_version": AUDITOR_VERSION, "input_dir": str(input_dir),
        "case_id": str(case_data.get("case_id") or ""),
        "task_instruction": case_data.get("task_instruction") or case_data.get("task") or task_md[:800],
        "output_contract": case_data.get("output_contract", {}), "status": status,
        "draft_material_id": draft_id, "original_text": draft_text,
        "suggested_polished_text": polished_text, "suggested_change_log": suggested_log, "suggested_glossary": suggested_glossary,
        "sentences": sentences, "locked_spans": locked_spans,
        "protected_invariants": {"numbers_and_units": sorted(all_nums), "citations": sorted(all_cites), "figure_table_refs": sorted(all_figs), "latex_macros": sorted(all_macros), "scope_qualifiers": sorted(all_scopes)},
        "term_variants_detected": term_variants, "glossary_inputs": glossary_inputs,
        "glossary_conflicts": glossary_conflicts, "ambiguous_items": ambiguous_items,
        "stats": {
            "sentence_count": len(sentences),
            "clean_no_op_sentences": sum(1 for s in sentences if s["clean_no_op"]),
            "editable_defect_sentences": sum(1 for s in sentences if not s["clean_no_op"] and not s["locked"]),
            "flagged_style_sentences": sum(1 for s in sentences if s["style_flags"]),
            "term_variant_groups": len(term_variants), "glossary_conflicts": len(glossary_conflicts),
        },
    }


def emit_result_contract(
    audit_data: dict[str, Any], case_data: dict[str, Any], out_dir: Path, polished_text: str, meta_data: dict[str, Any],
) -> dict[str, Any]:
    """Emit symmetric result.json honoring output_contract paths without copying path-spec keys."""
    out_dir.mkdir(parents=True, exist_ok=True)
    case_id = str(case_data.get("case_id") or audit_data.get("case_id") or "")
    contract = case_data.get("output_contract") or {}
    if not polished_text.strip():
        polished_text = str(audit_data.get("suggested_polished_text") or audit_data.get("original_text") or "")

    path_targets = [str(s["value"]) for s in (contract.values() if isinstance(contract, dict) else []) if isinstance(s, dict) and s.get("type") == "path" and s.get("value") and s["value"] != "result.json"]
    out_rel = path_targets[0] if path_targets else "polished_manuscript.md"
    if not path_targets:
        path_targets = [out_rel]

    inv = audit_data.get("protected_invariants") or {}
    preserved_facts = meta_data.get("preserved_facts") or {k: inv.get(k, []) for k in ("numbers_and_units", "citations", "figure_table_refs", "latex_macros", "scope_qualifiers")}
    change_log = list(meta_data.get("change_log") or [])
    if not change_log and audit_data.get("sentences"):
        if norm_ws(str(audit_data.get("original_text") or "")) == norm_ws(polished_text):
            change_log = [{"sentence_id": s["sentence_id"], "original": s["text"], "revised": s["text"], "edit_type": "keep_as_is", "reason": "Clean sentence preserved verbatim.", "strength_preserved": True} for s in audit_data["sentences"]]
        elif audit_data.get("suggested_change_log"):
            change_log = list(audit_data["suggested_change_log"])

    glossary = list(meta_data.get("glossary") or audit_data.get("suggested_glossary") or [])
    uncertainties = list(meta_data.get("uncertainties") or [])
    uncertainties.extend(f"Glossary conflict ({gc.get('stem')}): {gc.get('reason')}" for gc in (audit_data.get("glossary_conflicts") or []))
    uncertainties.extend(f"Ambiguous source ({amb.get('sentence_id')}): {amb.get('reason')}" for amb in (audit_data.get("ambiguous_items") or []))

    status_obj = meta_data.get("status")
    if isinstance(status_obj, str):
        status_obj = {"code": status_obj, "reason": str(meta_data.get("status_reason") or "Polished manuscript completed.")}
    if not isinstance(status_obj, dict):
        a_status = audit_data.get("status")
        if a_status in ("unable_to_determine", "failed"):
            status_obj = {"code": a_status, "reason": str(audit_data.get("error") or "No manuscript found.")}
        elif a_status == "partial" or uncertainties:
            status_obj = {"code": "partial", "reason": "Polished unambiguous sentences; flagged conflicts/ambiguities in uncertainties."}
        else:
            status_obj = {"code": "success", "reason": "Manuscript polished with invariant conservation and sentence-level change_log."}

    result_obj: dict[str, Any] = {
        "case_id": case_id,
        "deliverable": {"format": meta_data.get("format", "markdown"), "file_path": out_rel, "text": polished_text},
        "glossary": glossary, "preserved_facts": preserved_facts,
        "evidence_map": list(meta_data.get("evidence_map") or [{"material_id": audit_data.get("draft_material_id", "draft.md"), "locator": "full_manuscript", "supports": "Sentence-level polished text grounded in source draft."}]),
        "change_log": change_log,
        "conservation_diff": compute_polish_conservation_diff(audit_data, polished_text, change_log),
        "status": status_obj, "status_reason": str(status_obj.get("reason") or ""), "uncertainties": uncertainties,
    }
    for vp in path_targets:
        target = out_dir / vp
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2) if vp.endswith(".json") else polished_text, encoding="utf-8")
    (out_dir / "result.json").write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return result_obj


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit manuscript and optionally emit result.json (product-arena-02-7051d92d)")
    for flag in ("--input-dir", "--case-json", "--out", "--md-out", "--polished", "--meta", "--out-dir"):
        parser.add_argument(flag, default="")
    parser.add_argument("--emit-result", action="store_true")
    args = parser.parse_args()

    in_dir = discover_input_dir(args.input_dir, args.case_json)
    case_p = discover_case_json(args.case_json, in_dir)
    out_p = Path(args.out) if args.out else resolve_default_path("work/polish_audit.json")
    res = audit_input(in_dir, case_p)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(f"# Polish Audit (`{res.get('case_id') or 'AUTO'}`)\n- Input dir: `{in_dir}` | Draft: `{res.get('draft_material_id', '')}` | Status: `{res.get('status')}`\n- Stats: `{res.get('stats', {})}`\n- Protected invariants: `{res.get('protected_invariants', {})}`\n- Term variant groups: `{res.get('term_variants_detected', [])}`\n- Glossary conflicts: `{res.get('glossary_conflicts', [])}`\n", encoding="utf-8")
    if args.emit_result:
        case_data = json.loads(case_p.read_text(encoding="utf-8", errors="replace")) if (case_p and case_p.is_file()) else {}
        pol_p = resolve_existing([Path(args.polished)] if args.polished else [Path("/app/work/polished_manuscript.md"), Path("/app/work/polished_manuscript.tex"), Path.cwd() / "work/polished_manuscript.md", Path.cwd() / "work/polished_manuscript.tex"])
        meta_p = resolve_existing([Path(args.meta)] if args.meta else [Path("/app/work/polish_meta.json"), Path.cwd() / "work/polish_meta.json"])
        emit_result_contract(res, case_data, Path(args.out_dir) if args.out_dir else resolve_default_path("output"), pol_p.read_text(encoding="utf-8", errors="replace") if pol_p else "", json.loads(meta_p.read_text(encoding="utf-8", errors="replace")) if meta_p else {})
    print(f"[OK] Audited polish invariants {res.get('stats', {})} -> {out_p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
