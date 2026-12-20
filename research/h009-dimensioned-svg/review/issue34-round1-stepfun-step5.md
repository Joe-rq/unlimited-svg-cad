我会只读核对验收条件、冻结文件与新增实现，并复跑现有及新增测试；不会修改仓库文件。
检测到评审期间 `scripts/eval_structure_layers.py` 被其他进程修改了；我不会覆盖它，先核对新增工作树差异，避免把已修复问题报成现存缺陷。
评审基准：HEAD `0d99119`（`origin/main...HEAD`）。我未修改仓库；评审期间其他进程改动了工作树，以下按受审提交报告。

## P0
无。

## P1
无。

## P2

1. **混合文本仍会被过滤损坏** — `scripts/eval_structure_layers.py:170-192`  
   `_process` 只保留选中子节点，既不保留“选中但子节点全被排除”的 `<text>`，也不合并被排除子节点的 `tail`。  
   **复现：** `<text class="text">A<tspan class="text">B</tspan>C<tspan class="visible">D</tspan>E</text>` 经 annotation 过滤得到 `ABC`，应为 `ABCE`。现有测试只覆盖全部 tspan 被选中的情况。  
   **修复：** 文本内容与子元素层选择分开处理；保留父文本及被排除子节点的 tail，并补混合选中/排除用例。

2. **深度保护契约不一致** — `scripts/eval_structure_layers.py:302-321`、`:167-168`、`:265-268`  
   full 模式对 401 层普通嵌套仍返回 `evaluable=true`、`element_layers=null`，而非文档承诺的 `xml_too_deep`；另外 `<defs>` 等 `KEEP_TAGS` 子树绕过深度检查，1000 层 `<defs>` 会让 `select_layer` 抛 `RecursionError` 而非 `ValueError`。  
   **修复：** 对保留子树也执行深度校验，统一 full/非 full 行为，并让 `select_layer` 转换序列化递归异常；补 401 层和深 defs 边界测试。

3. **命名空间锁无法隔离外部 `ElementTree` 调用** — `scripts/eval_structure_layers.py:207-222`  
   `_NS_LOCK` 只约束本模块。其他线程在 `_serialize` 清空全局表后调用 `ET.register_namespace`，可改变输出前缀/SHA，随后该注册还会被 `finally` 恢复逻辑抹掉。  
   **复现：** 在序列化临界区注册 `urn:foo -> zz`，输出使用 `zz:`，调用结束后注册消失。  
   **修复：** 使用不修改进程全局表的本地序列化方案，或明确取消线程安全/确定性声明并补并发测试。

4. **`svg_png_line_f1` 未履行 `ValueError` 错误契约** — `scripts/eval_mask.py:164-184`；文档 `docs/experiments/exp005-layer-eval/README.md:40`  
   SVG 侧直接调用 `eval_render.svg_to_mask`，没有像 PNG 侧一样包装异常。  
   **复现：** `svg_png_line_f1("<svg>", png)` 抛 `xml.etree.ElementTree.ParseError`，不是文档声明的 `ValueError`。  
   **修复：** 包装 SVG 解析/渲染异常并补公开 API 测试。

5. **“164 条来自标注家具”归因错误** — `docs/experiments/exp005-layer-eval/README.md:69`  
   实际分层孤立读数为：annotation 15、sheet 30、construction 11，合计 126；full 234 的剩余 108 来自跨层交互。164 只是 `full - geometry`，不是标注层告警数。  
   **修复：** 改为“全图比几何层多 164 条”，或给出上述分量，避免把构造层和跨层交互算成标注家具。

6. **“超大 tol 已修”不成立** — `scripts/eval_mask.py:66-76`；`research/h009-dimensioned-svg/review/prready-34-response.md:35`  
   校验仍接受任意有限大 `tol`。  
   **复现：** 两个远角矩形在 `tol=2` 时 F1=0，`tol=1e9` 时 F1=1，验收门槛可被空操作满足。  
   **修复：** 设置与画布尺寸相关的合理上限，或如实登记“仅修复 NaN/Inf，巨大有限 tol 由调用方负责”。

## P3
无。

**验证：** 既有 68 + 35 + 20、新增 29 + 18 全部通过；受审 diff 中冻结文件零变化，SHA 与文档一致。命名空间与掩码错误包装两项已在评审期间出现的未提交工作树修改中看到修复迹象，但不在 HEAD 受审 diff 内。
