#!/usr/bin/env python3
"""h009 (#35): probe inference — base-retest or LoRA-adapter greedy inference on the frozen
DraftForge subset (L1/L2) or the Voron OOD pages.

Same per-item protocol, sidecar schema, env.json and resume/lock/heartbeat design as
scripts/h009_modelscope_infer.py (#32, frozen — imported, not modified): one greedy request
per item through infer_service.HFBackend.generate(prepared, GREEDY) (T=0, seed 42,
max_tokens 12288, 900 s limit), ModelScope local snapshot only, bundle verified before any
bundle module is imported. Differences:
  * optional --adapter-dir: a PEFT LoRA adapter (adapter_model.safetensors +
    adapter_config.json, both pinned by the bundle manifest) is attached to the base model
    AFTER HFBackend has wrapped the base model's generate (eval_render.load_model ordering
    note: model.infer() calls self.generate() on the base model). The adapter digest enters
    env.json and the config fingerprint; a run without --adapter-dir is the base-retest arm.
  * layers may be any names present in items.jsonl (L1,L2 for DraftForge; OOD for Voron).
  * env.json records probe=true, adapter_sha256 (null for base-retest), adapter_files.

Bundle (flat, verified against manifest.json):
  h009_probe_infer.py  h009_modelscope_infer.py  h007_modelscope_bench.py  infer_service.py
  deploy_bestofn.py  eval_render.py  items.jsonl  images/*.png  manifest.json
  [adapter/adapter_model.safetensors  adapter/adapter_config.json]

  from inside the bundle directory, bytecode off:
    python -B h009_probe_infer.py --bundle . --out /mnt/workspace/usvg-h009-probe/base-retest \
        --layers L1,L2
    python -B h009_probe_infer.py --bundle . --out /mnt/workspace/usvg-h009-probe/lora-eval \
        --layers L1,L2 --adapter-dir adapter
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

STATUSES = ("ok", "empty", "timeout", "error")
MAX_ATTEMPTS = 2      # one retry of a failed item (--retry-failed) at most


def load_done_probe(out: Path, it: dict, retry_failed: bool, fingerprint: str,
                    sha256_file) -> dict | None:
    """Sidecar reuse with a bounded retry: a sidecar that is intact, for this input/config and
    (status ok) whose SVG sha256 matches is reused. With --retry-failed, items whose status is
    timeout / error / empty are re-run ONCE (attempts < MAX_ATTEMPTS); anything else is reused."""
    stem = it["item_id"]
    diag = out / "gen" / f"{stem}.json"
    if not diag.is_file():
        return None
    try:
        rec = json.loads(diag.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        return None
    if not isinstance(rec, dict) or rec.get("input_sha256") != it["input_sha256"]:
        return None
    if rec.get("config_fingerprint") != fingerprint:
        return None
    if rec.get("status") not in STATUSES:
        return None
    sec = rec.get("generation_seconds")
    sec_ok = isinstance(sec, (int, float)) and not isinstance(sec, bool) and sec == sec
    if rec["status"] == "error":
        if sec is not None and not sec_ok:
            return None
    elif not sec_ok:
        return None
    if rec["status"] == "ok":
        svg = out / "gen" / f"{stem}.svg"
        want = rec.get("svg_sha256")
        if not isinstance(want, str) or not svg.is_file() or sha256_file(svg) != want:
            return None
    if retry_failed and rec["status"] in ("timeout", "error", "empty"):
        attempts = rec.get("attempts")
        if not isinstance(attempts, int) or isinstance(attempts, bool):
            attempts = 1
        if attempts < MAX_ATTEMPTS:
            return None
    return rec


def adapter_digest(adapter_dir: Path) -> str:
    """Same digest scheme as h009_train_probe._adapter_sha: name + bytes of the two files."""
    digest = hashlib.sha256()
    for name in ("adapter_model.safetensors", "adapter_config.json"):
        digest.update(name.encode("utf-8"))
        digest.update((adapter_dir / name).read_bytes())
    return digest.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default=".")
    ap.add_argument("--out", default="/mnt/workspace/usvg-h009-probe/out")
    ap.add_argument("--layers", default="L1,L2")
    ap.add_argument("--limit-l1", type=int, default=0)
    ap.add_argument("--limit-l2", type=int, default=0)
    ap.add_argument("--max-seconds", type=float, default=900.0)
    ap.add_argument("--retry-failed", action="store_true")
    ap.add_argument("--revision", default=None)
    ap.add_argument("--model-dir", default=None)
    ap.add_argument("--adapter-dir", default=None,
                    help="PEFT adapter directory (relative to the bundle unless absolute)")
    args = ap.parse_args()
    if min(args.limit_l1, args.limit_l2) < 0:
        raise SystemExit("negative --limit-* values are not allowed")

    bundle, out = Path(args.bundle).resolve(), Path(args.out)
    sys.path.insert(0, str(bundle))
    import h009_modelscope_infer as base_infer  # noqa: E402
    manifest_info = base_infer.verify_bundle(bundle)   # before any bundle module is imported
    import torch  # noqa: E402
    import deploy_bestofn  # noqa: E402
    import eval_render  # noqa: E402
    import infer_service as svc  # noqa: E402
    import h009_probe_infer as self_mod  # noqa: E402
    from h007_modelscope_bench import _percentiles, _version, load_with_fallback  # noqa: E402
    for mod_name, filename in (("deploy_bestofn", "deploy_bestofn.py"),
                               ("eval_render", "eval_render.py"),
                               ("infer_service", "infer_service.py"),
                               ("h009_modelscope_infer", "h009_modelscope_infer.py"),
                               ("h009_probe_infer", "h009_probe_infer.py")):
        if Path(sys.modules[mod_name].__file__).resolve() != (bundle / filename).resolve():
            raise SystemExit(f"{mod_name} was imported from {sys.modules[mod_name].__file__}, "
                             f"not from the verified copy {bundle / filename}")
    if Path(__file__).resolve() != (bundle / "h009_probe_infer.py").resolve():
        raise SystemExit(f"entry script {Path(__file__).resolve()} is not the verified bundle copy")
    del self_mod

    layers = set(args.layers.split(","))
    if not layers:
        raise SystemExit("--layers must be a non-empty list")
    if args.model_dir and not (Path(args.model_dir) / "config.json").is_file():
        raise SystemExit(f"--model-dir has no config.json: {args.model_dir}")
    snapshot = base_infer.local_snapshot(args.model_dir)
    if snapshot is None:
        raise SystemExit("no ModelScope local snapshot found (looked at --model-dir and the standard "
                         "ModelScope cache) — K3: populate the snapshot first, do not download implicitly")
    adapter_dir = None
    adapter_sha = None
    if args.adapter_dir:
        ad = Path(args.adapter_dir)
        adapter_dir = (ad if ad.is_absolute() else (bundle / ad)).resolve()
        if not adapter_dir.is_relative_to(bundle):
            raise SystemExit(f"--adapter-dir must be inside the verified bundle: {adapter_dir}")
        for name in ("adapter_model.safetensors", "adapter_config.json"):
            rel = (adapter_dir / name).relative_to(bundle).as_posix()
            if rel not in manifest_info["files"]:
                raise SystemExit(f"adapter file {rel} is not listed in the bundle manifest")
            if not (adapter_dir / name).is_file():
                raise SystemExit(f"adapter file missing: {adapter_dir / name}")
        adapter_sha = adapter_digest(adapter_dir)

    revision = svc.BASE_MODEL_REVISION if args.revision is None else args.revision.strip() or None
    limits = {"L1": args.limit_l1, "L2": args.limit_l2}       # 0 = no cap
    runtime = {"python": sys.version.split()[0], "torch": torch.__version__,
               "transformers": _version("transformers"), "modelscope": _version("modelscope"),
               "peft": _version("peft"),
               "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None}
    static_cfg = {"bundle_manifest_sha256": base_infer.sha256_file(bundle / "manifest.json"),
                  "revision_requested": revision,
                  "model_dir": str(Path(args.model_dir).resolve()) if args.model_dir else None,
                  "limits": limits, "max_seconds": args.max_seconds,
                  "max_tokens": svc.GREEDY["max_tokens"], "greedy": svc.GREEDY, "runtime": runtime,
                  "adapter_sha256": adapter_sha}
    fingerprint = hashlib.sha256(json.dumps(static_cfg, sort_keys=True).encode()).hexdigest()

    (out / "gen").mkdir(parents=True, exist_ok=True)
    lock_fd = base_infer.acquire_lock(out)
    t0 = time.monotonic()

    def beat(status, item_id, n_done):
        base_infer._atomic_write_json(out / "heartbeat.json", {
            "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "status": status, "last_item": item_id, "done": n_done, "total": len(todo),
            "elapsed_s": round(time.monotonic() - t0, 1)})

    try:
        base_infer._atomic_write(out / "pid", f"{os.getpid()}\n")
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
                             "cannot be verified; use a new --out")
        items = [json.loads(l) for l in (bundle / "items.jsonl").read_text(encoding="utf-8").splitlines()
                 if l.strip()]
        todo = base_infer.pick_items(items, layers, {"L1": args.limit_l1, "L2": args.limit_l2})
        if not todo:
            raise SystemExit(f"no items selected for layers {sorted(layers)}")
        done = {}
        for it in todo:
            rec = load_done_probe(out, it, args.retry_failed, fingerprint, base_infer.sha256_file)
            if rec is not None:
                done[it["item_id"]] = rec
        print(f"items: {len(todo)} selected, {len(done)} already done, "
              f"{len(todo) - len(done)} to run", flush=True)

        def rewrite_rows():
            base_infer._atomic_write(out / "rows.jsonl", "".join(
                json.dumps(done[it["item_id"]], ensure_ascii=False, allow_nan=False) + "\n"
                for it in todo if it["item_id"] in done))

        if len(todo) == len(done):
            if existing_env is None:
                raise SystemExit("all items look done but env.json is missing — refusing to "
                                 "summarise an unverifiable run; use a new --out")
            rewrite_rows()
            base_infer._atomic_write_json(out / "summary.json",
                                          base_infer.build_summary(todo, done, existing_env, 0.0,
                                                                   _percentiles), indent=1)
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
        if adapter_dir is not None:
            from peft import PeftModel
            peft_model = PeftModel.from_pretrained(backend.model, str(adapter_dir))
            peft_model.eval()
            backend.model = peft_model
            print(f"adapter attached: {adapter_dir} sha256 {adapter_sha[:16]}", flush=True)
        t_dig = time.monotonic()
        digest = base_infer.model_digest(backend.model_path)
        if existing_env is not None:
            if existing_env.get("model_files_sha256") != digest:
                raise SystemExit("the model snapshot differs from the one this --out started with "
                                 "— use a new --out")
            env = existing_env               # keep the first run's environment record
        else:
            env = dict(runtime, probe=True, model_path=backend.model_path,
                       entry_sha256=base_infer.sha256_file(bundle / "h009_probe_infer.py"),
                       bundle_manifest_sha256=static_cfg["bundle_manifest_sha256"],
                       model_source=model_source, revision_requested=revision,
                       revision_fallback=rev_fallback,
                       model_load_seconds=round(model_load_s, 2), max_seconds=args.max_seconds,
                       max_tokens=svc.GREEDY["max_tokens"], limits=limits,
                       bundle_files=len(manifest_info["files"]), config_fingerprint=fingerprint,
                       model_digest_seconds=round(time.monotonic() - t_dig, 1),
                       model_files_sha256=digest, version=svc.version_info(),
                       deploy_bestofn_sha256=base_infer.sha256_file(bundle / "deploy_bestofn.py"),
                       infer_service_sha256=base_infer.sha256_file(bundle / "infer_service.py"),
                       adapter_sha256=adapter_sha,
                       adapter_files=({n: base_infer.sha256_file(adapter_dir / n)
                                       for n in ("adapter_model.safetensors",
                                                 "adapter_config.json")}
                                      if adapter_dir is not None else None))
            base_infer._atomic_write_json(env_path, env, indent=1)
        print("ENV", json.dumps({k: v for k, v in env.items() if k != "model_files_sha256"},
                                ensure_ascii=False), flush=True)
        print(f"model files hashed: {len(digest)}", flush=True)

        t_run, n_done = time.monotonic(), len(done)
        for it in todo:
            if it["item_id"] in done:
                continue
            prev_attempts = 0
            prev_diag = out / "gen" / f"{it['item_id']}.json"
            if prev_diag.is_file():
                try:
                    prev = json.loads(prev_diag.read_text(encoding="utf-8"))
                    a = prev.get("attempts") if isinstance(prev, dict) else None
                    prev_attempts = a if isinstance(a, int) and not isinstance(a, bool) and a >= 1 else 1
                except (json.JSONDecodeError, UnicodeDecodeError, OSError):
                    prev_attempts = 0
            if prev_attempts >= MAX_ATTEMPTS:
                raise SystemExit(f"{it['item_id']}: retry budget exhausted "
                                 f"(attempts={prev_attempts}) — refusing a further attempt")
            image_path = bundle / it["image_file"]
            beat("running", it["item_id"], n_done)
            try:
                image_bytes = image_path.read_bytes()
                if base_infer.sha256_file(image_path) != it["input_sha256"]:
                    raise ValueError(f"{image_path.name}: sha256 differs from items.jsonl")
                res = base_infer.infer_one(backend, image_bytes, image_path.name)
            except Exception as exc:      # one bad item never kills the detached run
                res = {"status": "error", "detail": f"{type(exc).__name__}: {exc}"[:200],
                       "svg": None, "generated_tokens": None, "hit_token_limit": None,
                       "timeout": False, "prepare_seconds": None, "generation_seconds": 0.0}
            rec = {"item_id": it["item_id"], "layer": it["layer"], "family": it.get("family"),
                   "input_sha256": it["input_sha256"], "tokens_view": it.get("tokens_view"),
                   "config_fingerprint": fingerprint, "attempts": prev_attempts + 1,
                   **{k: v for k, v in res.items() if k != "svg"}}
            svg_path = out / "gen" / f"{it['item_id']}.svg"
            if res["svg"]:
                rec["svg_sha256"] = hashlib.sha256(res["svg"].encode("utf-8")).hexdigest()
                base_infer._atomic_write(svg_path, res["svg"])
            elif svg_path.is_file():
                svg_path.unlink()        # never leave a stale SVG next to a failed record
            base_infer._atomic_write_json(out / "gen" / f"{it['item_id']}.json", rec)
            done[it["item_id"]] = rec
            n_done += 1
            rewrite_rows()
            beat(res["status"], it["item_id"], n_done)
            print(json.dumps({"i": n_done, "of": len(todo), "item": it["item_id"],
                              "layer": it["layer"], "status": res["status"],
                              "tokens": res["generated_tokens"], "limit": res["hit_token_limit"],
                              "seconds": rec["generation_seconds"]}), flush=True)

        summary = base_infer.build_summary(todo, done, env, time.monotonic() - t_run, _percentiles)
        base_infer._atomic_write_json(out / "summary.json", summary, indent=1)
        beat("finished", None, n_done)
        print("SUMMARY", json.dumps({k: v for k, v in summary.items() if k != "env"},
                                    ensure_ascii=False), flush=True)
        return 0
    finally:
        os.close(lock_fd)


if __name__ == "__main__":
    sys.exit(main())
