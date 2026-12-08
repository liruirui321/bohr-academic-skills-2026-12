#!/usr/bin/env python3
"""
V2.1.0 Zero-dependency sentence-level polish auditor & surgical preprocessor
for product-arena-02-7051d92d (Writing 02: Academic Language Polishing).
- Auto-discovers input dir (--input-dir -> /input -> /app/input -> ./input -> cwd)
- Tolerates missing case.json and varied filenames (.md, .txt, .tex, .docx, .pdf, .json)
- Extracts protected invariants per sentence (numbers/units/intervals/stats, citations,
  LaTeX macros, figure/table refs, negation phrases & scope triggers, scope qualifiers,
  epistemic tier, locked spans), term/acronym variants, and grammar/redundancy/collocation/style issues.
- Protects already-clean sentences via accurate-draft no-op tagging (clean_no_op=True)
  and detects conflicting glossary rules without deadlocking.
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

AUDITOR_VERSION = "2.1.0"

NUM_UNIT_RE = re.compile(
    r"(?:\d+(?:\.\d+)?%\s*CI(?:\s*:\s*-?\d+(?:\.\d+)?\s*(?:[-–,]|to)\s*-?\d+(?:\.\d+)?|\s*\[\s*-?\d+(?:\.\d+)?\s*(?:[-–,]|to)\s*-?\d+(?:\.\d+)?\s*\]|\s*\(\s*-?\d+(?:\.\d+)?\s*(?:[-–,]|to)\s*-?\d+(?:\.\d+)?\s*\)|\s+-?\d+(?:\.\d+)?\s*(?:[-–,]|to)\s*-?\d+(?:\.\d+)?)|"
    r"(?:HR|OR|RR|SD|SEM|CI|IQR|F\([^)]+\)|t|χ2|R2|R²|n|N|r|P|p)\s*[=<>≤≥:]\s*-?\d+(?:\.\d+)?(?:\s*(?:[-–]|to)\s*-?\d+(?:\.\d+)?)?|"
    r"-?\d+(?:\.\d+)?\s*%?\s*±\s*-?\d+(?:\.\d+)?(?:\s*(?:%|‰|mg/dL|mg/kg|mg/mL|mmol/L|µg/mL|μg/mL|mg|g|kg|µg|μg|mL|L|mm|cm|nm|µm|μm|°C|K|kPa|MPa|eV|Hz|ms|s|min|h|days?|weeks?|months?|years?))?|"
    r"-?\d+(?:\.\d+)?(?:\s*(?:[-–]|to|and)\s*-?\d+(?:\.\d+)?)?\s*(?:%|‰|mg/dL|mg/kg|mg/mL|mmol/L|µg/mL|μg/mL|mg|g|kg|µg|μg|mL|L|mm|cm|nm|µm|μm|kDa|kPa|MPa|GPa|eV|kHz|MHz|GHz|Hz|mV|mA|°C|h|min|ms|s|days?|weeks?|months?|years?|patients|subjects|participants|cases|samples|例))",
    re.IGNORECASE,
)
CITE_RE = re.compile(r"(?:\[\s*\d+(?:\s*[-–,，]\s*\d+)*\s*\]|\([A-Z][A-Za-z\-']+[^)]{0,40},\s*\d{4}[a-z]?\)|\\cite[a-z]*\{[^}]+\})")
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
SCOPE_QUALIFIER_RE = re.compile(
    r"\b(?:preliminary|exploratory|pilot|post\s+hoc|retrospective|observational|in\s+vitro|in\s+vivo|ex\s+vivo|"
    r"subgroup|fasting\s+conditions|small\s+sample|single[- ]center|limited\s+to|restricted\s+to)\b|"
    r"初步|探索性|回顾性|亚组|体外|体内|小样本|单中心|仅限",
    re.IGNORECASE,
)

TENTATIVE_RE = re.compile(r"\b(?:may|might|could|suggests?|appears?\s+to|preliminary|exploratory|pilot|potentially|possibly)\b|可能|提示|初步|探索性|预实验", re.IGNORECASE)
MODERATE_RE = re.compile(r"\b(?:indicates?|associated\s+with|supports?|correlat(?:es?|ed|ion|ional)?(?:\s+with)?|observational|points?\s+to)\b|表明|相关|支持", re.IGNORECASE)
DEFINITIVE_RE = re.compile(r"\b(?:proves?|demonstrates?|confirms?|establishes?|causes?|causally|undeniably|definitively)\b|证明|证实|确证|必然导致|导致", re.IGNORECASE)

STYLE_SMELLS = [
    ("hype", re.compile(r"\b(?:groundbreaking|revolutionary|paradigm[- ]shift|perfectly\s+solves?|first\s+ever|unprecedented)\b|首次完美解决|颠覆性", re.IGNORECASE)),
    ("chinglish", re.compile(r"\b(?:with\s+the\s+rapid\s+development\s+of|there\s+are\s+many\s+factors|have\s+a\s+great\s+significance|more\s+and\s+more)\b|随着[^。；\n]{2,15}快速发展", re.IGNORECASE)),
    ("ai_tell", re.compile(r"(?:不是[^。；\n]{1,20}而是|综上所述[^。；\n]{0,15}重要意义|\bit\s+is\s+worth\s+noting\s+that\b|\bin\s+a\s+word\b)", re.IGNORECASE)),
]

# Surgical, meaning-preserving deterministic polish rules: (rule_id, edit_type, regex, replacement, reason)
SURGICAL_RULES: list[tuple[str, str, re.Pattern[str], str, str]] = [
    ("G_IT_HAVE", "grammar", re.compile(r"\bit have\b"), "it has", "Fixed third-person singular agreement ('it have' -> 'it has')."),
    ("G_PLURAL_SHOWS", "grammar", re.compile(r"\b(results|findings|data|experiments|analyses)\s+shows\b", re.I), r"\1 show", "Fixed plural subject-verb agreement ('shows' -> 'show')."),
    ("G_SING_DEMONSTRATE", "grammar", re.compile(r"\b([Tt]his|[Tt]he)\s+(study|result|analysis|method|model)\s+demonstrate\b"), r"\1 \2 demonstrates", "Fixed singular subject-verb agreement."),
    ("G_PLURAL_WAS", "grammar", re.compile(r"\b(patients|samples|subjects|mice|cells)\s+was\b", re.I), r"\1 were", "Fixed plural subject-verb agreement ('was' -> 'were')."),
    ("G_AN_TO_A", "grammar", re.compile(r"\b([Aa])n\s+(unique|uniform|unit|useful|universal)\b"), r"\1 \2", "Fixed indefinite article before consonant-glide sound."),
    ("G_A_TO_AN", "grammar", re.compile(r"\b([Aa])\s+(effective|efficient|important|elevated|improved|observed|unusual|optimal)\b"), r"\1n \2", "Fixed indefinite article before vowel sound."),
    ("G_DESPITE_OF", "grammar", re.compile(r"\b([Dd])espite\s+of\b"), r"\1espite", "Removed redundant 'of' after 'despite'."),
    ("G_COMPRISES_OF", "grammar", re.compile(r"\bcomprises\s+of\b", re.I), "comprises", "Removed redundant 'of' after 'comprises'."),
    ("G_DISCUSS_ABOUT", "grammar", re.compile(r"\bdiscuss\s+about\b", re.I), "discuss", "Removed redundant preposition after transitive verb 'discuss'."),
    ("G_EMPHASIZE_ON", "grammar", re.compile(r"\bemphasize\s+on\b", re.I), "emphasize", "Removed redundant preposition after transitive verb 'emphasize'."),
    ("G_BETWEEN_TO", "grammar", re.compile(r"\bbetween\s+([A-Za-z0-9.\-]+)\s+to\s+([A-Za-z0-9.\-]+)\b"), r"between \1 and \2", "Fixed correlative preposition ('between X and Y')."),
    ("G_HAS_BEEN_SHOWED", "grammar", re.compile(r"\bhas\s+been\s+showed\b", re.I), "has been shown", "Fixed irregular past participle ('showed' -> 'shown')."),
    ("G_WERE_MEASURE", "grammar", re.compile(r"\b(was|were)\s+measure\b", re.I), r"\1 measured", "Fixed passive participle ('measure' -> 'measured')."),
    ("R_DUE_TO_FACT", "syntax", re.compile(r"\bdue\s+to\s+the\s+fact\s+that\b", re.I), "because", "Removed wordy phrasing ('due to the fact that' -> 'because')."),
    ("R_IN_ORDER_TO_CAP", "syntax", re.compile(r"\bIn\s+order\s+to\s+"), "To ", "Tightened redundant infinitive opener ('In order to' -> 'To')."),
    ("R_IN_ORDER_TO", "syntax", re.compile(r"\bin\s+order\s+to\s+"), "to ", "Removed redundant 'in order' before infinitive."),
    ("R_AT_THIS_POINT", "syntax", re.compile(r"\bat\s+this\s+point\s+in\s+time\b", re.I), "currently", "Replaced wordy temporal phrase with 'currently'."),
    ("R_FOR_PURPOSE_OF", "syntax", re.compile(r"\bfor\s+the\s+purpose\s+of\b", re.I), "for", "Tightened 'for the purpose of' -> 'for'."),
    ("R_RETURN_BACK", "syntax", re.compile(r"\breturn\s+back\b", re.I), "return", "Removed pleonasm ('return back' -> 'return')."),
    ("R_COLLABORATE_TOGETHER", "syntax", re.compile(r"\bcollaborate\s+together\b", re.I), "collaborate", "Removed pleonasm ('collaborate together' -> 'collaborate')."),
    ("C_DO_EXPERIMENT", "register_and_style", re.compile(r"\bdo\s+an\s+experiment\b", re.I), "conduct an experiment", "Replaced informal collocation with academic verb 'conduct'."),
    ("C_MAKE_RESEARCH", "register_and_style", re.compile(r"\bmake\s+a\s+research\b", re.I), "conduct research", "Fixed non-idiomatic collocation ('make a research' -> 'conduct research')."),
    ("C_HAVE_GREAT_SIG", "chinglish_fix", re.compile(r"\bhave\s+a\s+great\s+significance\b", re.I), "hold substantial significance", "Replaced Chinglish phrase with academic collocation."),
    ("C_GIVE_BETTER_PERF", "chinglish_fix", re.compile(r"\bgive\s+a\s+better\s+performance\b", re.I), "achieve higher performance", "Replaced Chinglish collocation without altering factual scope."),
    ("C_MORE_AND_MORE", "chinglish_fix", re.compile(r"\bmore\s+and\s+more\s+([a-z]+)\b", re.I), r"increasingly \1", "Replaced informal 'more and more' with 'increasingly'."),
    ("C_WITH_RAPID_DEV", "chinglish_fix", re.compile(r"^With\s+the\s+rapid\s+development\s+of\s+([^,]+),\s*", re.I), r"Advances in \1 have prompted ", "Removed Chinglish cliché opener while keeping topic."),
    ("A_WORTH_NOTING", "register_and_style", re.compile(r"\bIt\s+is\s+worth\s+noting\s+that\s+([A-Za-z])"), lambda m: m.group(1).upper(), "Removed AI-tell filler ('It is worth noting that')."),
]


def resolve_input_dir(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if p.exists():
            return p
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir() and any(cand.iterdir()):
            return cand
    if (Path.cwd() / "case.json").exists():
        return Path.cwd()
    return Path(explicit) if explicit else (Path.cwd() / "__no_input__")


def resolve_default_out(subpath: str) -> Path:
    if Path("/app").exists():
        return Path("/app") / subpath
    return Path.cwd() / subpath


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_docx(path: Path) -> str:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    parts: list[str] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" in zf.namelist():
                root = ET.fromstring(zf.read("word/document.xml"))
                for p in root.findall(f".//{w_ns}p"):
                    txt = "".join((t.text or "") for t in p.findall(f".//{w_ns}t")).strip()
                    if txt:
                        parts.append(txt)
    except (OSError, zipfile.BadZipFile, ET.ParseError):
        return ""
    return "\n\n".join(parts)


def read_pdf(path: Path) -> str:
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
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
    streams = re.findall(rb"stream\r?\n(.*?)(?:\r?\n)?endstream", raw, re.DOTALL)
    out: list[str] = []
    for st in streams:
        data = st
        try:
            data = zlib.decompress(st)
        except zlib.error:
            pass
        lits = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", data)
        if lits:
            out.append(" ".join(x.decode("latin-1", errors="replace").replace("\\(", "(").replace("\\)", ")") for x in lits))
    return "\n".join(out)


def read_any_text(path: Path) -> str:
    suf = path.suffix.lower()
    if suf == ".docx":
        return read_docx(path)
    if suf == ".pdf":
        return read_pdf(path)
    return path.read_text(encoding="utf-8", errors="replace")


def split_sentences(text: str) -> list[str]:
    safe = text
    for abbr in ("et al.", "Fig.", "Figs.", "Tab.", "Tabs.", "Eq.", "Eqs.", "Ref.", "Sec.", "Vol.", "pp.", "Dr.", "Prof.", "vs.", "approx.", "ca.", "etc.", "e.g.", "i.e."):
        safe = safe.replace(abbr, abbr.replace(".", "<DOT>"))
    chunks = re.split(r"(?<=[。！？!?\.])\s+|\n+", safe)
    return [c.replace("<DOT>", ".").strip() for c in chunks if c and c.strip()]


def classify_tier(sent: str) -> str:
    if TENTATIVE_RE.search(sent):
        return "tentative"
    if DEFINITIVE_RE.search(sent):
        return "definitive"
    if MODERATE_RE.search(sent):
        return "moderate"
    return "neutral"


def detect_term_variants(text: str, sentences: list[str] | None = None) -> list[dict[str, Any]]:
    sents = sentences if sentences is not None else split_sentences(text)
    mid_buckets: dict[str, set[str]] = {}
    init_buckets: dict[str, set[str]] = {}
    for sent in sents:
        for m in re.finditer(r"\b[A-Za-z][A-Za-z0-9\-]{2,}\b", sent):
            tok = m.group(0)
            if "-" not in tok and not any(c.isupper() for c in tok[1:]):
                continue
            stem = re.sub(r"[-_]", "", tok).lower()
            prefix = sent[: m.start()]
            is_sent_initial = not re.search(r"[A-Za-z0-9]", prefix)
            has_internal_cap = any(c.isupper() for c in tok[1:])
            if is_sent_initial and tok[0].isupper() and not has_internal_cap:
                init_buckets.setdefault(stem, set()).add(tok)
            else:
                mid_buckets.setdefault(stem, set()).add(tok)

    out: list[dict[str, Any]] = []
    all_stems = sorted(set(mid_buckets) | set(init_buckets))
    for stem in all_stems:
        m_forms = set(mid_buckets.get(stem, set()))
        i_forms = set(init_buckets.get(stem, set()))
        # Filter out pure sentence-initial capitalizations whose lowercased form matches an existing form
        kept_init = {
            f for f in i_forms
            if (f[0].lower() + f[1:]) not in (m_forms | i_forms)
        }
        forms = m_forms | kept_init
        if len(forms) > 1:
            out.append({"stem": stem, "forms": sorted(forms)})
    return out


def parse_glossary_rules(glossary_inputs: list[dict[str, str]]) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Parse structured or text glossaries and detect conflicting canonical mappings."""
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
                conflicts.append({
                    "stem": stem,
                    "canonical_options": sorted({prev["canonical_term"], canon}),
                    "sources": [prev["source"], source],
                    "reason": f"Conflicting canonical forms for '{stem}': {prev['canonical_term']!r} vs {canon!r}",
                })
            else:
                prev["aliases"] = sorted(set(prev["aliases"]) | set(aliases))
        else:
            rules_by_stem[stem] = {"canonical_term": canon, "aliases": sorted(set(aliases)), "source": source}

    for g in glossary_inputs:
        fname = g["file"]
        content = g["content"]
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
                        canon = str(item.get("canonical_term") or item.get("canonical") or "")
                        als = [str(a) for a in (item.get("aliases") or item.get("variants") or []) if a]
                        add_rule(canon, als, fname)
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
                    als = [x.strip() for x in re.split(r"[,;/]", cols[1]) if x.strip()]
                    add_rule(cols[0], als, fname)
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
    """Deterministically polish sentences with genuine defects while leaving clean/locked sentences verbatim."""
    # Choose canonical form for each detected term variant group: prefer explicit glossary rule, else mixed-case hyphenated
    canon_map: dict[str, str] = {}
    glossary_out: list[dict[str, Any]] = []
    for stem, rule in glossary_rules.items():
        canon = rule["canonical_term"]
        for al in rule["aliases"]:
            if al != canon:
                canon_map[al] = canon
        glossary_out.append({
            "canonical_term": canon,
            "acronym": canon if len(canon) <= 12 else "",
            "variants_replaced": [al for al in rule["aliases"] if al != canon],
        })

    for tv in term_variants:
        stem = tv["stem"]
        forms = tv["forms"]
        if stem in glossary_rules:
            canon = glossary_rules[stem]["canonical_term"]
        else:
            # Prefer hyphenated form with lowercase suffix (e.g. RNA-seq) or most frequent
            scored = sorted(forms, key=lambda f: (("-" in f), any(c.islower() for c in f), draft_text.count(f)), reverse=True)
            canon = scored[0]
        replaced = [f for f in forms if f != canon]
        for f in replaced:
            canon_map.setdefault(f, canon)
        if not any(g["canonical_term"] == canon for g in glossary_out):
            glossary_out.append({"canonical_term": canon, "acronym": canon if len(canon) <= 12 else "", "variants_replaced": replaced})

    polished_text = draft_text
    change_log: list[dict[str, Any]] = []

    for s in sentences:
        orig = s["text"]
        if s["locked"]:
            change_log.append({
                "sentence_id": s["sentence_id"],
                "original": orig,
                "revised": orig,
                "edit_type": "keep_as_is",
                "reason": "Locked span preserved verbatim.",
                "strength_preserved": True,
            })
            continue

        rev = orig
        reasons: list[str] = []
        edit_types: list[str] = []

        # Apply glossary normalization (only outside citations/LaTeX macros)
        for var, canon in canon_map.items():
            pat = re.compile(rf"(?<![A-Za-z0-9\\{{]){re.escape(var)}(?![A-Za-z0-9}}])")
            if pat.search(rev):
                rev = pat.sub(canon, rev)
                reasons.append(f"Unified term variant '{var}' -> '{canon}'.")
                edit_types.append("terminology")

        # Apply surgical grammar/syntax/collocation rules
        for rule_id, etype, pat, repl, r_msg in SURGICAL_RULES:
            if callable(repl):
                new_rev, cnt = pat.subn(repl, rev)
            else:
                new_rev, cnt = pat.subn(repl, rev)
            if cnt > 0 and new_rev != rev:
                rev = new_rev
                reasons.append(r_msg)
                edit_types.append(etype)

        if rev == orig:
            change_log.append({
                "sentence_id": s["sentence_id"],
                "original": orig,
                "revised": orig,
                "edit_type": "keep_as_is",
                "reason": "Sentence already accurate and academic; preserved verbatim (no-op protection).",
                "strength_preserved": True,
            })
        else:
            if orig in polished_text:
                polished_text = polished_text.replace(orig, rev, 1)
            change_log.append({
                "sentence_id": s["sentence_id"],
                "original": orig,
                "revised": rev,
                "edit_type": edit_types[0] if edit_types else "grammar",
                "reason": " ".join(dict.fromkeys(reasons)),
                "strength_preserved": True,
            })

    return polished_text, change_log, glossary_out


