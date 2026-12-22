# 数学工作簿与 MCP

[安装与连接](../README.md) · [工具参数和返回结构](../src/layerweave_math/catalog.json) · [独立示例](../examples/)

## 组织题目

一个层可以是一道题、一个研究方向或一个项目组。层内可放文字、LaTeX、Lean 4 源码和子层。每个工作簿有独立的编号空间，同一工作簿内的层和对象共享编号。切换数据库后重新读取目录和编号。

用 `outline` 找层，`search` 查摘要，`read_item` 读全文、双向引用和批注。创建内容时先用 `create_layer` 取得层编号，再用 `add_object` 添加对象。编辑前读取 `version`，将它作为 `edit_item` 的预期版本，避免覆盖并发修改。批注使用 `annotate` 单独保存，行号从 1 开始。原行变动后，请重新核对标记为 `stale` 的批注。

## 追踪引用

`link` 从引用者指向被引用者。点「引用图」中的真实箭头可以编辑「用在何处」与「出处」。每条关系有独立的 `link_id`。绘图序号 `id` 会随布局变化。用 `read_link_note` 获取当前说明与 `revision`，再通过 `save_link_note` 传入 `link_id`、`expected_revision` 及需要更新的 `usage` 或 `citation`。省略字段会保留原值，传空串会清空该字段。仅改说明不改变证明指纹、核验状态和周期差异。

选中卡片后点「筛选」，先选关系类型，再选方向和一至三层深度。真实关系可跨层追踪。同一对象只显示一次，距离取最短路径。

| 方向 | MCP 参数 | 示例 |
|---|---|---|
| 它依赖什么 | `outgoing` | 从结论找引理 |
| 谁用到了它 | `incoming` | 从引理找结论 |
| 两边都看 | `both` | 顺、逆两个方向分别展开 |

用 `reference_diagram` 读取当前图。下面是参数示例，将编号换成当前工作簿实际返回的值。

```json
{
  "layer_id": 2,
  "neighborhood": 5,
  "direction": "outgoing",
  "depth": 2,
  "relations": ["数学前提", "核验入口"],
  "layout": "right",
  "compact": true
}
```

省略 `relations` 即包含全部类型。精简模式省去布局坐标与编排文本。局部分层图默认最多展示 80 个节点，可调 `max_nodes` 至 800。检查 `truncated` 和 `hidden_nodes`，需要全部结果时改用 `layout="list"` 并省略 `max_nodes`。

### 编排草图

「编排」支持简化的流程图语法。示例可以直接粘贴预览。

```mermaid
flowchart TD
A[前 n 项和的上界] -->|数学前提| B[归纳步骤]
A -->|数学前提| C[加法的单调性]
B -->|核验入口| D[Lean 声明]
```

`flowchart LR` 可改为横排。字母别名仅在图内生效，真实对象用 `n6` 或 `#6` 等本层可见编号。传 `source` 给 `reference_diagram` 可试排。使用 `save_reference_diagram` 和当前图的 `revision` 保存，传空字符串恢复自动图。草图连线只影响展示，实际依赖由 `link` 或 `sync_objects` 管理。

## 截图与定位

`canvas_screenshot` 接受 `layer_id`，可指定 `item_id` 与 Lean 行号 `line`。设 `detail="references"` 获取引用图，支持与上图相同的布局、筛选与展开参数，省略 `compact`。用返回的 `frame_id` 和原图左上角起算的像素坐标 `x`、`y` 调用 `canvas_locate`，真实箭头可返回 `reference.link_id`。服务在内存中保留最近 24 个截图索引，重启后需重新截图。用 `canvas_move` 单独记录自由画布位置。

## 同步和复核

- `sync_objects` 按来源命名空间与稳定编号匹配对象。先预览变更，再传预览游标和 `dry_run=false` 提交。只有提交完整的来源关系清单时才考虑 `prune_links=true`。停用后重新创建的关系使用新的编号。
- `lean_source` 按顺序导出 Lean 文本及对象行号范围。真实工程中的编译与重放需另行运行。`verification_status` 返回当前依据和指纹。`record_verification` 用于登记外部重放结果、工具链、报告位置和摘要。
- `research_report` 汇总对象和复核状态。`save_research_snapshot` 保存命名比较点，`list_research_snapshots` 列出比较点，`research_diff` 查看变化及影响路径。比较点只记录摘要，需单独备份工作簿。
- `set_review` 记录人工复核决定，填写理由与当前 `review_token`。人工决定与 Lean 重放结果分开保存。

## 可运行示例

在应用目录执行，选用尚未使用的目标路径。

```powershell
New-Item -ItemType Directory -Force output/example | Out-Null
.venv/Scripts/python.exe -I -X utf8 examples/demo.py output/example
.venv/Scripts/python.exe -I -X utf8 examples/preview.py
.venv/Scripts/python.exe -I -X utf8 examples/reference_walk.py output/walk.sqlite3
.venv/Scripts/python.exe -I -X utf8 -m layerweave_math.webapp --db output/walk.sqlite3 --port 8794 --open
```

前两个脚本生成并通过 MCP 读回自然数归纳示例。第三个脚本生成独立的引用图示例。打开「研究条目」，从加法单调性查看引用者，或从前 n 项和的上界追踪到另一个层的 Lean 声明。
