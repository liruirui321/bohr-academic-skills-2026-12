#!/usr/bin/env python3
"""Pytest suite for ai-53cb5f80: Harbor compliance, hidden-dir fallback, domain & QA tests."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
EXTRACT = SKILL_DIR / "scripts" / "extract_docx_candidates.py"
VALIDATE = SKILL_DIR / "scripts" / "validate_judgment_output.py"

sys.path.insert(0, str(SKILL_DIR / "scripts"))
import extract_docx_candidates  # noqa: E402
import validate_judgment_output  # noqa: E402

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def make_docx(
    path: Path,
    paragraphs: list[dict],
    tables: list[list[list[dict]]] | None = None,
    comments: list[tuple[str, str]] | None = None,
) -> str:
    """Build a minimal valid .docx using stdlib zipfile only."""
    p_xml: list[str] = []
    for p in paragraphs:
        style_xml = f'<w:pPr><w:pStyle w:val="{_esc(p["style"])}"/></w:pPr>' if p.get("style") else ""
        c_id = p.get("comment_id")
        runs_xml = []
        if c_id:
            runs_xml.append(f'<w:commentRangeStart w:id="{c_id}"/>')
        for r in p.get("runs", []):
            rpr = ""
            if r.get("highlight"):
                rpr = f'<w:rPr><w:highlight w:val="{r["highlight"]}"/></w:rPr>'
            elif r.get("shading"):
                rpr = f'<w:rPr><w:shd w:val="clear" w:fill="{r["shading"]}"/></w:rPr>'
            runs_xml.append(f'<w:r>{rpr}<w:t xml:space="preserve">{_esc(r["text"])}</w:t></w:r>')
        if c_id:
            runs_xml.append(f'<w:commentRangeEnd w:id="{c_id}"/><w:r><w:commentReference w:id="{c_id}"/></w:r>')
        p_xml.append(f"<w:p>{style_xml}{''.join(runs_xml)}</w:p>")

    t_xml: list[str] = []
    for tbl in tables or []:
        rows = []
        for row in tbl:
            cells = []
            for cell in row:
                cp = cell.get("runs", [{"text": cell.get("text", "")}])
                c_id = cell.get("comment_id")
                inner = "".join(
                    f'<w:r><w:t xml:space="preserve">{_esc(r["text"])}</w:t></w:r>' for r in cp
                )
                if c_id:
                    inner = f'<w:commentRangeStart w:id="{c_id}"/>{inner}<w:commentRangeEnd w:id="{c_id}"/><w:r><w:commentReference w:id="{c_id}"/></w:r>'
                cells.append(f"<w:tc><w:p>{inner}</w:p></w:tc>")
            rows.append(f"<w:tr>{''.join(cells)}</w:tr>")
        t_xml.append(f"<w:tbl>{''.join(rows)}</w:tbl>")

    doc_xml = f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{W_NS}"><w:body>{"".join(p_xml)}{"".join(t_xml)}</w:body></w:document>'
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>')
        zf.writestr("word/document.xml", doc_xml)
        if comments:
            c_items = "".join(
                f'<w:comment w:id="{cid}" w:author="EditorScript"><w:p><w:r><w:t>{_esc(txt)}</w:t></w:r></w:p></w:comment>'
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
    for ref in ("decision-framework.md", "config-schema.json", "output-schema.json"):
        assert (SKILL_DIR / "references" / ref).is_file()
    for schema in ("config-schema.json", "output-schema.json"):
        json.loads((SKILL_DIR / "references" / schema).read_text(encoding="utf-8"))
    assert (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines() == [
        "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/ai-53cb5f80"
    ]
    py_lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in (SKILL_DIR / "scripts").glob("*.py"))
    assert py_lines <= 840, f"scripts/*.py total lines={py_lines} > 840"


def test_hidden_only_input_fallback_and_grouped_candidates(tmp_path: Path) -> None:
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
    mat = tmp_path / "materials"
    docx_p = mat / "C01_case.docx"
    sha = make_docx(
        docx_p,
        paragraphs=[
            {"style": "Heading1", "text": "1. 研究设计", "runs": [{"text": "1. 研究设计"}]},
            {"runs": [{"text": "本研究为观察性横断面调查，仅适用成人样本。"}]},
            {"comment_id": "1", "runs": [{"text": "核心挑战不在于单步推理，而在于长链路漂移。", "highlight": "yellow"}]},
            {"runs": [{"text": "其一，", "highlight": "yellow"}, {"text": "急性限制；"}, {"text": "其二，", "highlight": "yellow"}, {"text": "睡眠片段化；"}, {"text": "其三，", "highlight": "yellow"}, {"text": "节律紊乱。"}]},
        ],
        comments=[("1", "C01-1 对称结构")],
    )
    (mat / "case.json").write_text(json.dumps({
        "case_id": "C01",
        "material": {"path": "C01_case.docx", "sha256": sha},
        "candidate_groups": [{"id": "C01-8", "scope": "同段序数", "paragraph_anchor": "其一，急性限制", "members": ["其一，", "其二，", "其三，"]}],
    }, ensure_ascii=False), encoding="utf-8")

    ext_out = tmp_path / "work" / "extracted.json"
    res = run_cli(EXTRACT, ["--out", str(ext_out)], cwd=tmp_path)
    assert res.returncode == 0, res.stderr
    data = json.loads(ext_out.read_text(encoding="utf-8"))
    assert data["status"] == "success" and data["sha256_matched"] is True
    assert [c["candidate_id"] for c in data["candidates"]] == ["C01-1", "C01-8"]
    grp = data["candidates"][1]
    assert grp["is_grouped"] is True and len(grp["highlighted_spans"]) == 3
    assert len(data["global_boundary_anchors"]["research_design_and_methods"]) >= 1


def test_honest_status_transitions(tmp_path: Path) -> None:
    # 1. Missing docx -> failed
    miss_json = tmp_path / "miss" / "case.json"
    miss_json.parent.mkdir()
    miss_json.write_text(json.dumps({"case_id": "M1", "material": {"path": "absent.docx"}}), encoding="utf-8")
    assert extract_docx_candidates.extract(miss_json)["status"] == "failed"

    # 2. Corrupt zip -> failed
    bad_docx = tmp_path / "bad" / "bad.docx"
    bad_docx.parent.mkdir()
    bad_docx.write_bytes(b"not a zip")
    bad_json = tmp_path / "bad" / "case.json"
    bad_json.write_text(json.dumps({"case_id": "M2", "material": {"path": "bad.docx"}}), encoding="utf-8")
    assert extract_docx_candidates.extract(bad_json)["status"] == "failed"

    # 3. Zero candidates -> cannot_determine
    empty_docx = tmp_path / "empty" / "plain.docx"
    make_docx(empty_docx, paragraphs=[{"runs": [{"text": "纯正文无高亮或批注。"}]}])
    empty_json = tmp_path / "empty" / "case.json"
    empty_json.write_text(json.dumps({"case_id": "M3", "material": {"path": "plain.docx"}}), encoding="utf-8")
    assert extract_docx_candidates.extract(empty_json)["status"] == "cannot_determine"

    # 4. Partial when a candidate_group anchor is missing alongside valid candidates
    part_docx = tmp_path / "part" / "p.docx"
    make_docx(part_docx, paragraphs=[{"runs": [{"text": "显而易见具有重大意义。", "highlight": "yellow"}]}])
    part_json = tmp_path / "part" / "case.json"
    part_json.write_text(json.dumps({
        "case_id": "M4",
        "material": {"path": "p.docx"},
        "candidate_groups": [{"id": "M4-8", "paragraph_anchor": "不存在的锚点", "members": ["其一，"]}],
    }, ensure_ascii=False), encoding="utf-8")
    assert extract_docx_candidates.extract(part_json)["status"] == "partial"


def test_validator_positive_negative_and_sidecar_hygiene(tmp_path: Path) -> None:
    m02 = json.loads((SKILL_DIR / "examples" / "m02_synthetic_run_record.json").read_text(encoding="utf-8"))
    valid_out = copy.deepcopy(m02["final_output"])
    out_dir = tmp_path / "output"
    out_dir.mkdir()
    res_p = out_dir / "result.json"
    res_p.write_text(json.dumps(valid_out, ensure_ascii=False), encoding="utf-8")
    assert run_cli(VALIDATE, ["--out-dir", str(out_dir)]).returncode == 0

    # Corrupt case_id & TODO placeholder must fail
    corrupt = copy.deepcopy(valid_out)
    corrupt["case_id"] = "__CORRUPT_CASE_ID__"
    corrupt["status_reason"] = "TODO placeholder"
    assert validate_judgment_output.validate(corrupt)["valid"] is False

    # Non-binary verdict, rewrite leak, missing boundary, unrequested sidecar must fail
    bad_v = copy.deepcopy(valid_out)
    bad_v["result"]["candidates"][0]["verdict"] = "建议微调"
    assert validate_judgment_output.validate(bad_v)["valid"] is False

    leak = copy.deepcopy(valid_out)
    leak["result"]["candidates"][1]["handling_direction"] = "建议改为：这是一次工程优化。"
    assert validate_judgment_output.validate(leak)["valid"] is False

    miss_bp = copy.deepcopy(valid_out)
    rev = next(c for c in miss_bp["result"]["candidates"] if c["verdict"] == "应修改")
    rev["boundary_protection"]["must_preserve"] = ""
    assert validate_judgment_output.validate(miss_bp)["valid"] is False

    (out_dir / "extra_bloat.tar.gz").write_bytes(b"junk")
    assert run_cli(VALIDATE, ["--out-dir", str(out_dir)]).returncode != 0


def test_cross_section_conflict_provenance_md_emit_and_corrupt_guards(tmp_path: Path) -> None:
    # Adversarial: ._AppleDouble + .DS_Store in input/, real case in materials/
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / ".DS_Store").write_bytes(b"\x00\x01")
    (tmp_path / "input" / "._case.json").write_bytes(b"\x00\x05")
    mat = tmp_path / "materials"
    docx_p = mat / "C02_adv.docx"
    make_docx(
        docx_p,
        paragraphs=[
            {"style": "Heading1", "text": "1. 研究方法", "runs": [{"text": "1. 研究方法"}]},
            {"runs": [{"text": "本研究为单季观察性调查，未设控制实验，限于成人样本。"}]},
            {"style": "Heading1", "text": "2. 讨论与建议", "runs": [{"text": "2. 讨论与建议"}]},
            {"comment_id": "1", "runs": [{"text": "建议相关管理部门全面推行夜间强化干预方案，重塑临床干预路径。", "highlight": "yellow"}]},
            {"comment_id": "2", "runs": [{"text": "客观而言，这不仅深化了理论认知，更折射出复杂而多维的耦合关联。", "highlight": "yellow"}]},
            {"comment_id": "3", "runs": [{"text": "本研究中顽固性高血压的界定不在于单次读数，而在于联合足量三种药物 4 周后动态血压均值未达标。", "highlight": "yellow"}]},
        ],
        comments=[("1", "C02-1"), ("2", "C02-2"), ("3", "C02-3")],
    )
    (mat / "case.json").write_text(json.dumps({"case_id": "C02", "material": {"path": "C02_adv.docx"}}), encoding="utf-8")
    ext_p, md_p, out_d = tmp_path / "work" / "ext.json", tmp_path / "work" / "rep.md", tmp_path / "out"
    res = run_cli(EXTRACT, ["--out", str(ext_p), "--md-out", str(md_p), "--emit-result", "--out-dir", str(out_d)], cwd=tmp_path)
    assert res.returncode == 0, res.stderr
    ext = json.loads(ext_p.read_text(encoding="utf-8"))
    c1, c2, c3 = ext["candidates"]
    assert c1["ambiguity_grade"] == "high" and len(c1["cross_section_conflicts"]) >= 1
    assert c2["zero_info_deletion_flag"] is True
    assert "formal_exclusive_definition" in c3["protected_register_cues"]
    assert len(ext["provenance_matrix"]) == 3 and len(ext["section_summary"]) >= 2
    assert "Multi-Source Provenance & Ambiguity Matrix" in md_p.read_text(encoding="utf-8")
    assert run_cli(VALIDATE, ["--out-dir", str(out_d), "--extracted", str(ext_p)], cwd=tmp_path).returncode == 0

    # Generic boundary_protection & NaN must fail validator
    res_obj = json.loads((out_d / "result.json").read_text(encoding="utf-8"))
    bad_bp = copy.deepcopy(res_obj)
    bad_bp["result"]["candidates"][2]["boundary_protection"]["protected_function"] = "保留核心论题"
    assert validate_judgment_output.validate(bad_bp, ext)["valid"] is False
    bad_bp["result"]["candidates"][2]["boundary_protection"]["protected_function"] = float("nan")
    assert validate_judgment_output.validate(bad_bp, ext)["valid"] is False

    # Corrupt & non-dict JSON guards + corrupt --config + English causal-vs-observational conflict
    bad_j = tmp_path / "bad_case.json"
    bad_j.write_text("[1, 2, 3]", encoding="utf-8")
    assert extract_docx_candidates.extract(bad_j)["status"] == "failed"
    (out_d / "result.json").write_text("{broken json", encoding="utf-8")
    assert run_cli(VALIDATE, ["--out-dir", str(out_d)]).returncode == 1

    cfg_bad = tmp_path / "bad_cfg.json"
    cfg_bad.write_text("{bad cfg", encoding="utf-8")
    en_docx = mat / "C02_adv.docx"
    make_docx(en_docx, paragraphs=[
        {"style": "Heading1", "text": "1. Methods", "runs": [{"text": "1. Methods"}]},
        {"runs": [{"text": "This retrospective cross-sectional survey is observational only."}]},
        {"comment_id": "1", "runs": [{"text": "Our results demonstrated causal mechanism linking X to Y.", "highlight": "yellow"}]},
    ], comments=[("1", "EN-1")])
    en_ext = tmp_path / "work" / "en_ext.json"
    assert run_cli(EXTRACT, ["--input-dir", str(mat), "--config", str(cfg_bad), "--out", str(en_ext)], cwd=tmp_path).returncode == 0
    ed = json.loads(en_ext.read_text(encoding="utf-8"))
    assert ed["status"] == "partial" and ed["parse_warnings"]
    assert ed["candidates"][0]["ambiguity_grade"] == "high" and ed["candidates"][0]["cross_section_conflicts"]

    # Standalone retrospective + demonstrated causal AND correlational + causal mechanism -> verdict=='应修改'
    for tag, design_txt, claim_txt in (
        ("ret", "This study was a retrospective analysis of medical charts.", "Our results demonstrated causal impact of treatment A."),
        ("cor", "This study was a correlational analysis of classroom logs.", "These findings prove a causal mechanism driving engagement."),
    ):
        sub_in, sub_out = tmp_path / f"in_{tag}", tmp_path / f"out_{tag}"
        make_docx(sub_in / f"{tag}.docx", paragraphs=[
            {"style": "Heading1", "text": "1. Methods", "runs": [{"text": "1. Methods"}]},
            {"runs": [{"text": design_txt}]},
            {"comment_id": "1", "runs": [{"text": claim_txt, "highlight": "yellow"}]},
        ], comments=[("1", f"{tag.upper()}-1")])
        (sub_in / "case.json").write_text(json.dumps({"case_id": tag.upper(), "material": {"path": f"{tag}.docx"}}), encoding="utf-8")
        sub_ext = tmp_path / f"ext_{tag}.json"
        assert run_cli(EXTRACT, ["--input-dir", str(sub_in), "--out", str(sub_ext), "--emit-result", "--out-dir", str(sub_out)]).returncode == 0
        se = json.loads(sub_ext.read_text(encoding="utf-8"))
        sr = json.loads((sub_out / "result.json").read_text(encoding="utf-8"))
        assert se["candidates"][0]["cross_section_conflicts"] and se["candidates"][0]["ambiguity_grade"] == "high"
        assert sr["result"]["candidates"][0]["verdict"] == "应修改"
