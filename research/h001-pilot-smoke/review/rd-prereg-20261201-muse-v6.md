# rd-prereg 对抗评审 — h001-pilot-smoke（Muse 谱系，v6）

- 评审对象：`research/h001-pilot-smoke/prereg.md`（修复轮次 5，2026-12-01 20:1x）
- 评审协议：rd-prereg attack list 逐条过，对照文件：`standard.md`、
  `verify_smoke.py`、`train_lora.py`、`check.sh`、`negatives.md`、
  `modal/app.py`、`configs/lora_pilot_modal.yaml`、exp001 README、
  `.gitignore`、`hypothesis.md`
- 评审方式：主会话直接审（Muse 谱系）；step-5 谱系平行复审见
  `rd-prereg-20261201-step5-v6.md`

## VERDICT: PASS

COUNTS: P0=0 P1=0 P2=1 P3=1

## 逐条核查（v5 的 P0/P1/P2 对照）

1. **P0-1 核心契约被判 uncertain——已闭合。** verdict_rules 现按
   verify 条目分档：1/3/4/5（loss、batch 键、图像 token、labels 掩码）
   失败 → failure；2/6/7（日志对账、adapter 保存、GPU）失败 →
   uncertain。check.sh 按模式分两类（契约类 8 条 / 基础设施类 10 条，
   T4 归基础设施类，与 verify 7 的 GPU 判据一致），宣判映射表写死
   7 行映射 + 两类模式清单 +「check.sh 只在 train 与 verify 均通过时
   定档；触发两类时以契约类为准」。inference_criteria 同步写明分档。
2. **P1-1 基础设施信号未定义——已闭合。** failure 档写明信号定义：
   日志中出现 OutOfMemoryError / CUDA out of memory / Killed /
   ConnectionError / ReadTimeout / 429，或「日志无 Python Traceback
   且 modal run 异常退出」的 Modal 层故障。
3. **P1-2 实际样本数未强制——已闭合。** train_lora.py 在冒烟模式下
   数据不足 8 行时训练前报错停跑（SMOKE_FAIL，exit 2）；报告新增
   samples_actual（数据集真实长度）+ sample_images + data_sha256；
   verify check 1 核对 samples_actual == 8。夹具实测：7 样本报告
   判 FAIL[1]。
4. **P1-3 模型 revision 未钉死——已闭合。** config 新增
   base_model_revision（b639846…），tokenizer 与 snapshot_download
   均按该 revision 取；verify check 1 核对 model_revision 等于钉死值。
   夹具实测：错误 revision 判 FAIL[1]。
5. **P1-4 冻结绑定未进放行链——已闭合。** README 步骤 3 补上第四个
   条件（宣判时人工核对 config_sha256/model_revision/code_sha256
   与冻结 commit 一致）；forward_smoke 把 verify/check 的完整输出
   持久化为 attempt-NN/verify.log 与 check.log（见 P2-2）。
6. **P1-5 未验证 LoRA-only——已闭合。** verify check 6 现要求
   adapter_config.json 的 peft_type == "LORA" 且 safetensors 权重
   文件存在。夹具实测：peft_type=FULL 判 FAIL[6]，仅 config 判 FAIL[6]。
7. **P1-6 clone patch 可能被跳过——已闭合。** 判定条件改为
   `(_clone + _anchor) not in _src`——只认锚点处的完整补丁块，
   字符串出现在注释或其他位置不再算已打补丁。
8. **P1-7 复核规则不足——已闭合。** 复核定为 pilot.jsonl 第 9–16 行
   （固定顺序，不挑）跑同一 10 步冒烟；「或降 lr」已删。prereg
   exploratory 与 hypothesis.md 双处一致。
9. **P1-8 README 失败处置冲突——已闭合。** FAIL 条目补上「这些改动
   都属新版本；本次注册验证即判 failure，不重试、不原地改码重跑」。
10. **P2-1 可追溯性——已闭合。** 报告新增 data_sha256、sample_images、
    versions（torch/transformers/peft/safetensors/accelerate）。
    sha256 截断 16 位是 64 位指纹，用于标识而非防碰撞，保留。
11. **P2-2 宣判不可重放——已闭合。** verify.log 与 check.log 持久化
    到 attempt 目录（与 smoke.log/report/adapter 同目录）。
12. **P2-3 attempt 上限缺口——已闭合。** makedirs 原子建目录 + 冲突
    重试（n+1），上限检查仍在建目录前；崩溃后残留的目录计入上限
    （保守方向）。
13. **P2-4 负例比例——已闭合。** 盘点表 15→16（PATTERNS 围栏实测
    16 条，check.sh 亦报 16 条），16+5+0=21，21/7=3.0；过时的
    「待补亲改 1」备注已删。
14. **P2-5 标准与注册判据不一致——已闭合。** standard.md §三
    「多形态对齐」改写：CLI 与 Modal 是同一份代码的两种入口，标准
    写成入口无关；注册宣判以 Modal 链为准，CLI 只作本地调试。
15. **P3-1 文档状态陈旧——已闭合。** design「当前正在跑」改为
    「已跑完（2026-12-01 19:16，SMOKE_PASS）」。
16. **P3-2 成本估计——已闭合。** prereg「约 $0.05-0.1」→「约 $0.16
    （探索性跑实测 $0.1612）」；README 步骤 2 同步为「约 8 分钟，
    约 $0.16」。
17. **P3-3 对立解释 tie-break——已闭合。** hypothesis.md 补上：
    多条同时成立时以日志中先出现的失败点定性，并列记入研究记录。
18. **P3-4 §2 为空模板——不改。** §2 是 Sato 跑完冒烟后亲改的格子，
    按 proto 技能 AI 不得代填；空着是设计，不是缺口。

## 未闭合（不挡冻结）

- **P2-1 代码/补丁哈希只记不校验。** code_sha256、patched_model_sha256
  记在报告里，verify 不校验；核对靠宣判时人工对照冻结 commit。
  v1.a 可接受；机械化需 --receipt，留待后续版本。
- **P3-1 每 batch 断言与新加的报告字段未在真 torch 上跑过。**
  host 无 torch；首次由注册跑本身验证——断言或字段逻辑若有 bug，
  注册跑以 failure 收场而非误过，fail-closed。

## 其余

- verify 夹具 5/5（PASS 7/7、7 样本 FAIL[1]、错误 revision FAIL[1]、
  非 LoRA adapter FAIL[6]、仅 config FAIL[6]）。
- check.sh 在探索性日志上 16 条护栏全过。
- prereg gate：`check_prereg.py check` exit 0。
- SSH 已验证：`ssh -F /home/hatch/.ssh/config lenovo-pc` 通；
  known_hosts 已固定到持久位置（见 TOOLS.md）。

## 建议

step-5 v6 若也 PASS，即可冻结（issue #2）。冻结时把 model revision
与 config 哈希一并记入 receipt 的 instrument 备注栏；冻结 commit
落地后第一件事是把合并后的代码同步到 PC（issue #3 的前置步骤）。
