#!/usr/bin/env python3
"""h009 (#32): base-model greedy inference on the DraftForge subset, HF-compatible entry.

One greedy request per item through infer_service.HFBackend.generate(prepared, GREEDY) — the
same request the confirm36 greedy reference made (T=0, seed 42, max_tokens 12288, input padded
to 2048 with (127,127,127)); h009 calls generate() directly, without the h007 retry/selector
wrapper. No scoring happens here: SVGs and per-item diagnostics come back for scripts/h009_score.py.

Resume-safe. Every finished item is written atomically (tmp file + os.replace):
    <out>/gen/<item_id>.svg    raw SVG (only when one was produced)
    <out>/gen/<item_id>.json   status / generated_tokens / hit_token_limit / timeout /
                               prepare_seconds / generation_seconds / svg_sha256 /
                               input_sha256 / config_fingerprint     (no SVG text inside)
    <out>/rows.jsonl           one line per finished item, rewritten atomically from the sidecars
    <out>/heartbeat.json       rewritten after every item (process liveness)
    <out>/summary.json         written when the run ends — including a re-run that finds
                               everything already done
    <out>/run.lock             held with flock() for the life of the process
A sidecar is reused only when its config_fingerprint matches this invocation's static config
(bundle manifest hash, revision, model dir, max_seconds, GREEDY spec), its input hash matches,
and — for status ok — its SVG file exists and matches svg_sha256. A truncated / corrupt / foreign
sidecar counts as "not done" and is re-run. An existing env.json whose fingerprint or model file
digest differs refuses the run: results from different environments are never mixed.
The model must be the ModelScope local snapshot (load_with_fallback must report "local-snapshot").

The bundle manifest is verified BEFORE any bundle module is imported, and the imports must come
from the verified directory.

Bundle (flat): h009_modelscope_infer.py  h007_modelscope_bench.py  infer_service.py
               deploy_bestofn.py  eval_render.py  items.jsonl  images/*.png  manifest.json

  smoke (3 items), from inside the bundle directory, bytecode writing off:
    python -B h009_modelscope_infer.py --bundle . --out /mnt/workspace/usvg-h009/out --layers smoke
  full, detached:
    cd /mnt/workspace/usvg-h009 && nohup python -B bundle/h009_modelscope_infer.py --bundle bundle \\
        --out /mnt/workspace/usvg-h009/out --layers L1,L2 > run.log 2>&1 &
"""
import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

