#!/usr/bin/env python3
"""h007 (#25): fixed-test-set timing bench on ModelScope Notebook (HF entry).

Runs the frozen infer_service policy on confirm36 through the HF-compatible
backend (deploy_bestofn.run_one) and records cold start, preprocess /
generation / scoring / end-to-end P50/P95, renderable rate, F1 and severe
degradation vs the greedy base reference. Resume-safe per part.

Bundle layout (flat directory):
  h007_modelscope_bench.py  infer_service.py  deploy_bestofn.py
  eval_render.py  confirm36.jsonl  images/*.png

Usage (inside the notebook venv):
  python h007_modelscope_bench.py --data confirm36.jsonl --image-root images \
      --out /mnt/workspace/usvg-h007-bench --limit 1
  python h007_modelscope_bench.py --data confirm36.jsonl --image-root images \
      --out /mnt/workspace/usvg-h007-bench
"""
import argparse
import io
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import infer_service as svc  # noqa: E402


def _percentiles(values):
    import numpy as np
    if not values:
        return {"p50": None, "p95": None, "mean": None, "n": 0}
    arr = np.asarray(values, dtype=float)
    return {"p50": round(float(np.percentile(arr, 50, method="linear")), 4),
            "p95": round(float(np.percentile(arr, 95, method="linear")), 4),
            "mean": round(float(arr.mean()), 4), "n": int(arr.size)}


def _version(pkg):
    try:
        mod = __import__(pkg)
        return getattr(mod, "__version__", "unknown")
    except Exception:
        return None


