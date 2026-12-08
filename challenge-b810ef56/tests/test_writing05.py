#!/usr/bin/env python3
"""
Positive, design-classification accuracy, epistemic modality calibration,
anti-cherry-picking, submission-ready prose, fatal-vs-warning checks, and Harbor
compliance tests for challenge-b810ef56 (Writing 05).
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/test_writing05.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
EXTRACTOR = SKILL_DIR / "scripts" / "extract_evidence_corpus.py"
BUILDER = SKILL_DIR / "scripts" / "build_evidence_deliverable.py"
VALIDATOR = SKILL_DIR / "scripts" / "verify_claim_grounding.py"


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    assert 1 <= len(files) <= 50
    total = 0
    for f in files:
        assert not f.is_symlink()
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert not rel.endswith((".pyc", ".log", ".pdf", ".docx"))
        sz = f.stat().st_size
        assert sz <= 500 * 1024
        total += sz
        f.read_text(encoding="utf-8")
    assert total <= 2 * 1024 * 1024
    sm = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    lines = sm.splitlines()
    nbytes = len(sm.encode("utf-8"))
    assert 65 <= len(lines) <= 82, f"SKILL.md lines={len(lines)} outside 65..82"
    assert nbytes <= 5800, f"SKILL.md bytes={nbytes} > 5800"
    assert "/app/output/result.json" in sm
    m = re.match(r"^---\n(.*?)\n---", sm, re.DOTALL)
    assert m and all(k in m.group(1) for k in ("name:", "version:", "description:"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert gh == ["https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-b810ef56"]


def test_binding_matrix_modality_and_anti_cherry_picking() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        (in_dir / "materials").mkdir(parents=True)
        work_dir.mkdir()
        out_dir.mkdir()

        case_json = in_dir / "case.json"
        case_json.write_text(
            json.dumps({
                "case_id": "SYN-W05-V21",
                "output_contract": {
                    "case_id": "preserve",
                    "deliverable": "calibrated prose",
                    "preserved_facts": "numbers and DOIs",
                    "evidence_map": "claim->source",
                    "change_log": "edits",
                },
            }),
            encoding="utf-8",
        )
        (in_dir / "task.md").write_text("Synthesize evidence on biomarker X with strength grading and conflicts.", encoding="utf-8")
        # Observational cohort mentioning "Unlike prior meta-analyses" must NOT be misclassified as High
        (in_dir / "materials" / "paper_a.md").write_text(
            "Full text study A (doi: 10.1000/syn.a). Methods and Results.\n\n"
            "Unlike prior meta-analyses, this retrospective observational cohort (n = 42) found biomarker X was associated with a 68.0% response rate (P = 0.04).",
            encoding="utf-8",
        )
        # Preprint RCT must be capped at Low / correlational_tentative
        (in_dir / "materials" / "paper_b_preprint.md").write_text(
            "medRxiv preprint (not peer-reviewed, doi: 10.1101/syn.b). Methods and Results.\n\n"
            "In a randomized controlled trial (n = 110), biomarker X showed no statistically significant difference (P = 0.31).",
            encoding="utf-8",
        )

        corpus_path = work_dir / "corpus.json"
        assert run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(corpus_path)], cwd=work_dir).returncode == 0
        corpus_data = json.loads(corpus_path.read_text(encoding="utf-8"))
        by_id = {s["source_id"]: s for s in corpus_data["sources"]}
        assert by_id["materials/paper_a.md"]["study_design"] == "observational_cohort"
        assert by_id["materials/paper_a.md"]["epistemic_modality"] == "correlational_tentative"
        assert by_id["materials/paper_b_preprint.md"]["study_design"] == "preprint"
        assert by_id["materials/paper_b_preprint.md"]["epistemic_modality"] == "correlational_tentative"
        assert "materials/paper_b_preprint.md" in corpus_data["corpus_conflict_summary"]["negative_or_null_sources"]

        # Cherry-picked draft omitting negative paper_b_preprint.md + using causal escalation
        draft_path = work_dir / "draft.md"
        draft_path.write_text(
            "Biomarker X establishes causality for a 68.0% response rate (n = 42; 10.1000/syn.a).",
            encoding="utf-8",
        )
        assert run_py(
            BUILDER,
            ["--case-json", str(case_json), "--corpus", str(corpus_path), "--draft", str(draft_path), "--out-dir", str(out_dir)],
            cwd=work_dir,
        ).returncode == 0

        # Zero unrequested sidecars in output/
        assert [p.name for p in out_dir.iterdir()] == ["result.json"]

        res_data = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert "establishes causality" not in res_data["deliverable"]["text"].lower()
        assert "paper_b_preprint.md" in res_data["deliverable"]["text"]
        assert len(res_data["claim_evidence_matrix"]) == 2
        assert all(
            m["supporting_record_ids"] and m["verbatim_excerpt"] and m["locator"] and m["epistemic_modality"] == "correlational_tentative"
            for m in res_data["claim_evidence_matrix"]
        )
        assert any(r["support_relation"] == "contradicts" for r in res_data["evidence_table"])

        pos = run_py(VALIDATOR, ["--case-json", str(case_json), "--corpus", str(corpus_path), "--out-dir", str(out_dir)])
        assert pos.returncode == 0, pos.stdout + pos.stderr
        assert json.loads(pos.stdout)["errors"] == []

        # Fallback synthesis without --draft produces submission-ready prose (no colon meta-prefix)
        out_dir2 = tmp / "output2"
        assert run_py(
            BUILDER,
            ["--case-json", str(case_json), "--corpus", str(corpus_path), "--out-dir", str(out_dir2)],
            cwd=work_dir,
        ).returncode == 0
        res2 = json.loads((out_dir2 / "result.json").read_text(encoding="utf-8"))
        assert "indicates:" not in res2["deliverable"]["text"].lower()
        assert "suggests:" not in res2["deliverable"]["text"].lower()

        def expect_fatal(name: str, mutator) -> None:
            bad = json.loads(json.dumps(res_data))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_json), "--corpus", str(corpus_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Fatal test '{name}' passed unexpectedly: {v.stdout}"

        expect_fatal("F1_wrong_case_id", lambda d: d.__setitem__("case_id", "BAD"))
        expect_fatal("F2_placeholder_tbd", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + "\nTBD verify later."))
        expect_fatal("F3_empty_deliverable", lambda d: (d["deliverable"].__setitem__("text", ""), d.__setitem__("result", {})))
        expect_fatal("F4_missing_status", lambda d: d.pop("status", None))
        expect_fatal("F5_missing_status_reason", lambda d: d.pop("status_reason", None))
        expect_fatal("F6_empty_status_reason", lambda d: d.__setitem__("status_reason", "   "))

        def expect_warning(name: str, mutator) -> None:
            w = json.loads(json.dumps(res_data))
            mutator(w)
            (out_dir / "result.json").write_text(json.dumps(w, ensure_ascii=False, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_json), "--corpus", str(corpus_path), "--out-dir", str(out_dir)])
            assert v.returncode == 0, f"Warning check '{name}' deadlocked: {v.stdout}"
            assert len(json.loads(v.stdout)["warnings"]) > 0, f"Warning check '{name}' produced no warning"

        expect_warning("W1_fabricated_quote", lambda d: d["evidence_table"][0].__setitem__("verbatim_excerpt", "This quote never appeared in paper A."))
        expect_warning("W2_fabricated_doi", lambda d: d["deliverable"].__setitem__("text", d["deliverable"]["text"] + " See 10.9999/fake.2026."))
        expect_warning("W3_modality_escalation", lambda d: d["claim_list"][0].__setitem__("epistemic_modality", "strong_causal_consensus"))
        expect_warning("W3b_definitively_proves_causality", lambda d: d["claim_list"][0].__setitem__("claim_text", "Biomarker X definitively proves causality."))
        expect_warning("W4_cherry_picking", lambda d: d.__setitem__("evidence_table", [d["evidence_table"][0]]))
        expect_warning("W5_meta_prefix", lambda d: d["deliverable"].__setitem__("text", "Here is the draft: " + d["deliverable"]["text"]))


def test_polarity_causality_and_prose_cleanup() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        work_dir = tmp / "work"
        out_dir = tmp / "output"
        (in_dir / "materials").mkdir(parents=True)
        work_dir.mkdir()
        out_dir.mkdir()

        case_json = in_dir / "case.json"
        case_json.write_text(json.dumps({"case_id": "SYN-POL-01"}), encoding="utf-8")
        (in_dir / "materials" / "R1.md").write_text(
            "# Large RCT R1 (doi: 10.1000/rct.101)\n\n"
            "Methods and Results: In this randomized controlled trial (n = 1200), treatment yielded a +15% improvement (P = 0.001).",
            encoding="utf-8",
        )
        (in_dir / "materials" / "R2.md").write_text(
            "# Preprint R2 (doi: 10.1101/pre.202)\n\n"
            "medRxiv preprint. Methods and Results: In this observational cohort (n = 45), no significant survival benefit was observed (P = 0.72).",
            encoding="utf-8",
        )
        corpus_p = work_dir / "corpus.json"
        assert run_py(EXTRACTOR, ["--input-dir", str(in_dir), "--out", str(corpus_p)]).returncode == 0
        c = json.loads(corpus_p.read_text(encoding="utf-8"))
        by_id = {s["source_id"]: s for s in c["sources"]}
        assert by_id["materials/R1.md"]["finding_polarity"] == "positive"
        assert by_id["materials/R2.md"]["finding_polarity"] == "negative_or_null"
        assert c["corpus_conflict_summary"]["has_conflicting_evidence"] is True

        # Fallback synthesis skips # Heading blocks, strips Methods and Results:, and avoids duplicate DOI
        assert run_py(BUILDER, ["--case-json", str(case_json), "--corpus", str(corpus_p), "--out-dir", str(out_dir)]).returncode == 0
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        txt = res["deliverable"]["text"]
        assert "Methods and Results:" not in txt
        assert "Large RCT R1" not in txt
        assert txt.count("10.1000/rct.101") == 1
        assert txt.count("10.1101/pre.202") == 1

        # Overclaim draft with "definitively proves causality" is calibrated
        draft_p = work_dir / "draft.md"
        draft_p.write_text("Preprint R2 definitively proves causality (doi: 10.1101/pre.202).", encoding="utf-8")
        out_dir2 = tmp / "output2"
        assert run_py(BUILDER, ["--case-json", str(case_json), "--corpus", str(corpus_p), "--draft", str(draft_p), "--out-dir", str(out_dir2)]).returncode == 0
        res2 = json.loads((out_dir2 / "result.json").read_text(encoding="utf-8"))
        assert "definitively proves causality" not in res2["deliverable"]["text"].lower()
        assert res2["deliverable"]["text"].count("10.1101/pre.202") == 1
        assert set(res.keys()) == set(res2.keys())
        assert "status" in res2 and "status_reason" in res2 and res2["status_reason"].strip()


def test_empty_input_ds_store_fallback_and_purity_guards(tmp_path: Path, monkeypatch) -> None:
    """Empty ./input/ with .DS_Store falls back to ./materials/; validator enforces TOP_LEVEL_KEYS & zero sidecars."""
    sys.path.insert(0, str(SKILL_DIR / "scripts"))
    from extract_evidence_corpus import discover_case_json, discover_input_dir  # noqa: E402
    from verify_claim_grounding import TOP_LEVEL_KEYS, validate  # noqa: E402

    monkeypatch.chdir(tmp_path)
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / ".DS_Store").write_text("junk", encoding="utf-8")
    mat = tmp_path / "materials"
    mat.mkdir()
    (mat / "case.json").write_text(json.dumps({
        "case_id": "SYN-FALLBACK-01",
        "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
    }), encoding="utf-8")
    (mat / "trial.md").write_text(
        "# Randomized Controlled Trial (doi: 10.1000/fb.1)\n\n"
        "Methods and Results: In this double-blind randomized controlled trial (n = 80 patients), endpoint delta was 12.5% [LOCKED] (P = 0.01).",
        encoding="utf-8",
    )

    in_dir, allow_rec = discover_input_dir()
    assert allow_rec is True and in_dir.resolve() == mat.resolve()
    cpath = discover_case_json("", in_dir)
    assert cpath is not None and cpath.resolve() == (mat / "case.json").resolve()

    out_dir = tmp_path / "output"
    corpus_p = tmp_path / "work" / "corpus.json"
    assert run_py(EXTRACTOR, ["--out", str(corpus_p), "--emit-result", "--out-dir", str(out_dir)], cwd=tmp_path).returncode == 0
    res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    assert res["case_id"] == "SYN-FALLBACK-01"
    assert res["status"]["code"] == "success"
    assert res["uncertainties"] == []
    assert set(res.keys()) == TOP_LEVEL_KEYS
    assert "12.5% [LOCKED]" in json.dumps(res["preserved_facts"])

    case_data = json.loads((mat / "case.json").read_text(encoding="utf-8"))
    corpus_data = json.loads(corpus_p.read_text(encoding="utf-8"))
    assert validate(case_data, corpus_data, out_dir)["valid"] is True

    # Reject copied output_contract path spec key
    bad_contract = dict(res, result_json={"type": "path", "value": "result.json"})
    (out_dir / "result.json").write_text(json.dumps(bad_contract), encoding="utf-8")
    assert validate(case_data, corpus_data, out_dir)["valid"] is False

    # Reject unexpected top-level key
    bad_extra = dict(res, unexpected_key="oops")
    (out_dir / "result.json").write_text(json.dumps(bad_extra), encoding="utf-8")
    assert validate(case_data, corpus_data, out_dir)["valid"] is False

    # Reject unrequested sidecar in out_dir
    (out_dir / "result.json").write_text(json.dumps(res), encoding="utf-8")
    (out_dir / "sidecar.md").write_text("unrequested", encoding="utf-8")
    assert validate(case_data, corpus_data, out_dir)["valid"] is False
    (out_dir / "sidecar.md").unlink()

    # Superlative not in corpus triggers non-deadlocking warning
    sup_res = json.loads(json.dumps(res))
    sup_res["deliverable"]["text"] += " This groundbreaking finding is unprecedented."
    (out_dir / "result.json").write_text(json.dumps(sup_res), encoding="utf-8")
    rep = validate(case_data, corpus_data, out_dir)
    assert rep["valid"] is True and any("superlative" in w.lower() for w in rep["warnings"])


if __name__ == "__main__":
    test_harbor_compliance()
    test_binding_matrix_modality_and_anti_cherry_picking()
    print("ALL challenge-b810ef56 V2.1 TESTS PASSED")
