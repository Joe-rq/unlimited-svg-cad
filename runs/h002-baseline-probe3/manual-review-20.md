# 20 manual-review IDs for the h002 baseline overlay inspection

Source: the 50 held-out part IDs, reproduced deterministically from
`data/cadvg/svg_raw.zip` (sha256 order, pilot excluded) and verified —
the first 5 match the probe-3 part IDs exactly. Characterized with
`scripts/characterize_heldout.py` (GT SVG structure) + closed-loop
counts; full table in `heldout_chars.json` / `heldout_loops.json`.

## The 20

| part_id | paths | chars | curve | closed loops | why included |
|---|---|---|---|---|---|
| 00816764 | 6 | 1898 | – | 2 | probed, F1 1.0000 |
| 00593240 | 3 | 1942 | Y | 2 | probed, F1 0.9820 |
| 00829088 | 9 | 6438 | Y | 5 | probed, F1 0.8923, most complex probed |
| 00041959 | 5 | 1645 | – | 2 | probed, F1 0.7746, weakest (extra edge) |
| 00829692 | 2 | 1297 | Y | 1 | probed, F1 0.9773 |
| 00788445 | 12 | 6475 | Y | 5 | most complex overall |
| 00650767 | 10 | 5015 | Y | 5 | dense + multi-loop |
| 00379809 | 10 | 4526 | Y | 3 | dense + curved |
| 00695096 | 7 | 5031 | Y | 4 | long SVG + multi-loop |
| 00779314 | 9 | 3945 | Y | 3 | dense + curved |
| 00138560 | 7 | 3116 | Y | 4 | multi-loop + curved |
| 00674538 | 7 | 2978 | Y | 3 | mid dense + curved |
| 00306516 | 7 | 2904 | Y | 3 | mid dense + curved |
| 00329618 | 3 | 925 | – | 1 | simplest part |
| 00277525 | 3 | 970 | – | 1 | simple, straight-line |
| 00494164 | 3 | 1032 | – | 1 | simple, straight-line |
| 00937274 | 2 | 1239 | Y | 1 | simple + curved |
| 00145272 | 6 | 1952 | – | 2 | mid-range, straight-line |
| 00543397 | 6 | 2097 | Y | 2 | mid-range, curved |
| 00822945 | 4 | 2177 | Y | 2 | mid-range, curved |

## Composition of the 20 (vs the 50)

- Curves: 14/20 (70%) vs 26/50 (52%) — deliberately curve-leaning,
  curves are a primary error class to test.
- Straight-line only: 6/20 (30%).
- >=3 closed loops (holes / inner contours): 9/20 (45%) vs 10/50 (20%).
- >=7 paths (dense): 9/20 (45%).
- <=3 paths (simple): 6/20 (30%).
- All 50 parts are pure `<path>` line drawings (no circles, lines,
  polylines or text elements); closed loops were counted by
  start-point == end-point per subpath (the paths use no `Z`).

## How to use

After the full-50 baseline run, build overlays for these 20 first
(same `make_overlays.py` approach as the 5-image probe) and look for
recurring error classes: extra/missing edges, displaced holes,
broken contours, curve distortion. The 5 probed ones already have
overlays in `overlays/`.
