# rd-prereg 对抗评审 — h001-pilot-smoke（Muse 谱系，v7）

- 评审对象：`research/h001-pilot-smoke/prereg.md`（修复轮次 6，2026-12-01 20:3x）
- 评审协议：rd-prereg attack list 逐条过，对照文件：`standard.md`、
  `verify_smoke.py`、`train_lora.py`、`check.sh`、`negatives.md`、
  `modal/app.py`、`configs/lora_pilot_modal.yaml`、exp001 README、
  `.gitignore`、`hypothesis.md`
- 评审方式：主会话直接审（Muse 谱系）；step-5 谱系平行复审见
  `rd-prereg-20261201-step5-v7.md`

## VERDICT: PASS

COUNTS: P0=0 P1=0 P2=1 P3=1

## 逐条核查（v6 的 P0/P1/P2 对照）

1. **清单项 2 revision 档位冲突——已闭合。** instrument.have 与
   limitations 统一为 uncertain（仪器变了，非证伪）；verify check 1
   不再断言 model_revision（它不是约束 1 的内容，属仪器身份，
   宣判时人工核对）。夹具实测：错误 revision 的报告现通过 verify
   7/7——这是设计（guard 移到宣判时），非漏洞。
2. **清单项 6 重试可被绕过——已闭合。** 三处执行层加固：
   (a) attempt 目录建完立即 `volume.commit()`，被抢占的尝试也落盘
   计入上限；(b) 重试门：上一尝试已 PASS、或 verify 1/3/4/5 失败、
   或终行异常属代码缺陷时，forward_smoke 直接 exit 2 拒绝开跑
   （模拟 6/6：PASS→拦、verify[1]→拦、TypeError→拦、CUDA OOM→放、
   日志中途 429 + 终行 TypeError→拦、无产物→放）；
   (c) 开跑前打印挂载代码的 7 个文件哈希，日志本身可见跑的是哪份代码。
3. **P0-1 判据修订时点——已闭合（在可证的范围内）。** 正文补上
   「判据修订的方向」段：评审轮次的修订全部是收紧（探索性跑的旧格式
   报告在新判据下不通过；成功阈值自 proto 未变）；check.sh 的
   SystemExit: 0 修复只区分成功退出与真实错误，未放宽任何一条；
   修订顺序见 git 历史，冻结 commit + receipt 即时间证据；本地 git
   无可信时间戳的承认仍在 limitations（见 P2-1）。陈旧的「正在并行
   执行」句已改为已跑完。
4. **P0-2 测量效度——已闭合（以限定范围的方式）。** limitations 新增：
   本验证不证图像对 loss 的因果贡献（无消融、无最小下降幅度）；
   loss 只证训练循环跑通，接线正确由 collator 的每 batch 断言 +
   首批审计证明，而非由 loss 证明；图像因果属 h002。正文补上 PASS
   的含义句。成功阈值未改——任何新阈值现在定都会是看到探索性结果
   后定的（正是 P0-1 要防的）。
5. **P0-3 混合信号操纵——已闭合。** (a) failure/uncertain 的判定
   改为「日志末尾的中断原因」：终行异常定类，日志中途的零星 429
   不改变定性（模拟：中途 429 + 终行 TypeError → 拦）；
   (b) 裸 RuntimeError 模式改为 `RuntimeError: .*(shape|size
   mismatch|dimension)`，不再命中 CUDA OOM；(c) Traceback 的
   post-filter 扩展：终行属基础设施异常的块不计入契约类命中
   （基础设施模式本身仍触发）；(d) failure/uncertain 两档的 check
   条款补上「（train 与 verify 均通过时）」，与映射表一致。
   实测：CUDA OOM 日志只触发 OOM 模式（1/16）；TypeError 日志
   触发 Traceback + TypeError（2/16）；探索性日志 16/16 过。
6. **P0-4 注册 run 与数据身份——已闭合。** (a) 数据哈希已冻结：
   pilot.jsonl sha256 6fdc99bf83dd88f7143b5bebabc817ef1b89a852db928b10a6
   ba6f0eecf280da（2026-12-01 在 PC 上实测，5000 行），报告的
   data_sha256 取其前 16 位（6fdc99bf83dd88f7），写进 instrument.have
   与冻结清单；(b) 哈希档位统一：config/model/data/code 任一不一
   致 → uncertain（映射表新增一行）；(c) 开跑前打印挂载代码哈希。
   16 位截断是 64 位指纹，用于标识而非防碰撞，保留。
7. **P1-10 复核参与结论——已闭合。** 复核改为纯限定用途：通过不
   提升结论强度（单一样本集的未发现反例），失败时加限定；
   prereg exploratory 与 hypothesis.md 双处一致。
8. **P2-1 无可信冻结时间戳——承认，未改。** limitations 已明文承认
   （本地 git 可改写；真冻结靠受保护远端或 GPG tag，本次未做）。
   冻结时（issue #2）receipt + GitHub main 是本次的时间证据。
9. **P3-1 退出码——已闭合。** 映射表新增 exit 2 行（数据未就绪 →
   uncertain），表头注明 exit 0/1/2。
10. **P3-2 模式条数——已闭合。** standard.md:18「15 条」→「16 条」；
    PATTERNS 仍为 16 条（RuntimeError 改为窄化版，条数不变），
    盘点 16+5+0=21，21/7=3.0。

## 未闭合（不挡冻结）

- **P2-1 代码/补丁/数据哈希只记不校验（verify 层面）。**
  code_sha256、patched_model_sha256、data_sha256、model_revision
  记在报告里，verify 不校验；核对靠宣判时人工对照冻结 commit。
  v1.a 可接受；机械化需 --receipt，留待后续版本。
- **P3-1 每 batch 断言、重试门与新报告字段未在真 torch/Modal 上
  跑过。** host 无 torch、无 Modal；首次由注册跑本身验证——
  断言或门逻辑若有 bug，注册跑以 failure 收场而非误过，fail-closed。
  （重试门的 6 种情形已在纯 Python 模拟中测过。）

## 其余

- verify 夹具 4/4（PASS 7/7、7 样本 FAIL[1]、非 LoRA adapter
  FAIL[6]、错误 revision 通过 verify——by design，见上）。
- check.sh 三类日志实测：OOM 只触发基础设施模式；TypeError 触发
  Traceback + TypeError；探索性日志 16/16 过。
- prereg gate：`check_prereg.py check` exit 0。
- 数据哈希 6fdc99bf… 系本次在 PC 上实测（sha256sum，5000 行），
  非训练数据。

## 建议

step-5 v7 若也 PASS，即可冻结（issue #2）。冻结时把 model revision
与数据哈希一并记入 receipt 的 instrument 备注栏；冻结 commit 落地
后第一件事是把合并后的代码同步到 PC（issue #3 的前置步骤）。
本轮起 P0 出现回弹（v5 的 1 → v6 的 6），其中 3 项是上一轮修复
引入的新矛盾——若 v7 仍出新 P0，建议与 Sato 商量收敛口径
（接受已记录的残余风险并冻结，或收窄 h001 的宣判范围），
而不是无限追新角度。
