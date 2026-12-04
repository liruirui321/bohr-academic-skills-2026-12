# Patent & Technical Literature Search Playbook (`challenge-ad3e9357`)

## 1. Patent Number & Date Discipline

- Always separate:
  - **Application Number** (`US16/123,456`, `PCT/US2020/012345`, `CN202010123456.X`)
  - **Publication Number** (`US20210123456A1`, `WO2021/123456A1`, `EP3812345A1`, `CN112345678A`)
  - **Grant Number** (`US11234567B2`, `EP3812345B1`, `CN112345678B`)
  - **Priority Number** (earliest priority claim, distinct from PCT/national filing date)
- **Kind codes matter**: `A1`/`A2` indicate unexamined/search-report publications; `B1`/`B2`/`C` indicate granted patents (jurisdiction-specific). Never treat an `A1` publication as a granted right.

## 2. Patent Family Scope & Boundaries

- **Simple Family (DOCDB)**: Members sharing identical priority document(s).
- **Extended Family (INPADOC)**: Members connected transitively via any shared priority.
- **Strict Local-Corpus Rule**: Observed priority or citation links inside a finite local corpus do **not** prove an exhaustive patent family and do **not** imply equal claim scope across jurisdictions (claims frequently narrow during prosecution or national phase). Always record:
  - `is_exhaustive_family: false` (unless verified against a complete official family table explicitly included in `/input`)
  - `equal_claim_scope_assumed: false`

## 3. Legal Status Verification & Lag Honesty

- Current legal status (`in_force`, `lapsed`, `expired`, `withdrawn`, `rejected`, `pending`) can change daily via annuity non-payment, opposition, or abandonment.
- Secondary aggregators or historical PDF facsimiles **never** certify current official legal status.
- When no live official registry response dated for the current `query_date` exists in `/input`, set `current_official_legal_status: "unknown"` and document `observed_status_date`, `status_source`, and lag risk in `uncertainties[]`.

## 4. Claims Versioning & No-FTO Boundary

- Every claim discussion must cite `patent_id`, `claim_version` (`application` | `granted` | `amended` | `unverified_ocr`), `source_document_id`, and `page`.
- **Forbidden Legal Conclusions**: Never render freedom-to-operate (FTO), infringement, or invalidity rulings. Keep analysis strictly descriptive and source-located.

## 5. Authorization Tiering (Green / Yellow / Red)

- **Green**: Public official open data or organizer-authorized local files — full metadata and verbatim excerpts permitted.
- **Yellow**: Partial metadata / time-limited or attribution-restricted extracts — summarize fields only within license scope; flag display limits.
- **Red**: Paywalled commercial DBs or confidential internal docs — never scrape, bypass auth, or output restricted full text; provide degraded query-template guidance instead.
