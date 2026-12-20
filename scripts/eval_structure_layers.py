#!/usr/bin/env python3
"""h009 (#34): layer-selective wrapper around eval_structure.evaluate_svg.

eval_structure.py judges an SVG as one undifferentiated drawing, so dimension
lines, extension lines, arrowheads, leaders and sheet frames are reported as
structural defects even though they are legitimate annotation furniture. This
module filters an SVG to one layer set and hands the filtered SVG to the
unchanged eval_structure.evaluate_svg: thresholds and verdict semantics stay
exactly as they are.

Modes:
  * full       - the original SVG text, untouched (identical to calling
                 eval_structure.evaluate_svg directly).
  * geometry   - part contour layers only (visible/hidden/thread edges).
  * annotation - dimension / leader / arrow / note linework and text.

Layer vocabulary (an element's own class/id/data-kind overrides its ancestors;
the effective layer is inherited down the tree):
  geometry:      <g id>:  outline, hidden, geometry
                 class:   visible, hidden, thread, thread-hidden
  annotation:    <g id>:  dimension, arrowheads, text
                 class:   dims subtree (dim, ext, leader, arrow, text),
                          any element with a data-kind attribute, notes,
                          cutting-plane, cutting-plane-end, proj-symbol,
                          label(s), callout(s), indicator(s), note(s),
                          annotation(s)
  sheet:         <g id>:  frame
                 class:   sheet, sheet-thick, sheet-thin, sheet-symbol,
                          sheet-text, paper, caption, title, title-block,
                          titleblock, border
  construction:  <g id>:  centerline
                 class:   center, centerline(s), construction, hatch, break,
                          break-fill

Tokens are compared case-insensitively with '_' normalised to '-'. An
unrecognised element stays unclassified: full mode keeps it, geometry and
annotation modes exclude it and count it in the report's `layer` block (no
silent mixing). Structural containers (<style>, <defs>, <title>, <desc>,
<metadata>) are always kept so <use> expansion and self-contained rendering
survive.

Usage:
  python scripts/eval_structure_layers.py --svg file.svg --mode geometry
  python scripts/eval_structure_layers.py --svg-dir dir --mode annotation --out report.json
  python scripts/eval_structure_layers.py --data confirm36.jsonl --mode full --out report.json
"""
import argparse
import copy
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import eval_structure as es  # noqa: E402

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
SCHEMA = es.SCHEMA
MODES = ("full", "geometry", "annotation")
LAYERS = ("geometry", "annotation", "sheet", "construction")
UNCLASSIFIED = "unclassified"
LAYER_NAMES = LAYERS + (UNCLASSIFIED,)

LAYER_ALIASES = {
    "geometry": frozenset({
        # exp002 <g id>
        "outline", "outlines", "geometry", "geom", "part", "part-geometry",
        # DraftForge <style> classes
        "visible", "hidden", "thread", "thread-hidden",
    }),
    "annotation": frozenset({
        # exp002 <g id>
        "dimension", "dimensions", "text", "texts",
        # exp002 / generic furniture
        "dim", "dims", "annotation", "annotations",
        "arrowheads", "arrowhead", "arrow", "arrows",
        "leader", "leaders", "ext", "extension", "extensions",
        "extension-line", "extension-lines",
        "label", "labels", "callout", "callouts",
        "indicator", "indicators", "note", "notes",
        # DraftForge view/sheet annotation classes
        "cutting-plane", "cutting-plane-end", "proj-symbol",
    }),
    "sheet": frozenset({
        "frame", "border", "title", "title-block", "titleblock",
        "sheet", "sheet-thick", "sheet-thin", "sheet-symbol", "sheet-text",
        "paper", "caption", "iso-inset", "iso-caption",
    }),
    "construction": frozenset({
        "center", "centerline", "centerlines", "center-line", "center-lines",
        "construction", "hatch", "break", "break-fill",
    }),
}
TOKEN_LAYER = {tok: layer for layer, toks in LAYER_ALIASES.items()
               for tok in toks}
KEEP_TAGS = frozenset({"style", "defs", "title", "desc", "metadata"})
CONTAINER_TAGS = frozenset({"svg", "g", "a", "switch"})
MODE_LAYERS = {
    "geometry": frozenset({"geometry"}),
    "annotation": frozenset({"annotation"}),
}


def _sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _svg_tag(el):
    tag = el.tag
    if isinstance(tag, str) and tag.startswith("{"):
        return tag.split("}", 1)[1]
    return tag


def _norm_token(tok):
    return tok.strip().lower().replace("_", "-")


def _own_layer(el):
    """Layer named explicitly on this element, or None (neutral/inherited)."""
    if el.get("data-kind") is not None:
        return "annotation"
    for attr in ("class", "id"):
        value = el.get(attr)
        if not value:
            continue
        for token in value.split():
            layer = TOKEN_LAYER.get(_norm_token(token))
            if layer is not None:
                return layer
    return None


def _count_layers(root):
    """Count leaf elements (outside <style>/<defs>/...) by effective layer."""
    counts = Counter({name: 0 for name in LAYER_NAMES})

    def walk(el, inherited):
        tag = _svg_tag(el)
        if tag in KEEP_TAGS:
            return
        layer = _own_layer(el) or inherited
        children = list(el)
        if not children:
            if tag not in CONTAINER_TAGS:
                counts[layer or UNCLASSIFIED] += 1
            return
        for child in children:
            walk(child, layer)

    walk(root, None)
    return {name: int(counts[name]) for name in LAYER_NAMES}


