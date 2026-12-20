#!/usr/bin/env python3
"""h009 (#34): layer-selective wrapper around eval_structure.evaluate_svg.

eval_structure.py judges an SVG as one undifferentiated drawing, so dimension
lines, extension lines, arrowheads, leaders and sheet frames are reported as
structural defects even though they are legitimate annotation furniture. This
module filters an SVG to one layer set and hands the filtered SVG to the
unchanged eval_structure.evaluate_svg: thresholds and verdict semantics stay
exactly as they are.

Modes:
  * full       - the original SVG text, untouched (same report as calling
                 eval_structure.evaluate_svg directly, plus the `layer` block).
  * geometry   - part contour layers only (visible/hidden/thread edges).
  * annotation - dimension / leader / arrow / note linework and text.

Layer vocabulary (full alias sets live in LAYER_ALIASES; core tokens below).
An element's own marker overrides its ancestors and is inherited down the
tree; priority is a non-empty data-kind on a <g> > class tokens in order >
id token:
  geometry:      <g id>:  outline, hidden, geometry
                 class:   visible, hidden, thread, thread-hidden
  annotation:    <g id>:  dimension, arrowheads, text
                 class:   dims subtree (dim, ext, leader, arrow, text),
                          <g data-kind="..."> groups, notes,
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
<metadata>) and SVG definition containers (<symbol>, <marker>, <clipPath>,
<mask>, <pattern>, <filter>, gradients) are always kept so <use> expansion
and self-contained rendering survive; their subtrees are not counted in
`element_layers`. Foreign-namespace elements are ignored like the evaluator
does. Documents nested deeper than MAX_LAYER_DEPTH return a not_evaluable
report (xml_too_deep).

Usage:
  python scripts/eval_structure_layers.py --svg file.svg --mode geometry
  python scripts/eval_structure_layers.py --svg-dir dir --mode annotation --out report.json
  python scripts/eval_structure_layers.py --data confirm36.jsonl --mode full --out report.json
"""
import argparse
import copy
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import eval_structure as es  # noqa: E402

_sha_text = es._sha_text
_svg_tag = es.evm._svg_tag

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
XML_NS = "http://www.w3.org/XML/1998/namespace"
SCHEMA = es.SCHEMA
MODES = ("full", "geometry", "annotation")
LAYERS = ("geometry", "annotation", "sheet", "construction")
UNCLASSIFIED = "unclassified"
LAYER_NAMES = LAYERS + (UNCLASSIFIED,)
MAX_LAYER_DEPTH = 400  # nesting guard: deeper nesting -> not_evaluable xml_too_deep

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
KEEP_TAGS = frozenset({
    "style", "defs", "title", "desc", "metadata",
    # SVG definition containers (same idea as eval_vector_metrics.
    # DEF_CONTAINER_TAGS): preserved verbatim so <use>/markers/clips resolve.
    "symbol", "clipPath", "mask", "pattern", "filter", "marker",
    "linearGradient", "radialGradient",
})
CONTAINER_TAGS = frozenset({"svg", "g", "a", "switch"})
MODE_LAYERS = {
    "geometry": frozenset({"geometry"}),
    "annotation": frozenset({"annotation"}),
}


def _norm_token(tok):
    return tok.strip().lower().replace("_", "-")


class _TooDeep(Exception):
    pass


def _own_layer(el, tag):
    """Layer named explicitly on this element, or None (neutral/inherited).

    Priority: non-empty data-kind on a <g> > class tokens in order > id token.
    """
    if tag == "g" and (el.get("data-kind") or "").strip():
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


def _check_subtree_depth(el, depth):
    stack = [(el, depth)]
    while stack:
        node, level = stack.pop()
        if level > MAX_LAYER_DEPTH:
            raise _TooDeep(
                f"SVG nesting exceeds MAX_LAYER_DEPTH={MAX_LAYER_DEPTH}")
        for child in list(node):
            stack.append((child, level + 1))


