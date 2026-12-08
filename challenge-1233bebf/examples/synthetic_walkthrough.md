# Synthetic G02 Walkthrough

Run inside any case directory (or pass `--input-dir` / `--case-json` explicitly); scripts auto-discover `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty or hidden-only directories:

1. Run `python3 -B scripts/inspect_relation_case.py --out /app/work/inspection.json --write-spec /app/work/diagram_spec.json` to inspect `original.png`, detect target orientation (`vertical` vs `horizontal`), and normalize `relations.json` into `/app/work/diagram_spec.json`.
2. Confirm all convergent/divergent arrows (`S1 -> HUB`, `S2 -> HUB`) and feedback/inhibition edges (`EFF -| HUB`) match `relations.json` and `task.md`, annotating `original_error` on corrected edges.
3. Run `python3 -B scripts/render_relation_diagram.py --spec-json /app/work/diagram_spec.json --out-dir /app/output --work-dir /app/work` to emit `/app/output/figure.png`, `/app/output/changes.md`, `/app/work/render_manifest.json`, and symmetric `/app/output/result.json`.
4. Run `python3 -B scripts/audit_relation_output.py --spec-json /app/work/diagram_spec.json --out-dir /app/output --work-dir /app/work` until exit code `0` confirms all 10 geometric, pixel, and contract checks pass.
