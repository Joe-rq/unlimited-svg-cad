# h006 实现记录 · Deviations

> 与 `_tmp/20261209-issue18/spec.md` 的偏离，及原因。2026-12-09。

1. **指标落独立脚本而非 `eval_render.py`**
   - spec 按 issue 原文写「在 eval_render.py 增加指标」；实现改为
     `scripts/eval_vector_metrics.py` 独立脚本。
   - 原因：`scripts/eval_render.py` 的 sha256 被 h004 freeze-manifest 与
     `h004_gate.py` 的 `HF_CODE`/`VLLM_CODE` 绑定，改动会破坏已签收据实验的复算链。
   - 复查：`git diff --name-only` 证明 eval_render.py / deploy_bestofn.py / h004 脚本零改动。

2. **扰动变体 6 → 7，新增 `flatten_only` 对照**
   - 原因：GT 含 C 曲线，扰动需把 path 重写为折线（flatten）；为把折线化偏差与
     扰动效应分离，加入「只 flatten 不扰动」的对照。
   - 结果：`flatten_only` 的 GT F1 均值 1.0（min 1.0），偏差可忽略。

3. **`<use>` 元素语义修正**
   - pdftocairo 把文字转曲为 `<defs><g id="glyph-*">` + `<use>` 引用（OOD 图 726 个/件）。
   - 初版把 `use` 计为「不可映射」，会让 OOD GT 的 `dxf_elem_coverage` ≈ 0.58（误导）；
     修正为单列 `dxf_n_use` 并计入可映射（glyph 是几何/文本引用，不是位图）。
   - CAD-VGDrawing GT 无 use，扰动实验与 GT 自检读数不受影响（重跑逐位一致）。

4. **文字可编辑性的 GT 来源 = `pdftotext`，不是 GT SVG 的 `<text>`**
   - pdftocairo -svg 输出文字为轮廓 path（`<text>`=0）；GT SVG 无法提供文本真值。
   - 本期只定义口径（见 `ood-prep.md` §3），执行待预算解冻。

5. **本机 cairo 动态库**
   - 本机 Python venv 的 cairosvg 需要 `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib`
     （Homebrew cairo 不在 dyld 默认搜索路径）。运行扰动实验需带该变量；纯指标脚本
     （eval_vector_metrics / test_vector_metrics）不依赖 cairo。

6. **OOD 数据下载走 `gh api` 的 raw 端点**
   - 直接 curl raw.githubusercontent.com 连接失败（exit 56）；`gh api -H "Accept:
     application/vnd.github.raw"` 成功。下载清单见 `_tmp/20261209-issue18/download_ood.sh`。

## 首轮双谱系评审（codex/GPT）修复记录

> 2026-12-09。codex 判定 Phase 1 Gate 暂不通过（P0×5、P1×7）。以下逐条对应修复；
> 修复后读数以 `runs/h006/perturbation_report.json` 与 `runs/h006/metrics_gt36.json` 为准。

**P0**
1. 节点冗余：按子路径切链（M 抬笔不再跨链共线）；共线中间点必须落在两邻点之间（折返/尖刺不判）；
   闭环把首节点作为中间节点检查；零长段保留供重复检测。→ 单测 8 项覆盖。
2. 重合线段：分组成员要求「近平行 + 两端点到代表线距离 ≤0.5px」并在组代表轴统一投影；
   改用「按序覆盖」算法（第三条完全重合只计 2 份重复）；`OVERLAP_EPS=1px` 生效（亚像素重叠不计）。
   → 平移不变、倾斜 2.8px 不误判、0.25px 重叠不误计，单测覆盖。
3. DXF 完整性：`<use>` 解析 defs 目标并展开（缺失目标/位图目标计 unmapped）；空几何（只有 M）计 empty
   不计 mappable；新增 `dxf_n_entities`，audit_ok 要求实体数 >0。→ 反例单测全部覆盖。
4. 统计口径重算：把**原 selector argmax** 列为基线并注明其 36/36 是候选顺序红利；
   给出头部组随机期望 **49.5%**；指标等值抽签改为按候选身份排序后的确定性抽签；
   forward/reverse 候选顺序统计**完全一致**（顺序无关已实证）。结论从「88.9% vs 34.3%」修正为
   **「dup 75.0% vs 随机 49.5%」**，node 44.4% 判有害，dxf 判无区分度。
