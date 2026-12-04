# Research Library & File Management Playbook (`challenge-2bfd9194`)

## 1. Content-Hash vs Filename Identity
- Compute `sha256` on every readable file in `/input` (excluding `case.json` and `task.md` control descriptors).
- Two files with identical `sha256` are **exact content duplicates** regardless of differing filenames or alias directories.
- Two files with the same or similar filename but different `sha256` are **distinct versions or collisions**—never overwrite one with the other.

## 2. Version-Chain Reconstruction
1. Extract version indicators from administrative version notes, `aliases` / `version_notes` in `case.json`, or filename markers (`v1`, `v2`, `draft`, `rev`, `final`, `preprint`, `published`, `SI`).
2. Group related files by `(logical_doc_id or norm_stem or doi)`.
3. Order chain nodes chronologically/semantically (`draft`/`v1`/`preprint` -> `revised`/`v2` -> `published`/`final`), explicitly setting `active_version` and `archived_versions`.

## 3. Metadata Provenance Rule
- Every populated metadata field (`title`, `authors`, `year`, `doi`, `doc_type`, `project`) must carry a provenance pointer (`metadata_provenance[field]`), e.g. `companion_metadata.csv:row3`, `pdf_text`, or `case.json:version_notes[0]`.
- Missing fields remain `null` and are listed in `missing_metadata_fields`. Never hallucinate Zotero tags, DOIs, or author names.

## 4. Non-Destructive Materialization & Rollback
- Copy readable primary files to `{doc_type}/{year_or_undated}/{clean_name}` and duplicate aliases to `_duplicates_archive/{short_hash}_{clean_name}`.
- Recompute `sha256` at the target path to assert `hash_verified: true`.
- Emit `operations_log[]` and `rollback_plan[]` so every move/copy/rename is 100% reversible and auditable.
