#!/usr/bin/env python3
"""Pytest suite for ai-e194e609: Harbor compliance, hidden-dir fallback, conservation & QA tests."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
EXTRACT = SKILL_DIR / "scripts" / "extract_rewrite_targets.py"
VALIDATE = SKILL_DIR / "scripts" / "validate_rewrite_output.py"

sys.path.insert(0, str(SKILL_DIR / "scripts"))
import extract_rewrite_targets  # noqa: E402
import validate_rewrite_output  # noqa: E402

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def make_docx(path: Path, paragraphs: list[dict], comments: list[tuple[str, str]] | None = None) -> str:
    """Build a minimal valid .docx using stdlib zipfile only."""
    p_xml: list[str] = []
    for p in paragraphs:
        style_xml = f'<w:pPr><w:pStyle w:val="{_esc(p["style"])}"/></w:pPr>' if p.get("style") else ""
        c_id = p.get("comment_id")
        runs_xml = [f'<w:commentRangeStart w:id="{c_id}"/>'] if c_id else []
        for r in p.get("runs", []):
            rpr = f'<w:rPr><w:highlight w:val="{r["highlight"]}"/></w:rPr>' if r.get("highlight") else ""
            runs_xml.append(f'<w:r>{rpr}<w:t xml:space="preserve">{_esc(r["text"])}</w:t></w:r>')
        if c_id:
            runs_xml.append(f'<w:commentRangeEnd w:id="{c_id}"/><w:r><w:commentReference w:id="{c_id}"/></w:r>')
        p_xml.append(f"<w:p>{style_xml}{''.join(runs_xml)}</w:p>")
    doc_xml = f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{W_NS}"><w:body>{"".join(p_xml)}</w:body></w:document>'
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>')
        zf.writestr("word/document.xml", doc_xml)
        if comments:
            c_items = "".join(
                f'<w:comment w:id="{cid}" w:author="Editor"><w:p><w:r><w:t>{_esc(txt)}</w:t></w:r></w:p></w:comment>'
                for cid, txt in comments
            )
            zf.writestr("word/comments.xml", f'<?xml version="1.0" encoding="UTF-8"?><w:comments xmlns:w="{W_NS}">{c_items}</w:comments>')
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_cli(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], cwd=str(cwd) if cwd else None, capture_output=True, text=True, check=False)


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts]
    assert 1 <= len(files) <= 50
    total = 0
    for f in files:
        assert not f.is_symlink()
        assert f.suffix not in (".pyc", ".log", ".pdf", ".docx", ".bak")
        assert f.stat().st_size <= 500 * 1024
        total += f.stat().st_size
        f.read_text(encoding="utf-8")
    assert total <= 2 * 1024 * 1024

    sm = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert 65 <= len(sm.splitlines()) <= 72, f"SKILL.md lines={len(sm.splitlines())}"
    assert len(sm.encode("utf-8")) <= 5300, f"SKILL.md bytes={len(sm.encode('utf-8'))}"
    assert "--input-json /input" not in sm and "--case-json /input" not in sm and "--input-dir /input" not in sm
    fm = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert fm and all(k in fm.group(1) for k in ("name:", "version:", "description:"))
    for ref in ("rewrite-playbook.md", "config-schema.json", "output-schema.json"):
        assert (SKILL_DIR / "references" / ref).is_file()
    for schema in ("config-schema.json", "output-schema.json"):
        json.loads((SKILL_DIR / "references" / schema).read_text(encoding="utf-8"))
    assert (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines() == [
        "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/ai-e194e609"
    ]
    py_lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in (SKILL_DIR / "scripts").glob("*.py"))
    assert py_lines <= 840, f"scripts/*.py total lines={py_lines} > 840"


def test_hidden_only_input_fallback_and_fact_anchors(tmp_path: Path) -> None:
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
    mat = tmp_path / "materials"
    docx_p = mat / "C03_en.docx"
    sha = make_docx(
        docx_p,
        paragraphs=[
            {"style": "Heading1", "text": "1. Introduction", "runs": [{"text": "1. Introduction"}]},
            {"comment_id": "1", "runs": [{"text": "[E01] Our proposed study of 36 EMI sessions (Macaro, 2018) retains [LOCKED]IRB-2026-04[/LOCKED] and cannot be generalized indiscriminately.", "highlight": "yellow"}]},
        ],
        comments=[("1", "E01")],
    )
    (mat / "case.json").write_text(json.dumps({"case_id": "C03", "material": {"path": "C03_en.docx", "sha256": sha}}), encoding="utf-8")

    ext_out = tmp_path / "work" / "targets.json"
    res = run_cli(EXTRACT, ["--out", str(ext_out)], cwd=tmp_path)
    assert res.returncode == 0, res.stderr
    data = json.loads(ext_out.read_text(encoding="utf-8"))
    assert data["status"] == "success" and data["sha256_matched"] is True
    fa = data["targets"][0]["fact_anchors"]
    assert fa["detected_language"] == "en"
    assert "(Macaro, 2018)" in fa["citations"]
    assert "36" in fa["numbers_and_units"]
    assert "IRB-2026-04" in fa["locked_spans"]


def test_honest_status_transitions(tmp_path: Path) -> None:
    miss_json = tmp_path / "miss" / "case.json"
    miss_json.parent.mkdir()
    miss_json.write_text(json.dumps({"case_id": "M1", "material": {"path": "missing.docx"}}), encoding="utf-8")
    assert extract_rewrite_targets.extract(miss_json)["status"] == "failed"

    empty_docx = tmp_path / "empty" / "plain.docx"
    make_docx(empty_docx, paragraphs=[{"runs": [{"text": "Plain context paragraph only."}]}])
    empty_json = tmp_path / "empty" / "case.json"
    empty_json.write_text(json.dumps({"case_id": "M2", "material": {"path": "plain.docx"}}), encoding="utf-8")
    assert extract_rewrite_targets.extract(empty_json)["status"] == "cannot_determine"

    part_docx = tmp_path / "part" / "p.docx"
    make_docx(part_docx, paragraphs=[{"runs": [{"text": "[E01] Proposed 20-sample pilot.", "highlight": "yellow"}]}])
    part_json = tmp_path / "part" / "case.json"
    part_json.write_text(json.dumps({"case_id": "M3", "expected_target_count": 8, "material": {"path": "p.docx"}}), encoding="utf-8")
    assert extract_rewrite_targets.extract(part_json)["status"] == "partial"


def test_validator_conservation_and_negative_qa(tmp_path: Path) -> None:
    m02 = json.loads((SKILL_DIR / "examples" / "m02_synthetic_run_record.json").read_text(encoding="utf-8"))
    valid_out = copy.deepcopy(m02["final_output"])
    out_dir = tmp_path / "output"
    out_dir.mkdir()
    (out_dir / "result.json").write_text(json.dumps(valid_out, ensure_ascii=False), encoding="utf-8")
    assert run_cli(VALIDATE, ["--out-dir", str(out_dir)]).returncode == 0

    # Corrupt case_id & TODO placeholder
    corrupt = copy.deepcopy(valid_out)
    corrupt["case_id"] = "__CORRUPT_CASE_ID__"
    corrupt["status_reason"] = "TODO placeholder"
    assert validate_rewrite_output.validate(corrupt)["valid"] is False

    # Build synthetic extracted anchor to test numeric, citation, [LOCKED], qualifier, and language guards
    ext = {
        "status": "success",
        "targets": [{
            "target_id": "E01",
            "original_paragraph": "Our proposed 36-class EMI study (Macaro, 2018) keeps [LOCKED]IRB-2026-04[/LOCKED] and cannot be generalized indiscriminately.",
            "fact_anchors": {
                "detected_language": "en",
                "numbers_and_units": ["36"],
                "citations": ["(Macaro, 2018)"],
                "locked_spans": ["IRB-2026-04"],
                "epistemic_status_markers": ["proposed"],
                "comparison_negation_markers": ["cannot"],
            },
        }],
    }
    base_item = copy.deepcopy(valid_out)
    base_item["result"]["rewrites"] = [copy.deepcopy(valid_out["result"]["rewrites"][0])]
    base_item["result"]["rewrites"][0]["language"] = "en"
    base_item["result"]["rewrites"][0]["original_excerpt"] = ext["targets"][0]["original_paragraph"]
    base_item["result"]["rewrites"][0]["action"] = "保真改写"
    base_item["result"]["rewrites"][0]["replacement_text"] = (
        "This proposed 36-class EMI study (Macaro, 2018) preserves IRB-2026-04 and cannot be generalized indiscriminately."
    )
    assert validate_rewrite_output.validate(base_item, ext)["valid"] is True

    # Drop [LOCKED] span
    bad_lock = copy.deepcopy(base_item)
    bad_lock["result"]["rewrites"][0]["replacement_text"] = bad_lock["result"]["rewrites"][0]["replacement_text"].replace("IRB-2026-04", "IRB-OTHER")
    assert validate_rewrite_output.validate(bad_lock, ext)["valid"] is False

    # Drop 'indiscriminately' qualifier while keeping negation
    bad_qual = copy.deepcopy(base_item)
    bad_qual["result"]["rewrites"][0]["replacement_text"] = bad_qual["result"]["rewrites"][0]["replacement_text"].replace(" indiscriminately", "")
    assert validate_rewrite_output.validate(bad_qual, ext)["valid"] is False

    # Escalate proposed -> completed
    bad_status = copy.deepcopy(base_item)
    bad_status["result"]["rewrites"][0]["replacement_text"] = (
        "This 36-class EMI study (Macaro, 2018) preserves IRB-2026-04, has been fully validated, and cannot be generalized indiscriminately."
    )
    assert validate_rewrite_output.validate(bad_status, ext)["valid"] is False

    # CJK leak in English target
    bad_lang = copy.deepcopy(base_item)
    bad_lang["result"]["rewrites"][0]["replacement_text"] = "这项拟开展的36节课研究(Macaro, 2018)保留IRB-2026-04且不可随意外推。"
    assert validate_rewrite_output.validate(bad_lang, ext)["valid"] is False

    # Unrequested sidecar in output dir
    (out_dir / "sidecar.tar.gz").write_bytes(b"junk")
    assert run_cli(VALIDATE, ["--out-dir", str(out_dir)]).returncode != 0


def test_factual_anchor_diff_unit_drift_stats_obs_causal_and_corrupt_guards(tmp_path: Path) -> None:
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / "._case.json").write_bytes(b"\x00\x05")
    mat = tmp_path / "materials"
    docx_p = mat / "C02_adv.docx"
    make_docx(
        docx_p,
        paragraphs=[
            {"style": "Heading1", "text": "1. 方法", "runs": [{"text": "1. 方法"}]},
            {"runs": [{"text": "本研究为自然梯度观察性样带调查，仍需控制实验验证。"}]},
            {"comment_id": "1", "runs": [{"text": "[E01] 在低温与强辐射的双重驱动下，沿 2800–4400 m 海拔梯度，防护等级 IP66 传感器精度为 0.5 mm（R² = 0.62，P < 0.001），δ13C 变化为 1.9‰ [4]。", "highlight": "yellow"}]},
        ],
        comments=[("1", "E01")],
    )
    (mat / "case.json").write_text(json.dumps({"case_id": "C02", "material": {"path": "C02_adv.docx"}}), encoding="utf-8")
    ext_p, md_p, out_d = tmp_path / "work" / "ext.json", tmp_path / "work" / "audit.md", tmp_path / "out"
    res = run_cli(EXTRACT, ["--out", str(ext_p), "--md-out", str(md_p), "--emit-result", "--out-dir", str(out_d)], cwd=tmp_path)
    assert res.returncode == 0, res.stderr
    ext = json.loads(ext_p.read_text(encoding="utf-8"))
    assert ext["observational_context"]["detected"] is True
    fa = ext["targets"][0]["fact_anchors"]
    assert "IP66" in fa["technical_codes"] and "δ13C" in fa["technical_codes"]
    assert "66" not in fa["numbers_and_units"] and "13" not in fa["numbers_and_units"]
    assert "R² = 0.62" in fa["statistical_tests"] and "P < 0.001" in fa["statistical_tests"]
    assert "Side-by-Side Target Anchor Ledger" in md_p.read_text(encoding="utf-8")
    assert run_cli(VALIDATE, ["--out-dir", str(out_d), "--extracted", str(ext_p)], cwd=tmp_path).returncode == 0

    base = json.loads((out_d / "result.json").read_text(encoding="utf-8"))
    good_rw = copy.deepcopy(base)
    good_rw["result"]["rewrites"][0]["action"] = "保真改写"
    good_rw["result"]["rewrites"][0]["replacement_text"] = "伴随低温与强辐射条件，沿 2800–4400 m 海拔梯度，防护等级 IP66 传感器精度保持 0.5 mm（R² = 0.62，P < 0.001），δ13C 变化为 1.9‰ [4]。"
    assert validate_rewrite_output.validate(good_rw, ext)["valid"] is True

    # Unit drift (0.5 mm -> 0.5 cm) must fail
    bad_unit = copy.deepcopy(good_rw)
    bad_unit["result"]["rewrites"][0]["replacement_text"] = bad_unit["result"]["rewrites"][0]["replacement_text"].replace("0.5 mm", "0.5 cm")
    assert validate_rewrite_output.validate(bad_unit, ext)["valid"] is False

    # Accidental new ungrounded number (10%) must fail
    bad_num = copy.deepcopy(good_rw)
    bad_num["result"]["rewrites"][0]["replacement_text"] += " 误差下降 10%。"
    assert validate_rewrite_output.validate(bad_num, ext)["valid"] is False

    # Dropped statistical test (P < 0.001) must fail
    bad_stat = copy.deepcopy(good_rw)
    bad_stat["result"]["rewrites"][0]["replacement_text"] = bad_stat["result"]["rewrites"][0]["replacement_text"].replace("，P < 0.001", "")
    assert validate_rewrite_output.validate(bad_stat, ext)["valid"] is False

    # Observational causal leap ('共同驱动') must fail
    bad_causal = copy.deepcopy(good_rw)
    bad_causal["result"]["rewrites"][0]["replacement_text"] = bad_causal["result"]["rewrites"][0]["replacement_text"].replace("伴随低温与强辐射条件", "低温与强辐射共同驱动结果")
    assert validate_rewrite_output.validate(bad_causal, ext)["valid"] is False

    # Corrupt & non-dict JSON + NaN guards + corrupt --config
    bad_j = tmp_path / "bad.json"
    bad_j.write_text("[1,2]", encoding="utf-8")
    assert extract_rewrite_targets.extract(bad_j)["status"] == "failed"
    cfg_bad = tmp_path / "bad_cfg.json"
    cfg_bad.write_text("[1,2]", encoding="utf-8")
    cfg_ext = tmp_path / "work" / "cfg_ext.json"
    assert run_cli(EXTRACT, ["--input-dir", str(mat), "--config", str(cfg_bad), "--out", str(cfg_ext)], cwd=tmp_path).returncode == 0
    ce = json.loads(cfg_ext.read_text(encoding="utf-8"))
    assert ce["status"] == "partial" and ce["parse_warnings"]
    bad_nan = copy.deepcopy(good_rw)
    bad_nan["result"]["rewrites"][0]["issues_addressed"] = float("nan")
    assert validate_rewrite_output.validate(bad_nan, ext)["valid"] is False
    (out_d / "result.json").write_text("{corrupt", encoding="utf-8")
    assert run_cli(VALIDATE, ["--out-dir", str(out_d)]).returncode == 1