def _process(el, inherited, wanted, depth=0):
    """Return (filtered node or None, drawn-element counts over the source tree).

    wanted=None counts only (no tree is built). A drawing element (anything
    outside CONTAINER_TAGS, e.g. path/line/use/text) is counted once and kept
    iff its own effective layer is wanted, independent of any non-rendered
    children (title/desc/foreign metadata). A structural container (g/svg/a/
    switch) is kept only if it has kept children (empty containers pruned).
    Tails of dropped children are re-attached so mixed text content survives.
    Raises _TooDeep past MAX_LAYER_DEPTH.
    """
    if depth > MAX_LAYER_DEPTH:
        raise _TooDeep(
            f"SVG nesting exceeds MAX_LAYER_DEPTH={MAX_LAYER_DEPTH}")
    tag = _svg_tag(el)
    if tag is None:  # foreign namespace metadata (inkscape:, sodipodi:, ...)
        return None, Counter()
    if tag in KEEP_TAGS:
        _check_subtree_depth(el, depth)
        return (el if wanted is not None else None), Counter()
    layer = _own_layer(el, tag) or inherited
    children = list(el)
    if tag not in CONTAINER_TAGS:
        counts = Counter({layer or UNCLASSIFIED: 1})
        if wanted is None or layer not in wanted:
            return None, counts
        if not children:
            return el, counts
        new = ET.Element(el.tag, dict(el.attrib))
        new.tail = el.tail
        leading = el.text or ""
        last = None
        for child in children:
            kept, _ = _process(child, layer, wanted, depth + 1)
            if kept is not None:
                new.append(kept)
                last = kept
            elif child.tail:
                if last is not None:
                    last.tail = (last.tail or "") + child.tail
                else:
                    leading += child.tail
        new.text = leading
        return new, counts
    counts = Counter()
    kept_children = []
    leading = el.text or ""
    for child in children:
        kept, sub = _process(child, layer, wanted, depth + 1)
        counts.update(sub)
        if kept is not None:
            kept_children.append(kept)
        elif child.tail:
            if kept_children:
                prev = kept_children[-1]
                prev.tail = (prev.tail or "") + child.tail
            else:
                leading += child.tail
    if wanted is None or not kept_children:
        return None, counts
    new = ET.Element(el.tag, dict(el.attrib))
    new.text = leading
    new.tail = el.tail
    for child in kept_children:
        new.append(child)
    return new, counts


def _normalize_counts(counts):
    return {name: int(counts[name]) for name in LAYER_NAMES}


def _split_qname(name):
    if isinstance(name, str) and name.startswith("{"):
        uri, local = name[1:].split("}", 1)
        return uri, local
    return None, name


def _serialize(root):
    """Serialize with a LOCAL namespace prefix map (no global ET state).

    ElementTree keeps a process-global URI->prefix map and its default-
    namespace mode also strips prefixes from namespaced attributes, which can
    change or corrupt attribute semantics (e.g. s:display vs display). Here we
    assign prefixes locally, rewrite tags/attributes as plain QNames, declare
    the namespaces on the root and let ET only escape text/attributes.
    """
    used_uris = []
    seen = set()
    svg_attr = False
    plain_el = False

    def note(uri):
        if uri is None or uri == XML_NS:
            return
        if uri not in seen:
            seen.add(uri)
            used_uris.append(uri)

    for el in root.iter():
        uri, _ = _split_qname(el.tag)
        if uri is None:
            plain_el = True  # e.g. <data xmlns=""/> under a namespaced tree
        note(uri)
        for key in el.attrib:
            auri, _ = _split_qname(key)
            if auri == SVG_NS:
                svg_attr = True
            note(auri)

    mapping = {}
    decls = []
    if SVG_NS in seen:
        if svg_attr or plain_el:
            # default namespace would capture plain elements / collapse
            # namespaced attributes; use an explicit svg: prefix instead.
            mapping[SVG_NS] = "svg"
            decls.append(("svg", SVG_NS))
        else:
            mapping[SVG_NS] = ""
            decls.append(("", SVG_NS))
    for prefix, uri in (("xlink", XLINK_NS),):
        if uri in seen:
            mapping[uri] = prefix
            decls.append((prefix, uri))
    foreign = 0
    for uri in used_uris:
        if uri in mapping:
            continue
        prefix = f"ns{foreign}"
        foreign += 1
        mapping[uri] = prefix
        decls.append((prefix, uri))

    def qname(name):
        uri, local = _split_qname(name)
        if uri is None:
            return local
        if uri == XML_NS:
            return f"xml:{local}"
        prefix = mapping[uri]
        return f"{prefix}:{local}" if prefix else local

    def convert(el, is_root):
        attrib = {}
        if is_root:
            for prefix, uri in decls:
                attrib["xmlns" if not prefix else f"xmlns:{prefix}"] = uri
        for key, value in el.attrib.items():
            attrib[qname(key)] = value
        new = ET.Element(qname(el.tag), attrib)
        new.text = el.text
        new.tail = el.tail
        for child in el:
            new.append(convert(child, False))
        return new

    return ET.tostring(convert(root, True), encoding="unicode")


def _layer_block(mode, source_text, selected_text, counts, filtered):
    source_sha = _sha_text(source_text)
    return {
        "mode": mode,
        "selected_layers": list(LAYER_NAMES) if mode == "full" else [mode],
        "filtered": filtered,
        "source_sha256": source_sha,
        "filtered_sha256": source_sha if selected_text is source_text
        else _sha_text(selected_text),
        "unclassified_elements": None if counts is None
        else counts[UNCLASSIFIED],
        "element_layers": counts,
    }