def _filter_tree(el, inherited, wanted):
    """Return (filtered copy or None, leaf layer counts over the source tree)."""
    tag = _svg_tag(el)
    if tag in KEEP_TAGS:
        return copy.deepcopy(el), Counter()
    layer = _own_layer(el) or inherited
    children = list(el)
    if not children:
        if tag in CONTAINER_TAGS:
            return None, Counter()
        counts = Counter({layer or UNCLASSIFIED: 1})
        if layer in wanted:
            return copy.deepcopy(el), counts
        return None, counts
    counts = Counter()
    kept_children = []
    for child in children:
        kept, sub = _filter_tree(child, layer, wanted)
        counts.update(sub)
        if kept is not None:
            kept_children.append(kept)
    if layer in wanted or kept_children:
        new = ET.Element(el.tag, dict(el.attrib))
        for child in kept_children:
            new.append(child)
        return new, counts
    return None, counts


def _serialize(root):
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("xlink", XLINK_NS)
    return ET.tostring(root, encoding="unicode")


def _layer_block(mode, source_text, selected_text, counts, filtered):
    return {
        "mode": mode,
        "selected_layers": list(LAYER_NAMES) if mode == "full" else [mode],
        "filtered": filtered,
        "source_sha256": _sha_text(source_text),
        "filtered_sha256": _sha_text(selected_text),
        "unclassified_elements": None if counts is None
        else counts[UNCLASSIFIED],
        "element_layers": counts,
    }


def select_layer(svg_text, mode="full"):
    """Return the SVG text for ``mode``: 'full' | 'geometry' | 'annotation'.

    Raises ValueError for an unknown mode and xml.etree.ElementTree.ParseError
    for malformed XML in a filtering mode (callers that want the evaluator's
    not-evaluable report should use evaluate_svg, which handles that case).
    """
    if mode not in MODES:
        raise ValueError(
            f"unknown mode {mode!r}; expected one of {', '.join(MODES)}")
    if mode == "full":
        return svg_text
    root = ET.fromstring(svg_text)
    new_root, _ = _filter_tree(root, None, MODE_LAYERS[mode])
    if new_root is None:
        new_root = ET.Element(root.tag, dict(root.attrib))
    return _serialize(new_root)


def evaluate_svg(svg_text, mode="full", name=None):
    """Evaluate an SVG in the requested layer mode.

    Returns the eval_structure report (same schema, thresholds and verdict
    semantics) plus a top-level `layer` block describing the selection. In
    full mode the original text is passed through untouched and `input.sha256`
    is the original document hash; in geometry/annotation mode it is the hash
    of the filtered SVG actually evaluated.
    """
    if mode not in MODES:
        raise ValueError(
            f"unknown mode {mode!r}; expected one of {', '.join(MODES)}")
    if mode == "full":
        report = es.evaluate_svg(svg_text, name=name)
        try:
            counts = _count_layers(ET.fromstring(svg_text))
        except ET.ParseError:
            counts = None
        report["layer"] = _layer_block(mode, svg_text, svg_text, counts,
                                       filtered=False)
        return report
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError as exc:
        report = es.evaluate_svg(svg_text, name=name)
        block = _layer_block(mode, svg_text, svg_text, None, filtered=False)
        block["parse_error"] = str(exc)
        report["layer"] = block
        return report
    new_root, counts = _filter_tree(root, None, MODE_LAYERS[mode])
    if new_root is None:
        new_root = ET.Element(root.tag, dict(root.attrib))
    selected = _serialize(new_root)
    report = es.evaluate_svg(selected, name=name)
    report["layer"] = _layer_block(mode, svg_text, selected,
                                   {name: int(counts[name])
                                    for name in LAYER_NAMES},
                                   filtered=True)
    return report


def _batch_summary(rows):
    by_type = {}
    evaluable = 0
    for row in rows:
        if row["evaluable"]:
            evaluable += 1
        for key, value in row["summary"]["by_type"].items():
            by_type[key] = by_type.get(key, 0) + value
    return {"n_images": len(rows), "n_evaluable": evaluable,
            "n_not_evaluable": len(rows) - evaluable,
            "n_issues": sum(by_type.values()), "by_type": by_type}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", default=None)
    ap.add_argument("--svg-dir", default=None)
    ap.add_argument("--data", default=None)
    ap.add_argument("--mode", choices=MODES, default="full",
                    help="layer selection: full | geometry | annotation")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    if not any([args.svg, args.svg_dir, args.data]):
        ap.error("one of --svg / --svg-dir / --data is required")
    if args.svg:
        text = Path(args.svg).read_text(encoding="utf-8")
        report = evaluate_svg(text, mode=args.mode, name=Path(args.svg).name)
        payload = json.dumps(report, ensure_ascii=False, indent=2)
        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(payload + "\n", encoding="utf-8")
        print(payload)
        return
    inputs = []
    if args.svg_dir:
        for path in sorted(Path(args.svg_dir).glob("*.svg")):
            inputs.append((path.stem, path.read_text(encoding="utf-8")))
    if args.data:
        for line in Path(args.data).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            inputs.append((Path(row["image"]).stem, row["target"]))
    if args.limit:
        inputs = inputs[:args.limit]
    if not inputs:
        raise SystemExit("eval_structure_layers: no inputs")
    rows = [evaluate_svg(text, mode=args.mode, name=name)
            for name, text in inputs]
    report = {"schema": SCHEMA, "mode": args.mode,
              "thresholds": es._thresholds(),
              "summary": _batch_summary(rows), "rows": rows}
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
        print(f"eval_structure_layers: mode={args.mode} "
              f"n={len(rows)} issues={report['summary']['n_issues']} "
              f"by_type={report['summary']['by_type']} -> {args.out}")
    else:
        print(payload)


if __name__ == "__main__":
    main()