def audit_input(input_dir: Path) -> dict[str, Any]:
    if not input_dir.exists():
        return {"auditor_version": AUDITOR_VERSION, "status": "unable_to_determine", "error": f"Input dir missing: {input_dir}", "sentences": []}

    case_path = input_dir / "case.json"
    case_data: dict[str, Any] = {}
    if case_path.exists():
        try:
            loaded = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                case_data = loaded
        except json.JSONDecodeError:
            case_data = {}

    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    draft_files: list[Path] = []
    glossary_files: list[Path] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name in ("case.json", "task.md") or p.name.startswith("."):
            continue
        nl = p.name.lower()
        if any(k in nl for k in ("glossary", "terms", "style")):
            glossary_files.append(p)
        elif p.suffix.lower() in (".md", ".txt", ".tex", ".docx", ".pdf", ".json"):
            draft_files.append(p)

    draft_text = ""
    draft_id = "case.json"
    if draft_files:
        preferred = [p for p in draft_files if any(k in p.name.lower() for k in ("draft", "manuscript", "paper", "text", "abstract"))]
        chosen = preferred[0] if preferred else draft_files[0]
        draft_id = chosen.relative_to(input_dir).as_posix()
        draft_text = read_any_text(chosen)
        if not draft_text.strip() and len(draft_files) > 1:
            for alt in draft_files:
                cand_txt = read_any_text(alt)
                if cand_txt.strip():
                    draft_id = alt.relative_to(input_dir).as_posix()
                    draft_text = cand_txt
                    break
    if not draft_text.strip():
        for k in ("draft", "manuscript", "original", "text", "source_text"):
            if isinstance(case_data.get(k), str) and case_data[k].strip():
                draft_text = case_data[k]
                break

    if not draft_text.strip():
        return {
            "auditor_version": AUDITOR_VERSION,
            "input_dir": str(input_dir),
            "case_id": str(case_data.get("case_id") or ""),
            "output_contract": case_data.get("output_contract", {}),
            "status": "unable_to_determine",
            "error": "No manuscript text found to polish.",
            "sentences": [],
            "protected_invariants": {},
            "term_variants_detected": [],
            "glossary_inputs": [],
            "glossary_conflicts": [],
            "ambiguous_items": [],
        }

    glossary_inputs = [
        {"file": p.relative_to(input_dir).as_posix(), "content": read_any_text(p)}
        for p in glossary_files
    ]
    glossary_rules, glossary_conflicts = parse_glossary_rules(glossary_inputs)
    sents_raw = split_sentences(draft_text)
    term_variants = detect_term_variants(draft_text, sents_raw)
    variant_tokens = {f for tv in term_variants for f in tv["forms"]}
    for rule in glossary_rules.values():
        variant_tokens.update(rule["aliases"])
    sentences: list[dict[str, Any]] = []
    locked_spans: list[str] = []
    ambiguous_items: list[dict[str, str]] = []
    all_nums: set[str] = set()
    all_cites: set[str] = set()
    all_figs: set[str] = set()
    all_macros: set[str] = set()
    all_scopes: set[str] = set()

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

        all_nums.update(nums)
        all_cites.update(cites)
        all_figs.update(figs)
        all_macros.update(macros)
        all_scopes.update(scopes)

        has_defects = bool(flags or rule_hits or term_hits)
        is_clean_no_op = (not is_locked) and (not has_defects)

        sentences.append(
            {
                "sentence_id": f"S{idx:03d}",
                "locked": is_locked,
                "clean_no_op": is_clean_no_op,
                "recommended_action": "keep_as_is" if (is_locked or is_clean_no_op) else "surgical_edit",
                "text": s,
                "epistemic_tier": classify_tier(s),
                "numbers_units": nums,
                "citations": cites,
                "figure_table_refs": figs,
                "latex_macros": macros,
                "negation_cues": negs,
                "scope_qualifiers": scopes,
                "style_flags": flags,
                "rule_hits": rule_hits,
                "term_variant_hits": term_hits,
            }
        )

    # Suppress term variants that have conflicting glossary rules from automatic replacement
    conflict_stems = {c["stem"] for c in glossary_conflicts}
    safe_rules = {k: v for k, v in glossary_rules.items() if k not in conflict_stems}
    safe_variants = [tv for tv in term_variants if tv["stem"] not in conflict_stems]

    polished_text, suggested_log, suggested_glossary = _apply_surgical_polish(sentences, draft_text, safe_rules, safe_variants)

    status = "partial" if (glossary_conflicts or ambiguous_items) else "success"
    return {
        "auditor_version": AUDITOR_VERSION,
        "input_dir": str(input_dir),
        "case_id": str(case_data.get("case_id") or ""),
        "task_instruction": case_data.get("task_instruction") or case_data.get("task") or task_md[:800],
        "output_contract": case_data.get("output_contract", {}),
        "status": status,
        "draft_material_id": draft_id,
        "original_text": draft_text,
        "suggested_polished_text": polished_text,
        "suggested_change_log": suggested_log,
        "suggested_glossary": suggested_glossary,
        "sentences": sentences,
        "locked_spans": locked_spans,
        "protected_invariants": {
            "numbers_and_units": sorted(all_nums),
            "citations": sorted(all_cites),
            "figure_table_refs": sorted(all_figs),
            "latex_macros": sorted(all_macros),
            "scope_qualifiers": sorted(all_scopes),
        },
        "term_variants_detected": term_variants,
        "glossary_inputs": glossary_inputs,
        "glossary_conflicts": glossary_conflicts,
        "ambiguous_items": ambiguous_items,
        "stats": {
            "sentence_count": len(sentences),
            "clean_no_op_sentences": sum(1 for s in sentences if s["clean_no_op"]),
            "editable_defect_sentences": sum(1 for s in sentences if not s["clean_no_op"] and not s["locked"]),
            "flagged_style_sentences": sum(1 for s in sentences if s["style_flags"]),
            "term_variant_groups": len(term_variants),
            "glossary_conflicts": len(glossary_conflicts),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit manuscript for academic language polishing (product-arena-02-7051d92d)")
    parser.add_argument("--input-dir", default="", help="Input directory (auto-discovers /input, /app/input, input, cwd)")
    parser.add_argument("--out", default="", help="Output JSON path")
    parser.add_argument("--md-out", default="", help="Optional markdown summary path")
    args = parser.parse_args()

    in_dir = resolve_input_dir(args.input_dir or None)
    out_p = Path(args.out) if args.out else resolve_default_out("work/polish_audit.json")

    res = audit_input(in_dir)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            f"# Polish Audit (`{res.get('case_id') or 'AUTO'}`)",
            f"- Input dir: `{in_dir}` | Draft: `{res.get('draft_material_id', '')}` | Status: `{res.get('status')}`",
            f"- Stats: `{res.get('stats', {})}`",
            f"- Protected invariants: `{res.get('protected_invariants', {})}`",
            f"- Term variant groups: `{res.get('term_variants_detected', [])}`",
            f"- Glossary conflicts: `{res.get('glossary_conflicts', [])}`",
        ]
        md_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[OK] Audited polish invariants {res.get('stats', {})} -> {out_p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