def _validate_mode(mode):
    if mode not in MODES:
        raise ValueError(
            f"unknown mode {mode!r}; expected one of {', '.join(MODES)}")


def _filter_document(svg_text, mode):
    root = ET.fromstring(svg_text)
    _check_subtree_depth(root, 0)
    new_root, counts = _process(root, None, MODE_LAYERS[mode])
    if new_root is None:
        new_root = ET.Element(root.tag, dict(root.attrib))
    _attach_referenced_targets(root, new_root)
    return _serialize(new_root), _normalize_counts(counts)


_URL_REF_RE = re.compile(r"url\(\s*['\"]?#([^)'\"\s]+)")


def _iter_references(root):
    for el in root.iter():
        for key, value in el.attrib.items():
            if not isinstance(value, str):
                continue
            local = key.rsplit("}", 1)[-1].lower()
            if local == "href":
                stripped = value.strip()
                if stripped.startswith("#") and len(stripped) > 1:
                    yield stripped[1:]
            else:
                for match in _URL_REF_RE.finditer(value):
                    yield match.group(1)


def _rewrite_references(element, mapping):
    for el in element.iter():
        for key, value in list(el.attrib.items()):
            if not isinstance(value, str):
                continue
            local = key.rsplit("}", 1)[-1].lower()
            if local == "href":
                stripped = value.strip()
                if stripped.startswith("#") and len(stripped) > 1:
                    old = stripped[1:]
                    if old in mapping:
                        el.set(key, "#" + mapping[old])
            elif "url(" in value:
                new = _URL_REF_RE.sub(
                    lambda m: f"url(#{mapping[m.group(1)]})"
                    if m.group(1) in mapping else m.group(0), value)
                if new != value:
                    el.set(key, new)


def _ids_under_keep(root):
    keep_ids = set()
    stack = list(root)
    while stack:
        el = stack.pop()
        if _svg_tag(el) in KEEP_TAGS:
            for sub in el.iter():
                eid = sub.get("id")
                if eid:
                    keep_ids.add(eid)
            continue
        stack.extend(list(el))
    return keep_ids


def _attach_referenced_targets(original_root, filtered_root):
    """Copy referenced resource targets into a non-rendered <defs> and rewire.

    Any href="#id" / url(#id) reference kept in the filtered tree is resolved
    against the ORIGINAL document: the original target subtree is copied with
    fresh unique ids (so a partially kept target is not reused and no id is
    duplicated), the copied subtree's internal references are rewired, and the
    references in the filtered tree are pointed at the copies. Targets living
    inside an intact KEEP_TAGS definition subtree are left alone.
    """
    initial_refs = list(_iter_references(filtered_root))
    if not initial_refs:
        return
    targets = {}
    for el in original_root.iter():
        eid = el.get("id")
        if eid and eid not in targets:
            targets[eid] = el
    keep_ids = _ids_under_keep(original_root)
    filtered_ids = {el.get("id") for el in filtered_root.iter()
                    if el.get("id")}
    used_ids = set(filtered_ids)
    mapping = {}
    copies = []
    counter = 0
    queue = list(initial_refs)
    seen = set()
    while queue:
        rid = queue.pop(0)
        if rid in seen:
            continue
        seen.add(rid)
        if rid in keep_ids and rid in filtered_ids:
            continue
        if rid in mapping:
            continue  # already copied as a descendant of an earlier target
        target = targets.get(rid)
        if target is None or _svg_tag(target) is None:
            continue
        copied = copy.deepcopy(target)
        for sub in copied.iter():
            eid = sub.get("id")
            if eid and eid not in mapping:
                while f"__usvgref_{counter}" in used_ids:
                    counter += 1
                new_id = f"__usvgref_{counter}"
                counter += 1
                mapping[eid] = new_id
                used_ids.add(new_id)
        copies.append(copied)
        queue.extend(_iter_references(target))
    if not copies:
        return
    _rewrite_references(filtered_root, mapping)
    for copied in copies:
        for sub in copied.iter():
            eid = sub.get("id")
            if eid in mapping:
                sub.set("id", mapping[eid])
        _rewrite_references(copied, mapping)
    root_tag = filtered_root.tag
    ns = root_tag.split("}", 1)[0] + "}" if isinstance(root_tag, str) \
        and root_tag.startswith("{") else ""
    defs = None
    for child in filtered_root:
        if _svg_tag(child) == "defs":
            defs = child
            break
    if defs is None:
        defs = ET.Element(ns + "defs")
        filtered_root.append(defs)
    for copied in copies:
        defs.append(copied)


