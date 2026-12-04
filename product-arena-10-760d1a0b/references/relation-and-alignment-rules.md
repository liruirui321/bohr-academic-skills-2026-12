# Relation, Alignment & Multi-Hop Query Rules (V2 / Reading 15)

## 1. Metadata & Format Isolation
- `corpus-manifest.json`, `primary-material.json`, `secondary-material.json`, `secondary-publisher.xml`, and `material.json` are ingested with strict per-`source_id` metadata boundaries.
- Root DOI/title/authors belong solely to Paper 1. Multiple file formats of Paper 2 share one `source_id`.
- Non-PDF JATS/JSON corpora (`has_pdf_pages: false`) cite `paragraph_id` + `section`—never invent PDF `page: 1`.

## 2. Entity Normalization & Non-Merge Conflict Rules
- **Cross-paper concept merge (`scope: "cross_paper_concept"`)**: Only when identical full terms and abbreviations match across papers; paper-scoped `Sample`, `Dataset`, `Method`, and `Metric` nodes remain separate and link to the abstract concept via `PART_OF`.
- **Non-merge conflicts (`non_merge_conflicts[]`)**: Recorded whenever an acronym expands differently across papers or whenever shared method/material terminology covers distinct physical samples, datasets, or experimental conditions.

## 3. Multi-Hop Query & Cypher Deliverables
- `execute_graph_query()` performs 1-hop / 2-hop directed traversal across `nodes` and `edges` (`MATCH (s:Sample)-[*1..2]->(t)`), returning matched path subgraphs and verbatim paragraph citations.
- Outputs `/app/output/result.json`, `/app/output/knowledge_graph.json`, and `/app/output/knowledge_graph.cypher`.

## 4. Zero-Deadlock Validation (`validate_kg_output.py`)
- **Exit 1 ONLY on**: missing/invalid `/app/output/result.json`, empty deliverable (or missing required `output_contract` path), `case_id` mismatch when `case.json` specifies one, or unreplaced placeholder strings.
- **Exit 0 with `warnings`**: advisory checks for metadata bleed, fabricated PDF pages, verbatim excerpt checks, `non_merge_conflicts`, and `>=3` queries.
