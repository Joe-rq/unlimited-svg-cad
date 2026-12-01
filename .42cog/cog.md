# Unlimited-SVG CAD LoRA 训练 — 认知模型

<meta>
  <document-id>usvg-cog</document-id>
  <version>1.0.0</version>
  <project>Unlimited-SVG CAD LoRA 训练</project>
  <type>Cognitive Model</type>
  <created>2026-12-01</created>
  <depends>intent.md, real.md</depends>
</meta>

## Document Purpose

这个系统里**有哪些东西**，谁产生它们，它们之间什么关系。

**列不出实体，后面的流程都是空转。** 先列全，再管关系。

---

<cog>

## 核心实体

| 实体 | 是什么 | 存在哪 | 谁产生 |
|---|---|---|---|
| **工作单元** | 一次训练 run：`runs/rNNN-<短名>/`（config 副本 + adapter + eval 报告 + 成本记录） | `runs/` | `configs/*.yaml` + `scripts/prepare_data.py` + `modal/app.py` 跑出来的 |
| **交付物** | LoRA adapter + eval 报告（渲染对比分数） | `runs/rNNN-<短名>/` | 一次训练 run |
| **真相源** | 判断对错的依据从哪来 | `vault/truth/` | 渲染对比实测、CAD-VGDrawing 原始数据 |
| **训练样本** | 一张 CAD 工程图 PNG（2048）+ prompt `<image> SVG:` + 目标 SVG | `data/cadvg/`（prepare 后） | `scripts/prepare_data.py`，原料是 CAD-VGDrawing SVG |
| **配置** | 一次 run 的超参（LoRA r、lr、seq len、视图） | `configs/` | 人定，run 时抄一份进 `runs/rNNN-*/` |

**「工作单元」是最要紧的一行**——它是这个系统的分形：一件做通了，一百件就是重复它。
它怎么算合格，见 `intent.md` 的「作品区」小节——**判据只有一份**。

## 参与者

| | 负责 | 不负责 |
|---|---|---|
| **人** | 意图的源头 · 挑错 · 定标 · 最终拍板 | 不做能被规则判对错的检查 |
| **AI** | 源头之后的一切：整理 / 生成 / 检查 | 不定方向、不定标准 |

有别人参与就加行：同事、外部协作者、使用者，各自负责什么。

## 关键关系

把上面的实体连起来，一句一条。例：

- **谁是谁的输入**：CAD-VGDrawing SVG → `scripts/prepare_data.py` → 训练样本 → `modal/app.py` 读 `configs/*.yaml` → 一次 run 的 adapter → `scripts/eval_render.py` 渲染对比 → eval 报告
- **谁定谁的标准**：人亲手改的那一版 `intent.md` 收敛方向，定了后面所有 run 的验收标准；eval 报告只按它判
- **什么一变、什么就得跟着变**：真实 sec/sample 一变，`docs/MODAL_EVAL.md` 的成本估算与 Month 1/2 排期就得跟着改；forward() 烟测一变（通/不通），train_lora.py 的写法就得跟着改

> **真相是角色，不是属性**——上游的作品流进你的 `vault/raw/`，才成为你的真相源。
> 同一份东西，在它自己家里是作品，到你这里才是原料。

</cog>
