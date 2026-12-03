# rd-prereg 对抗评审 — h001-pilot-smoke（Muse 谱系，v4）

- 评审对象：`research/h001-pilot-smoke/prereg.md`（修复轮次 3，2026-12-01 19:4x）
- 评审协议：rd-prereg attack list（`~/workspace/custom-skills/rd-prereg/references/attack-list.md`）
  逐条过，对照文件：`standard.md`、`verify_smoke.py`、`train_lora.py`、
  `check.sh`、`negatives.md`、`modal/app.py`、`configs/lora_pilot_modal.yaml`、
  `docs/experiments/exp001-forward-smoke/README.md`、`.gitignore`、
  `hypothesis.md`、`CLAUDE.md`
- 评审方式：主会话直接审（Muse 谱系）；step-5 谱系平行复审见
  `rd-prereg-20261201-step5-v4.md`

## VERDICT: PASS

COUNTS: P0=0 P1=0 P2=1 P3=1

## 逐条核查（v3 的 P0/P1 对照）

1. **P0-1 判据分类与自相矛盾——已闭合。** failure 档现给机械判定：日志含
   TypeError/形状/labels/键错误（check.sh 对应模式命中）且无基础设施错误
   信号 → failure；uncertain 档的 verify 未过情形改称「辅助约束失败」，
   并明文写出与 failure 档不重叠（前者跑完 10 步且 loss 有效，后者跑不完
   或 loss 无效）。stopping_rule 与之交叉引用一致。新增「宣判映射」表：
   train/verify/check 三个 exit 码到三档的映射已写死；attempt-NN/ 内
   三份产物一一对应、不许跨尝试拼凑。standard.md v1.a 行补上 check.sh 绿，
   并注明 check.sh 是独立护栏层、不是第 8 条约束。
2. **P0-2 注册身份未锁定——已闭合。** `forward_smoke()` 改为无参数函数：
   10 步、8 样本、configs/lora_pilot_modal.yaml 均已写死，任何改参的跑
   都是探索性。verify check 1 核对报告的 smoke_steps_requested==10、
   smoke_samples==8、lora_r==16（字面量有意与 prereg 重复，verify 是执行点）。
   报告新增 config_sha256、model_revision（HF snapshot 哈希）、argv；
   code_sha256 扩到 7 个文件。夹具实测：lora_r=32 与 samples=16 的报告
   均判 FAIL[1]。
3. **P0-3 验证器未真正核验——已闭合。** check 6 现要求
   adapter_model.safetensors（仅有 config 的目录判 FAIL[6]，夹具实测）；
   collator 审计新增 seq_mask 对齐（True 位置 == IMAGE_TOKEN_ID 位置），
   verify check 4 核验（错位夹具判 FAIL[4]）。check 7 的 GPU 字符串是
   `torch.cuda.get_device_name(0)` 的运行时取值，不是 config 自报——
   v3 的该子项不成立，不改。
4. **P1-1 check.sh 429 误报——已闭合。** 模式改为 `\b429\b`；loss 值
   2.4291 的日志实测 exit 0（16 条护栏全过）。
5. **P1-2 Volume 数据路径——v3 的发现是 brief 缺件，不是缺陷。**
   `configs/lora_pilot_modal.yaml`（data: /data/cadvg/pilot.jsonl）早已
   存在且 forward_smoke 默认用它；探索性跑已从 Volume 读到数据。本轮
   brief 已补上该文件。
6. **P1-3 复核未登记——已闭合。** prereg exploratory 新增：注册版 PASS 后
   换 8 个新样本或降 lr 复核一次，结果记入研究记录，不改动 verdict。
7. **P2-1 尝试记录覆盖——已闭合。** forward_smoke 按 attempt-NN/ 递增建
   目录（attempt-01、02…），三份产物同目录；旧尝试不被覆盖。
8. **P2-2 追溯清单——已闭合（余 P2-1 见下）。** code_sha256 现含 7 个文件
   （train/verify/app/check/standard/negatives/config）；宣判时用
   `git show <冻结 commit>:<path>` 的 sha256 与报告核对的程序已写入
   limitations。
9. **P2-3 标准包门——已闭合。** 新增第 21 条负面模式（磁盘满），
   21/7 = 3.0。§2 亲改格子为空是设计如此（Sato 跑完冒烟后亲改，AI 不填），
   不是缺口。

## 未闭合（不挡冻结）

- **P2-1 代码哈希只记不校验。** verify 不读 code_sha256；核对靠宣判时
  人工对照冻结 commit。v1.a 可接受；机械化需把 receipt 的哈希喂给
  verify（--receipt），留待后续版本。
- **P3-1 首批审计。** collator 只审计首批；其余 7 个样本由 10 步 loss
  序列覆盖（bs=1，每样本各训 10 次，异常样本会反映在 loss 上）。有界，
  不挡冻结。

## 其余

- 夹具 6/6：PASS 7/7、lora_r 错 FAIL[1]、样本数错 FAIL[1]、seq_mask
  错位 FAIL[4]、仅 config 的 adapter FAIL[6]、非法 UTF-8 报告干净
  VERIFY_FAIL 无 traceback。
- prereg gate：`check_prereg.py check` exit 0。
- P3-3（UnicodeDecodeError）与 P3-4（「恰好 10 步」措辞）均已修；
  P3-1（单臂「vs 不执行」）属契约检查固有形态；P3-2（模糊清单项）已
  标注「提醒，不进 verdict」。

## 建议

step-5 v4 若也 PASS，即可冻结（issue #2）。冻结时把 config 哈希与
模型 revision 一并记入 receipt 的 instrument 备注栏。
