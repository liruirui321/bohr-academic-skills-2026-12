# Synthetic End-to-End Walkthrough (`challenge-308a6fdc`, Writing 01)

> **Notice**: 100% synthetic example for interface and workflow demonstration only (`synthetic_example: true`). Not a formal test case.

## 1. Synthetic Input Layout
- `case.json`: `case_id = "SYN-W01-001"`, requests a Methods + Results section draft from experimental notes (`materials/lab_notes.md`) and BibTeX references (`materials/refs.bib`).
- `materials/lab_notes.md`: Documents an observational cohort (`n = 64`), mean age `54.2 years`, recovery rate `78.1%`, `P = 0.012`, and Table 1 summary.
- `materials/refs.bib`: Contains `chen2023cohort` (`doi = {10.1000/syn.2023.01}`).

## 2. Commands Run
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/audit_and_index_materials.py \
  --input-dir /tmp/syn_w01/input --out /tmp/syn_w01/work/material_index.json

PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build_result_contract.py \
  --case-json /tmp/syn_w01/input/case.json \
  --index /tmp/syn_w01/work/material_index.json \
  --draft /tmp/syn_w01/work/draft_manuscript.md \
  --meta /tmp/syn_w01/work/writing_meta.json \
  --out-dir /tmp/syn_w01/output

PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validate_writing_output.py \
  --case-json /tmp/syn_w01/input/case.json \
  --index /tmp/syn_w01/work/material_index.json \
  --out-dir /tmp/syn_w01/output
```

## 3. Expected Outcome
- `validate_writing_output.py` returns `{"valid": true, "errors": []}` (`exit 0`).
- Missing ethics approval number is flagged in `deliverable.missing_sections_or_fields` and `uncertainties` rather than fabricated.
