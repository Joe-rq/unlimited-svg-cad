# h007 推理服务（issue #25）

> 承接 #16 / #15；封装 h004 已验证的自适应 Best-of-N（tau=0.90），供 #28 转换原型调用。
> h004 冻结证据（`runs/h004-bestofn/`、`modal/h004_*.py`、`scripts/deploy_bestofn.py`、`scripts/eval_render.py`）**未改动**。

## 产物

| 文件 | 内容 |
|---|---|
| `scripts/infer_service.py` | 可复用模块：冻结策略、预处理、选择/回退、`usvg-infer-v1` 结果契约、`VLLMBackend`（OpenAI 兼容）/`HFBackend`、单图/批量/失败重试、CLI |
| `modal/h007_infer.py` | 热服务 `InferenceService`（每容器一个 vLLM server，同 `h004_vllm_cost.py` 的 SERVER_CMD/镜像配置）：`health` / `convert` / `convert_batch` / `bench`；`--bench` 固定测试集（confirm36 / fresh24）计时与质量报告 |
| `scripts/h007_policy_replay.py` | 离线回放：用 h004 冻结逐行 choices 复算决策 |
| `runs/h007/policy_replay.json` | 回放结果（SHA `10c5888b93fc…`）：confirm36 36/36、pilot24 24/24 逐字段一致 |
| `runs/h007/sample_result_offline.json` | 样例输出（由 h004 冻结行 00001014 的 selectors 构建；标注 `svg` 缺失与计时口径） |
| `scripts/test_infer_service.py` | 21 项回归测试（含离线回放） |

## 接口契约（`usvg-infer-v1`）

`convert_one(backend, image_bytes, filename) -> dict`（单图）；`run_batch(backend, items)` 逐件独立、失败不中断；`retry_failed(backend, results, items)` 只重跑失败件。核心字段：

```json
{
  "schema": "usvg-infer-v1", "id": "00001014", "attempt": 1,
  "status": "ok", "reason": null, "detail": null,
  "input_sha256": "<sha256(image bytes)>", "filename": "...",
  "svg": "<svg ...> or null",
  "selected": {"sample": 2, "selector": 1.0, "has_svg": true, "source": "candidate", "stage": "first_batch"},
  "candidates": [{"sample": 0, "stage": "first_batch", "has_svg": true, "selector": 0.9887}],
  "selection": {"basis": "first_batch_ge_tau", "stopped_at_4": true, "candidates_generated": 4, "generations": 4, "tau": 0.9, "tie_break": "lowest_sample"},
  "fallback_reason": null, "warnings": [],
  "version": {"model": "baidu/Unlimited-SVG", "revision": "b639846504cd82058351bd2db65da17c4a848b6c", "protocol": "vllm-early4-8-tau0.90-v1", "service_code_sha256": "..."},
  "timings": {"preprocess_s": 0.0, "generate_s": 0.0, "scoring_s": 0.0, "total_s": 0.0, "stages": {"first_batch_s": 0.0, "supplement_s": null, "greedy_s": null}}
}
```

- **策略（冻结自 h004）**：首批 n=4（seed 42, samples 0–3, T=0.7, top_p=0.95, top_k=0, repetition_penalty=1, max_tokens=12288）→ 最高 selector ≥ 0.90 即停（并列取最小 sample）；否则补采 n=4（seed 47, samples 4–7）取 8 个中最高；全部无效（无 SVG 或 selector=None）才懒调贪心 base（sample 99, T=0）兜底；base 也无效 → `status=failed, reason=base_fallback_failed`。
- **失败原因**：`first_batch_timeout` / `first_batch_request_error` / `supplement_timeout`（有首批有效候选则降级选首批并记 warning；无则继续兜底）/ `supplement_request_error` / `base_fallback_timeout` / `base_fallback_request_error` / `base_fallback_failed` / `preprocess_error` / 批量层的 `unexpected_error`。每请求默认重试 1 次（同 h004 ask）。
- **选择依据 `selection.basis`**：`first_batch_ge_tau` / `best_of_8` / `best_first_batch_after_supplement_failure` / `greedy_fallback`。
- 预处理固定：alpha 压白底、exif transpose、2048 bicubic pad（灰 127）给生成；512 LANCZOS pad 做输入掩膜（ink<200）；评分 `selector_score(render_mask(svg), inp_mask, tol=2.0)` 同 `deploy_bestofn.py`。

## 运行说明

