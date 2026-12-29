# 用法九 · 在关系上记录用途与出处

「前 n 项和的上界」和「分段求和估计」都用到了「加法的单调性」。打开引理时，希望知道哪些结论引用了它。点开其中一条线时，想知道的是**这一处为什么用它**。[返回扩展指南](README.md)

| 引用者 | 被引用者 | 用在何处 | 出处 |
|---|---|---|---|
| 前 n 项和的上界 | 加法的单调性 | 把前 n 项的上界与下一项的上界相加 | 归纳步骤 |
| 分段求和估计 | 加法的单调性 | 合并两段各自的上界 | 分段估计第二步 |

引理正文只存一份。两条 `bind` 各有自己的编号，因此可以分别保存说明。同理，一张原画被两个镜头采用时，一个镜头可能参考构图，另一个只采用配色。

## 先找到那条关系

这里约定箭头从引用者指向被引用者。给定已打开的 `connection`、实际项目编号 `project_id` 和引理对象编号 `lemma_id`，反查用到它的记录。

```python
from layerweave.support.api import read_bindings

incoming = read_bindings(connection, "object", project_id, lemma_id,
                         direction="incoming")
for edge in incoming:
    print(edge["id"], edge["source_kind"], edge["source_project_id"],
          edge["source_id"], edge["tips"])
```

输出第一项是 `bind.id`，在同一数据库里唯一。接下来的三项共同指认引用者，跨项目时也能找对记录。用 `outgoing` 可以反过来查某个结论引用了谁。若还要读两端正文，用完整身份调用 [read_record](../../src/layerweave/support/API.md)，并处理目标已不存在的情况。

[Math 的工作簿](https://github.com/aceddad/LayerWeave/blob/798ff1093d3b53d3061f107da4fa06e204ffad62/apps/layerweave-math/src/layerweave_math/notebook.py)约定把「数学前提」「背景参考」等关系名放进 `bind.tips`。通用接口把这个字段留给调用者自由填写。接入已有项目时，先确认哪些值有固定含义，保留原有备注。

## 给每条关系附一份说明

只需一句备注时可以直接用 `tips`。要分别查询用途和出处，可以用[工具表](03-managed-tables.md)按 `bind.id` 存一份说明。下面的示例使用全库独立编号，与跨项目的 `bind` 一一对应。Math 的工作簿只管理一个项目，它将说明保存在该项目下。

以下登记在已初始化、没有待提交事务的连接上执行。函数接收上一步选中的一条 `edge` 记录，为它首次添加说明。

```python
from layerweave.support.api import register_tables, transaction

register_tables(connection, {
    "example_link_note": {
        "scoped": False,
        "id_source": "provided",
        "fields": {"usage": "TEXT", "citation": "TEXT", "binding": "JSON"},
        "logical_references": [{"fields": ["id"], "kind": "bind"}],
        "exchange": {"on_copy": "skip"},
    }
})


def add_link_note(connection, edge, usage, citation):
    with transaction(connection) as write:
        current = write.read("bind", id=edge["id"])
        if current != edge:
            raise ValueError("关联已变动，请重新选择")
        return write.create("example_link_note", {
            "id": edge["id"], "usage": usage, "citation": citation,
            "binding": current,
        })
```

`binding` 留下写说明时的端点与备注。再次展示时，用 `read_record(connection, "example_link_note", id=edge["id"])` 查说明，核对当前关联仍和记录中的 `binding` 一致。上例把备注也视为关系含义的一部分。若只有端点决定含义，可以只比较两端的完整身份。

同一条关系再次编辑时，用 `write.update` 修改已有说明。逻辑引用不会级联清理，删线后重建会取得新的 `bind.id`，旧说明不会自动挂给新线。若要一起撤销建线和写说明，把两次创建放在[同一个写会话](04-composing-tools.md)里。

## 让图中的箭头能回到原记录

main 的[关系编排工具](../../src/layerweave/tool/builtin/usage/diagram/README.md)用 `generate_diagram` 生成真实关联图，返回的箭头带 `bind_id`，可以拿它读取上面的说明。用 `read_diagram` 试排简写或打开 Data 草图时，`bind_id` 为空。

在 [Math 引用图](https://github.com/aceddad/LayerWeave/blob/798ff1093d3b53d3061f107da4fa06e204ffad62/apps/layerweave-math/src/layerweave_math/references.py)里，箭头的 `id` 是当前绘图的序号。带 `link_id` 的箭头才能用它打开[真实关系说明](https://github.com/aceddad/LayerWeave/blob/798ff1093d3b53d3061f107da4fa06e204ffad62/apps/layerweave-math/src/layerweave_math/link_notes.py)。临时连线即便恰好连接同一对对象，也只用于展示。

沿图阅读时，还要决定是否允许中途掉头。假设甲和乙都引用丙。从甲出发只查前提，会找到丙。若要找同样用到丙的乙，就再从丙反查引用者。Math 的双向追踪分别沿两个方向展开，通用 [walk_relations](../../src/layerweave/tool/builtin/usage/GUIDE.md#沿关联展开) 的 `both` 则允许在每一步换方向。选哪种，取决于你是在追踪依赖，还是在寻找相关条目。

如果引理正文后来变了，参见[变更影响分析](10-change-impact.md)。
