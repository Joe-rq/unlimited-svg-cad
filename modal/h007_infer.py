"""h007 (#25): Modal inference service wrapping the h004 vLLM adaptive policy.

Warm service (one vLLM server per container, same SERVER_CMD as the frozen
modal/h004_vllm_cost.py) exposing:
  InferenceService.health()
  InferenceService.convert(image_b64, filename)            -> usvg-infer-v1
  InferenceService.convert_batch(items)                    -> batch JSON
  InferenceService.bench(dataset, limit, with_base_reference, attempt)
      fixed-test-set timing + quality report (P50/P95, renderable, F1,
      severe degradation vs greedy base reference).

Local usage:
  modal run modal/h007_infer.py --health
  modal run modal/h007_infer.py --image _tmp/20261206-confirm36/images/00001014_FrontTopRight.png --out runs/h007/sample_result.json
  modal run modal/h007_infer.py --bench confirm --out runs/h007/bench_confirm.json

The frozen h004 evidence under runs/h004-bestofn/ and modal/h004_*.py is
never modified. Deployment revision/max-model-len/sample params are fixed
in scripts/infer_service.py.
"""
import base64
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import modal

VOLUME_NAME = "unlimited-svg-cad"
HF_REPO = "baidu/Unlimited-SVG"
HF_REVISION = "b639846504cd82058351bd2db65da17c4a848b6c"

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("libcairo2", "libpango-1.0-0")
    .pip_install(
        "vllm==0.33.0", "torch==2.14.0", "nvidia-cudnn-cu13==9.24.0.43",
        "openai==3.60.0", "pillow==13.0.0", "cairosvg", "numpy", "scipy",
    )
    .add_local_file("modal/patch_vllm_processor.py",
                    remote_path="/root/patch_vllm_processor.py", copy=True)
    .run_commands("python /root/patch_vllm_processor.py")
    .add_local_file("scripts/deploy_bestofn.py",
                    remote_path="/root/scripts/deploy_bestofn.py")
    .add_local_file("scripts/eval_render.py",
                    remote_path="/root/scripts/eval_render.py")
    .add_local_file("scripts/infer_service.py",
                    remote_path="/root/scripts/infer_service.py")
    .add_local_file("_tmp/20261206-confirm36/confirm36.jsonl",
                    remote_path="/root/data/confirm36.jsonl")
    .add_local_file("_tmp/20261206-bestofn/fresh24.jsonl",
                    remote_path="/root/data/fresh24.jsonl")
)

app = modal.App("usvg-h007-infer")
volume = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)

SERVER_CMD = [
    "vllm", "serve", HF_REPO,
    "--served-model-name", "Unlimited-SVG",
    "--trust-remote-code",
    "--limit-mm-per-prompt", '{"image":1}',
    "--max-model-len", "32768",
    "--max-num-seqs", "8",
    "--gpu-memory-utilization", "0.8",
    "--mm-processor-cache-gb", "0",
    "--compilation-config",
    '{"cudagraph_mode":"FULL_DECODE_ONLY","cudagraph_capture_sizes":[1,2,4,8]}',
    "--host", "127.0.0.1", "--port", "10000",
    "--revision", HF_REVISION,
]


def _wait_ready(proc, log_path, deadline_s=600):
    t0 = time.time()
    while time.time() - t0 < deadline_s:
        if proc.poll() is not None:
            tail = log_path.read_text(errors="replace")[-4000:]
            raise RuntimeError(f"vLLM server exited early:\n{tail}")
        try:
            with urllib.request.urlopen(
                    "http://127.0.0.1:10000/v1/models", timeout=5) as r:
                if r.status == 200:
                    return time.time() - t0
        except Exception:
            pass
        time.sleep(5)
    raise RuntimeError("vLLM server not ready")


def _percentiles(values):
    import numpy as np
    if not values:
        return {"p50": None, "p95": None, "mean": None, "n": 0}
    arr = np.asarray(values, dtype=float)
    return {"p50": round(float(np.percentile(arr, 50, method="linear")), 4),
            "p95": round(float(np.percentile(arr, 95, method="linear")), 4),
            "mean": round(float(arr.mean()), 4), "n": int(arr.size)}


