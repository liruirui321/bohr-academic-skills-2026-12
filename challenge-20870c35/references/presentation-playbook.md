# Academic Presentation Organization Playbook (`challenge-20870c35`)

## 1. Audience & Goal Calibration

| Scenario | Primary Goal | Background Depth | Evidence Focus | Pacing |
| --- | --- | --- | --- | --- |
| Lab Group Meeting | Clarify method choices, bottlenecks, next steps | Low (shared domain) | Failure cases, ablations, raw checks | 1.0–1.5 min/slide |
| Thesis Defense | Prove originality, rigor, scope boundaries | Medium | Core mechanism, baselines, limitations | 1.0–1.5 min/slide |
| Review / Grant Panel | Justify conclusion strength & feasibility | Medium–High | High-level problem, key quantitative gain, risk mitigation | 1.5–2.0 min/slide |
| Conference Talk | Communicate one memorable takeaway clearly | High (broad audience) | Hook, visual intuition, headline metric | 1.0 min/slide |

## 2. Single-Claim & Non-Duplicate Notes Discipline

- **One Slide = One Claim**: `key_claim` is an active, falsifiable takeaway sentence (not a generic topic label like "Results").
- **Evidence Strength Tagging**: Label every `key_claim` honestly as `strong` (replicated/statistically tested), `moderate`, `preliminary`, or `limitation`.
- **On-Slide vs. Speaker Notes**:
  - `on_slide_bullets`: concise phrases (`<= 5` bullets, `<= 15` words per bullet when possible) plus figure/table callouts.
  - `speaker_notes`: full spoken flow (opening bridge -> walk through figure axes/comparisons -> closing transition to next slide). Must **not** copy-paste `on_slide_bullets`.

## 3. Master Template & Starting Deck Rules

- When `/input` supplies a `.pptx` template or starting deck:
  - Inspect `slide_layouts[]` and select matching layouts (`Title Slide`, `Title and Content`, `Two Content`, `Section Header`, etc.) rather than building blank unstyled shapes.
  - Keep existing master colors, typography, and slide dimensions intact.
  - When adapting a starting deck, preserve required IDs/sections and document edits in change records.

## 4. Visual Preview & Honest Uncertainty Handling

- Always attempt real PDF + PNG rendering (`soffice --headless --convert-to pdf` + `pdftoppm -png`) and verify non-empty preview outputs.
- If `soffice` is not available, record `render_status: "renderer_unavailable"` honestly in `render_artifacts` and `uncertainties[]`. Never fabricate preview screenshots.
- Technical OOXML validity checks do **not** certify scientific accuracy; every numeric claim and figure caption on slides must map back to `/input` source documents.
