# Synthetic G02 Walkthrough

1. Run `inspect_relation_case.py` on `/input/case.json` to inspect `original.png` (e.g., landscape `960x480`), detect target orientation (`vertical`), and normalize `relations.json` into `/app/work/diagram_spec.json`.
2. Verify all convergent arrows (`S1 -> HUB`, `S2 -> HUB`) and negative feedback (`EFF -| HUB`) match `relations.json` and mark `original_error` on reversed edges.
3. Run `render_relation_diagram.py` to generate portrait `/app/output/figure.png`, `/app/output/changes.md`, `/app/output/render_manifest.json`, and `/app/output/result.json`.
4. Run `audit_relation_output.py` until exit code `0` confirms all 10 checks pass.
