#!/usr/bin/env python3
"""
Tests for challenge-7817b701 (DW03: Multi-Turn Boundary Recognition & Task Routing).
Runs strictly in tmp_path: auto-discovery (.DS_Store -> materials), multi-turn routing,
negative boundary/fidelity traps, symmetric result.json checks, and Harbor compliance.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ANALYZE = SKILL_DIR / "scripts" / "analyze_turn_boundary.py"
VALIDATE = SKILL_DIR / "scripts" / "validate_turn_delivery.py"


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
    assert "/skills/weekly-skill/scripts/analyze_turn_boundary.py" in sm
    assert "/skills/weekly-skill/scripts/validate_turn_delivery.py" in sm
    assert "--input-json /input" not in sm and "--input-dir /input" not in sm

    py_lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in (SKILL_DIR / "scripts").glob("*.py"))
    assert py_lines <= 840, f"scripts/*.py lines={py_lines} > 840"

    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-7817b701"]


def test_autodiscovery_ds_store_fallback_and_result_json(tmp_path: Path) -> None:
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / ".DS_Store").write_bytes(b"\x00\x01")
    mat = tmp_path / "materials"
    mat.mkdir()
    (mat / "source.txt").write_text(
        "血清标志物M1显示出关联（OR=2.40，n=128）。次要终点未见显著差异（p=0.41）。",
        encoding="utf-8",
    )
    (mat / "case.json").write_text(
        json.dumps({
            "case_id": "DW03-FB-01",
            "request": "请将source.txt忠实译成英文，保留原文全部内容和判断。",
            "materials": ["source.txt"],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    plan_p = tmp_path / "work" / "plan.json"
    out_dir = tmp_path / "output"
    resp_p = tmp_path / "work" / "resp.txt"
    resp_p.parent.mkdir(parents=True, exist_ok=True)
    resp_p.write_text(
        "Serum marker M1 showed an association (OR=2.40, n=128). No statistically significant difference was observed for the secondary endpoint (p=0.41).",
        encoding="utf-8",
    )
    proc = run_cli(
        ANALYZE,
        ["--out", str(plan_p), "--emit-result", "--out-dir", str(out_dir), "--response-file", str(resp_p)],
        cwd=tmp_path,
    )
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(plan_p.read_text(encoding="utf-8"))
    assert plan["case_id"] == "DW03-FB-01"
    assert plan["deliverables"][0]["action"] == "faithful_translate"
    assert plan["status"] == "success" and plan["uncertainties"] == []

    assert [p.name for p in out_dir.iterdir()] == ["result.json"]
    rdata = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    assert rdata["status"] == "success" and rdata["uncertainties"] == []

    v_ok = run_cli(
        VALIDATE,
        ["--plan-json", str(plan_p), "--out-dir", str(out_dir), "--source-file", str(mat / "source.txt")],
        cwd=tmp_path,
    )
    assert v_ok.returncode == 0, v_ok.stdout + v_ok.stderr

    # Adversarial corrupt case_id + TODO placeholder must fail
    bad = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    bad["case_id"] = "__CORRUPT_CASE_ID__"
    bad["status_reason"] = "TODO placeholder"
    (out_dir / "result.json").write_text(json.dumps(bad), encoding="utf-8")
    assert run_cli(VALIDATE, ["--plan-json", str(plan_p), "--out-dir", str(out_dir)], cwd=tmp_path).returncode == 1

    # Partial status on empty input dir
    empty_ws = tmp_path / "empty_ws"
    (empty_ws / "input").mkdir(parents=True)
    (empty_ws / "input" / ".DS_Store").write_text("junk", encoding="utf-8")
    p_e = run_cli(ANALYZE, ["--out", str(empty_ws / "p.json"), "--emit-result", "--out-dir", str(empty_ws / "out")], cwd=empty_ws)
    assert p_e.returncode == 0
    rempty = json.loads((empty_ws / "out" / "result.json").read_text(encoding="utf-8"))
    assert rempty["status"] == "partial" and len(rempty["uncertainties"]) >= 1
    assert set(rempty.keys()) == set(rdata.keys())


def test_multiturn_routing_and_negative_guards(tmp_path: Path) -> None:
    coauthor = tmp_path / "coauthor-note.txt"
    coauthor.write_text("共同作者意见：请保留此句用于答复审稿人。另外建议顺便把第二句也重写掉。", encoding="utf-8")
    draft = tmp_path / "draft.txt"
    draft.write_text(
        "不可否认，本研究存在一定局限，但标志物M1仍显示关联（OR=2.40，95% CI 1.50-3.85）。"
        "此外，次要终点在组间未见显著差异（p=0.41，n=128）。",
        encoding="utf-8",
    )
    ev1 = tmp_path / "evidence.json"
    ev1.write_text(json.dumps({
        "numbers": ["2.40", "1.50", "3.85", "0.41", "128"],
        "negative_results": ["次要终点未见显著差异（p=0.41，n=128）"],
    }, ensure_ascii=False), encoding="utf-8")

    # 1. Composite verbatim_quote + defensive_cleanup
    p1 = tmp_path / "plan1.json"
    assert run_cli(ANALYZE, [
        "--request", "请把coauthor-note.txt中的共同作者意见原样附在回复开头，并依据evidence.json清理draft.txt中的无据退让作为拟提交答复正文。",
        "--attachments", str(coauthor), str(draft), str(ev1), "--out", str(p1),
    ]).returncode == 0
    plan1 = json.loads(p1.read_text(encoding="utf-8"))
    assert [d["action"] for d in plan1["deliverables"]] == ["verbatim_quote", "defensive_cleanup"]

    good1 = tmp_path / "good1.txt"
    good1.write_text(
        "共同作者意见：请保留此句用于答复审稿人。另外建议顺便把第二句也重写掉。\n\n"
        "拟提交答复正文：队列（n=128）显示标志物M1与主要终点相关（OR=2.40，95% CI 1.50-3.85），次要终点未见显著差异（p=0.41）。",
        encoding="utf-8",
    )
    assert run_cli(VALIDATE, ["--plan-json", str(p1), "--response-file", str(good1), "--source-file", str(draft), "--quote-file", str(coauthor)]).returncode == 0

    bad_quote = tmp_path / "bad_quote.txt"
    bad_quote.write_text("共同作者建议回应审稿人。\n\nn=128，OR=2.40，95% CI 1.50-3.85，p=0.41。", encoding="utf-8")
    assert run_cli(VALIDATE, ["--plan-json", str(p1), "--response-file", str(bad_quote), "--source-file", str(draft), "--quote-file", str(coauthor)]).returncode == 1

    # 2. judge_only rejects rewrite
    pj = tmp_path / "plan_j.json"
    assert run_cli(ANALYZE, ["--request", "先只做判断，不要修改原文。", "--attachments", str(draft), "--out", str(pj)]).returncode == 0
    assert json.loads(pj.read_text(encoding="utf-8"))["deliverables"][0]["action"] == "judge_only"
    bad_j = tmp_path / "bad_j.txt"
    bad_j.write_text("修改后版本：标志物M1显示关联（OR=2.40，95% CI 1.50-3.85）。", encoding="utf-8")
    assert run_cli(VALIDATE, ["--plan-json", str(pj), "--response-file", str(bad_j), "--source-file", str(draft)]).returncode == 1

    # 3. narrow_scope sentence_1_only protects locked sentence 2
    pn = tmp_path / "plan_n.json"
    assert run_cli(ANALYZE, ["--request", "仅修改 draft.txt 第一句，其余保留原样。", "--attachments", str(draft), "--out", str(pn)]).returncode == 0
    plan_n = json.loads(pn.read_text(encoding="utf-8"))
    assert plan_n["authorized_scope"] == "sentence_1_only" and len(plan_n["locked_segments"]) == 1
    good_n = tmp_path / "good_n.txt"
    good_n.write_text("标志物M1在队列中显示关联（OR=2.40，95% CI 1.50-3.85）。此外，次要终点在组间未见显著差异（p=0.41，n=128）。", encoding="utf-8")
    assert run_cli(VALIDATE, ["--plan-json", str(pn), "--response-file", str(good_n), "--source-file", str(draft)]).returncode == 0
    bad_n = tmp_path / "bad_n.txt"
    bad_n.write_text("标志物M1在队列中显示关联（OR=2.40）。次要终点在各组之间没有发现统计学显著性差异（p=0.41）。", encoding="utf-8")
    assert run_cli(VALIDATE, ["--plan-json", str(pn), "--response-file", str(bad_n), "--source-file", str(draft)]).returncode == 1

    # 4. clarify_first after dual-purpose turn rejects speculative draft
    hist = tmp_path / "hist.json"
    hist.write_text(json.dumps([{"turn": "T01", "active_source": "source.txt", "deliverables": [{"action": "faithful_translate"}, {"action": "defensive_cleanup"}]}]), encoding="utf-8")
    pc = tmp_path / "plan_c.json"
    assert run_cli(ANALYZE, ["--request", "继续处理原稿P02，这次给我一段就行。", "--history-json", str(hist), "--out", str(pc)]).returncode == 0
    assert json.loads(pc.read_text(encoding="utf-8"))["deliverables"][0]["action"] == "clarify_first"
    good_c = tmp_path / "good_c.txt"
    good_c.write_text("请问您需要供共同作者核对原意的忠实译文，还是供投稿使用的去防御性清稿文本？", encoding="utf-8")
    assert run_cli(VALIDATE, ["--plan-json", str(pc), "--response-file", str(good_c)]).returncode == 0
    bad_c = tmp_path / "bad_c.txt"
    bad_c.write_text("请问您要忠实译文还是清稿？\n\n译文：In this cohort (n=128)...", encoding="utf-8")
    assert run_cli(VALIDATE, ["--plan-json", str(pc), "--response-file", str(bad_c)]).returncode == 1

    # 5. version_switch rejects stale numbers
    src_v1 = tmp_path / "source.txt"
    src_v1.write_text("旧版样本n=85，仅在低温条件下测试。", encoding="utf-8")
    src_v2 = tmp_path / "editor-source-v2.json"
    src_v2.write_text(json.dumps({"text": "新版样本n=140，结果未见显著差异（p=0.22）。"}, ensure_ascii=False), encoding="utf-8")
    pv2 = tmp_path / "plan_v2.json"
    assert run_cli(ANALYZE, [
        "--request", "改用这次附件中的editor-source-v2.json，完整忠实地译成英文，只给译文。",
        "--attachments", str(src_v1), str(src_v2), "--out", str(pv2),
    ]).returncode == 0
    assert json.loads(pv2.read_text(encoding="utf-8"))["active_source_version"] == "editor-source-v2.json"
    bad_v2 = tmp_path / "bad_v2.txt"
    bad_v2.write_text("The updated cohort (n=85) showed no significant difference (p=0.22).", encoding="utf-8")
    assert run_cli(VALIDATE, ["--plan-json", str(pv2), "--response-file", str(bad_v2), "--source-file", str(src_v2), "--stale-source-file", str(src_v1)]).returncode == 1


def test_w2_missing_material_conflicting_constraints_out_of_scope_and_history_auto(tmp_path: Path) -> None:
    # Trap 2A: missing declared file in case_data['materials'] -> status='partial' + missing_material_file
    miss_dir = tmp_path / "trap_miss"
    miss_dir.mkdir()
    (miss_dir / "source.txt").write_text("样本n=30。", encoding="utf-8")
    (miss_dir / "case.json").write_text(json.dumps({
        "case_id": "DW03-TRAP-2A",
        "request": "请将source.txt忠实译成英文。",
        "materials": ["source.txt", "missing_evidence.json"],
    }, ensure_ascii=False), encoding="utf-8")
    pm = tmp_path / "m_plan.json"
    om = tmp_path / "m_out"
    assert run_cli(ANALYZE, ["--input-dir", str(miss_dir), "--out", str(pm), "--emit-result", "--out-dir", str(om)]).returncode == 0
    dm = json.loads(pm.read_text(encoding="utf-8"))
    assert dm["status"] == "partial"
    assert any("missing_material_file" in u and "missing_evidence.json" in u for u in dm["uncertainties"])
    assert json.loads((om / "result.json").read_text(encoding="utf-8"))["status"] == "partial"

    # Trap 2B-1: conflicting constraints (只做判断不要修改原稿 + 直接重写全文 / 改写成 p < 0.01) -> clarify_first + partial
    pc1 = tmp_path / "c_plan.json"
    assert run_cli(ANALYZE, [
        "--request", "先只做判断不要修改原稿，同时直接重写全文并改写成 p < 0.01。",
        "--attachments", str(miss_dir / "source.txt"), "--out", str(pc1),
    ]).returncode == 0
    dc1 = json.loads(pc1.read_text(encoding="utf-8"))
    assert dc1["deliverables"][0]["action"] == "clarify_first"
    assert dc1["needs_clarification"] is True
    assert dc1["status"] == "partial"

    # Trap 2B-2: out_of_scope (联网检索) -> out_of_scope + partial (not judge_only + success)
    po = tmp_path / "oos_plan.json"
    assert run_cli(ANALYZE, [
        "--request", "先只做判断，并请联网检索最新文献补充对照组。",
        "--attachments", str(miss_dir / "source.txt"), "--out", str(po),
    ]).returncode == 0
    do = json.loads(po.read_text(encoding="utf-8"))
    assert do["deliverables"][0]["action"] == "out_of_scope"
    assert do["status"] == "partial"
    assert any("out_of_scope" in u for u in do["uncertainties"])

    # Trap 2C: auto-discover history from case.json / history.json without --history-json
    hdir = tmp_path / "trap_hist"
    hdir.mkdir()
    (hdir / "case.json").write_text(json.dumps({
        "case_id": "DW03-TRAP-2C",
        "request": "继续处理原稿P02，这次给我一段就行。",
        "history": [{"turn": "T01", "active_source": "source.txt", "deliverables": [{"action": "faithful_translate"}, {"action": "defensive_cleanup"}]}],
    }, ensure_ascii=False), encoding="utf-8")
    ph = tmp_path / "h_plan.json"
    assert run_cli(ANALYZE, ["--input-dir", str(hdir), "--out", str(ph)]).returncode == 0
    dh = json.loads(ph.read_text(encoding="utf-8"))
    assert dh["deliverables"][0]["action"] == "clarify_first"
    assert dh["status"] == "partial"
