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


def run_py(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True, check=False)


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

    fm = re.match(r"^---\n(.*?)\n---", (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"), re.DOTALL)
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

        print("ALL challenge-1e85736f TESTS PASSED (Harbor + Positive + 10 Negative Checks)")


if __name__ == "__main__":
    test_harbor_compliance()
    test_positive_and_negatives()
