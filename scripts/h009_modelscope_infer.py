#!/usr/bin/env python3
"""h009 (#32): base-model greedy inference on the DraftForge subset, HF-compatible entry.

One greedy request per item through infer_service.HFBackend.generate(prepared, GREEDY) — the
very call the confirm36 greedy reference made (runs/h007/bench_confirm_modelscope.json):
T=0, seed 42, max_tokens 12288, input padded to 2048 with (127,127,127).
No scoring happens here: SVGs and per-item diagnostics come back for scripts/h009_score.py.

Resume-safe. Every finished item is written atomically (tmp file + os.replace):
    <out>/gen/<item_id>.svg    raw SVG (only when one was produced)
    <out>/gen/<item_id>.json   status / generated_tokens / hit_token_limit / timeout / seconds
                               / svg_sha256 / input_sha256   (no SVG text inside)
    <out>/rows.jsonl           one line per finished item, rewritten atomically from the sidecars
    <out>/heartbeat.json       rewritten after every item (process liveness)
    <out>/summary.json         written when the run ends — including a re-run that finds
                               everything already done
    <out>/run.lock             single-run lock (pid of the active process)
A corrupt / truncated sidecar is treated as "not done" and re-run; a finished item is only
trusted when its sidecar matches the input hash and (status ok) its SVG file matches svg_sha256.

The bundle manifest is verified BEFORE any bundle module is imported.

Bundle (flat): h009_modelscope_infer.py  h007_modelscope_bench.py  infer_service.py
               deploy_bestofn.py  eval_render.py  items.jsonl  images/*.png  manifest.json

  smoke (3 items):
    python h009_modelscope_infer.py --bundle . --out /mnt/workspace/usvg-h009/out --layers smoke
  full, detached:
    cd /mnt/workspace/usvg-h009 && nohup python h009_modelscope_infer.py --bundle . \\
        --out /mnt/workspace/usvg-h009/out --layers L1,L2 > run.log 2>&1 &
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

LAYERS = ("smoke", "L1", "L2")
REQUIRED = ("items.jsonl",)


def sha256_file(path: Path) -> str:
    """Standalone copy for the flat bundle (cannot import the local h009_fetch_draftforge there)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return None


def _atomic_write_json(path: Path, obj, **kw) -> None:
    _atomic_write(path, json.dumps(obj, ensure_ascii=False, allow_nan=False, **kw) + "\n")


