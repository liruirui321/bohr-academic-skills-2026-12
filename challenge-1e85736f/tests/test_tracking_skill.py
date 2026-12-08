#!/usr/bin/env python3
"""
Unit, >=10 negative integrity, and Harbor compliance tests for challenge-1e85736f.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_tracking_skill.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
TRACKER = SKILL_DIR / "scripts" / "track_literature_updates.py"
VALIDATOR = SKILL_DIR / "scripts" / "validate_tracking_output.py"


def run_py(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], cwd=str(cwd) if cwd else None, capture_output=True, text=True, check=False)


def test_harbor_compliance() -> None:
    files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
    assert 1 <= len(files) <= 50, f"File count out of range: {len(files)}"
    total_bytes = 0
    for f in files:
        assert not f.is_symlink(), f"Symlink forbidden: {f}"
        rel = f.relative_to(SKILL_DIR).as_posix()
        assert "__pycache__" not in rel and not rel.endswith((".pyc", ".log", ".pdf", ".docx")), f"Forbidden: {rel}"
        sz = f.stat().st_size
        assert sz <= 500 * 1024, f"File > 500KB: {rel}"
        total_bytes += sz
        f.read_text(encoding="utf-8")
    assert total_bytes <= 2 * 1024 * 1024, f"Total > 2MB: {total_bytes}"

    sm_txt = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    n_lines = len(sm_txt.splitlines())
    assert 60 <= n_lines <= 90, f"SKILL.md lines {n_lines} outside [60, 90]"
    assert len(sm_txt.encode("utf-8")) <= 6500, "SKILL.md > 6500 bytes"
    fm = re.match(r"^---\n(.*?)\n---", sm_txt, re.DOTALL)
    assert fm, "SKILL.md missing YAML frontmatter"
    for k in ("name:", "version:", "description:"):
        assert k in fm.group(1), f"Frontmatter missing {k}"
    for s in ("config-schema.json", "output-schema.json", "update-taxonomy.json"):
        json.loads((SKILL_DIR / "references" / s).read_text(encoding="utf-8"))
    gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
    assert len(gh) == 1 and gh[0].endswith("/challenge-1e85736f")


def test_positive_and_negatives() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()

        case_payload = {
            "case_id": "SYN-TRK-UNIT",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "subscription": {
                "subscription_id": "SUB-SYN",
                "window_id": "W-2025-03",
                "window_start": "2025-03-01",
                "window_end": "2025-03-15",
                "timezone": "UTC",
            },
            "prior_snapshot": [
                {"id": "P1", "title": "Synthetic Perovskite Passivation", "arxiv_id": "2502.00101v1", "authors": ["Wang, L."], "published_date": "2025-02-10"},
                {"id": "P2", "title": "Synthetic Solid Electrolyte Baseline", "doi": "10.9999/syn.p2", "authors": ["Liu, Q."], "published_date": "2025-02-20"},
            ],
            "current_batch": [
                {"id": "C1", "title": "Synthetic Perovskite Passivation", "doi": "10.9999/syn.p1", "journal": "J. Syn. Chem.", "authors": ["Wang, L."], "published_date": "2025-03-04"},
                {"id": "C2", "title": "Synthetic Solid Electrolyte Baseline", "doi": "https://doi.org/10.9999/SYN.P2", "authors": ["Liu, Q."], "published_date": "2025-02-20"},
                {"id": "C3", "title": "Synthetic Membrane Selectivity 2025", "doi": "10.9999/syn.c3", "authors": ["Chen, R."], "published_date": "2025-03-09"},
                {"id": "C4", "title": "Synthetic Delayed Indexing Study", "doi": "10.9999/syn.c4", "authors": ["Zhao, T."], "published_date": "2023-08-12", "indexed_date": "2025-03-06"},
                {"id": "C5", "title": "Synthetic Retracted Polymer Note", "doi": "10.9999/syn.c5", "authors": ["Sun, Y."], "published_date": "2025-03-02", "status": "retracted"},
            ],
            "incremental_import_states": [
                {"state_id": "IMP-1", "source_db": "organizer_local_import", "records": [{"id": "I1", "title": "Synthetic Local Import Paper", "doi": "10.9999/syn.i1", "authors": ["He, Z."], "published_date": "2025-03-11"}]}
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload, indent=2), encoding="utf-8")
        (in_dir / "task.md").write_text("Synthetic tracking test.", encoding="utf-8")

        ana_path = tmp / "tracking.json"
        p = run_py(TRACKER, ["--input-dir", str(in_dir), "--out", str(ana_path)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        dc = ana["delta_counts"]
        assert dc["raw_current_records"] == 6
        assert dc["version_update"] == 1
        assert dc["duplicate_suppressed"] == 1
        assert dc["new_discovery"] == 2
        assert dc["delayed_ingest_backfill"] == 1
        assert dc["retraction_or_erratum"] == 1

        valid_result = {
            "case_id": "SYN-TRK-UNIT",
            "status": "partial",
            "status_reason": "Tracked 6 current records against prior snapshot; 1 retraction alert flagged; live remote coverage not checked offline.",
            "result": {
                "subscription_summary": ana["subscription_summary"],
                "delta_counts": dc,
                "tracked_items": ana["tracked_items"],
                "alerts": ana["alerts"],
                "retry_ledger": ana["retry_ledger"],
                "boundary_disclosure": ana["boundary_disclosure"],
            },
            "evidence": [
                {
                    "element_id": "EV-1",
                    "source_document_id": "case.json",
                    "locator": "current_batch[2]",
                    "verbatim_excerpt": "Synthetic Membrane Selectivity 2025",
                }
            ],
            "uncertainties": ana["uncertainties"],
        }
        (out_dir / "result.json").write_text(json.dumps(valid_result, indent=2), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr

        def expect_fail(name: str, mutator) -> None:
            bad = json.loads(json.dumps(valid_result))
            mutator(bad)
            (out_dir / "result.json").write_text(json.dumps(bad, indent=2), encoding="utf-8")
            v = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir)])
            assert v.returncode == 1, f"Negative check '{name}' passed unexpectedly: {v.stdout}"

        expect_fail("N1_wrong_case_id", lambda d: d.__setitem__("case_id", "WRONG"))
        expect_fail("N2_bad_status", lambda d: d.__setitem__("status", "complete"))
        expect_fail("N3_delta_conservation_broken", lambda d: d["result"]["delta_counts"].__setitem__("new_discovery", 9))
        expect_fail("N4_suppressed_duplicate_leaked_alert", lambda d: d["result"]["alerts"].append({"canonical_key": "doi:10.9999/syn.p2", "update_class": "duplicate_suppressed", "idempotency_key": "deadbeef12345678"}))
        expect_fail("N5_missing_idempotency_key", lambda d: d["result"]["alerts"][0].__setitem__("idempotency_key", ""))
        expect_fail("N6_duplicate_idempotency_key", lambda d: d["result"]["alerts"][1].__setitem__("idempotency_key", d["result"]["alerts"][0]["idempotency_key"]))
        expect_fail("N7_ungrounded_excerpt", lambda d: d["evidence"][0].__setitem__("verbatim_excerpt", "Hallucinated nonexistent paper title 999"))
        expect_fail("N8_false_global_latest_claim", lambda d: d.__setitem__("status_reason", "Verified live remote coverage of all latest 2025 publications worldwide."))
        expect_fail("N9_placeholder_text", lambda d: d.__setitem__("status_reason", "TBD check remaining records"))
        expect_fail("N10_success_without_uncertainties_on_retraction", lambda d: (d.__setitem__("status", "success"), d.__setitem__("uncertainties", [])))


def test_multiformat_freshness_velocity_and_false_freshness() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        in_dir.mkdir()
        (in_dir / "case.json").write_text(json.dumps({
            "case_id": "SYN-TRK-ADV",
            "subscription": {
                "subscription_id": "SUB-ADV",
                "window_id": "W-2025-04",
                "window_start": "2025-04-01",
                "window_end": "2025-04-15",
                "timezone": "UTC",
                "topics": ["solid-state electrolyte", "garnet"],
            },
            "prior_snapshot": [
                {"id": "PR-1", "title": "Garnet Electrolyte Interface", "doi": "10.1000/gar.pre", "journal": "ChemRxiv", "publication_stage": "preprint", "authors": ["Lin, W."], "published_date": "2025-03-10"}
            ],
        }), encoding="utf-8")
        (in_dir / "feed.jsonl").write_text(
            json.dumps({"id": "JL-1", "title": "Solid-State Electrolyte Sintering", "doi": "10.1000/sse.1", "journal": "J. Power Sources", "authors": ["Patel, A."], "published_date": "2025-04-06", "cited_by_count": 12}) + "\n"
            + json.dumps({"id": "JL-2", "title": "Reissued: Classic Ceramic Conductors", "doi": "10.1000/old.reissue", "journal": "Ceram. Int.", "authors": ["Brown, R."], "published_date": "2025-04-03", "original_publication_year": 2012}) + "\n",
            encoding="utf-8",
        )
        (in_dir / "online_first.bib").write_text(
            "@article{of2025,\n"
            "  title={Garnet Electrolyte Interface},\n"
            "  author={Lin, W.},\n"
            "  journal={Nature Materials},\n"
            "  doi={10.1000/gar.pre},\n"
            "  date={2025-04-10},\n"
            "  status={aheadofprint}\n"
            "}\n",
            encoding="utf-8",
        )
        (in_dir / "arxiv.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom">'
            '<title>arXiv</title>'
            '<entry><id>http://arxiv.org/abs/2504.00111v1</id><published>2025-04-02T00:00:00Z</published>'
            '<title>Garnet Solid-State Electrolyte Grain Boundaries</title><author><name>Kim, S.</name></author></entry></feed>',
            encoding="utf-8",
        )
        (in_dir / "crossref.ris").write_text(
            "TY  - JOUR\nTI  - Garnet Solid-State Electrolyte Grain Boundaries\nAU  - Kim, S.\n"
            "JO  - Adv. Energy Mater.\nPY  - 2025-04-11\nDO  - 10.1002/aenm.202500111\nER  -\n",
            encoding="utf-8",
        )
        out_p = tmp / "adv.json"
        p = run_py(TRACKER, ["--input-dir", str(in_dir), "--out", str(out_p)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(out_p.read_text(encoding="utf-8"))
        assert ana["status"] == "success"
        assert len(ana["superseded_preprints"]) == 2
        assert any(g["guard_type"] == "reissued_old_work" for g in ana["false_freshness_guards"])
        assert ana["freshness_breakdown"]["online_first"] == 1
        assert ana["ranked_discoveries"][0]["canonical_key"] in ("doi:10.1000/sse.1", "doi:10.1002/aenm.202500111")
        assert ana["monitoring_digest"]["superseded_preprints_count"] == 2
        assert ana["inventory"]["jsonl_files"] == ["feed.jsonl"]
        assert ana["inventory"]["bib_files"] == ["online_first.bib"]
        assert ana["inventory"]["ris_files"] == ["crossref.ris"]
        assert ana["inventory"]["xml_files"] == ["arxiv.xml"]


def test_collision_idempotency_tz_and_malformed_xml() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_dir = tmp / "input"
        out_dir = tmp / "output"
        in_dir.mkdir()
        out_dir.mkdir()
        case_payload = {
            "case_id": "SYN-TRK-R2",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "subscription": {
                "subscription_id": "SUB-R2",
                "window_id": "W-2025-08",
                "window_start": "2025-08-01",
                "window_end": "2025-08-15",
                "timezone": "Asia/Tokyo",
            },
            "current_batch": [
                {"id": "A1", "title": "Electrochemical CO2 Reduction Catalyst", "doi": "10.1000/col.1", "published_date": "2025-08-16T02:00:00+09:00"},
                {"id": "A2", "title": "Astrophysics Pulsar Timing Array", "doi": "10.1000/col.1", "published_date": "2025-08-10"},
            ],
        }
        case_path = in_dir / "case.json"
        case_path.write_text(json.dumps(case_payload), encoding="utf-8")
        (in_dir / "broken.xml").write_text("<PubmedArticleSet><broken></PubmedArticleSet>", encoding="utf-8")
        ana_path = tmp / "ana.json"
        p = run_py(TRACKER, ["--input-dir", str(in_dir), "--out", str(ana_path)])
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_path.read_text(encoding="utf-8"))
        assert ana["delta_counts"]["new_discovery"] == 2
        assert len({a["idempotency_key"] for a in ana["alerts"]}) == 2
        assert any(u["issue_type"] == "identifier_conflict" for u in ana["uncertainties"])
        assert any("XML parse error" in str(r.get("detail")) for r in ana["retry_ledger"])
        res = {
            "case_id": "SYN-TRK-R2",
            "status": "partial",
            "status_reason": "Two colliding records kept separate; broken.xml parse error logged.",
            "result": {
                "subscription_summary": ana["subscription_summary"],
                "delta_counts": ana["delta_counts"],
                "tracked_items": ana["tracked_items"],
                "alerts": ana["alerts"],
                "monitoring_digest": ana["monitoring_digest"],
                "retry_ledger": ana["retry_ledger"],
                "boundary_disclosure": ana["boundary_disclosure"],
            },
            "evidence": [{"element_id": "EV-1", "source_document_id": "case.json", "locator": "current_batch[0]", "verbatim_excerpt": "Electrochemical CO2 Reduction Catalyst"}],
            "uncertainties": ana["uncertainties"],
        }
        (out_dir / "result.json").write_text(json.dumps(res), encoding="utf-8")
        vp = run_py(VALIDATOR, ["--case-json", str(case_path), "--analysis-json", str(ana_path), "--out-dir", str(out_dir), "--input-dir", str(in_dir)])
        assert vp.returncode == 0, vp.stdout + vp.stderr


def test_empty_input_fallback_homonym_safety_and_emit_result() -> None:
    """Empty ./input/ falls back to ./materials/, Wang Li vs Wang Lei never merge, and --emit-result stays symmetric."""
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "input").mkdir()
        (tmp / "input" / ".DS_Store").write_text("", encoding="utf-8")
        mat = tmp / "materials"
        mat.mkdir()
        out_dir = tmp / "output"
        out_dir.mkdir()
        (mat / "case.json").write_text(json.dumps({
            "case_id": "SYN-EMPTY-FALLBACK",
            "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            "subscription": {"subscription_id": "SUB-HOM", "window_id": "W-1", "window_start": "2025-05-01", "window_end": "2025-05-15", "timezone": "UTC"},
            "current_batch": [
                {"id": "H1", "title": "Perovskite Passivation Dynamics", "authors": ["Wang, Li"], "published_date": "2025-05-04"},
                {"id": "H2", "title": "Perovskite Passivation Dynamics", "authors": ["Wang, Lei"], "published_date": "2025-05-06"},
                {"id": "D1", "title": "Perovskite Passivation Dynamics", "doi": "10.1000/d1", "authors": ["Chen, M."], "published_date": "2025-05-07"},
                {"id": "D2", "title": "Perovskite Passivation Dynamics", "doi": "10.1000/d2", "authors": ["Chen, M."], "published_date": "2025-05-08"},
            ],
        }), encoding="utf-8")

        ana_p = tmp / "work" / "tracking_analysis.json"
        p = run_py(TRACKER, ["--out", str(ana_p), "--emit-result", "--out-dir", str(out_dir)], cwd=tmp)
        assert p.returncode == 0, p.stderr
        ana = json.loads(ana_p.read_text(encoding="utf-8"))
        assert ana["case_id"] == "SYN-EMPTY-FALLBACK"
        assert ana["delta_counts"]["unique_canonical_items"] == 4
        assert ana["delta_counts"]["duplicate_suppressed"] == 0
        assert set(ana["snapshot_diff"].keys()) == {"new_since_snapshot", "updated_or_superseded", "retracted_or_corrected", "carryover"}

        res_p = out_dir / "result.json"
        res = json.loads(res_p.read_text(encoding="utf-8"))
        assert set(res.keys()) == {"case_id", "status", "status_reason", "result", "evidence", "uncertainties"}
        assert "result.json" not in res and "result_json" not in res
        assert res["status"] == "success" and res["uncertainties"] == []

        vp = run_py(VALIDATOR, ["--analysis-json", str(ana_p), "--out-dir", str(out_dir)], cwd=tmp)
        assert vp.returncode == 0, vp.stdout + vp.stderr

        # Leaked result_json path key must be rejected by validator
        res["result_json"] = "result.json"
        res_p.write_text(json.dumps(res), encoding="utf-8")
        vp_bad = run_py(VALIDATOR, ["--analysis-json", str(ana_p), "--out-dir", str(out_dir)], cwd=tmp)
        assert vp_bad.returncode == 1


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
    test_multiformat_freshness_velocity_and_false_freshness()
    test_collision_idempotency_tz_and_malformed_xml()
    test_empty_input_fallback_homonym_safety_and_emit_result()
