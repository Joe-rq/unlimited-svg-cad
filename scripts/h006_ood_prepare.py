#!/usr/bin/env python3
"""h006 Phase 2: prepare open-source real engineering drawings for OOD eval.

PDFs are fetched separately (gh api; see _tmp/20261209-issue18/download_ood.sh).
This script verifies each file against the pinned commit ref and the
expected sha256 (a renamed or substituted file is rejected), then extracts:

  PDF -> SVG   (pdftocairo -svg)       ground-truth vector geometry
      -> PNG   (pdftocairo -png -r300) model input (not used until budget
                                       unfreezes; generation is out of scope)
      -> TXT   (pdftotext)             reference text layer

Validation is strict: every command's exit code is checked, the PNG must
decode, and text extraction failure (`error`) is distinguished from a
successful extraction with no text (`vector_only`).

Outputs a full local manifest (paths) and an optional public manifest with
metadata only (repo/ref/commit/url/sha256/license/status) that is safe to
commit. PDFs and extracted files stay in _tmp/ (gitignored).

Usage:
  python scripts/h006_ood_prepare.py \
      --pdf-dir _tmp/20261209-issue18/ood/pdf \
      --out-dir _tmp/20261209-issue18/ood \
      --manifest _tmp/20261209-issue18/ood/ood_manifest.json \
      --public-manifest research/h006-vector-eval/ood-manifest.json
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

LICENSE = "GPL-3.0"
PIN = {
    "VoronDesign/Voron-2": ("Voron2.4",
                            "7b32e405f0719881cca782500c822e01e3b16bf2"),
    "VoronDesign/Voron-0": ("Voron0.2r1",
                            "a0d5d1bc91d1b3bc0af6109384d8704f2bf97d10"),
    "VoronDesign/Voron-Trident": ("main",
                                  "7fcb3257a3063225934d9608f82037aa6587d844"),
}
# part_id -> (repo, path, expected sha256 of the PDF bytes)
SOURCES = {
    "v2-buildplate-250": ("VoronDesign/Voron-2",
                          "Drawing_DXFs/Build_Plate/VORON_2.4_Build_Plate_250mm.pdf",
                          "337fcee867b21e94d766a1db41a459d5240d8142cdac13e68b4639feb4aa0724"),
    "v2-buildplate-300": ("VoronDesign/Voron-2",
                          "Drawing_DXFs/Build_Plate/VORON_2.4_Build_Plate_300mm.pdf",
                          "dec7f68b117ac9048c751a1cba2c0622ddb6bc978f11ea0df89e4a9574537cca"),
    "v2-buildplate-350": ("VoronDesign/Voron-2",
                          "Drawing_DXFs/Build_Plate/VORON_2.4_Build_Plate_350mm.pdf",
                          "527d2551e045769002a71b1f609f07ccff742dbf9e18718ed9a6ab9a7beaaf42"),
    "v2-back-panel": ("VoronDesign/Voron-2",
                      "Drawing_DXFs/Panels/Back_Panel.pdf",
                      "3f4eb02f35d56638a89b72816dbd4fdc3c776a21960ab96c61d9cd93b34156af"),
    "v2-bottom-panel": ("VoronDesign/Voron-2",
                        "Drawing_DXFs/Panels/Bottom_Panel.pdf",
                        "02f681b69c89918c3ca63c8b19ab8b22acd77ddb15a5566917ad52b03dceaf74"),
    "v2-deck-panel": ("VoronDesign/Voron-2",
                      "Drawing_DXFs/Panels/Deck_Panel.PDF",
                      "4ebc9aff92d93014cc25d17cc70eb027f891e26272db8587a71576e3bab7e25b"),
    "v0-buildplate": ("VoronDesign/Voron-0",
                      "Drawings/Buildplate_v0.2.PDF",
                      "a4260f6065f95cf05e01dc78b7447a1866d98696b86703f6837818eeaa14cd41"),
    "v0-bottom-panel": ("VoronDesign/Voron-0",
                        "Drawings/Bottom_Panel.PDF",
                        "4ab75b406b5dcfbbe269641659d084140e61ffcffc56b74f7dff050b419c6991"),
    "v0-deck-panel": ("VoronDesign/Voron-0",
                      "Drawings/Deck_Panel_v0.2.PDF",
                      "29da4d5c4e2b2ea4b5ff28c5c637a8f8e9cad05fa5e9c86a15b5d4da782a6e92"),
    "v0-front-door": ("VoronDesign/Voron-0",
                      "Drawings/Front_Door_v0.2.PDF",
                      "bf1134bacfae8655bad4520cf858acddb3b976d2fd1fb6be3b8dac729138f691"),
    "v0-hotend-mount": ("VoronDesign/Voron-0",
                        "Drawings/Hotend_Mount_Dimensions.PDF",
                        "9f53d68650e5feb8a8de48d1e7ca2488ee3dbf64f138e44b71326c0887e8d3ed"),
    "v0-lower-rear-panel": ("VoronDesign/Voron-0",
                            "Drawings/Lower_Rear_Panel_v0.2.PDF",
                            "aeab6b8b689cbf8e7648bb96afc04aaa76d62e687a743469dfa54403fbe3f617"),
    "v0-mid-panel": ("VoronDesign/Voron-0",
                     "Drawings/Mid_Panel_v0.2.PDF",
                     "8af8dc713e24ddc0da867ce453a52998b4b2e29fcf8776d84971f02119394ceb"),
    "v0-motor-panel": ("VoronDesign/Voron-0",
                       "Drawings/Motor_Panel_v0.2.PDF",
                       "4a616be7363278df51aeaa1117c2d7bdfdedad603998323a1441f5c00103da03"),
    "v0-side-panel": ("VoronDesign/Voron-0",
                      "Drawings/Side_Panel_v0.2.PDF",
                      "c932c74fc03c8edb3d7f3da22038fd0875d05cca3f26464a3661847e9d29c069"),
    "v0-tophat-panels": ("VoronDesign/Voron-0",
                         "Drawings/Tophat_Panels_v0.2.PDF",
                         "445475c1de08638e678aa2336b6c248b172c3978bef15b6748919c6c6679f153"),
    "v0-upper-rear-panel": ("VoronDesign/Voron-0",
                            "Drawings/Upper_Rear_Panel_v0.2.PDF",
                            "4198ee82bebb440159b69542b653d3e405fe4be75fc8d9f1084063321d16dbe2"),
    "trident-buildplate-250": ("VoronDesign/Voron-Trident",
                               "Drawings_DXFs/Build_Plate/VRN-BP-VT-250-R0_-_VORON_Trident_Build_Plate_250mm.pdf",
                               "0bb2a759d9fbf382d2c212c1e4beb652d4fec9f79d078636151f0e4715219b86"),
    "trident-buildplate-300": ("VoronDesign/Voron-Trident",
                               "Drawings_DXFs/Build_Plate/VRN-BP-VT-300-R0_-_VORON_Trident_Build_Plate_300mm.pdf",
                               "2dee568921562c309e75e30010e5321bfd3c054004ea7a4e4309360d181591ca"),
    "trident-buildplate-350": ("VoronDesign/Voron-Trident",
                               "Drawings_DXFs/Build_Plate/VRN-BP-VT-350-R0_-_VORON_Trident_Build_Plate_350mm.pdf",
                               "035357f56aa0c18f0210c711abb36461ad09d3cdbbfd66f5f3066d380a907fc2"),
}
ENGINEERING_TOKENS = ("TYP", "THRU", "PLCS", "REF", "MATERIAL", "SCALE",
                      "NOTES", "TOLERANCE", "PROJECT", "DRAWING", "TITLE")


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


def _pages(pdf):
    code, out, _ = _run(["pdfinfo", str(pdf)])
    if code != 0:
        return None
    m = re.search(r"^Pages:\s+(\d+)", out, re.MULTILINE)
    return int(m.group(1)) if m else None


def svg_stats(svg_path):
    text = svg_path.read_text(encoding="utf-8", errors="replace")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return {"svg_parse_ok": False}
    if root.tag.startswith("{"):
        ns, local = root.tag[1:].split("}", 1)
        if ns != "http://www.w3.org/2000/svg" or local != "svg":
            return {"svg_parse_ok": False}
    elif root.tag != "svg":
        return {"svg_parse_ok": False}
    counts = {"path": 0, "text": 0, "use": 0, "image": 0,
              "defs_path": 0, "geom_path": 0}

    def walk(node, in_defs):
        tag = node.tag.split("}")[-1]
        if tag in counts:
            counts[tag] += 1
        if tag == "path":
            has_draw = re.search(r"[LCQAHVlcqahv]", node.get("d", "")) is not None
            if in_defs:
                counts["defs_path"] += 1
            elif has_draw:
                counts["geom_path"] += 1
        child_defs = in_defs or tag == "defs"
        for ch in list(node):
            walk(ch, child_defs)

    walk(root, False)
    return {"svg_parse_ok": True, "svg_bytes": svg_path.stat().st_size,
            **counts}


def text_stats(txt_path, txt_ok):
    if not txt_ok or not txt_path.is_file():
        return {"text_chars": 0, "text_digits": 0, "engineering_tokens": [],
                "text_extract_ok": False}
    t = txt_path.read_text(encoding="utf-8", errors="replace")
    words = {w.upper() for w in re.findall(r"[A-Za-z]{2,}", t)}
    tokens = [w for w in ENGINEERING_TOKENS if w in words]
    return {"text_chars": len(t.strip()),
            "text_digits": len(re.findall(r"\d", t)),
            "engineering_tokens": tokens, "text_extract_ok": True}


def png_ok(png_path):
    try:
        from PIL import Image
        with Image.open(png_path) as im:
            if im.format != "PNG":
                return False
            im.load()  # verify() alone accepts some corrupt pixel payloads
        return True
    except Exception:
        return False


def extract(pdf, out_dir, part_id):
    svg_path = out_dir / "svg" / f"{part_id}.svg"
    png_path = out_dir / "png" / f"{part_id}.png"
    txt_path = out_dir / "txt" / f"{part_id}.txt"
    for d in ("svg", "png", "txt"):
        (out_dir / d).mkdir(parents=True, exist_ok=True)
    for p in (svg_path, png_path, txt_path):
        p.unlink(missing_ok=True)
    codes = {}
    codes["svg"], _, _ = _run(
        ["pdftocairo", "-svg", str(pdf), str(svg_path)])
    codes["png"], _, _ = _run(
        ["pdftocairo", "-png", "-r", "300", "-singlefile",
         str(pdf), str(png_path.with_suffix(""))])
    codes["txt"], _, _ = _run(["pdftotext", str(pdf), str(txt_path)])
    return svg_path, png_path, txt_path, codes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--public-manifest", default=None)
    ap.add_argument("--skip-extract", action="store_true")
    args = ap.parse_args()

    for tool in ("pdftocairo", "pdftotext", "pdfinfo"):
        if not shutil.which(tool):
            raise SystemExit(f"missing poppler tool: {tool}")

    pdf_dir = Path(args.pdf_dir)
    out_dir = Path(args.out_dir)
    parts = []
    public_parts = []
    for part_id in sorted(SOURCES):
        pdf = pdf_dir / f"{part_id}.pdf"
        src = SOURCES[part_id]
        if not pdf.is_file():
            repo, path, expected = src
            ref, commit = PIN[repo]
            for ext in ("svg", "png", "txt"):
                (out_dir / ext / f"{part_id}.{ext}").unlink(missing_ok=True)
            rec = {"part_id": part_id,
                   "source_repo": repo, "source_ref": ref,
                   "source_commit": commit,
                   "source_url": f"https://github.com/{repo}/blob/{commit}/{path}",
                   "source_license": LICENSE,
                   "pdf_sha256": None, "pdf_bytes": 0, "pages": None,
                   "extraction_status": "rejected",
                   "reason": "pdf missing from --pdf-dir"}
            parts.append(rec)
            public_parts.append({k: rec.get(k) for k in
                                 ("part_id", "source_repo", "source_ref",
                                  "source_commit", "source_url",
                                  "source_license", "pdf_sha256", "pdf_bytes",
                                  "pages", "text_layer", "text_digits",
                                  "engineering_tokens", "geom_path",
                                  "defs_path", "extraction_status", "reason")})
            print(f"{part_id:<24} rejected   pdf missing", flush=True)
            continue
        pages = _pages(pdf)
        actual_sha = _sha256(pdf)
        rec = {"part_id": part_id,
               "source_url": None, "source_license": None,
               "source_repo": None, "source_ref": None, "source_commit": None,
               "pdf_sha256": actual_sha, "pdf_bytes": pdf.stat().st_size,
               "pages": pages}
        if not src:
            rec.update({"extraction_status": "rejected",
                        "reason": "unknown source (not in pinned list)"})
            parts.append(rec)
            public_parts.append({k: rec.get(k) for k in
                                 ("part_id", "source_repo", "source_ref",
                                  "source_commit", "source_url",
                                  "source_license", "pdf_sha256", "pdf_bytes",
                                  "pages", "text_layer", "text_digits",
                                  "engineering_tokens", "geom_path",
                                  "defs_path", "extraction_status", "reason")})
            print(f"{part_id:<24} rejected   unknown source", flush=True)
            continue
        repo, path, expected_sha = src
        ref, commit = PIN[repo]
        rec.update({
            "source_repo": repo, "source_ref": ref, "source_commit": commit,
            "source_url": f"https://github.com/{repo}/blob/{commit}/{path}",
            "source_license": LICENSE})
        if actual_sha != expected_sha:
            for ext in ("svg", "png", "txt"):
                (out_dir / ext / f"{part_id}.{ext}").unlink(missing_ok=True)
            rec.update({"extraction_status": "rejected",
                        "reason": "sha256 mismatch against pinned list"})
            parts.append(rec)
            public_parts.append({k: rec.get(k) for k in
                                 ("part_id", "source_repo", "source_ref",
                                  "source_commit", "source_url",
                                  "source_license", "pdf_sha256", "pdf_bytes",
                                  "pages", "text_layer", "text_digits",
                                  "engineering_tokens", "geom_path",
                                  "defs_path", "extraction_status", "reason")})
            print(f"{part_id:<24} rejected   sha mismatch", flush=True)
            continue
        if not args.skip_extract:
            svg_path, png_path, txt_path, codes = extract(pdf, out_dir, part_id)
        else:
            svg_path = out_dir / "svg" / f"{part_id}.svg"
            png_path = out_dir / "png" / f"{part_id}.png"
            txt_path = out_dir / "txt" / f"{part_id}.txt"
            codes = {"svg": 0 if svg_path.is_file() else 1,
                     "png": 0 if png_path.is_file() else 1,
                     "txt": 0 if txt_path.is_file() else 1}
        svg = svg_stats(svg_path) if svg_path.is_file() else {}
        txt = text_stats(txt_path, codes.get("txt") == 0)
        png_valid = png_ok(png_path)
        rec.update({
            "gt_svg_path": str(svg_path), "png_path": str(png_path),
            "text_txt_path": str(txt_path),
            "extract_codes": codes, "png_valid": png_valid,
            **{k: svg.get(k) for k in ("svg_parse_ok", "svg_bytes", "path",
                                       "text", "use", "image", "defs_path",
                                       "geom_path")},
            **txt})
        if not txt["text_extract_ok"]:
            rec["text_layer"] = "error"
        elif rec["text_chars"] > 0:
            rec["text_layer"] = "text"
        else:
            rec["text_layer"] = "vector_only"
        if pages != 1:
            status, reason = "rejected", f"pages={pages}"
        elif any(code != 0 for code in codes.values()):
            status, reason = "rejected", f"extract failed: {codes}"
        elif args.skip_extract:
            status, reason = "unverified", "extraction skipped"
        elif not svg.get("svg_parse_ok"):
            status, reason = "rejected", "svg parse failed"
        elif not png_valid:
            status, reason = "rejected", "png extraction failed"
        elif rec["text_layer"] == "error":
            status, reason = "rejected", "pdftotext failed"
        elif svg.get("geom_path", 0) < 1:
            status, reason = "rejected", "no geometry paths outside defs"
        else:
            status, reason = "validated", None
        rec["extraction_status"] = status
        rec["reason"] = reason
        rec["notes"] = (f"geom_path={svg.get('geom_path')} "
                        f"defs_path={svg.get('defs_path')} "
                        f"text_chars={rec['text_chars']} "
                        f"tokens={','.join(rec['engineering_tokens'])}")
        parts.append(rec)
        public_parts.append({k: rec[k] for k in
                             ("part_id", "source_repo", "source_ref",
                              "source_commit", "source_url", "source_license",
                              "pdf_sha256", "pdf_bytes", "pages",
                              "text_layer", "text_digits",
                              "engineering_tokens", "geom_path", "defs_path",
                              "extraction_status", "reason")})
        print(f"{part_id:<24} {status:<10} {rec['notes']}", flush=True)

    manifest = {"created": "2026-12-09",
                "source_license": LICENSE,
                "description": "Open-source Voron PDF drawings (print-to-PDF, "
                               "vector geometry + text layer), prepared for "
                               "h006 OOD evaluation. Generation/scoring runs "
                               "only after the budget freeze is lifted.",
                "n_parts": len(parts),
                "n_validated": sum(1 for p in parts
                                   if p["extraction_status"] == "validated"),
                "parts": parts}
    out = Path(args.manifest)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2, ensure_ascii=False),
                   encoding="utf-8")
    if args.public_manifest:
        pub = {"created": manifest["created"],
               "source_license": LICENSE,
               "description": manifest["description"],
               "n_parts": len(public_parts),
               "n_validated": sum(1 for p in public_parts
                                  if p["extraction_status"] == "validated"),
               "parts": public_parts}
        pub_path = Path(args.public_manifest)
        pub_path.parent.mkdir(parents=True, exist_ok=True)
        pub_path.write_text(json.dumps(pub, indent=2, ensure_ascii=False),
                            encoding="utf-8")
        print(f"public manifest -> {pub_path}")
    print(f"manifest: {manifest['n_validated']}/{manifest['n_parts']} "
          f"validated -> {out}")


if __name__ == "__main__":
    main()
