# Multi-Database Federated Search & Merge Provenance (`challenge-5c918ff0`)

Zero-dependency (Python 3.9+ stdlib) multi-database federated literature search normalizer, native syntax translator, PRISMA reconciler, homonym-guarded deduplicator, and coverage/date/language bias auditor.

## Scope & Zero-Dependency Design
- **Stdlib-only**: `merge_multidb.py` and `validate_multidb_output.py` run cleanly on Python 3.9+ standard library (`pdftotext` probed opportunistically if PDFs exist).
- **Resilient Path Discovery**: Both CLI scripts accept `--input-dir` and `--case-json` optionally and fall back cleanly across `[explicit, /input, /app/input, ./input, ./materials, .]`, never crashing when `/input` is absent.
- **Offline Provenance Boundary**: Explicitly sets `live_remote_coverage: "not_checked_offline"` and `global_novelty_claim: false`.

## Quick CLI Usage
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/merge_multidb.py --input-dir ./input --out ./work/multidb_merge.json --md-out ./work/multidb_report.md
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validate_multidb_output.py --case-json ./input/case.json --merge-json ./work/multidb_merge.json --out-dir ./output
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/
```

## Failure-Mode Self-Checks vs. Baseline
| Failure Mode | Baseline Gap | Guardrail Implemented |
| --- | --- | --- |
| Mechanical query copy | Missing WoS/IEEE syntax & silent tag drift | Native syntax matrix (`PubMed`, `Scopus`, `WoS TS=`, `IEEE`, `CNKI`, `OpenAlex`, `arXiv`, `Crossref`) + `query_drift` detection |
| Duplicate counting & homonyms | Common surname collisions (`Zhang, W.` vs `Zhang, L.`) | `authors_compatible` surname + initial guard, ID-collision gate (`< 0.55`), erratum/target separation |
| PRISMA accounting mismatch | Implicit hit totals without reconciliation check | `merge_summary.prisma_reconciliation` verifies `sum(db_hits) - duplicates_merged_count == merged_unique_records` |
| Missing vs. unparsed conflation | Malformed DOIs/years coerced or dropped | Separates `missing_in_source` from `unknown_unparsed` and preserves `field_provenance` |
| Clean-case uncertainty bloat | Journal abbreviations polluted `uncertainties[]` | Logs abbreviation variants in `field_conflicts[]` while keeping clean cases `status="success", uncertainties=[]` |