def select_layer(svg_text, mode="full"):
    """Return the SVG text for ``mode``: 'full' | 'geometry' | 'annotation'.

    Raises ValueError for an unknown mode or nesting deeper than
    MAX_LAYER_DEPTH, and xml.etree.ElementTree.ParseError for malformed XML
    in a filtering mode (callers that want the evaluator's not-evaluable
    report should use evaluate_svg, which handles those cases).
    """
    _validate_mode(mode)
    if mode == "full":
        try:
            root = ET.fromstring(svg_text)
        except ET.ParseError:
            return svg_text
        try:
            _check_subtree_depth(root, 0)
        except (_TooDeep, RecursionError) as exc:
            raise ValueError(str(exc)) from exc
        return svg_text
    try:
        selected, _ = _filter_document(svg_text, mode)
    except (_TooDeep, RecursionError) as exc:
        raise ValueError(str(exc)) from exc
    return selected


def _not_evaluable_report(svg_text, name, reason, parse_error=None):
    report = {
        "schema": SCHEMA,
        "coordinate_space": "512px normalised (eval_vector_metrics frame; "
                            "origin top-left, y down)",
        "input": {"name": name, "sha256": _sha_text(svg_text)},
        "evaluable": True,
        "not_evaluable_reason": None,
        "parse_error": parse_error,
        "thresholds": es._thresholds(),
        "geometry": None,
        "metrics": {},
        "issues": [],
        "summary": {},
    }
    es._not_evaluable(report, reason)
    return report


def evaluate_svg(svg_text, mode="full", name=None):
    """Evaluate an SVG in the requested layer mode.

    Returns the eval_structure report (same schema, thresholds and verdict
    semantics) plus a top-level `layer` block describing the selection. In
    full mode the original text is passed through untouched and `input.sha256`
    is the original document hash; in geometry/annotation mode it is the hash
    of the filtered SVG actually evaluated. Documents nested deeper than
    MAX_LAYER_DEPTH return a not_evaluable report (reason `xml_too_deep`).
    """
    _validate_mode(mode)
    if mode == "full":
        try:
            root = ET.fromstring(svg_text)
        except ET.ParseError:
            report = es.evaluate_svg(svg_text, name=name)
            block = _layer_block(mode, svg_text, svg_text, None,
                                 filtered=False)
            if report.get("parse_error"):
                block["parse_error"] = report["parse_error"]
            report["layer"] = block
            return report
        try:
            _check_subtree_depth(root, 0)
            counts = _normalize_counts(_process(root, None, None)[1])
        except (_TooDeep, RecursionError) as exc:
            report = _not_evaluable_report(svg_text, name, "xml_too_deep",
                                           str(exc))
            block = _layer_block(mode, svg_text, svg_text, None,
                                 filtered=False)
            block["parse_error"] = str(exc)
            report["layer"] = block
            return report
        try:
            report = es.evaluate_svg(svg_text, name=name)
        except RecursionError as exc:
            report = _not_evaluable_report(svg_text, name, "xml_too_deep",
                                           str(exc))
            block = _layer_block(mode, svg_text, svg_text, None,
                                 filtered=False)
            block["parse_error"] = str(exc)
            report["layer"] = block
            return report
        block = _layer_block(mode, svg_text, svg_text, counts,
                             filtered=False)
        if report.get("parse_error"):
            block["parse_error"] = report["parse_error"]
        report["layer"] = block
        return report
    try:
        selected, counts = _filter_document(svg_text, mode)
    except ET.ParseError as exc:
        report = es.evaluate_svg(svg_text, name=name)
        block = _layer_block(mode, svg_text, svg_text, None, filtered=False)
        block["parse_error"] = str(exc)
        report["layer"] = block
        return report
    except (_TooDeep, RecursionError) as exc:
        report = _not_evaluable_report(svg_text, name, "xml_too_deep",
                                       str(exc))
        block = _layer_block(mode, svg_text, svg_text, None, filtered=False)
        block["parse_error"] = str(exc)
        report["layer"] = block
        return report
    try:
        report = es.evaluate_svg(selected, name=name)
    except RecursionError as exc:
        report = _not_evaluable_report(selected, name, "xml_too_deep",
                                       str(exc))
    report["layer"] = _layer_block(mode, svg_text, selected, counts,
                                   filtered=True)
    return report


def _batch_summary(rows):
    return es._report_summary(rows)


def _write_output(path, text):
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + f".tmp.{os.getpid()}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, out)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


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
            _write_output(args.out, payload + "\n")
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
    if args.limit is not None:
        if args.limit < 0:
            ap.error("--limit must be >= 0")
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
        _write_output(args.out, payload + "\n")
        print(f"eval_structure_layers: mode={args.mode} "
              f"n={len(rows)} issues={report['summary']['n_issues']} "
              f"by_type={report['summary']['by_type']} -> {args.out}")
    else:
        print(payload)


if __name__ == "__main__":
    main()
