#!/usr/bin/env python3
"""
Tests for challenge-4ca18f1d (Writing 25: Bilingual Terminology Library).
Runs strictly in tmp_path: auto-discovery (.DS_Store -> materials), declared_library QA,
10 negative integrity cases, symmetric result.json checks, and Harbor compliance.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
INSPECT = SKILL_DIR / "scripts" / "inspect_term_case.py"
VALIDATE = SKILL_DIR / "scripts" / "validate_term_bundle.py"
EXAMPLE_DIR = SKILL_DIR / "examples" / "declared_library"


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
    assert "/skills/weekly-skill/scripts/inspect_term_case.py" in sm
    assert "/skills/weekly-skill/scripts/validate_term_bundle.py" in sm
    assert "--input-json /input" not in sm and "--input-dir /input" not in sm

    py_lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in (SKILL_DIR / "scripts").glob("*.py"))
    assert py_lines <= 840, f"scripts/*.py lines={py_lines} > 840"

    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-4ca18f1d"]


def test_autodiscovery_ds_store_fallback_to_materials(tmp_path: Path) -> None:
    # Empty ./input with only .DS_Store must be skipped in favor of ./materials
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / ".DS_Store").write_bytes(b"\x00\x01DSStore")
    mat = tmp_path / "materials"
    (mat / "source-cards").mkdir(parents=True)
    (mat / "sources.json").write_text(
        json.dumps({
            "sources": [{
                "source_id": "FB-S1",
                "work_id": "FB-W1",
                "title": "Porous Carbon Characterization",
                "language": "zh",
                "read_scope": "excerpt_only",
                "excerpts": [{"excerpt_id": "E1", "quote": "微孔指孔径小于2 nm的孔隙。", "locator": "Section 2"}],
            }]
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (mat / "input.json").write_text(
        json.dumps({
            "case_id": "FALLBACK-C02",
            "mode": "build",
            "source_index": "sources.json",
            "network_policy": "offline_materials_only",
        }),
        encoding="utf-8",
    )
    out_insp = tmp_path / "work" / "insp.json"
    out_dir = tmp_path / "output"
    proc = run_cli(INSPECT, ["--out", str(out_insp), "--emit-result", "--out-dir", str(out_dir)], cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    idata = json.loads(out_insp.read_text(encoding="utf-8"))
    assert idata["case_id"] == "FALLBACK-C02"
    assert idata["canonical_sources_count"] == 1
    assert idata["status"] == "success"
    assert idata["uncertainties"] == []

    # Verify zero unrequested sidecars and symmetric result.json
    assert [p.name for p in out_dir.iterdir()] == ["result.json"]
    rdata = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    assert rdata["status"] == "success" and rdata["uncertainties"] == []
    assert run_cli(VALIDATE, ["--out-dir", str(out_dir)], cwd=tmp_path).returncode == 0

    # Adversarial check: corrupt case_id + TODO placeholder must fail
    bad = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    bad["case_id"] = "__CORRUPT__"
    bad["status_reason"] = "TODO placeholder"
    (out_dir / "result.json").write_text(json.dumps(bad), encoding="utf-8")
    assert run_cli(VALIDATE, ["--out-dir", str(out_dir)], cwd=tmp_path).returncode == 1

    # Partial check when directory has no readable sources
    empty_ws = tmp_path / "empty_ws"
    (empty_ws / "input").mkdir(parents=True)
    (empty_ws / "input" / ".DS_Store").write_text("junk", encoding="utf-8")
    p_empty = run_cli(INSPECT, ["--out", str(empty_ws / "insp.json"), "--emit-result", "--out-dir", str(empty_ws / "out")], cwd=empty_ws)
    assert p_empty.returncode == 0
    rempty = json.loads((empty_ws / "out" / "result.json").read_text(encoding="utf-8"))
    assert rempty["status"] == "partial" and len(rempty["uncertainties"]) >= 1
    assert set(rempty.keys()) == set(rdata.keys())


def test_declared_example_and_10_negative_violations(tmp_path: Path) -> None:
    insp_out = tmp_path / "ex_insp.json"
    insp = run_cli(INSPECT, ["--input-json", str(EXAMPLE_DIR / "input.json"), "--out", str(insp_out)])
    assert insp.returncode == 0, insp.stderr
    idata = json.loads(insp_out.read_text(encoding="utf-8"))
    assert idata["mode"] == "maintain"
    assert idata["canonical_sources_count"] == 2
    assert any(p["reason_code"] == "access_failed" for p in idata["pending_triggers"])

    val = run_cli(VALIDATE, ["--out-dir", str(EXAMPLE_DIR / "outputs" / "SYN_ECAT"), "--input-json", str(EXAMPLE_DIR / "input.json")])
    assert val.returncode == 0, val.stdout + val.stderr
    vdata = json.loads(val.stdout)
    assert vdata["valid"] is True and vdata["collected_count"] == 4 and vdata["pending_count"] == 1

    base_case = tmp_path / "neg_base"
    shutil.copytree(EXAMPLE_DIR, base_case)

    def expect_fail(name: str, mutator) -> None:
        case_copy = tmp_path / f"neg_{name}"
        shutil.copytree(base_case, case_copy)
        od = case_copy / "outputs" / "SYN_ECAT"
        mutator(od)
        res = run_cli(VALIDATE, ["--out-dir", str(od), "--input-json", str(case_copy / "input.json")])
        assert res.returncode == 1, f"Expected failure for {name}, got pass: {res.stdout}"

    expect_fail("missing_file", lambda d: (d / "summary.md").unlink())
    expect_fail("fabricated_quote", lambda d: (d / "evidence.json").write_text(
        json.dumps(dict(json.loads((d / "evidence.json").read_text(encoding="utf-8")), evidence=[
            dict(json.loads((d / "evidence.json").read_text(encoding="utf-8"))["evidence"][0], quote="Paraphrased fake quote.")
        ] + json.loads((d / "evidence.json").read_text(encoding="utf-8"))["evidence"][1:]), ensure_ascii=False), encoding="utf-8"))
    expect_fail("dangling_evidence", lambda d: (d / "terms.json").write_text(
        (d / "terms.json").read_text(encoding="utf-8").replace('"EV-01"', '"EV-NONEXISTENT"', 1), encoding="utf-8"))
    expect_fail("unbacked_term", lambda d: _mut_json(d / "terms.json", lambda o: o["terms"][0].__setitem__("evidence_ids", [])))
    expect_fail("double_card", lambda d: _mut_json(d / "sources.json", lambda o: o["sources"].append({"source_id": "source-card-SYN-S01", "work_id": "W99", "language": "en", "read_scope": "card_only", "excerpts": []})))
    expect_fail("same_doi_distinct_work", lambda d: _mut_json(d / "sources.json", lambda o: o["sources"][1].__setitem__("work_id", "DISTINCT-WRONG")))
    expect_fail("bad_pending_code", lambda d: _mut_json(d / "pending.json", lambda o: o["terms"][0].__setitem__("pending_code", "later_maybe")))
    expect_fail("silent_deletion", lambda d: _mut_json(d / "terms.json", lambda o: o.__setitem__("terms", [t for t in o["terms"] if t["term_id"] != "ECAT-03"])))
    expect_fail("false_online_claim", lambda d: _mut_json(d / "run-log.json", lambda o: o.__setitem__("network_used", True)))
    expect_fail("conflate_review", lambda d: _mut_json(d / "terms.json", lambda o: o["terms"][0].__setitem__("review_status", "expert_verified")))


def _mut_json(path: Path, fn) -> None:
    obj = json.loads(path.read_text(encoding="utf-8"))
    fn(obj)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def test_w2_missing_declared_file_and_corrupt_json_traps(tmp_path: Path) -> None:
    # Trap 1A: declared change_requests missing on disk -> status='partial' + missing_declared_file
    miss_dir = tmp_path / "trap_missing"
    shutil.copytree(EXAMPLE_DIR, miss_dir)
    (miss_dir / "materials" / "change-requests.json").unlink()
    out_m = tmp_path / "m_insp.json"
    res_m = tmp_path / "m_out"
    pm = run_cli(INSPECT, ["--input-json", str(miss_dir / "input.json"), "--out", str(out_m), "--emit-result", "--out-dir", str(res_m)])
    assert pm.returncode == 0, pm.stderr
    dm = json.loads(out_m.read_text(encoding="utf-8"))
    assert dm["status"] == "partial"
    assert any("missing_declared_file" in u and "change_requests" in u for u in dm["uncertainties"])
    assert json.loads((res_m / "result.json").read_text(encoding="utf-8"))["status"] == "partial"

    # Trap 1B: corrupt JSON in existing_library & change_requests -> exit 0, status='partial', corrupt_json logged
    bad_dir = tmp_path / "trap_corrupt"
    shutil.copytree(EXAMPLE_DIR, bad_dir)
    (bad_dir / "materials" / "existing-library.json").write_text("{bad json!!!", encoding="utf-8")
    (bad_dir / "materials" / "change-requests.json").write_text("{corrupt!!", encoding="utf-8")
    out_b = tmp_path / "b_insp.json"
    res_b = tmp_path / "b_out"
    pb = run_cli(INSPECT, ["--input-json", str(bad_dir / "input.json"), "--out", str(out_b), "--emit-result", "--out-dir", str(res_b)])
    assert pb.returncode == 0, pb.stderr
    db = json.loads(out_b.read_text(encoding="utf-8"))
    assert db["status"] == "partial"
    assert any("corrupt_json" in u and "existing_library" in u for u in db["uncertainties"])
    assert any("corrupt_json" in u and "change_requests" in u for u in db["uncertainties"])
    assert json.loads((res_b / "result.json").read_text(encoding="utf-8"))["status"] == "partial"
