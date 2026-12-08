# h004 Gate 证据说明

- `verdict.json` 是 2026-12-08 冻结运行的机械终判（success）。证据哈希写在 verdict 的 `evidence` 字段。
- 完整复现需要本地 `_tmp/20261206-bestofn/` 与 `_tmp/20261206-confirm36/`（JSONL、输入图）。这些数据被 `.gitignore` 排除，未入库；干净 checkout 无法直接重跑 Gate。
- 若本地数据缺失，当前 Gate 可能在 `check_manifest_files` 处抛异常而不是输出 `uncertain`；这是已知限制（见 `implementation-notes.md` D5）。
- 不要仅凭本目录已有的 `verdict.json` 判断新运行；每次 Gate 运行应输出到新路径或先删除旧 verdict。
- 运行读数（供复核）：confirm 36 件 F1 0.9969135、严重退化 0/36；pilot HF 串行 164.2135s/图、vLLM early 4.5978s/图，比值 0.0279991。
