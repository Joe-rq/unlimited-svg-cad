我会按只审 `0d99119..HEAD` 的范围做独立复审，不修改仓库文件。

1. 核对 HEAD、diff、冻结文件 SHA 与工作区状态 → 验证：`git status` / `git diff --stat` / SHA 对照。
2. 逐项复核 ROUND 1 的 P0/P1/P2 修复及相关新测试 → 验证：代码路径与针对性复现。
3. 审查新 diff 的正确性、边界条件、文档契约与测试缺口 → 验证：静态检查 + 只读测试。
4. 运行既有与新增测试 → 验证：68 + 35 + 20 + 35 + 21，并关闭字节码写入。
冻结文件 diff 为空，HEAD 与提交链一致。工作区已有一处未提交的 README 修改和若干未跟踪评审文件；我会按 `0d99119..HEAD` 的提交内容评审，不触碰这些现有改动。测试将串行运行，避免资源叠加。
评审期间工作树出现了新的未提交修改（`eval_mask.py`、`eval_structure_layers.py` 也被其他进程改动）。我会把最终验证切到临时目录中的 `HEAD dc201d9` 归档再跑一遍，确保报告只针对指定提交。
评审基准严格按指定的 `0d99119..dc201d9`。评审期间其他进程将 HEAD 推进到了 `d024fec`；以下结论针对 `dc201d9`。我未修改仓库文件。

## P0

无。

## P1

1. **`scripts/eval_mask.py:193-211`：P0-3 只修了单位字符串完全相同的情况。**
   - `width="1200px" height="600"`、`width="12.5in" height="600px"`、`width="1.2e3" height="600"` 都绕过宽高比检查。
   - **复现：** `viewBox="0 0 600 600"`，原生渲染为 `1200×600` PNG，`svg_png_line_f1` 静默返回 **0.0**，不抛 `ValueError`。
   - **建议：** 按 SVG/CairoSVG 规则解析指数记法，把绝对单位统一换算成像素后比较比例；无法证明同构时显式拒绝，并补混合单位/无单位用例。

2. **`scripts/eval_structure_layers.py:376-391`：P1-1 把“ID 仍存在”误当成“引用目标完整”。**
   - `_process` 已裁剪目标子树后，`_attach_referenced_targets` 因 `present` 包含该 ID 而不补回原定义。
   - **复现 A：** `<g id="shape"><path class="visible"/><path/></g><use class="visible" href="#shape"/>`：full 为 4 段，geometry 仅 2 段；按选中实例语义应为 3 段。
   - **复现 B：** `<g id="edge"><title>Edge</title><path d="M10 10 L110 10"/></g><use class="visible" href="#edge"/>`：full 2 段，geometry 为 `no_visible_geometry`，应为 1 段。
   - **建议：** 区分“完整保留的目标”和“仅剩元数据/部分子树的过滤壳”；引用闭包应基于原始定义保存，不能只查过滤树中的 ID。补这两种回归用例。

## P2

1. **`scripts/eval_mask.py:156`、`:76-81`：`png_to_mask` 被无关的 `tol` 上限误伤。**
   - `png_to_mask` 不接收 `tol`，却调用带默认 `tol=2.0` 的 `_validate_render_args`。
   - **复现：** `png_to_mask(Image.new("RGB",(10,10),"white"), size=16)` 抛 `ValueError: tol must be in [0, 0.8]`；`size=1..39` 均失败，违反文档的 `size ∈ [1,4096]`。即使 `svg_png_line_f1(..., size=16, tol=0)`，PNG 侧仍会被默认 `tol=2` 拒绝。
   - **建议：** 将尺寸/阈值校验与 `tol` 校验拆开；仅在 F1 入口校验 `tol`，补小尺寸用例。

2. **`scripts/eval_structure_layers.py:177-188`、`:417-419`：深度契约仍未统一。**
   - 图元和外命名空间节点会提前返回，因而不检查其子树；`select_layer(..., "full")` 更直接返回原文。
   - **复现：** `<text class="text">` 内嵌 405 层 `<tspan>`，旁边放可见线：full/geometry 均 `evaluable=true`，annotation 才返回 `xml_too_deep`；`select_layer(svg,"full")` 也直接返回超深原文。
   - **建议：** 在模式分流前对源树做一次迭代深度检查；full 的 `select_layer` 校验后仍返回原文。

3. **`scripts/eval_structure_layers.py:383-406`：引用闭包会产生重复 ID 和不确定 SHA。**
   - 引用集合来自 `set`，复制祖先目标时不会登记其内部 ID，因此后代目标可能被再次复制。
   - **复现：** 两个 `<use>` 分别引用 `#shape` 和其中的 `#edge`，输出出现两个 `id="edge"`；`PYTHONHASHSEED=1/2` 得到不同 `filtered_sha256`。
   - **建议：** 按源文档顺序确定性遍历引用闭包，登记已复制子树内全部 ID，必要时重写引用/生成唯一 ID，并补祖先与后代同时被引用的测试。

4. **`scripts/eval_structure_layers.py:273-279`：默认 SVG 命名空间会捕获无命名空间后代。**
   - **复现：** `<defs><data xmlns=""/></defs>` 经 `select_layer` 后，`data` 往返解析为 `{http://www.w3.org/2000/svg}data`，原始 QName 被改变。
   - **建议：** 树中存在无命名空间元素时使用显式 `svg:` 前缀，或在对应子树输出 `xmlns=""`；补完整 QName 往返测试。

## P3

1. **`docs/experiments/exp005-layer-eval/README.md:82`：文档仍与新增引用补全行为冲突。**
   - §3.2 仍写“目标本身在被排除层内可能不展开”，但 §1.1 和代码已会自动补全。
   - **建议：** 同步说明简单目标会补全，并登记部分保留目标的边界。

## 验证汇总

- 在临时目录的 `dc201d9` 归档上复跑：**68 + 35 + 20 + 35 + 21 全过**。
- exp002：full **234** / geometry **70** / annotation **15**；同图 SVG/PNG 10 对，最低 F1 **0.98985**。
- 指定冻结文件在 `0d99119..dc201d9` 中零差异，SHA 与文档一致。
- ROUND 1 的图元/元数据取舍、混合文本、SVG 命名空间属性、并发注册、超大 `tol`、畸形 SVG、164 净差归因均已核实；P0-3、P1-1 和深度契约为部分修复。
- 未验证：DraftForge 123 对复跑，本地数据不在仓库。