def verify_bundle(bundle: Path) -> dict:
    """Every file the run reads must match manifest.json, nothing else may be present;
    otherwise refuse to start (called before any bundle module is imported)."""
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        raise SystemExit("bundle manifest has no file table")
    bad = []
    for rel, want in files.items():
        pure = Path(rel)
        if pure.is_absolute() or ".." in pure.parts:
            bad.append(f"{rel}: unsafe path in manifest")
            continue
        path = bundle / rel
        if not path.is_file():
            bad.append(f"{rel}: missing")
        elif sha256_file(path) != want:
            bad.append(f"{rel}: sha256 differs")
    actual = {p.relative_to(bundle).as_posix() for p in bundle.rglob("*")
              if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"}
    actual.discard("manifest.json")
    extra = sorted(actual - set(files))
    if extra:
        bad.append(f"not in the manifest: {extra[:5]}")
    missing_required = [rel for rel in REQUIRED if rel not in files]
    if missing_required:
        bad.append(f"required file not in the manifest: {missing_required}")
    if bad:
        raise SystemExit(f"bundle does not match its manifest: {bad[:5]} ({len(bad)} problems)")
    return manifest


def model_digest(model_path: str) -> dict:
    """sha256 of every regular file in the model snapshot (recursive), keyed by relative path:
    weights, config, tokenizer files and the trusted remote code."""
    root = Path(model_path)
    return {p.relative_to(root).as_posix(): sha256_file(p)
            for p in sorted(root.rglob("*"))
            if p.is_file() and not p.name.startswith(".")}


def pick_items(items: list, layers: set, limit: dict) -> list:
    """Keep file order (the frozen draw order) inside each layer."""
    kept, seen = [], Counter()
    for it in items:
        if it["layer"] not in layers:
            continue
        seen[it["layer"]] += 1
        cap = limit.get(it["layer"], 0)
        if cap and seen[it["layer"]] > cap:
            continue
        kept.append(it)
    return kept


def infer_one(backend, image_bytes: bytes, filename: str) -> dict:
    """Greedy base request + diagnostics read from deploy_bestofn.GEN (the live counter).
    prepare() is inside the try: a bad image becomes an error record, never a dead run."""
    import deploy_bestofn
    import infer_service as svc

    spec = dict(svc.GREEDY)
    t0 = time.monotonic()
    out = {"status": "error", "detail": None, "svg": None, "generated_tokens": None,
           "hit_token_limit": None, "timeout": None}
    deploy_bestofn.GEN["counter"] = None    # never read the previous item's counter
    try:
        prepared = backend.prepare(image_bytes, filename)
        raw = backend.generate(prepared, spec)
        out["svg"] = raw["choices"][0]["svg"]
        out["status"] = "ok" if out["svg"] else "empty"
    except svc.BackendTimeout as exc:
        out.update(status="timeout", detail=f"{type(exc).__name__}: {exc}"[:200])
    except Exception as exc:
        out.update(status="error", detail=f"{type(exc).__name__}: {exc}"[:200])
    seconds = time.monotonic() - t0
    counter = deploy_bestofn.GEN.get("counter")     # set by run_one only for THIS request
    if counter is not None:
        out["generated_tokens"] = int(counter.count)
        # mirrors the frozen flags in deploy_bestofn.run_one (deploy_bestofn.py:216-217)
        out["hit_token_limit"] = bool(counter.count >= spec["max_tokens"])
        out["timeout"] = bool(seconds >= backend.timeout_s * 0.98)
    out["generation_seconds"] = round(seconds, 3)
    if out["status"] == "error" and out["timeout"]:
        out["status"] = "timeout"
    return out


def load_done(out: Path, it: dict, retry_failed: bool) -> dict | None:
    """A finished item is trusted only if its sidecar is intact, belongs to this input and
    (status ok) its SVG file exists and matches svg_sha256. Anything else counts as not done."""
    stem = it["item_id"]
    diag = out / "gen" / f"{stem}.json"
    if not diag.is_file():
        return None
    try:
        rec = json.loads(diag.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        return None                      # truncated / corrupt sidecar: re-run the item
    if not isinstance(rec, dict) or rec.get("input_sha256") != it["input_sha256"]:
        return None
    if retry_failed and rec.get("status") in ("timeout", "error"):
        return None
    if rec.get("status") == "ok":
        svg = out / "gen" / f"{stem}.svg"
        if not svg.is_file():
            return None
        want = rec.get("svg_sha256")
        if want and sha256_file(svg) != want:
            return None
    return rec


def acquire_lock(out: Path) -> Path:
    """One run per --out: an existing lock held by a live process refuses a second start;
    a lock left by a dead process is taken over."""
    lock = out / "run.lock"
    for _ in range(2):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w") as f:
                f.write(f"{os.getpid()}\n")
            return lock
        except FileExistsError:
            try:
                pid = int(lock.read_text(encoding="utf-8").strip() or "0")
            except (OSError, ValueError):
                pid = 0
            alive = False
            if pid > 0:
                try:
                    os.kill(pid, 0)
                    alive = True
                except ProcessLookupError:
                    alive = False
                except PermissionError:
                    alive = True
            if alive:
                raise SystemExit(f"another run appears active (pid {pid}, lock {lock}) — refusing")
            lock.unlink(missing_ok=True)
    raise SystemExit(f"could not acquire {lock}")


def build_summary(todo: list, done: dict, env, wall_seconds: float, percentiles) -> dict:
    rows = [done[it["item_id"]] for it in todo if it["item_id"] in done]
    by_layer = {}
    for layer in sorted({r["layer"] for r in rows}):
        sub = [r for r in rows if r["layer"] == layer]
        by_layer[layer] = {"n": len(sub), "ok": sum(1 for r in sub if r["status"] == "ok"),
                           "empty": sum(1 for r in sub if r["status"] == "empty"),
                           "timeout": sum(1 for r in sub if r["status"] == "timeout"),
                           "error": sum(1 for r in sub if r["status"] == "error"),
                           "hit_token_limit": sum(1 for r in sub if r.get("hit_token_limit")),
                           "seconds": percentiles([r["generation_seconds"] for r in sub])}
    return {"schema": "h009-infer-summary-v1", "env": env, "n": len(rows),
            "n_selected": len(todo), "wall_seconds": round(wall_seconds, 1),
            "by_layer": by_layer,
            "status_counts": {s: sum(1 for r in rows if r["status"] == s)
                              for s in ("ok", "empty", "timeout", "error")}}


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
    ap.add_argument("--revision", default=None)
    ap.add_argument("--model-dir", default=None)
    args = ap.parse_args()
    if min(args.limit_l1, args.limit_l2) < 0:
        raise SystemExit("negative --limit-* values are not allowed")

    bundle, out = Path(args.bundle), Path(args.out)
    verify_bundle(bundle)                     # before any bundle module is imported
    import infer_service as svc  # noqa: E402  (bundle modules, verified above)
    from h007_modelscope_bench import _percentiles, _version, load_with_fallback  # noqa: E402

    layers = set(args.layers.split(","))
    if not layers or layers - set(LAYERS):
        raise SystemExit(f"--layers must be a non-empty subset of {LAYERS}, got {sorted(layers)}")
    if args.model_dir and not (Path(args.model_dir) / "config.json").is_file():
        raise SystemExit(f"--model-dir has no config.json: {args.model_dir}")
    revision = svc.BASE_MODEL_REVISION if args.revision is None else args.revision.strip() or None

    (out / "gen").mkdir(parents=True, exist_ok=True)
    lock = acquire_lock(out)
    t0 = time.monotonic()

    def beat(status, item_id, n_done):
        _atomic_write_json(out / "heartbeat.json", {
            "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "status": status, "last_item": item_id, "done": n_done, "total": len(todo),
            "elapsed_s": round(time.monotonic() - t0, 1)})

    try:
        _atomic_write(out / "pid", f"{os.getpid()}\n")
        items = [json.loads(l) for l in (bundle / "items.jsonl").read_text(encoding="utf-8").splitlines()
                 if l.strip()]
        todo = pick_items(items, layers, {"L1": args.limit_l1, "L2": args.limit_l2})
        if not todo:
            raise SystemExit(f"no items selected for layers {sorted(layers)}")
        done = {}
        for it in todo:
            rec = load_done(out, it, args.retry_failed)
            if rec is not None:
                done[it["item_id"]] = rec
        print(f"items: {len(todo)} selected, {len(done)} already done, "
              f"{len(todo) - len(done)} to run", flush=True)

        def rewrite_rows():
            _atomic_write(out / "rows.jsonl", "".join(
                json.dumps(done[it["item_id"]], ensure_ascii=False, allow_nan=False) + "\n"
                for it in todo if it["item_id"] in done))

        if len(todo) == len(done):
            env_path = out / "env.json"
            env = json.loads(env_path.read_text(encoding="utf-8")) if env_path.is_file() else None
            rewrite_rows()
            _atomic_write_json(out / "summary.json",
                               build_summary(todo, done, env, 0.0, _percentiles), indent=1)
            beat("finished", None, len(done))
            print("nothing to do — summary.json and heartbeat refreshed", flush=True)
            return 0

        t_load = time.monotonic()
        loaded, model_source, rev_fallback = load_with_fallback(revision, args.model_dir)
        model_load_s = time.monotonic() - t_load
        backend = svc.HFBackend(preloaded=loaded, timeout_s=args.max_seconds)
        import torch
        env = {"gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
               "torch": torch.__version__, "transformers": _version("transformers"),
               "modelscope": _version("modelscope"), "model_path": backend.model_path,
               "model_source": model_source, "revision_requested": revision,
               "revision_fallback": rev_fallback, "model_load_seconds": round(model_load_s, 2),
               "max_seconds": args.max_seconds, "max_tokens": svc.GREEDY["max_tokens"],
               "python": sys.version.split()[0]}
        t_dig = time.monotonic()
        digest = model_digest(backend.model_path)
        env["model_digest_seconds"] = round(time.monotonic() - t_dig, 1)
        _atomic_write_json(out / "env.json",
                           dict(env, model_files_sha256=digest, version=svc.version_info(),
                                deploy_bestofn_sha256=sha256_file(bundle / "deploy_bestofn.py"),
                                infer_service_sha256=sha256_file(bundle / "infer_service.py")), indent=1)
        print("ENV", json.dumps(env, ensure_ascii=False), flush=True)
        print(f"model files hashed: {len(digest)}", flush=True)

        t_run, n_done = time.monotonic(), len(done)
        for it in todo:
            if it["item_id"] in done:
                continue
            image_path = bundle / it["image_file"]
            beat("running", it["item_id"], n_done)
            try:
                image_bytes = image_path.read_bytes()
                if hashlib.sha256(image_bytes).hexdigest() != it["input_sha256"]:
                    raise ValueError(f"{image_path.name}: sha256 differs from items.jsonl")
                res = infer_one(backend, image_bytes, image_path.name)
            except Exception as exc:      # one bad item never kills the detached run
                res = {"status": "error", "detail": f"{type(exc).__name__}: {exc}"[:200], "svg": None,
                       "generated_tokens": None, "hit_token_limit": None, "timeout": None,
                       "generation_seconds": 0.0}
            # the SVG is written once, as its own file; the record keeps diagnostics only
            rec = {"item_id": it["item_id"], "layer": it["layer"], "family": it["family"],
                   "input_sha256": it["input_sha256"], "tokens_view": it["tokens_view"],
                   **{k: v for k, v in res.items() if k != "svg"}}
            if res["svg"]:
                rec["svg_sha256"] = hashlib.sha256(res["svg"].encode("utf-8")).hexdigest()
                _atomic_write(out / "gen" / f"{it['item_id']}.svg", res["svg"])
            _atomic_write_json(out / "gen" / f"{it['item_id']}.json", rec)
            done[it["item_id"]] = rec
            n_done += 1
            rewrite_rows()
            beat(res["status"], it["item_id"], n_done)
            print(json.dumps({"i": n_done, "of": len(todo), "item": it["item_id"],
                              "layer": it["layer"], "status": res["status"],
                              "tokens": res["generated_tokens"], "limit": res["hit_token_limit"],
                              "seconds": rec["generation_seconds"]}), flush=True)

        summary = build_summary(todo, done, env, time.monotonic() - t_run, _percentiles)
        _atomic_write_json(out / "summary.json", summary, indent=1)
        beat("finished", None, n_done)
        print("SUMMARY", json.dumps({k: v for k, v in summary.items() if k != "env"},
                                    ensure_ascii=False), flush=True)
        return 0
    finally:
        lock.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