@app.cls(image=image, gpu="L4", volumes={"/data": volume},
         timeout=3600, scaledown_window=600, cpu=4, memory=32768)
class InferenceService:
    @modal.enter()
    def start(self):
        sys.path.insert(0, "/root/scripts")
        t_start = time.monotonic()
        log_path = Path("/data/runs/h007-infer/server.log")
        log_path.parent.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env["HF_HOME"] = "/data/hf-cache"
        env["VLLM_USE_V2_MODEL_RUNNER"] = "0"
        env["TRITON_ALLOW_NON_CONSTEXPR_GLOBALS"] = "1"
        import sysconfig
        purelib = Path(sysconfig.get_path("purelib"))
        env["LD_LIBRARY_PATH"] = str(purelib / "nvidia/cudnn/lib") + (
            ":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
        env["PATH"] = str(purelib / "nvidia/cuda_nvcc/bin") + ":" + env.get(
            "PATH", "")
        env["CUDA_HOME"] = str(purelib / "nvidia/cuda_nvcc")
        env["VLLM_USE_FLASHINFER_SAMPLER"] = "0"
        self._log_file = log_path.open("w")
        self._proc = subprocess.Popen(SERVER_CMD, env=env,
                                      stdout=self._log_file,
                                      stderr=subprocess.STDOUT)
        self.ready_s = _wait_ready(self._proc, log_path)
        from infer_service import VLLMBackend, REQUEST_TIMEOUT_S
        self.backend = VLLMBackend(base_url="http://127.0.0.1:10000/v1",
                                   timeout=REQUEST_TIMEOUT_S)
        self.started_s = time.monotonic() - t_start
        print(f"h007 service ready in {self.ready_s:.1f}s "
              f"(total {self.started_s:.1f}s)", flush=True)

    @modal.exit()
    def stop(self):
        try:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        finally:
            self._log_file.close()
            volume.commit()

    @modal.method()
    def health(self):
        from infer_service import PROTOCOL, version_info
        return {"status": "ok", "server_ready_s": round(self.ready_s, 2),
                "container_start_s": round(self.started_s, 2),
                "protocol": PROTOCOL, "version": version_info()}

    @modal.method()
    def convert(self, image_b64: str, filename: str = "input.png",
                tau: float = 0.90):
        from infer_service import convert_one
        image_bytes = base64.b64decode(image_b64)
        result = convert_one(self.backend, image_bytes, filename=filename,
                             tau=tau, item_id=Path(filename).stem)
        result["server"] = {"server_ready_s": round(self.ready_s, 2)}
        return result

    @modal.method()
    def convert_batch(self, items: list, tau: float = 0.90):
        from infer_service import run_batch, version_info
        decoded = []
        for it in items:
            decoded.append({
                "id": it.get("id", it.get("filename")),
                "filename": it.get("filename", it.get("id", "input") + ".png"),
                "image_bytes": base64.b64decode(it["image_b64"]),
            })
        results = run_batch(self.backend, decoded, tau=tau)
        for res in results:
            res["server"] = {"server_ready_s": round(self.ready_s, 2)}
        return {"schema": "usvg-infer-batch-v1",
                "version": version_info(), "n": len(results),
                "n_ok": sum(1 for r in results if r["status"] == "ok"),
                "results": results}

    @modal.method()
    def bench(self, dataset: str = "confirm", limit: int = 0,
              with_base_reference: bool = True, attempt: str = "b1"):
        from infer_service import (GREEDY, TAU, convert_one,
                                   greedy_reference, version_info)
        from deploy_bestofn import render_mask
        from eval_render import line_f1

        jsonl = ("/root/data/confirm36.jsonl" if dataset == "confirm"
                 else "/root/data/fresh24.jsonl")
        rows_in = [json.loads(line) for line in
                   Path(jsonl).read_text().splitlines() if line.strip()]
        if limit:
            rows_in = rows_in[:limit]

        def f1_of(svg, gt_mask):
            if not svg or gt_mask is None:
                return None
            try:
                return float(line_f1(render_mask(svg), gt_mask, 2.0))
            except Exception:
                return None

        rows = []
        t_bench = time.monotonic()
        for idx, row in enumerate(rows_in):
            part = Path(row["image"]).stem
            part_id = part.split("_")[0]
            image_path = Path(f"/data/cadvg/images/{part_id}_FrontTopRight.png")
            if not image_path.is_file():
                rows.append({"part": part, "status": "failed",
                             "reason": "image_missing"})
                continue
            image_bytes = image_path.read_bytes()
            res = convert_one(self.backend, image_bytes,
                              filename=image_path.name, tau=TAU,
                              item_id=part_id)
            gt_mask = None
            try:
                gt_mask = render_mask(row["target"])
            except Exception:
                gt_mask = None
            sel_f1 = f1_of(res.get("svg"), gt_mask)
            renderable = bool(res["status"] == "ok" and sel_f1 is not None)
            base = None
            base_f1 = None
            severe = None
            if with_base_reference:
                base = greedy_reference(self.backend, image_bytes,
                                        filename=image_path.name)
                base_f1 = f1_of(base.get("svg"), gt_mask)
                if base_f1 is not None and sel_f1 is not None:
                    severe = bool(base_f1 - sel_f1 > 0.10)
            rows.append({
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
            })
            print(json.dumps({"i": idx + 1, "part": part,
                              "status": res["status"],
                              "f1": sel_f1, "base_f1": base_f1,
                              "total_s": res["timings"]["total_s"]}),
                  flush=True)

        ok = [r for r in rows if r.get("status") == "ok"]
        timing_keys = ("preprocess_s", "generate_s", "scoring_s", "total_s")
        timings = {key: _percentiles([r["timings"][key] for r in ok])
                   for key in timing_keys}
        f1_vals = [r["selected_f1"] for r in rows
                   if r.get("selected_f1") is not None]
        n = len(rows)
        severe_rows = [r for r in rows if r.get("severe") is True]
        report = {
            "schema": "usvg-h007-bench-v1",
            "dataset": dataset, "attempt": attempt, "n": n,
            "n_ok": len(ok), "n_failed": n - len(ok),
            "cold_start_seconds": round(self.ready_s, 2),
            "container_start_seconds": round(self.started_s, 2),
            "server_ready_then_first_request_s": None,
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
            "with_base_reference": with_base_reference,
            "timings_p50_p95": timings,
            "wall_seconds": round(time.monotonic() - t_bench, 2),
            "version": version_info(),
            "rows": rows,
        }
        out = Path(f"/data/runs/h007-infer/bench_{dataset}_{attempt}.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2)
                       + "\n")
        volume.commit()
        return report


@app.local_entrypoint()
def main(health: bool = False, image: str = "", out: str = "",
         bench: str = "", limit: int = 0, with_base_reference: bool = True,
         attempt: str = "b1"):
    if health:
        print(json.dumps(InferenceService().health.remote(),
                         ensure_ascii=False, indent=2))
        return
    if image:
        path = Path(image)
        res = InferenceService().convert.remote(
            base64.b64encode(path.read_bytes()).decode("ascii"),
            path.name)
        payload = json.dumps(res, ensure_ascii=False, indent=2)
        if out:
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            Path(out).write_text(payload + "\n", encoding="utf-8")
            svg_out = Path(out).with_suffix(".svg")
            if res.get("svg"):
                svg_out.write_text(res["svg"] + "\n", encoding="utf-8")
        print(json.dumps({k: res[k] for k in
                          ("schema", "status", "reason", "selected",
                           "selection", "fallback_reason", "timings")},
                         ensure_ascii=False, indent=2))
        return
    if bench:
        report = InferenceService().bench.remote(
            dataset=bench, limit=limit,
            with_base_reference=with_base_reference, attempt=attempt)
        summary = {k: v for k, v in report.items() if k != "rows"}
        if out:
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            Path(out).write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8")
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return
    raise SystemExit("choose --health, --image or --bench")
