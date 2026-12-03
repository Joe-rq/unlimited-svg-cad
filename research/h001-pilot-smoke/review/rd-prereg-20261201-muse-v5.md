# rd-prereg 对抗评审 — h001-pilot-smoke（Muse 谱系，v5）

- 评审对象：`research/h001-pilot-smoke/prereg.md`（修复轮次 4，2026-12-01 19:5x）
- 评审协议：rd-prereg attack list 逐条过，对照文件：`standard.md`、
  `verify_smoke.py`、`train_lora.py`、`check.sh`、`negatives.md`、
  `modal/app.py`、`configs/lora_pilot_modal.yaml`、exp001 README、
  `.gitignore`、`hypothesis.md`
- 评审方式：主会话直接审（Muse 谱系）；step-5 谱系平行复审见
  `rd-prereg-20261201-step5-v5.md`

## VERDICT: PASS

COUNTS: P0=0 P1=0 P2=1 P3=1

## 逐条核查（v4 的 P0/P1/P2 对照）

1. **P0-1 前见数据低报——已闭合。** foreknowledge.human 已由 6 改为 7，
   注释与 note 写明探索性冒烟 2026-12-01 19:16 跑完 SMOKE_PASS
   （loss 3.7585→2.0953）并已披露；limitations 的「若结果已出」条改为
   已发生的陈述。
2. **P0-2 被测 forward 被运行时改写——已闭合。** hypothesis 与
   instrument.have 现明文写出被测对象是「经数值等价 clone patch 后的
   forward」：补丁只改 autograd 合法性（clone 是恒等操作，数值不变、
   数学不变），锚点与补丁文本写死在 train_lora.py，补丁后文件哈希记
   在报告的 patched_model_sha256 里；「不许改模型逻辑」的冻结边界
   明确为该补丁开例外。锚点移动导致 patch 失败（AssertionError）
   按 failure 档处理（见 P0-4 的通用规则）。
3. **P0-3 验证器只审计首样本——已闭合。** collator 现对每 batch 构造时
   断言三条不变式（图像 token 数 == 1057、seq_mask True 位置 ==
   IMAGE_TOKEN_ID 位置、labels 恰在 prompt 段全 -100 且 target 段全
   非 -100），违规即 ValueError 停跑。纯 Python 模拟实测：正常 batch
   与截断 batch 通过；labels 写反、seq_mask 错位、图像 token 数
   1056 均被拦。审计日志仍只记首批，但约束 4、5 对全 batch 的成立
   由断言保证（违规会 crash → failure 档），standard.md 已注明。
4. **P0-4 代码缺陷归类冲突——已闭合。** failure 档改为通用规则：
   日志中出现任何 Python 异常（TypeError、ValueError、AssertionError、
   形状不匹配、labels/键错误等，含 prompt 占位符 ValueError 与 patch
   锚点 AssertionError）且无基础设施错误信号 → failure；stopping_rule
   与宣判映射表第一行已同步为同一规则。
5. **P1-1 探索性与确认性混用——已闭合。** README 的「有效证据」改为
   「探索性证据（非注册宣判）」；prereg 正文写明注册跑的宣判对象是
   冻结后的 7 条约束机验（forward 本身是否能跑，探索性跑已初步证实）；
   复核失败时研究记录须明文写出对结论的限定（对立解释 3 未被排除），
   不得只报 PASS（prereg exploratory 与 hypothesis.md 双处）。
6. **P2-1 模型版本未冻结——已闭合。** instrument.have 登记冻结时 main
   的 HEAD b639846504cd82058351bd2db65da17c4a848b6c（2026-12-01 查 HF
   API）；宣判时核对报告的 model_revision，不一致记 uncertain。
7. **P2-2 三次上限无熔断——已闭合。** forward_smoke() 在 attempt-03
   已存在时直接 exit 2，不跑。模拟实测：空目录→attempt-01，
   01 后→02，03 后→CAP。
8. **P2-3 冻结清单与报告不一致——已闭合。** prereg 现写 code_sha256
   含 6 个文件，config 另记 config_sha256，与代码一致。
9. **P3-1 步数口径——已闭合。** README:9 改为「恰好 10 步中」；全文
   无残留「10 步内」指步数（prereg failure 档的「10 步内中断」是时间
   窗口，另有说明）。
10. **P3-2 操纵变量文辞——已闭合。** manipulated 去掉「vs 不执行」，
    注明单臂无对照臂。

## 未闭合（不挡冻结）

- **P2-1 补丁后模型文件哈希只记不校验。** patched_model_sha256 记在
  报告里，verify 不校验；核对靠宣判时人工对照冻结 commit（补丁文本
  在 train_lora.py 里，本身已被 code_sha256 覆盖，故补丁内容是确定
  的）。v1.a 可接受；机械化需 --receipt，留待后续版本。
- **P3-1 每 batch 断言未在真 torch 上跑过。** 断言逻辑经纯 Python
  模拟实测 5/5，但 host 无 torch，collator 的真实 __call__ 路径
  首次由注册跑本身验证——若断言本身有 bug，注册跑会以 failure
  收场而非误过，属于 fail-closed。

## 其余

- verify 夹具 6/6（PASS 7/7、r 错、样本数错、mask 错位、仅 config
  的 adapter、非法 UTF-8 报告干净失败）。
- prereg gate：`check_prereg.py check` exit 0。
- 模型 revision b639846504cd82058351bd2db65da17c4a848b6c 系本次从 HF API
  实查（2026-12-01），非训练数据。

## 建议

step-5 v5 若也 PASS，即可冻结（issue #2）。冻结时把 model revision
与 config 哈希一并记入 receipt 的 instrument 备注栏。
