#!/usr/bin/env python3
"""h003-B: build pairwise training data (chosen=clean, rejected=corrupted).

Corruptions (Sato-decided 50:50):
  A: append one nonexistent straight edge (length >= 20 viewBox units);
  C: taper the whole drawing along y (x scaled down toward the far end,
     width ratio ~1.33 -> above the 1.2 C threshold).

Image inputs remain the clean GT renderings (pilot images), same distribution
as evaluation. Frozen pilot subset: configs/h002_finetune_1000.parts.

Usage:
  python3 scripts/h003_make_pairs.py --pilot _tmp/.../pilot.jsonl \
      --parts configs/h002_finetune_1000.parts --out data/cadvg/h003_pairs_1000.jsonl
"""
import argparse
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import h003_vector_ac as v  # noqa: E402


def flatten_svg(svg_text):
    """Rewrite every path as an absolute polyline path (curves flattened)."""
    out = []
    for tag in re.findall(r"<path\b[^>]*>", svg_text):
        if re.search(r'fill="(?:#ffffff|white|#fff)"', tag):
            continue
        dm = re.search(r'\sd="([^"]+)"', tag)
        if not dm:
            continue
        pts = v.path_points(dm.group(1))
        if not pts:
            continue
        d = f"M {pts[0][0][0]:.3f} {pts[0][0][1]:.3f} " + " ".join(
            f"L {b[0]:.3f} {b[1]:.3f}" for _, b in pts)
        out.append(f'<path d="{d}" fill="none" stroke="black" stroke-width="1.5"/>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" '
            'width="200" height="200"><rect width="100%" height="100%" fill="white"/>'
            + "".join(out) + "</svg>")


def corrupt_a(svg_text, rng):
    flat = flatten_svg(svg_text)
    x1, y1 = rng.uniform(30, 120), rng.uniform(30, 160)
    ang = rng.uniform(-1.2, 1.2)
    L = rng.uniform(25, 70)
    x2, y2 = x1 + L * __import__("math").cos(ang), y1 + L * __import__("math").sin(ang)
    extra = (f'<path d="M {x1:.2f} {y1:.2f} L {x2:.2f} {y2:.2f}" '
             f'fill="none" stroke="black" stroke-width="1.5"/>')
    return flat.replace("</svg>", extra + "</svg>")


def corrupt_c(svg_text, c=0.0022):
    """Projective (homography) corruption: straight lines stay straight but
    parallelism is broken (width ratio grows toward the far end)."""
    flat = flatten_svg(svg_text)
    new_paths = []
    for tag in re.findall(r"<path\b[^>]*>", flat):
        dm = re.search(r'\sd="([^"]+)"', tag)
        if not dm:
            continue
        nums = [float(n) for n in re.findall(r"[-+]?\d*\.?\d+", dm.group(1))]
        pts = list(zip(nums[0::2], nums[1::2]))
        tr = []
        for x, y in pts:
            d = 1.0 + c * max(0.0, y)
            tr.append((x / d * 1.25, y / d * 1.25))
        dstr = " ".join(f"{'M' if i == 0 else 'L'} {x:.3f} {y:.3f}"
                        for i, (x, y) in enumerate(tr))
        new_paths.append(f'<path d="{dstr}" fill="none" stroke="black" stroke-width="1.5"/>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" '
            'width="200" height="200"><rect width="100%" height="100%" fill="white"/>'
            + "".join(new_paths) + "</svg>")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pilot", required=True)
    ap.add_argument("--parts", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    rows = [json.loads(l) for l in open(a.pilot) if l.strip()]
    by_part = {}
    for r in rows:
        by_part[Path(r["image"]).stem.split("_")[0]] = r
    parts = [x.strip() for x in open(a.parts) if x.strip()]
    assert len(parts) == 1000, len(parts)
    rng = random.Random(a.seed)
    order = list(parts)
    rng.shuffle(order)
    kinds = ["A"] * 500 + ["C"] * 500
    out = []
    for part, kind in zip(order, kinds):
        r = by_part[part]
        chosen = flatten_svg(r["target"])  # symmetric style: both arms flattened
        if kind == "A":
            rejected = None
            for _ in range(8):
                cand = corrupt_a(chosen, rng)
                af, _ = v.ac_metrics(chosen, cand)
                if af > v.EXTRA_FRAC:
                    rejected = cand
                    break
            assert rejected is not None, f"{part}: A corruption not detectable"
        else:
            # Projective wedge: straight lines stay straight, parallelism
            # breaks. The vector detector's C channel is weak on some parts,
            # so we do NOT gate construction on detection (training signal is
            # pairwise preference, not the detector).
            rejected = corrupt_c(chosen)
        assert rejected != chosen
        out.append({"image": r["image"], "prompt": r.get("prompt", "<image> SVG:"),
                    "chosen": chosen, "rejected": rejected, "corrupt": kind})
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in out) + "\n")
    print(json.dumps({"n": len(out), "A": sum(1 for x in out if x["corrupt"] == "A"),
                      "C": sum(1 for x in out if x["corrupt"] == "C"),
                      "out": a.out}))


if __name__ == "__main__":
    main()
