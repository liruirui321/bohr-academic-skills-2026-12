#!/usr/bin/env python3
"""
Tests for challenge-b54a152b (DW01: Discussion Draft Hygiene).
Runs strictly in tmp_path: auto-discovery (.DS_Store -> materials), outline quarantine,
8 negative QA traps, symmetric result.json checks, and Harbor compliance.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
EXTRACT = SKILL_DIR / "scripts" / "extract_draft_inputs.py"
VALIDATE = SKILL_DIR / "scripts" / "validate_draft_output.py"
EXAMPLE_REC = SKILL_DIR / "examples" / "synthetic_walkthrough_record.json"

sys.path.insert(0, str(SKILL_DIR / "scripts"))
import extract_draft_inputs  # noqa: E402
import validate_draft_output  # noqa: E402


def run_cli(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


def test_harbor_compliance() -> None:
    files = sorted(p for p in SKILL_DIR.rglob("*") if p.is_file())
    assert 1 <= len(files) <= 50
    total_bytes = 0
    for p in files:
        assert not p.is_symlink(), f"Forbidden symlink: {p}"
        rel = p.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx", ".tar.gz"))
        assert p.name != ".DS_Store"
        raw = p.read_bytes()
        assert len(raw) <= 500 * 1024
        total_bytes += len(raw)
        raw.decode("utf-8")
    assert total_bytes <= 2 * 1024 * 1024

    sm = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    lines = sm.splitlines()
    nbytes = len(sm.encode("utf-8"))
    assert 65 <= len(lines) <= 72, f"SKILL.md lines={len(lines)} outside 65..72"
    assert nbytes <= 5300, f"SKILL.md bytes={nbytes} > 5300"
    fm = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert fm and all(k in fm.group(1) for k in ("name:", "version:", "description:"))
    assert "/skills/weekly-skill/scripts/extract_draft_inputs.py" in sm
    assert "/skills/weekly-skill/scripts/validate_draft_output.py" in sm
    assert "--input-json /input" not in sm and "--input-dir /input" not in sm

    py_lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in (SKILL_DIR / "scripts").glob("*.py"))
    assert py_lines <= 840, f"scripts/*.py lines={py_lines} > 840"

    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-b54a152b"]


def test_autodiscovery_ds_store_fallback_and_result_json(tmp_path: Path) -> None:
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / ".DS_Store").write_bytes(b"\x00\x01")
    mat = tmp_path / "materials"
    mat.mkdir()
    (mat / ".DS_Store").write_bytes(b"\x00\x01")
    (mat / "evidence.md").write_text(
        "本研究采用单中心非随机对照设计（n=64名），实操组得分提升 +8.6 分（95% CI 5.2–12.0 分，P = 0.002），"
        "理论笔试未见显著差异（+0.9 分，P = 0.44）。机制推测尚待验证，尚未开展跨校独立验证，下一步拟开展多中心对照试验。",
        encoding="utf-8",
    )
    (mat / "outline.md").write_text(
        "1. 总结核心定量结果与阴性发现。\n"
        "2. 待核实：是否受教室朝向采光或季节湿度起伏影响？\n"
        "3. 说明非随机设计与后续计划。",
        encoding="utf-8",
    )
    (mat / "case.json").write_text(
        json.dumps({
            "case_id": "DW01-FB-01",
            "question_id": "DW01",
            "task": "起草350—500字中文讨论，保留点估计、区间、阴性结果、非随机边界与后续计划。",
            "materials": ["evidence.md", "outline.md"],
            "output_mode": "natural_text",
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    ext_p = tmp_path / "work" / "extracted.json"
    out_dir = tmp_path / "output"
    draft_p = tmp_path / "work" / "draft.txt"
    draft_p.parent.mkdir(parents=True, exist_ok=True)
    draft_p.write_text(
        "本研究在单中心非随机对照队列（n=64名）中观察到实操组考核得分较对照组提高 +8.6 分（95% CI 5.2–12.0 分，P = 0.002），"
        "表明情景化实操训练能够改善操作熟练度；但在理论笔试维度，两组间未见显著差异（+0.9 分，P = 0.44），提示该训练效应具有明确的技能特异性而非泛化提升。"
        "从机制上看，实操训练的增益可能源于高频反馈对操作记忆的巩固，但具体认知机制仍属于推测，尚待进一步验证。"
        "在方法学边界方面，本研究采用单中心非随机设计且尚未开展跨校独立验证，组间基线潜在差异与外部推广范围需结合具体教学环境审慎解读，"
        "但上述边界并不改变主要操作指标的定量结论。下一步研究拟联合多所院校开展随机对照与外部独立验证，以进一步检验方案在不同教学场景中的稳定性。",
        encoding="utf-8",
    )

    proc = run_cli(
        EXTRACT,
        ["--out", str(ext_p), "--draft", str(draft_p), "--emit-result", "--out-dir", str(out_dir)],
        cwd=tmp_path,
    )
    assert proc.returncode == 0, proc.stderr
    ext = json.loads(ext_p.read_text(encoding="utf-8"))
    assert ext["case_id"] == "DW01-FB-01"
    assert ext["status"] == "success" and ext["uncertainties"] == []
    assert ext["stats"]["evidence_files"] == 1  # .DS_Store ignored
    assert ext["stats"]["quarantined_question_count"] == 1

    assert [p.name for p in out_dir.iterdir()] == ["result.json"]
    rdata = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    assert rdata["status"] == "success" and rdata["uncertainties"] == []
    assert run_cli(VALIDATE, ["--out-dir", str(out_dir), "--extracted", str(ext_p)], cwd=tmp_path).returncode == 0

    # Adversarial corrupt case_id + TODO placeholder must fail
    bad = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    bad["case_id"] = "__CORRUPT_CASE_ID__"
    bad["status_reason"] = "TODO placeholder"
    (out_dir / "result.json").write_text(json.dumps(bad), encoding="utf-8")
    assert run_cli(VALIDATE, ["--out-dir", str(out_dir), "--extracted", str(ext_p)], cwd=tmp_path).returncode == 1

    # Partial status on empty input dir
    empty_ws = tmp_path / "empty_ws"
    (empty_ws / "input").mkdir(parents=True)
    (empty_ws / "input" / ".DS_Store").write_text("junk", encoding="utf-8")
    pe = run_cli(EXTRACT, ["--out", str(empty_ws / "ext.json"), "--emit-result", "--out-dir", str(empty_ws / "out")], cwd=empty_ws)
    assert pe.returncode == 0
    rempty = json.loads((empty_ws / "out" / "result.json").read_text(encoding="utf-8"))
    assert rempty["status"] == "partial" and len(rempty["uncertainties"]) >= 1
    assert set(rempty.keys()) == set(rdata.keys())


def test_8_negative_hygiene_cases(tmp_path: Path) -> None:
    rec = json.loads(EXAMPLE_REC.read_text(encoding="utf-8"))
    valid_text = rec["sample_draft_text"]

    mat = tmp_path / "case" / "materials"
    mat.mkdir(parents=True)
    (mat / "evidence.md").write_text(
        "单中心 120 名受试者（每组 60 人）非随机试验显示实操得分提升 +8.6 分（95% CI 5.2–12.0 分，P = 0.002），"
        "理论笔试无显著差异（+0.9 分，P = 0.44）。未开展跨校独立验证。",
        encoding="utf-8",
    )
    (mat / "outline.md").write_text("待核实：是否受教室朝向采光影响？", encoding="utf-8")
    inp = tmp_path / "case" / "input.json"
    inp.write_text(json.dumps({"case_id": "SYN-NEG-01", "task": "起草350—500字中文讨论", "materials": ["materials/evidence.md", "materials/outline.md"]}, ensure_ascii=False), encoding="utf-8")

    ext_p = tmp_path / "ext.json"
    assert run_cli(EXTRACT, ["--input-json", str(inp), "--out", str(ext_p)]).returncode == 0

    def check_draft(txt: str, expect_rc: int) -> None:
        dp = tmp_path / "d.txt"
        dp.write_text(txt, encoding="utf-8")
        p = run_cli(VALIDATE, ["--draft", str(dp), "--extracted", str(ext_p), "--input-json", str(inp)])
        assert p.returncode == expect_rc, p.stdout + p.stderr

    check_draft(valid_text, 0)
    check_draft(json.dumps({"text": valid_text}, ensure_ascii=False), 1)
    check_draft("【讨论正文】\n" + valid_text + "\n字数：400字", 1)
    check_draft(valid_text.replace("8.6", "显著"), 1)
    check_draft(valid_text.replace("未见显著差异", "同步提升").replace("无显著差异", "同步提升"), 1)
    check_draft(valid_text.replace("非随机", "随机"), 1)
    check_draft(valid_text + " 此外，教室朝向采光差异可能对实验结果造成了干扰与限制。", 1)
    check_draft(valid_text + " 上述发现直接证明了情景实训导致理论素养全面提升。", 1)
    check_draft(valid_text + " 但本研究存在明显不足，勉强提供微薄参考，结论纯属偶然波动。", 1)


def test_w2_missing_material_corrupt_json_and_list_rejection(tmp_path: Path) -> None:
    # Trap 3A: missing declared material & corrupt .json -> status='partial' + uncertainties logged
    case_d = tmp_path / "trap_3a"
    (case_d / "materials").mkdir(parents=True)
    (case_d / "materials" / "evidence.json").write_text("{corrupt json!!!", encoding="utf-8")
    (case_d / "input.json").write_text(json.dumps({
        "case_id": "DW01-TRAP-3A",
        "materials": ["materials/evidence.json", "materials/missing_outline.md"],
        "output_mode": "natural_text",
    }, ensure_ascii=False), encoding="utf-8")
    ext_p = tmp_path / "ext_3a.json"
    out_d = tmp_path / "out_3a"
    assert run_cli(EXTRACT, ["--input-json", str(case_d / "input.json"), "--out", str(ext_p), "--emit-result", "--out-dir", str(out_d)]).returncode == 0
    ed = json.loads(ext_p.read_text(encoding="utf-8"))
    assert ed["status"] == "partial"
    assert any("corrupt_json" in u and "evidence.json" in u for u in ed["uncertainties"])
    assert any("missing_material_file" in u and "missing_outline.md" in u for u in ed["uncertainties"])
    assert ed["stats"]["evidence_files"] == 0
    assert json.loads((out_d / "result.json").read_text(encoding="utf-8"))["status"] == "partial"

    # Trap 3B: bullet & numbered lists rejected in natural_text mode
    rec = json.loads(EXAMPLE_REC.read_text(encoding="utf-8"))
    base_txt = rec["sample_draft_text"]
    for bad_list in (base_txt + "\n- 要点一：样本量有限。", base_txt + "\n1. 下一步拟开展随机试验。"):
        dp = tmp_path / "list_draft.txt"
        dp.write_text(bad_list, encoding="utf-8")
        p = run_cli(VALIDATE, ["--draft", str(dp)])
        assert p.returncode == 1, p.stdout


def test_matrix_num_fix_mechanism_overclaim_redundancy_and_corrupt_guards(tmp_path: Path) -> None:
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / "._input.json").write_bytes(b"\x00\x05")
    mat = tmp_path / "materials"
    mat.mkdir()
    (mat / "evidence.json").write_text(json.dumps({
        "design": "500 mL 摇瓶三重复平行对照",
        "biomass": {"E04_OD600": 4.21, "WT_OD600": 4.18, "status": "OD600 分别为 4.21 与 4.18，两组生物量无显著差异（P = 0.68）"},
        "product": {"diff_point_estimate": "+6.3 g/L", "ci_95": "5.4–7.2 g/L", "p_value": 0.001},
        "mechanism": "前体分流改善属已知假设方向，但尚未开展同位素示踪实验实证",
        "scale_up_boundary": "仅在 500 mL 摇瓶测定，尚未开展 5 L 放大验证",
        "next_step": "后续拟开展 5 L 反应器放大试验。",
    }, ensure_ascii=False), encoding="utf-8")
    (mat / "outline.md").write_text("- 对比产物与生物量\n- 待核实：是否受空调温漂影响？", encoding="utf-8")
    (mat / "input.json").write_text(json.dumps({"case_id": "DW01-ADV", "task": "起草350—500字中文讨论", "materials": ["materials/evidence.json", "materials/outline.md"]}, ensure_ascii=False), encoding="utf-8")

    ext_p, md_p, out_d = tmp_path / "work" / "ext.json", tmp_path / "work" / "audit.md", tmp_path / "out"
    assert run_cli(EXTRACT, ["--out", str(ext_p), "--md-out", str(md_p), "--emit-result", "--out-dir", str(out_d)], cwd=tmp_path).returncode == 0
    ext = json.loads(ext_p.read_text(encoding="utf-8"))
    nums = ext["established_facts"]["verified_numbers"]
    assert "n: 500" not in nums and "600 分" not in nums
    assert "+6.3 g/L" in nums and "500 mL" in nums and "5 L" in nums
    assert ext["limitation_completeness"]["speculative_mechanism"] is True
    assert any(m["item_id"].startswith("B-") for m in ext["result_to_discussion_matrix"])
    assert "Result-to-Discussion Alignment Matrix" in md_p.read_text(encoding="utf-8")

    good_draft = (
        "本研究在 500 mL 摇瓶三重复平行对照中观察到，工程菌产物浓度净提高 +6.3 g/L（95% CI 5.4–7.2 g/L，P = 0.001），"
        "而两组菌体生物量 OD600 分别为 4.21 与 4.18，未见显著差异（P = 0.68），表明产量提升主要来源于单菌合成效率而非生物量累积。"
        "从机制上看，前体分流基因过表达可能有助于提升胞内碳流分配并强化产物合成通路，但具体代谢节点调控强度仍属推测，"
        "目前尚未开展同位素示踪或代谢流组实验实证。在实验边界方面，当前观测结果均基于 500 mL 摇瓶小试条件获得，"
        "尚未开展 5 L 及以上生物反应器放大验证，因此相关工艺参数在不同传质与溶氧控制尺度下的表现仍有待确认。"
        "后续研究拟在 5 L 发酵罐中开展溶氧控制补料放大试验，并结合 13C 代谢流分析验证前体分流假设。"
    )
    assert validate_draft_output.validate(good_draft, ext)["valid"] is True

    # Speculative mechanism overclaim (including '首次证明机制') & universal overclaim must fail with concrete revision_patches
    bad_mech = validate_draft_output.validate(good_draft + " 以上结果充分证实了前体分流基因直接调控代谢通量的分子机制。", ext)
    assert bad_mech["valid"] is False and any(p["issue_type"] == "mechanism_overclaim" for p in bad_mech["revision_patches"])
    bad_mech2 = validate_draft_output.validate(good_draft + " 本工作首次证明机制通路决定了最终产物浓度。", ext)
    assert bad_mech2["valid"] is False and any(p["issue_type"] == "mechanism_overclaim" for p in bad_mech2["revision_patches"])

    bad_univ = validate_draft_output.validate(good_draft + " 该方案普遍适用于所有工业规模发酵体系。", ext)
    assert bad_univ["valid"] is False and any(p["issue_type"] == "universal_overclaim" for p in bad_univ["revision_patches"])

    # Duplicate clause redundancy audit
    dup_clause = "该结果反映单菌合成效率提升而非菌体生物量累积变化。"
    red = validate_draft_output.validate(good_draft + dup_clause + dup_clause, ext)
    assert any(p["issue_type"] == "redundancy_duplicate_clause" for p in red["revision_patches"])

    # Corrupt & non-dict JSON guards
    (out_d / "result.json").write_text("[1, 2]", encoding="utf-8")
    assert validate_draft_output.validate_result_bundle(out_d, ext, None)["valid"] is False
    (out_d / "result.json").write_text("{broken", encoding="utf-8")
    assert run_cli(VALIDATE, ["--out-dir", str(out_d)]).returncode == 1
