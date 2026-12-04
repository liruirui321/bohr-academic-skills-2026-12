# Relation Diagram Arrow Correction & Layout Reflow Playbook (G02)

## 1. Core Scientific Fidelity Invariants
1. **Zero Silent Node/Label Drops**: Every node and label present in `relations.json` (and verified scientific elements in `original.png`) MUST appear in `figure.png`. Never delete nodes or qualifiers to make a tight layout fit—instead expand canvas dimensions along the primary flow axis.
2. **Exact Source -> Target Polarity**: Arrowheads always point **to `target`** from `source`:
   - Convergent mechanism (`A -> C`, `B -> C`): arrowheads terminate on `C` at distinct spaced border ports, never reversing to `C -> A`.
   - Divergent mechanism (`A -> B`, `A -> C`): arrowheads originate from distinct ports on `A` and terminate on `B`, `C`.
   - Inhibition (`-|`): perpendicular T-bar terminates at `target` (e.g., `#C0392B` crimson or dark stroke).
   - Bidirectional (`<->`): arrowheads at both ends; opposing unidirectional edges (`A -> B` and `B -> A`) are drawn as two separate parallel offset paths (`±14 px`), NEVER merged into a single ambiguous line.
   - Feedback / cyclic edges (`layer(target) <= layer(source)`): routed cleanly along outer side corridors (`left` or `right` for vertical layout; `top` or `bottom` for horizontal layout) so lines never cut across intermediate node boxes.

## 2. Layout Reflow Rules (`horizontal` <-> `vertical`)
- **Vertical (`TB`, Portrait)**: Primary flow top-to-bottom (`height > width`, aspect ratio typically `1:1.25` to `1:1.8`). Nodes in the same topological layer share a horizontal row; multi-layer flows stack vertically with `>= 84 px` inter-layer gap for readable edge labels.
- **Horizontal (`LR`, Landscape)**: Primary flow left-to-right (`width > height`, aspect ratio typically `1.3:1` to `2.0:1`). Nodes in the same layer share a vertical column with `>= 110 px` inter-layer gap to accommodate horizontal label pills without truncation.
- **Port Distribution**: When `k` incoming or outgoing edges attach to one side of a node box of span `L`, space attachment ports across `[0.2L, 0.8L]` ordered by the partner node's transverse coordinate to eliminate line crossings near node boundaries.

## 3. Collision Avoidance & Typography
- **Supersampled Crisp Rendering**: Render at `2x` resolution (`scale=2`) in RGB and downsample with `Image.Resampling.LANCZOS` for anti-aliased lines, arrowheads, rounded rectangles, and text.
- **Pill Labels on Edges**: Place edge labels inside white-filled rounded pill badges with thin matching borders. Test candidate slots (`t = 0.50, 0.36, 0.64, 0.25, 0.75` plus transverse nudges) against all node boxes and already-placed edge pills.
- **Font Fallback Matrix (macOS + Linux Harbor)**:
  - `Arial Unicode.ttf`, `PingFang.ttc`, `Hiragino Sans GB.ttc`, `NotoSansCJK-Regular.ttc`, `NotoSansSC-Regular.otf`, `wqy-zenhei.ttc`, `DejaVuSans.ttf`.

## 4. When to Use Path A vs Path B
- **Path A (Primary Deterministic Engine)**: Use `render_relation_diagram.py` whenever the task is a node-and-arrow flowchart, mechanism diagram, signaling pathway, or framework diagram fully specified by `relations.json` + `task.md`. Guarantees 100% arrow direction accuracy and zero overlapping boxes.
- **Path B (Hybrid / Image-Editor Fallback)**: Only if `capability_scope.json` explicitly authorizes generative image editing AND `original.png` contains photographic/hand-drawn anatomical assets that cannot be represented as styled schematic boxes. Even then, lock `relations.json`, audit every edge direction visually, and never fabricate automated collision metrics.