5. OOD 许可入口：SOURCES 增加逐件 **expected sha256** 与 **commit pin**；未知文件名/SHA 不符一律
   rejected；public manifest 入库。改名绕过已不可行（单测式验证：改名后 SHA 不匹配即拒）。

**P1**
1. 解析器：S/T 用规范反射（相对坐标只加端点；此前 S 被当二次曲线、相对 S/T 的 ctrl 被二次加 cur）；
   Z 重置 prev_ctrl；A 弧按 SVG 2 F.6.5 采样 16 段（弦近似假重合消失）；支持紧凑 flag（"A10 10 0 0120 0"）。
2. 归一化：flatten 在变换之后进行（scale(20) 下 Q 长度与显式等价路径一致）；无 viewBox 时用
   width/height；`viewBox="0 0 0 0"` 返回无效而非崩溃；外部命名空间元素忽略；`<text x="10 20">` 多值不崩。
3. `display:none` / `visibility:hidden` 的元素计分前排除。
4. 扰动剂量改为**件级全局**（2%/2%/20% 按全部线段计），逐变体记录 `changed`/`seg_delta`；
   未实际改变的变体按结构健康计（no-op 不再被误判退化）。
5. 结论措辞：`flatten_only` 的 F1=1.0 只说明 2px 容差看不见差异（评审实测 24/36 张 mask 有变化），
   不再写成「渲染无偏差」；Spearman 正相关注明是混合组效应与 F1 盲区，不按独立样本解读。
6. OOD 校验：三个 poppler 命令退出码检查；PNG 必须可解码；文字层区分 `text` / `vector_only` / `error`。
7. 清单入库：`ood-manifest.json`（元数据）+ 本地 `_tmp` 清单（含路径）；三个仓库 ref 全部 pin 到 commit。

**P2/P3**：dxf 均值按自身有效性取样；`OVERLAP_EPS` 实际生效；文字匹配口径改为唯一 token 并登记重复缺失；
每 (part,kind) 独立 RNG（`--kinds` 顺序不再改变扰动）；报告绑定数据 SHA 与 `eval_render.py` SHA；
删除 `svg_stats` 的重复 XML 解析。

**修复后复核**：单测 34/34；GT 自检两次逐位一致；扰动 252 行 forward==reverse；
OOD 20/20 validated（SHA 全匹配）。

## 第二轮评审（codex/GPT，修复后代码）修复记录

> 2026-12-09 第二轮对修复版又判定 P0×4、P1×5。核心是解析器仍需结构性升级，以下为最终实现。

**P0**
1. 子路径边界：解析器改为 `_path_struct`，显式返回 `{segs, closed}` 子路径（M 开新链、Z 标记闭合）；
   节点分析不再用坐标距离猜边界。反例：`M0 0L10 0M10 0L20 0`（首尾相接的两个子路径）→ 0 冗余，4 节点；
   无 Z 的近端点 `M0 0L10 0L10 10L0 .25` 不判闭合。
2. 重合线段：单链聚类沿排序 (theta, offset)，成员需与前驱**成对**满足「两端点到对方直线的距离 ≤ 0.5px」；
   簇内 `sum(区间) - union(区间)`，`OVERLAP_EPS` 应用于簇级。顺序无关（排序键确定）、
   倾斜 2.8px 不误并、拆成 20 段 0.5px 的复制仍计 10px、亚像素重叠被忽略。
3. 贝塞尔平坦度：弃用 ac2 的 cubic/quad，改自适应细分（控制点须落在弦段范围内且垂距 ≤ FLATTEN_TOL，
   否则 de Casteljau 细分，深度上限 8）。退化曲线 `M0 0C0 100 100 100 0 0` 不再被抹掉；
   折返 `M0 0Q100 0 10 0` 保留。A 弧按弧长采样（16→按弧长，上限 64），半径 256 半圆误差 < 0.1px。
4. use 展开：拓扑与 DXF 共用展开逻辑（`_use_target` + 循环栈 + `expand_symbol`）；
   `<use id=loop href=#loop>` 计 unmapped 不递归；symbol 引用正常展开；同一条 defs 路径引用两次
   拓扑可见（vector_ok=True）；深度上限 64，超限计 unmapped。

**P1**
1. 解析器：S/T 只在各自曲线族内反射（`prev_cubic`/`prev_quad` 分开维护）；`style="display:none"` 生效；
    `visibility:hidden` 可被显式 `visible` 子元素覆盖；`<line x2=10/>` 缺省属性按 0；零宽/零高 rect
    不再产生重合边；13 层 g 不再被深度上限丢弃。
