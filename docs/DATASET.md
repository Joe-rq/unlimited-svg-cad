# Dataset — mechanical CAD for Unlimited-SVG

## Choice: CAD-VGDrawing (Drawing2CAD, ACM MM 2025)

- 157,591 SVG→CAD pairs, train/val/test 90% / 5% / 5%.
- Source: DeepCAD (178,238 models); 176k processed in FreeCAD
  TechDraw, filtered to 161,407, then SVG sequence length ≤ 100
  kept → 157,591.
- Each model: 4 views — Front, Top, Right, FrontTopRight (isometric).
  SVG pre-processed: path simplification, dedup, reordering,
  200×200 viewBox. PNG via CairoSVG (224×224 in the paper; this repo
  re-renders at 2048 for Unlimited-SVG parity — see below).
- SVG commands: only LineTo (L) and CubicBézier (C), 8 params each.
  No `<text>`, no dimension lines, no title block.

## Token budget vs Unlimited-SVG's 30k cap

- Per view: ≤ 100 commands → roughly 500–1,500 tokens (estimate:
  ~10–15 tokens per command in the model's tokenizer).
- 4 views combined: ~2k–6k tokens. Well inside the 30k cap.
- Training sequence in this repo: 1,024 vision tokens + prompt +
  SVG target, capped at 3,072 tokens (`max_seq_len` in configs).
  Samples exceeding it are dropped in `prepare_data.py` and counted.

Strategy: train single-view first (isometric), split the 4 views
into separate samples (×4 data, ~630k samples). Multi-view only
after single-view quality holds.

## Known gaps (do not ignore)

1. No text / dimensions. Unlimited-SVG's strength is preserving
   small text; this dataset cannot teach it. Mitigation: Stage 2
   adds a TechDraw dimension pass via the Drawing2CAD export
   pipeline (released in that repo), or mix in a small annotated set.
2. Geometry is simple (DeepCAD sketch-and-extrude). Real machining
   drawings are harder. Use MFCAD++ (59,655 synthetic machining
   parts, STEP only — render yourself) and Fusion 360 Gallery
   (8,625 human sequences, non-commercial) as test sets, not train.
3. Licence: Drawing2CAD repo is MIT; the data inherits DeepCAD,
   whose data licence is not stated clearly. Check before any
   commercial use.

## Download

Manual — the dataset is a Google Drive link in
https://github.com/lllssc/Drawing2CAD (README → Dataset).
Extract under `data/cadvg/` so `data/cadvg/svg_raw/` exists.
`scripts/prepare_data.py` will refuse to run without it and print
the exact expected layout.

## Alternatives considered (and why not primary)

- DeepCAD raw: 178k sequences, no drawings — render yourself via
  the Drawing2CAD pipeline. Backup path if CAD-VGDrawing link dies.
- OpenECAD: 100k/150k/200k image→CAD-code pairs, code ≤ 1,024 /
  2,048 / 3,072 tokens. Target is CAD code, not SVG — useful as a
  token-budget sanity check, not as labels.
- MFCAD++: 59,655 STEP models, no drawings. Supplementary only.
- ArchCAD / FloorPlanCAD: architecture, not mechanical. Out of
  scope for this repo.
