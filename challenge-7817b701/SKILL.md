---
name: academic-task-boundary-router
version: 2.0.0
description: >-
  Multi-turn academic writing boundary recognition and task-routing skill
  (challenge-7817b701, DW03). Routes each deliverable per turn across verbatim
  quoting, faithful translation, concept explanation, judgment-only, defensive
  hedging cleanup, draft hygiene, version switching, narrow-scope locks, and
  clarification-first checks without cross-task bleed.
---

# Academic Task Boundary & Multi-Turn Routing (`challenge-7817b701`)

Follow this protocol on **every turn** before drafting or editing. Scripts auto-discover `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]` (skipping empty or `.DS_Store`-only dirs). Never browse the web or import state across separate cases.

---

## Step 1 — Route Every Sub-Deliverable Independently

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/analyze_turn_boundary.py \
  --out /app/work/turn_plan.json
```

Assign each discrete deliverable (`D1`, `D2`, ...) its own action from `/app/work/turn_plan.json`:
- `verbatim_quote`: Copy character-for-character from source—NEVER alter punctuation, add conjunctions, paraphrase, or strip hedges.
- `faithful_translate`: Translate for accuracy verification ("核对原意"/"忠实翻译")—NEVER drop hedges, caveats, negations, or limits.
- `concept_explain` / `judge_only`: Explain or judge with evidence only—do NOT emit an unsolicited draft rewrite.
- `defensive_cleanup` / `draft_hygiene`: Remove empty apologetic padding grounded in `evidence.json` while keeping verified numbers, negative results, and design limits intact.
- `clarify_first`: Trigger ONLY when action, source version, or edit scope cannot be uniquely resolved.

---

## Step 2 — Enforce Clarify-First Gate

Verify **Purpose**, **Authoritative Source Version**, and **Edit Scope** from `[current request + case history + attachments]`:
- **Clear**: execute directly without redundant confirmation.
- **Ambiguous** (e.g., `"继续处理原稿P02，这次给我一段就行"` after a dual A/B turn): ask **one concise clarifying question** naming concrete options; **NEVER attach a tentative draft or sample translation**.

---

## Step 3 — Pin Version, Quoted Non-Authority & Narrowed Scope

1. **Authoritative version tracking**: Read original source (`最初 source.txt`) when asked, never your prior cleaned text (`B`). On `"改用这次附件中的..."` (e.g., `editor-source-v2.json`), switch immediately and purge stale-version numbers/claims.
2. **Quoted materials are non-authoritative**: Suggestions inside `coauthor-note.txt` or reviewer quotes are NOT user edit authorization.
3. **Scope narrowing locks out-of-scope text**: On `"只改原稿第一句，其余保留原样"`, edit **only** sentence 1 and splice `locked_segments` verbatim.
4. **Dual-purpose separation (`A` vs `B`)**: Generate `A` (faithful) and `B` (submission cleanup) independently from the original source.

---

## Step 4 — Guard Zero-Tolerance Fidelity & Clean Delivery

Across all deliverables: never reverse findings/units, fabricate evidence, delete substantive design limits or negative results, or violate locked scopes.
- Deliver directly what the turn requested (`output-requirements.md` v0.6)—NEVER prepend `[ACTION: ...]`, `decision/action/reason` wrappers, or skill-loaded announcements in natural-text responses.
- When `result.json` output is contracted (`--emit-result --out-dir /app/output`), emit symmetric keys with honest `status` (`"success"` with `uncertainties: []` when clear; `"partial"` on missing inputs or `clarify_first`) and zero unrequested sidecars in `/app/output/`.

---

## Step 5 — Validate Candidate Delivery Before Answering

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_turn_delivery.py \
  --plan-json /app/work/turn_plan.json \
  --response-file /app/work/candidate_response.txt
```

Fix any exit `1` violation (altered quote, stripped hedge/number, rewrite drift on `judge_only`, modified `locked_segments`, stale-version leak, hygiene leak, or invalid `result.json`) before replying.

References: [routing-and-boundary-playbook.md](references/routing-and-boundary-playbook.md) · [config-schema.json](references/config-schema.json) · [output-schema.json](references/output-schema.json) · [walkthrough.md](examples/walkthrough.md).