LAYERS = ("smoke", "L1", "L2")
STATUSES = ("ok", "empty", "timeout", "error")
REQUIRED = ("h009_modelscope_infer.py", "h007_modelscope_bench.py", "infer_service.py",
            "deploy_bestofn.py", "eval_render.py", "items.jsonl")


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
    """Every file in the bundle directory must be listed in manifest.json with a matching
    sha256, and nothing else may be present: no extra files, no symlinks, no bytecode caches.
    Called before any bundle module is imported."""
    mpath = bundle / "manifest.json"
    if not mpath.is_file():
        raise SystemExit(f"bundle has no manifest.json: {bundle}")
    try:
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        raise SystemExit(f"bundle manifest is unreadable: {mpath}")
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
        if path.is_symlink():
            bad.append(f"{rel}: symlink not allowed")
        elif not path.is_file():
            bad.append(f"{rel}: missing")
        elif sha256_file(path) != want:
            bad.append(f"{rel}: sha256 differs")
    actual, symlinks, bytecode = set(), [], []
    for p in bundle.rglob("*"):
        rel = p.relative_to(bundle).as_posix()
        if p.is_symlink():
            symlinks.append(rel)
        elif p.is_file():
            if p.suffix == ".pyc" or "__pycache__" in p.parts:
                bytecode.append(rel)
            actual.add(rel)
    actual.discard("manifest.json")
    if symlinks:
        bad.append(f"symlinks in the bundle: {symlinks[:5]}")
    if bytecode:
        bad.append(f"bytecode files not allowed (run with python -B): {bytecode[:5]}")
    extra = sorted(actual - set(files))
    if extra:
        bad.append(f"not in the manifest (remove them / run with python -B): {extra[:5]}")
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
    prepare() is inside the try: a bad image becomes an error record, never a dead run.
    prepare_seconds and generation_seconds are timed separately; timeout=True only when the
    frozen HFBackend raises BackendTimeout (it does so when run_one's own wall clock reaches
    0.98 x backend.timeout_s). hit_token_limit mirrors run_one: generated tokens reached the cap."""
    import deploy_bestofn
    import infer_service as svc

    spec = dict(svc.GREEDY)
    out = {"status": "error", "detail": None, "svg": None, "generated_tokens": None,
           "hit_token_limit": None, "timeout": False, "prepare_seconds": None,
           "generation_seconds": None}
    deploy_bestofn.GEN["counter"] = None    # never read the previous item's counter
    t0 = time.monotonic()
    t_gen = None
    try:
        prepared = backend.prepare(image_bytes, filename)
        out["prepare_seconds"] = round(time.monotonic() - t0, 3)
        t_gen = time.monotonic()
        raw = backend.generate(prepared, spec)
        out["svg"] = raw["choices"][0]["svg"]
        out["status"] = "ok" if out["svg"] else "empty"
    except svc.BackendTimeout as exc:
        out.update(status="timeout", timeout=True,
                   detail=f"{type(exc).__name__}: {exc}"[:200])
    except Exception as exc:
        out.update(status="error", detail=f"{type(exc).__name__}: {exc}"[:200])
    if t_gen is not None:
        out["generation_seconds"] = round(time.monotonic() - t_gen, 3)
    counter = deploy_bestofn.GEN.get("counter")     # set by run_one only for THIS request
    if counter is not None:
        out["generated_tokens"] = int(counter.count)
        out["hit_token_limit"] = bool(counter.count >= spec["max_tokens"])
    return out


def load_done(out: Path, it: dict, retry_failed: bool, config_fingerprint: str) -> dict | None:
    """A finished item is trusted only if its sidecar is intact, belongs to this input and this
    configuration, has the expected shape and (status ok) its SVG file exists and matches
    svg_sha256. Anything else counts as not done."""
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
    if rec.get("config_fingerprint") != config_fingerprint:
        return None
    if rec.get("status") not in STATUSES:
        return None
    sec = rec.get("generation_seconds")
    sec_ok = isinstance(sec, (int, float)) and not isinstance(sec, bool) and sec == sec
    if rec["status"] == "error":
        if sec is not None and not sec_ok:
            return None                  # prepare() may fail before any timing exists
    elif not sec_ok:
        return None
    if retry_failed and rec.get("status") in ("timeout", "error"):
        return None
    if rec.get("status") == "ok":
        svg = out / "gen" / f"{stem}.svg"
        want = rec.get("svg_sha256")
        if not isinstance(want, str) or not svg.is_file() or sha256_file(svg) != want:
            return None
    return rec


def local_snapshot(model_dir=None) -> Path | None:
    """The ModelScope local snapshot this run must load, resolved BEFORE any model loader runs:
    --model-dir if given, else the standard ModelScope cache locations (same order as
    h007_modelscope_bench.load_with_fallback). None when no complete snapshot is present."""
    candidates = []
    if model_dir:
        candidates.append(Path(model_dir))
    candidates.append(Path("/mnt/workspace/.cache/modelscope/models/"
                           "baidu--Unlimited-SVG/snapshots/master"))
    candidates.append(Path.home() / ".cache/modelscope/models/baidu--Unlimited-SVG/"
                                   "snapshots/master")
    for cand in candidates:
        if (cand / "config.json").is_file():
            return cand.resolve()
    return None


def acquire_lock(out: Path) -> int:
    """One run per --out. A non-blocking exclusive flock on out/run.lock, held for the life of
    the process (the kernel releases it if the process dies). Returns the lock file descriptor."""
    lock = out / "run.lock"
    fd = os.open(lock, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        try:
            pid = os.pread(fd, 32, 0).decode("utf-8", "ignore").strip()
        except OSError:
            pid = "?"
        os.close(fd)
        raise SystemExit(f"another run appears active (lock {lock}, pid {pid or '?'}) — refusing")
    os.ftruncate(fd, 0)
    os.write(fd, f"{os.getpid()}\n".encode())
    os.fsync(fd)
    return fd


def build_summary(todo: list, done: dict, env, wall_seconds: float, percentiles) -> dict:
    rows = [done[it["item_id"]] for it in todo if it["item_id"] in done]
    by_layer = {}
    for layer in sorted({r["layer"] for r in rows}):
        sub = [r for r in rows if r["layer"] == layer]
        secs = [r["generation_seconds"] for r in sub
                if isinstance(r.get("generation_seconds"), (int, float))]
        by_layer[layer] = {"n": len(sub), "ok": sum(1 for r in sub if r["status"] == "ok"),
                           "empty": sum(1 for r in sub if r["status"] == "empty"),
                           "timeout": sum(1 for r in sub if r["status"] == "timeout"),
                           "error": sum(1 for r in sub if r["status"] == "error"),
                           "hit_token_limit": sum(1 for r in sub if r.get("hit_token_limit")),
                           "seconds": percentiles(secs)}
    return {"schema": "h009-infer-summary-v1", "env": env, "n": len(rows),
            "n_selected": len(todo), "wall_seconds": round(wall_seconds, 1),
            "by_layer": by_layer,
            "status_counts": {s: sum(1 for r in rows if r["status"] == s) for s in STATUSES}}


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
    bundle = bundle.resolve()
    manifest_info = verify_bundle(bundle)    # before any bundle module is imported
    sys.path.insert(0, str(bundle))           # imports must come from the verified directory
    import deploy_bestofn  # noqa: E402
    import eval_render  # noqa: E402
    import infer_service as svc  # noqa: E402
    from h007_modelscope_bench import _percentiles, _version, load_with_fallback  # noqa: E402
    for mod_name, filename in (("deploy_bestofn", "deploy_bestofn.py"),
                               ("eval_render", "eval_render.py"),
                               ("infer_service", "infer_service.py"),
                               ("h007_modelscope_bench", "h007_modelscope_bench.py")):
        if Path(sys.modules[mod_name].__file__).resolve() != (bundle / filename).resolve():
            raise SystemExit(f"{mod_name} was imported from {sys.modules[mod_name].__file__}, "
                             f"not from the verified copy {bundle / filename}")
    if Path(__file__).resolve() != (bundle / "h009_modelscope_infer.py").resolve():
        raise SystemExit(f"entry script {Path(__file__).resolve()} is not the verified bundle copy "
                         f"{bundle / 'h009_modelscope_infer.py'} — run it from inside the bundle")
    import torch

    layers = set(args.layers.split(","))
    if not layers or layers - set(LAYERS):
        raise SystemExit(f"--layers must be a non-empty subset of {LAYERS}, got {sorted(layers)}")
    if args.model_dir and not (Path(args.model_dir) / "config.json").is_file():
        raise SystemExit(f"--model-dir has no config.json: {args.model_dir}")
    snapshot = local_snapshot(args.model_dir)
    if snapshot is None:
        raise SystemExit("no ModelScope local snapshot found (looked at --model-dir and the standard "
                         "ModelScope cache) — K3: populate the snapshot first, do not download implicitly")
    revision = svc.BASE_MODEL_REVISION if args.revision is None else args.revision.strip() or None
    limits = {"L1": args.limit_l1, "L2": args.limit_l2}       # 0 = no cap
    runtime = {"python": sys.version.split()[0], "torch": torch.__version__,
               "transformers": _version("transformers"), "modelscope": _version("modelscope"),
               "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None}
    static_cfg = {"bundle_manifest_sha256": sha256_file(bundle / "manifest.json"),
                  "revision_requested": revision,
                  "model_dir": str(Path(args.model_dir).resolve()) if args.model_dir else None,
                  "limits": limits, "max_seconds": args.max_seconds,
                  "max_tokens": svc.GREEDY["max_tokens"], "greedy": svc.GREEDY, "runtime": runtime}
    fingerprint = hashlib.sha256(json.dumps(static_cfg, sort_keys=True).encode()).hexdigest()

    (out / "gen").mkdir(parents=True, exist_ok=True)
    lock_fd = acquire_lock(out)
    t0 = time.monotonic()

    def beat(status, item_id, n_done):
        _atomic_write_json(out / "heartbeat.json", {
            "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "status": status, "last_item": item_id, "done": n_done, "total": len(todo),
            "elapsed_s": round(time.monotonic() - t0, 1)})

    try:
        _atomic_write(out / "pid", f"{os.getpid()}\n")
        env_path = out / "env.json"
        existing_env = None
        if env_path.is_file():
            try:
                existing_env = json.loads(env_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError, OSError):
                raise SystemExit(f"{env_path} is unreadable — refusing to mix results; use a new --out")
            if not isinstance(existing_env, dict) or existing_env.get("config_fingerprint") != fingerprint:
                raise SystemExit(f"{env_path} was written for a different configuration "
                                 f"(fingerprint mismatch) — use a new --out")
        elif any((out / "gen").glob("*.json")) or (out / "summary.json").is_file():
            raise SystemExit("results exist in out/ but env.json is missing — the run identity "
                             "(model snapshot digest) cannot be verified; use a new --out")
        items = [json.loads(l) for l in (bundle / "items.jsonl").read_text(encoding="utf-8").splitlines()
                 if l.strip()]
        todo = pick_items(items, layers, {"L1": args.limit_l1, "L2": args.limit_l2})
        if not todo:
            raise SystemExit(f"no items selected for layers {sorted(layers)}")
        done = {}
        for it in todo:
            rec = load_done(out, it, args.retry_failed, fingerprint)
            if rec is not None:
                done[it["item_id"]] = rec
        print(f"items: {len(todo)} selected, {len(done)} already done, "
              f"{len(todo) - len(done)} to run", flush=True)

        def rewrite_rows():
            _atomic_write(out / "rows.jsonl", "".join(
                json.dumps(done[it["item_id"]], ensure_ascii=False, allow_nan=False) + "\n"
                for it in todo if it["item_id"] in done))

        if len(todo) == len(done):
            if existing_env is None:
                raise SystemExit("all items look done but env.json is missing — refusing to "
                                 "summarise an unverifiable run; use a new --out")
            rewrite_rows()
            _atomic_write_json(out / "summary.json",
                               build_summary(todo, done, existing_env, 0.0, _percentiles), indent=1)
            beat("finished", None, len(done))
            print("nothing to do — summary.json and heartbeat refreshed", flush=True)
            return 0

        t_load = time.monotonic()
        loaded, model_source, rev_fallback = load_with_fallback(revision, str(snapshot))
        model_load_s = time.monotonic() - t_load
        if model_source != "local-snapshot":
            raise SystemExit("the model was not loaded from the ModelScope local snapshot "
                             f"(model_source={model_source!r})")
        backend = svc.HFBackend(preloaded=loaded, timeout_s=args.max_seconds)
        t_dig = time.monotonic()
        digest = model_digest(backend.model_path)
        if existing_env is not None:
            if existing_env.get("model_files_sha256") != digest:
                raise SystemExit("the model snapshot differs from the one this --out started with "
                                 "— use a new --out")
            env = existing_env               # keep the first run's environment record
        else:
            env = dict(runtime, model_path=backend.model_path, model_source=model_source,
                       revision_requested=revision, revision_fallback=rev_fallback,
                       model_load_seconds=round(model_load_s, 2), max_seconds=args.max_seconds,
                       max_tokens=svc.GREEDY["max_tokens"], limits=limits,
                       bundle_files=len(manifest_info["files"]), config_fingerprint=fingerprint,
                       model_digest_seconds=round(time.monotonic() - t_dig, 1),
                       model_files_sha256=digest, version=svc.version_info(),
                       deploy_bestofn_sha256=sha256_file(bundle / "deploy_bestofn.py"),
                       infer_service_sha256=sha256_file(bundle / "infer_service.py"))
            _atomic_write_json(env_path, env, indent=1)
        print("ENV", json.dumps({k: v for k, v in env.items() if k != "model_files_sha256"},
                                ensure_ascii=False), flush=True)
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
                       "generated_tokens": None, "hit_token_limit": None, "timeout": False,
                       "prepare_seconds": None, "generation_seconds": 0.0}
            # the SVG is written once, as its own file; the record keeps diagnostics only
            rec = {"item_id": it["item_id"], "layer": it["layer"], "family": it["family"],
                   "input_sha256": it["input_sha256"], "tokens_view": it["tokens_view"],
                   "config_fingerprint": fingerprint,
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
        os.close(lock_fd)


if __name__ == "__main__":
    sys.exit(main())
