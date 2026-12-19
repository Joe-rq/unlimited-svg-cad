#!/usr/bin/env python3
"""h009 (#32): base-model greedy inference on the DraftForge subset, HF-compatible entry.

One greedy request per item through infer_service.HFBackend.generate(prepared, GREEDY) — the
very call the confirm36 greedy reference made (runs/h007/bench_confirm_modelscope.json):
T=0, seed 42, max_tokens 12288, input padded to 2048 with (127,127,127).
No scoring happens here: SVGs and per-item diagnostics come back for scripts/h009_score.py.

Resume-safe. Every finished item is written at once:
    <out>/gen/<item_id>.svg    raw SVG (only when one was produced)
    <out>/gen/<item_id>.json   generated_tokens / hit_token_limit / timeout / seconds / status
    <out>/rows.jsonl           one line per item, appended
    <out>/heartbeat.json       rewritten after every item (process liveness)
    <out>/summary.json         rewritten when the run ends

Bundle (flat): h009_modelscope_infer.py  h007_modelscope_bench.py  infer_service.py
               deploy_bestofn.py  eval_render.py  items.jsonl  images/*.png  manifest.json

  smoke (3 items):
    python h009_modelscope_infer.py --bundle . --out /mnt/workspace/usvg-h009/out --layers smoke
  full, detached:
    cd /mnt/workspace/usvg-h009 && nohup python h009_modelscope_infer.py --bundle . \\
        --out /mnt/workspace/usvg-h009/out --layers L1,L2 > run.log 2>&1 &
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import deploy_bestofn  # noqa: E402
import infer_service as svc  # noqa: E402
from h007_modelscope_bench import _percentiles, _version, load_with_fallback  # noqa: E402


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_bundle(bundle: Path) -> dict:
    """Every file the run reads must match manifest.json; otherwise refuse to start."""
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    bad = []
    for rel, want in manifest["files"].items():
        path = bundle / rel
        if not path.is_file():
            bad.append(f"{rel}: missing")
        elif sha256_file(path) != want:
            bad.append(f"{rel}: sha256 differs")
    if bad:
        raise SystemExit(f"bundle does not match its manifest: {bad[:5]} ({len(bad)} files)")
    return manifest


def model_digest(model_path: str) -> dict:
    """sha256 of every file in the model snapshot: weights, config and the trusted remote code."""
    return {p.name: sha256_file(p) for p in sorted(Path(model_path).iterdir())
            if p.is_file() and not p.name.startswith(".")}


def pick_items(items: list, layers: set, limit: dict) -> list:
    """Keep file order (the frozen draw order) inside each layer."""
    kept, seen = [], {}
    for it in items:
        if it["layer"] not in layers:
            continue
        seen[it["layer"]] = seen.get(it["layer"], 0) + 1
        cap = limit.get(it["layer"], 0)
        if cap and seen[it["layer"]] > cap:
            continue
        kept.append(it)
    return kept


def infer_one(backend, image_bytes: bytes, filename: str) -> dict:
    """Greedy base request + diagnostics read from deploy_bestofn.GEN (the live counter)."""
    prepared = backend.prepare(image_bytes, filename)
    spec = dict(svc.GREEDY)
    t0 = time.monotonic()
    out = {"status": "error", "detail": None, "svg": None, "generated_tokens": None,
           "hit_token_limit": None, "timeout": None}
    try:
        raw = backend.generate(prepared, spec)
        out["svg"] = raw["choices"][0]["svg"]
        out["status"] = "ok" if out["svg"] else "empty"
    except svc.BackendTimeout as exc:
        out.update(status="timeout", detail=f"{type(exc).__name__}: {exc}"[:200])
    except Exception as exc:
        out.update(status="error", detail=f"{type(exc).__name__}: {exc}"[:200])
    seconds = time.monotonic() - t0
    counter = deploy_bestofn.GEN.get("counter")
    if counter is not None:
        out["generated_tokens"] = int(counter.count)
        out["hit_token_limit"] = bool(counter.count >= spec["max_tokens"])
        out["timeout"] = bool(seconds >= backend.timeout_s * 0.98)
    out["generation_seconds"] = round(seconds, 3)
    if out["status"] == "error" and out["timeout"]:
        out["status"] = "timeout"
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default=".")
    ap.add_argument("--out", default="/mnt/workspace/usvg-h009/out")
    ap.add_argument("--layers", default="L1,L2")
    ap.add_argument("--limit-l1", type=int, default=0, help="0 = no cap")
    ap.add_argument("--limit-l2", type=int, default=0, help="0 = no cap")
    ap.add_argument("--max-seconds", type=float, default=900.0,
                    help="wall-clock limit for one generation (hang guard, not a quality cap)")
    ap.add_argument("--retry-failed", action="store_true",
                    help="re-run items whose recorded status is timeout/error")
    ap.add_argument("--revision", default=svc.BASE_MODEL_REVISION)
    ap.add_argument("--model-dir", default=None)
    args = ap.parse_args()

    bundle, out = Path(args.bundle), Path(args.out)
    manifest = verify_bundle(bundle)
    (out / "gen").mkdir(parents=True, exist_ok=True)
    (out / "pid").write_text(str(__import__("os").getpid()) + "\n")
    items = [json.loads(l) for l in (bundle / "items.jsonl").read_text(encoding="utf-8").splitlines()
             if l.strip()]
    todo = pick_items(items, set(args.layers.split(",")), {"L1": args.limit_l1, "L2": args.limit_l2})
    done = {}
    for it in todo:
        diag = out / "gen" / f"{it['item_id']}.json"
        if diag.is_file():
            rec = json.loads(diag.read_text(encoding="utf-8"))
            if rec.get("input_sha256") == it["input_sha256"] and not (
                    args.retry_failed and rec.get("status") in ("timeout", "error")):
                done[it["item_id"]] = rec
    print(f"items: {len(todo)} selected, {len(done)} already done, "
          f"{len(todo) - len(done)} to run", flush=True)
    if len(todo) == len(done):
        print("nothing to do", flush=True)
        return 0

    t_load = time.monotonic()
    loaded, model_source, rev_fallback = load_with_fallback(args.revision.strip() or None,
                                                            args.model_dir)
    model_load_s = time.monotonic() - t_load
    backend = svc.HFBackend(preloaded=loaded, timeout_s=args.max_seconds)
    import torch
    env = {"gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
           "torch": torch.__version__, "transformers": _version("transformers"),
           "modelscope": _version("modelscope"), "model_path": backend.model_path,
           "model_source": model_source, "revision_requested": args.revision or None,
           "revision_fallback": rev_fallback, "model_load_seconds": round(model_load_s, 2),
           "max_seconds": args.max_seconds, "max_tokens": svc.GREEDY["max_tokens"],
           "python": sys.version.split()[0]}
    t_dig = time.monotonic()
    digest = model_digest(backend.model_path)
    env["model_digest_seconds"] = round(time.monotonic() - t_dig, 1)
    (out / "env.json").write_text(json.dumps(
        dict(env, model_files_sha256=digest, version=svc.version_info(),
             deploy_bestofn_sha256=sha256_file(bundle / "deploy_bestofn.py"),
             infer_service_sha256=sha256_file(bundle / "infer_service.py")), indent=1) + "\n",
        encoding="utf-8")
    print("ENV", json.dumps({k: v for k, v in env.items()}, ensure_ascii=False), flush=True)
    print(f"model files hashed: {len(digest)}", flush=True)

    def beat(status, item_id, n_done):
        (out / "heartbeat.json").write_text(json.dumps({
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "status": status,
            "last_item": item_id, "done": n_done, "total": len(todo),
            "elapsed_s": round(time.monotonic() - t_load, 1)}) + "\n", encoding="utf-8")

    t_run, n_done = time.monotonic(), len(done)
    for i, it in enumerate(todo):
        if it["item_id"] in done:
            continue
        image_path = bundle / it["image_file"]
        if sha256_file(image_path) != it["input_sha256"]:
            raise SystemExit(f"{image_path}: sha256 differs from items.jsonl")
        beat("running", it["item_id"], n_done)
        res = infer_one(backend, image_path.read_bytes(), image_path.name)
        rec = {"item_id": it["item_id"], "layer": it["layer"], "family": it["family"],
               "input_sha256": it["input_sha256"], "tokens_view": it["tokens_view"],
               **res, "generation_seconds": round(res["generation_seconds"], 3)}
        if res["svg"] is not None:
            (out / "gen" / f"{it['item_id']}.svg").write_text(res["svg"], encoding="utf-8")
        (out / "gen" / f"{it['item_id']}.json").write_text(
            json.dumps(rec, ensure_ascii=False) + "\n", encoding="utf-8")
        with (out / "rows.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(rec, ensure_ascii=False) + "\n")
            handle.flush()
        done[it["item_id"]] = rec
        n_done += 1
        beat("ok" if res["status"] == "ok" else res["status"], it["item_id"], n_done)
        print(json.dumps({"i": n_done, "of": len(todo), "item": it["item_id"],
                          "layer": it["layer"], "status": res["status"],
                          "tokens": res["generated_tokens"], "limit": res["hit_token_limit"],
                          "seconds": rec["generation_seconds"]}), flush=True)

    rows = [done[it["item_id"]] for it in todo if it["item_id"] in done]
    sec = [r["generation_seconds"] for r in rows]
    by_layer = {}
    for layer in sorted({r["layer"] for r in rows}):
        sub = [r for r in rows if r["layer"] == layer]
        by_layer[layer] = {"n": len(sub), "ok": sum(1 for r in sub if r["status"] == "ok"),
                           "empty": sum(1 for r in sub if r["status"] == "empty"),
                           "timeout": sum(1 for r in sub if r["status"] == "timeout"),
                           "error": sum(1 for r in sub if r["status"] == "error"),
                           "hit_token_limit": sum(1 for r in sub if r.get("hit_token_limit")),
                           "seconds": _percentiles([r["generation_seconds"] for r in sub])}
    summary = {"schema": "h009-infer-summary-v1", "env": env, "n": len(rows),
               "n_selected": len(todo), "wall_seconds": round(time.monotonic() - t_run, 1),
               "by_layer": by_layer,
               "status_counts": {s: sum(1 for r in rows if r["status"] == s)
                                 for s in ("ok", "empty", "timeout", "error")}}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n",
                                      encoding="utf-8")
    beat("finished", None, n_done)
    print("SUMMARY", json.dumps({k: v for k, v in summary.items() if k != "env"},
                                ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
