# Literature & Material Auto-Classification Playbook (`challenge-666fefb0`)

## 1. Classification Hierarchy & Multi-Topic Boundary
- Organize into deterministic folders: `{primary_category}/{doc_type}/{year_or_undated}/{canonical_filename}`.
- Determine `primary_category` from explicit taxonomy rules in `case.json`, companion metadata, or grounded text/abstract keyword evidence (falling back to `uncategorized` rather than guessing).
- If a document matches multiple topics, assign the highest-scoring topic (lexicographic tie-break) as `primary_category` and record remaining topics in `secondary_categories[]` without duplicating physical files.

## 2. Controlled Tag Generation (Anti-Explosion)
- Normalize raw extracted terms through `synonym_map` in `controlled-tag-vocab.json`.
- Cap `controlled_tags` at `<= 6` unique canonical tags per document.
- Record `tag_source` (`metadata` | `text_content` | `taxonomy_rule`).

## 3. Fallback-Safe Auto-Naming
- Standard template: `{FirstAuthor}-{Year}-{ShortTitle}.{ext}` when all three fields are verified.
- Fallback template when author or title is missing: `{DocType}-{YearOrUndated}-{CleanStem}.{ext}`.
- Sanitize special characters (`<>:"/\|?*`), collapse whitespace to `_`, cap filename length at `96` chars, and append `_{sha256[:8]}` if a target path collision occurs.

## 4. Version Differentiation & Non-Overwriting Dedup
- Exact byte-identical files (`sha256` match) -> archive secondary copies to `_duplicates_archive/`.
- Logical version families (`published` > `revised` > `preprint` > `supplementary`) -> keep every distinct version in `version_groups[]` with `keep_primary` and `archive_secondary` roles; never overwrite earlier versions.
