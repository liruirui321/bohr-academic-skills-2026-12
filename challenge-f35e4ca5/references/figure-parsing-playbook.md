# Scientific Figure & Table Parsing Playbook (`challenge-f35e4ca5`)

## 1. Scope & Boundary Rules (Organizer Supplied Scope v2)

1. Parse **every provided image** in `organizer_supplied_scope.required_actual_image_files` (verifying file existence and SHA-256) and **every literal source table** in `material.json` (covering all `required_literal_source_table_ids`).
2. Captions referenced in body text (`Fig. 2`, `Fig. 3`, etc.) without an actual image file in `/input` belong in `unprovided_objects_gaps[]`. Never fabricate numeric curves, axes, or error bars for unprovided images.
3. Status semantics:
   - `answered`: All provided images and literal tables in scope are parsed cleanly (even if unreadable fields or unprovided captions are documented as gaps).
   - `partial`: One or more provided scope objects could not be parsed.
   - `insufficient_evidence`: Key source file/table required by the question lacks readable evidence.
   - `input_error`: Missing file, corrupt image, or SHA-256 mismatch.

## 2. Archetype Rules

- **Photos / Schematics (`photo_or_schematic`)**: Mark `axes_and_units.applicable = false`. Extract labeled components, flow arrows, scale bar if present, and panel labels (`A`, `B`, ...).
- **Line / Scatter / Kinetics (`line_scatter`)**: Identify `linear` vs `log10` vs `dual_y` axes, exact tick range, legend series mapping, and calibrate digitized readings with `is_approximate: true` and pixel error bounds.
- **Spectra (`spectrum`)**: Record x-axis wavenumber/wavelength/m/z units, peak centers & relative intensities; note that visual glyph outlines are not deconvolved physical peak shapes.
- **Bar / Box / Statistical Plots (`bar_box_stat`)**: Distinguish bar height vs box median/IQR vs whiskers; require explicit error-bar definition (`SD`, `SEM`, `95% CI`, or `unreported`), sample size `n`, and exact significance stars/p-values.
- **Micrographs (`micrograph`)**: Locate physical scale bar, convert pixel lengths via scale-bar ratio, and avoid guessing uncalibrated magnifications.

## 3. Epistemic Claim Taxonomy (`claims[]`)

- `direct_visual_read`: Directly observable text, tick, bar, or marker on the provided image.
- `literal_table_value`: Verbatim cell, header, or condition from `material.json` tables.
- `reasonable_inference`: Comparative trend or physical implication strictly bounded by observed elements.
- `cannot_determine`: Unreadable, occluded, unlabeled unit/error definition, or missing image data.