2. 扰动：件级全局剂量；translate 偏移按元素累积 transform 缩放；每 (part, kind) RNG 以 part stem 为键
    （`--kinds` 顺序不影响扰动）；无 viewBox 时用 width/height。
3. 统计：全部改为**解析期望**（指标最优值类内均匀抽签的期望健康率），去掉单次抽签噪声；
    argmax 给出 first/last 两个方向的健康数（36/36 vs 0/36），顺序红利被实证；
    精确并列组（gap=0）与 0.02 头部组分开列。
4. 报告：Spearman 用实测值（dup +0.278、node +0.009），注明混合组与描述性；
    报告绑定 data / eval_render / deploy_bestofn / eval_vector_metrics 四个 SHA。
5. OOD：任一提取命令非 0 即 rejected（不再沿用旧产物）；PNG 用 `Image.load()` 解码校验；
    `--skip-extract` 产出 `unverified` 而非 validated；public manifest 的计数与列表一致。

**修复后复核**：单测 51/51；GT 自检两次逐位一致（node 0.0248、dup 0.0048）；
扰动 252 行解析期望（dup 65.9% vs 随机 49.4%；exact-top 91.7% vs 59.7%）；OOD 20/20 validated。

## 第三轮评审（codex/GPT，第二轮修复后）修复记录

> 2026-12-09 第三轮判定 P0×3、P1×6。核心是重合指标在极端输入下的稳定性和管线假通过路径，
> 以下为最终实现与复核。

**P0**
1. 重合指标：方向角改为**有符号 [-90, 90]**（消除 0/180 接缝把平行线拆开）；排序键增加
   (lo, hi, len) 消除输入顺序依赖；成员与**簇参考线（首成员）**双向成对（两端点到对方直线
   ≤0.5px，两个方向都查），切断单链传递与单向漏口。四条 0/.4/.8/1.2 → 两个独立重复对 =20，
   不再是一条链的 30；远处线段不影响；0.25° 整体旋转不改变分组；交换两条近共线线段的输入顺序
   读数不变（有单测）。
2. `<use>` 引用 `symbol`：应用 viewBox → use(width,height) 视口映射（缩放 + 平移）。
3. DXF use 覆盖率：walk 返回「是否产出可映射内容」，use 只在展开产出后计 mappable；
   循环引用只计 unmapped（不再 mappable+unmapped 各一）。

**P1**
1. 扰动重写保留 M/Z 子路径结构（`_rewrite_subpaths`）；changed 用「子路径结构 + 几何」比较，
   结构变化也计入。
2. 采样池只含可见、非 defs 的 path（与指标一致）；`scale(4 1)` 非均匀缩放与 rotate 90 的偏移
   方向差异登记为已知局限；`split_dup` 偏移 0.6→0.4px（必须在指标容差 0.5px 内）。
3. 弧采样数按**变换后**弧长计算（scale(256) 下不再采 8 段）；Bezier 深度上限 8→12。
4. 形状/可见性：零宽高 rect 不渲染（SVG 2）；polygon 按闭合子路径处理（与 path Z 一致）；
   `style` 的 visibility 优先于属性；深度上限只作用于 use 展开栈（普通 65 层 g 不再被丢）。
5. 统计收窄：每个指标同时报「所选候选的期望 GT F1」——dup 在 0.02 头部组的期望 GT F1
   （0.998686）低于随机（0.999149），不是免费胜利；倍数改为「平均重合比例」；
   36/36 vs 0/36 表述为两种固定顺序的平局敏感性。
6. OOD：PNG 必须 format==PNG 且可解码；SVG 根元素必须是 svg；遍历 SOURCES 而非磁盘
   （缺件计 rejected）；提取前删除旧产物。

**P2/P3**：报告绑定扰动脚本、h003 transform 代码与输入 PNG 聚合 SHA；CLI 拒绝重复/未知 kinds；
删除未用变量；docstring 与实现同步（自适应细分、参考线聚类）。

**修复后复核**：单测 57/57；GT 自检两次逐位一致（node 0.0248、dup 0.0048）；
扰动 252 行（gap·dup 66.7% vs 随机 49.4%、exact-top 92.4% vs 59.7%；dup 选择的期望 GT F1
0.998686 vs 随机 0.999149）；OOD 20/20 validated，缺件目录 1/20（19 件 rejected）。