```bash
# 回归测试（$0，本地）
.venv/bin/python scripts/test_infer_service.py
.venv/bin/python scripts/h007_policy_replay.py        # 离线回放 h004 冻结行

# HF 兼容入口（GPU 机，依赖 requirements.txt；逐候选顺序采样，seed+i）
.venv/bin/python scripts/infer_service.py --backend hf --revision b639846504cd82058351bd2db65da17c4a848b6c --image in.png --out out.json
# 或既有冻结 HF CLI（同策略）：
python scripts/deploy_bestofn.py --image in.png --out out/ --n 8 --early-stop --tau 0.90 --revision b639846504cd82058351bd2db65da17c4a848b6c

# vLLM 兼容入口（已有 vLLM server）
.venv/bin/python scripts/infer_service.py --backend vllm --base-url http://127.0.0.1:10000/v1 --image in.png --out out.json
.venv/bin/python scripts/infer_service.py --backend hf --manifest items.jsonl --out batch.json   # {"id","path"} 或 {"id","image_base64"}

# Modal 热服务（单图 / 批量 / 健康检查 / 固定测试集计时）
modal run modal/h007_infer.py --health
modal run modal/h007_infer.py --image path/to.png --out runs/h007/sample_result.json
modal run modal/h007_infer.py --bench confirm --out runs/h007/bench_confirm.json
```

`InferenceService.convert(image_b64, filename)` / `convert_batch([{id, filename, image_b64}])` 可供 #28 服务通过 `modal.Function.from_name("usvg-h007-infer","InferenceService").convert.remote(...)` 或本地 `infer_service` 调用。

## 离线回放（已通过）

`scripts/h007_policy_replay.py` 对 h004 Gate 冻结逐行文件复算 `stopped_at_4 / fallback_to_base / selected_sample / selected_selector / generated_candidates`：`quality_confirm_early_rows.jsonl` 36/36 一致，`cost_pilot_early_rows.jsonl` 24/24 一致（两文件 SHA 记录在 `runs/h007/policy_replay.json`）。

## 固定测试集计时（2026-12-17，魔搭 Notebook 免费 24GB GPU，HF 兼容入口）

- 运行：魔搭免费 GPU 实例（NVIDIA A10，torch 2.13.0+cu130，transformers 4.46.3，modelscope 1.40.1，复用 `/mnt/workspace/venv-usvg`），`scripts/h007_modelscope_bench.py`（与 `Modal bench` 同策略/同 confirm36/同评分，走 `HFBackend(preloaded=...)` 顺序采样）。模型来自本地 ModelScope snapshot（master；`revision_requested/used=null, model_source=local-snapshot`；首次下载+加载冒烟 156.78 s，正式跑从本地缓存加载 13.61 s）。
- 结果文件：`runs/h007/bench_confirm_modelscope.json`（SHA-256 `d191d2e0a230…`，schema `usvg-h007-bench-v1`，`backend: hf-compatible (deploy_bestofn.run_one sequential)`）。

| 指标 | 结果 |
|---|---|
| n / n_ok / n_failed | 36 / 36 / 0 |
| 可渲染率 | 1.000（36/36） |
| F1（全 36 件均值；选中样本） | **0.972918**（全零口径同值，无不可渲染件） |
| 严重退化（相对贪心 base，>0.10） | **0 / 36** |
| 冷启动（模型加载，本地快照） | 13.61 s |
| 预处理 P50 / P95 | 0.1626 s / 0.1683 s |
| 生成 P50 / P95 | 41.4375 s / 119.8664 s（mean 51.7598 s） |
| 评分 P50 / P95 | 0.1254 s / 0.3106 s |
| 端到端 P50 / P95 | 41.7304 s / 120.1702 s（mean 52.071 s） |
| 策略行为 | 33 件首批 ≥0.90 早停；3 件补采到 8 候选（00008453→sample 4、00032221→sample 5、00037495→sample 4）；0 兜底 |
| 总墙钟 | 2232.61 s（约 37.2 min） |

- 口径限制：这是 **HF 兼容入口的顺序采样**（候选分布与 vLLM 批量路径不同，吞吐远慢于 vLLM 4.598 s/图）；Modal spend limit 下未获取 vLLM 部署路径的固定测试集计时，待额度恢复跑 `modal run modal/h007_infer.py --bench confirm --out runs/h007/bench_confirm.json` 可补齐。魔搭仅提供 master 默认分支快照，HF commit 固定 revision `b6398465…` 未在魔搭验证（报告如实记录 `revision_used=null`）。
- 复现：按 `research/h007-infer-service/MODELSCOPE-BENCH.md`（bundle v2 已优先使用本地 snapshot 避免网络快照超时；上传包 SHA-256 `7f3c491c0a30…`）。

## 已知边界

- vLLM 路径是 h004 验证过的部署路径；HF 入口只镜像同一策略（逐候选 seed+i，非批采样，候选分布与 vLLM 不同，同 h004 部署备注）。
- 服务调用方需自备超时重试策略（单请求 timeout 120 s；单图结果自带 `status/reason` 供重试）。
- 未跑通的实际 GPU 读数见上节；本地仅完成 CPU 单元测试与离线回放。