def load_with_fallback(revision, model_dir=None):
    """Prefer a local ModelScope snapshot (offline); else pinned; else default."""
    from deploy_bestofn import load_model
    candidates = []
    if model_dir:
        candidates.append(Path(model_dir))
    for base in (
            Path("/mnt/workspace/.cache/modelscope/models/"
                 "baidu--Unlimited-SVG/snapshots/master"),
            Path.home() / ".cache/modelscope/models/baidu--Unlimited-SVG/"
                          "snapshots/master"):
        if base.is_dir() and base not in candidates:
            candidates.append(base)
    for local in candidates:
        if (local / "config.json").is_file():
            print(f"using local ModelScope snapshot: {local}", flush=True)
            return load_model(str(local), None), "local-snapshot", None
    if revision:
        try:
            loaded = load_model(svc.BASE_MODEL, revision)
            return loaded, "pinned", None
        except Exception as exc:
            print(f"pinned revision failed: {type(exc).__name__}: {exc}",
                  flush=True)
            print("falling back to ModelScope default branch", flush=True)
    loaded = load_model(svc.BASE_MODEL, None)
    return loaded, "default", (None if not revision else
                               "pinned revision failed")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="confirm36.jsonl")
    ap.add_argument("--image-root", default="images")
    ap.add_argument("--out", default="/mnt/workspace/usvg-h007-bench")
    ap.add_argument("--revision", default=svc.BASE_MODEL_REVISION,
                    help="pin revision; empty string = ModelScope default")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--max-seconds", type=float, default=120.0)
    ap.add_argument("--model-dir", default=None)
    ap.add_argument("--attempt", default="ms1")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows_path = out / "rows_confirm.jsonl"
    rows_in = [json.loads(line) for line in
               Path(args.data).read_text(encoding="utf-8").splitlines()
               if line.strip()]
    if args.limit:
        rows_in = rows_in[:args.limit]
    done = {}
    if rows_path.exists():
        for line in rows_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                done[rec["part"]] = rec
            except Exception:
                continue

    revision = args.revision.strip() or None
    t_load = time.monotonic()
    loaded, model_source, rev_fallback = load_with_fallback(
        revision, args.model_dir)
    model_load_s = time.monotonic() - t_load
    backend = svc.HFBackend(preloaded=loaded, timeout_s=args.max_seconds)

    import torch
    from deploy_bestofn import render_mask
    from eval_render import line_f1
    gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
    env = {
        "gpu": gpu, "torch": torch.__version__,
        "transformers": _version("transformers"),
        "modelscope": _version("modelscope"),
        "model_path": backend.model_path,
        "revision_requested": revision,
        "revision_used": (revision if model_source == "pinned" else None),
        "model_source": model_source,
        "revision_fallback": rev_fallback,
        "model_load_seconds": round(model_load_s, 2),
        "max_seconds": args.max_seconds,
    }
    print("ENV", json.dumps(env, ensure_ascii=False), flush=True)

    def f1_of(svg, gt_mask):
        if not svg or gt_mask is None:
            return None
        try:
            return float(line_f1(render_mask(svg), gt_mask, 2.0))
        except Exception:
            return None

    t_bench = time.monotonic()
    for idx, row in enumerate(rows_in):
        part = Path(row["image"]).stem
        if part in done:
            print(f"[{idx + 1}/{len(rows_in)}] {part}: resumed", flush=True)
            continue
        image_path = Path(args.image_root) / Path(row["image"]).name
        if not image_path.is_file():
            print(f"[{idx + 1}] {part}: missing image {image_path}",
                  flush=True)
            continue
        image_bytes = image_path.read_bytes()
        res = svc.convert_one(backend, image_bytes,
                              filename=image_path.name, tau=svc.TAU,
                              item_id=part)
        gt_mask = None
        try:
            gt_mask = render_mask(row["target"])
        except Exception:
            gt_mask = None
        sel_f1 = f1_of(res.get("svg"), gt_mask)
        renderable = bool(res["status"] == "ok" and sel_f1 is not None)
        base = svc.greedy_reference(backend, image_bytes,
                                     filename=image_path.name)
        base_f1 = f1_of(base.get("svg"), gt_mask)
        severe = None
        if base_f1 is not None and sel_f1 is not None:
            severe = bool(base_f1 - sel_f1 > 0.10)
        rec = {
            "part": part, "status": res["status"],
            "reason": res["reason"],
            "selected_sample": (res["selected"] or {}).get("sample"),
            "selected_selector": (res["selected"] or {}).get("selector"),
            "selected_source": (res["selected"] or {}).get("source"),
            "selection_basis": res["selection"]["basis"],
            "fallback_reason": res["fallback_reason"],
            "candidates": res["candidates"],
            "selected_f1": sel_f1, "base_f1": base_f1,
            "severe": severe, "renderable": renderable,
            "timings": res["timings"],
            "warnings": res["warnings"],
        }
        with rows_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(rec, ensure_ascii=False) + "\n")
            handle.flush()
        done[part] = rec
        print(json.dumps({"i": idx + 1, "part": part,
                          "status": res["status"],
                          "f1": sel_f1, "base_f1": base_f1,
                          "total_s": res["timings"]["total_s"]}),
              flush=True)

    rows = [done[Path(r["image"]).stem] for r in rows_in
            if Path(r["image"]).stem in done]
    ok = [r for r in rows if r["status"] == "ok"]
    timings = {key: _percentiles([r["timings"][key] for r in ok])
               for key in ("preprocess_s", "generate_s", "scoring_s",
                           "total_s")}
    f1_vals = [r["selected_f1"] for r in rows
               if r.get("selected_f1") is not None]
    n = len(rows)
    severe_rows = [r for r in rows if r.get("severe") is True]
    report = {
        "schema": "usvg-h007-bench-v1",
        "dataset": "confirm36", "attempt": args.attempt,
        "backend": "hf-compatible (deploy_bestofn.run_one sequential)",
        "env": env,
        "n": n, "n_expected": len(rows_in),
        "n_ok": len(ok), "n_failed": n - len(ok),
        "cold_start_seconds": round(model_load_s, 2),
        "renderable_rate": round(
            sum(1 for r in rows if r.get("renderable")) / n, 6)
        if n else None,
        "mean_f1_selected": round(sum(f1_vals) / len(f1_vals), 6)
        if f1_vals else None,
        "mean_f1_all_zero": round(
            sum((r["selected_f1"] or 0.0) for r in rows) / n, 6)
        if n else None,
        "f1_measured": len(f1_vals),
        "severe_degradation": len(severe_rows),
        "severe_parts": [r["part"] for r in severe_rows],
        "timings_p50_p95": timings,
        "wall_seconds": round(time.monotonic() - t_bench, 2),
        "version": svc.version_info(),
        "rows": rows,
    }
    out_path = out / f"bench_confirm_{args.attempt}.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2)
                        + "\n", encoding="utf-8")
    summary = {k: v for k, v in report.items() if k != "rows"}
    print("REPORT", str(out_path), flush=True)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
