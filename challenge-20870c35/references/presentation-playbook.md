# Academic Presentation Organization Playbook (`challenge-20870c35`, v2.0)

## 1. Audience-Level & Time-Budget Calibration

| `audience_level` | Primary Goal | Background & Jargon | Time Allocation Rule |
| --- | --- | --- | --- |
| `specialist_conference` | Prove novelty & headline SOTA gain quickly | Domain jargon ok; <= 1 framing slide | `1.0–1.5 min/core slide`; `sum <= talk_duration_minutes` |
| `interdisciplinary` | Convey intuition & cross-field value | Define acronyms; avoid unglossed math walls | `1.2–2.0 min/core slide`; move equations to `backup_qa` |
| `thesis_defense` | Defend originality, rigor & boundaries | Formal definitions + full baseline contrast | `1.2–2.0 min/core slide`; triage appendix to `backup_qa` |
| `lab_group_meeting` | Diagnose bottlenecks & align next steps | Minimal background; foreground ablations/failures | `1.0–1.8 min/core slide`; raw logs to `backup_qa` |

## 2. Strict 1-Claim-Per-Slide Arc & Evidence Binding

- **Narrative Arc**: Order live slides cleanly along `hook_gap -> method_design -> quantitative_evidence -> ablation_limitation -> takeaway` rather than dumping paper sections verbatim.
- **Unique `key_claim`**: Every slide must state one falsifiable takeaway sentence (never generic labels like `"Results"` or `"Methods"` and never duplicating another slide's claim).
- **Verbatim Metric & Figure Binding**: Every quantitative number, percentage, p-value, or `Fig./Table` on a slide must bind via `evidence_refs` / `source_mappings` to an actual `/input` `source_document_id`, `locator`, and `verbatim_excerpt`. **Zero ungrounded metric claims or vague slide-only hype.**
- **Zero Overstuffed Slides**: Keep `on_slide_bullets <= 5` concise phrases (`<= 140 chars` each); place transitions, pacing cues, and spoken context in distinct `speaker_notes` (Jaccard `<= 0.72`).

## 3. Visual vs. Backup-Slide Triage

- Tag each slide `slide_role` (`core_visual` | `core_text` | `backup_qa`) and `is_backup` (`true`/`false`).
- When appendix tables, extended ablations, or sensitivity sweeps exceed `talk_duration_minutes`, move them to `backup_qa` (`is_backup: true`, `allocated_minutes: 0`) and cross-reference them in `qa_prep[].target_slide`.

## 4. Master Template, Preview & Honest Status Rules

- Preserve master `slide_layouts[]`, theme dimensions, and image aspect ratios without text/figure overlap.
- Attempt real PDF/PNG preview rendering (`soffice` + `pdftoppm`). If `soffice` is absent, set `render_status: "renderer_unavailable"` honestly in `render_artifacts` while keeping `status: "success"` and `uncertainties: []` on clean solvable decks.
