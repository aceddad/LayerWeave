# 用法八 · 同一份内容，按顺序读、在画布上摆、沿引用查

写证明时，想把「加法的单调性」拖到两条用到它的结论中间，方便对照。导出讲义时，仍希望先讲引理，再讲两条结论。只要把**阅读顺序和卡片坐标分开保存**，两种需要就可以同时满足。[返回扩展指南](README.md)

## 三种读法共用一份正文

以 [LayerWeave Math 的引用示例](https://github.com/aceddad/LayerWeave/blob/798ff1093d3b53d3061f107da4fa06e204ffad62/apps/layerweave-math/examples/reference_walk.py)为例，取「研究条目」层里的三个对象。

| 想做什么 | 读取什么 | 用户操作会改变什么 |
|---|---|---|
| 顺序读讲义 | 用 `query_objects` 读取本层直属对象，按 `begin / end / id` 排列 | 调整阅读顺序时改对象的序号 |
| 并排对照 | 读取同一批对象，按当前画布的坐标摆放卡片 | 拖动卡片时只改布局记录 |
| 从引理反查结论 | 查指向引理的 `bind`，按端点身份找到两条结论 | 切换焦点或展开范围只改变当前展示 |

Math 用普通文字层和文字对象保存内容。根层的轴单位是序号，精度为 1，正文、公式和代码通过 `information.kind` 区分。其他应用也可以沿用秒轴或帧轴。比如把两个镜头拖到一起比较色调时，镜头在成片里的起止时间仍然有效。

## 按层保存坐标

只想让应用先自动摆一版，可以把简写交给 [diagram 工具](../../src/layerweave/tool/builtin/usage/diagram/README.md)，或让它从真实关联生成图。默认结果提供卡片矩形和箭头路径。下面再给每张画布保存用户拖动过的位置。

一种简单做法是每层一张画布，工具表复用层的 `(project_id, id)`，每张画布只记录用户移动过的卡片。没有坐标的卡片由上层应用自动摆放。同一个对象出现在两张画布上时，两边可以各摆各的。

下面用处于事务外的已初始化连接 `connection` 登记示例表。这个例子只放当前项目中本层的直属对象，坐标以画布为准，缩放和滚动由界面处理。

```python
from layerweave.support.api import register_tables, transaction

register_tables(connection, {
    "example_canvas": {
        "id_source": "provided",
        "fields": {"positions": "JSON"},
        "logical_references": [{"fields": ["project_id", "id"], "kind": "layer"}],
        "exchange": {"on_copy": "skip"},
    }
})


def place_card(connection, project_id, layer_id, object_id, x, y):
    with transaction(connection) as write:
        obj = write.read("object", project_id=project_id, id=object_id)
        if obj is None or obj["layer"] != layer_id:
            raise ValueError("请使用当前层的直属对象")
        canvas = write.read("example_canvas", project_id=project_id, id=layer_id)
        positions = dict(canvas["positions"]) if canvas else {}
        positions[str(object_id)] = {"x": x, "y": y}
        if canvas:
            write.update("example_canvas", layer_id, {"positions": positions},
                         project_id=project_id)
        else:
            write.create("example_canvas", {"id": layer_id, "positions": positions},
                         project_id=project_id)
```

传入实际项目、层和对象编号调用 `place_card`。先后移动两张卡片，再用 `query_objects` 读取这一层，两个对象的顺序和正文都应保持原样。`positions` 是整体写回的 JSON 字典，所以每次移动先在同一个事务里读出已有坐标。

重开画布时，以下片段沿用已登记的示例表和实际的 `project_id`、`layer_id`。返回列表保持阅读顺序，坐标为 `None` 的条目交给界面自动排版。

```python
from layerweave.support.api import query_objects, read_record, read_snapshot

with read_snapshot(connection):
    canvas = read_record(connection, "example_canvas", project_id=project_id, id=layer_id)
    positions = canvas["positions"] if canvas else {}
    cards = [
        (obj["id"], obj["name"], positions.get(str(obj["id"])))
        for obj in query_objects(connection, project_id, layer_id=layer_id)
    ]
```

从当前成员出发查坐标，对象移走后就不会凭旧坐标又出现一张卡片。示例选择在交换复制时跳过布局，因为 JSON 键里的对象编号不会自动换号。复制策略见[工具表的逻辑引用](03-managed-tables.md#逻辑引用与复制策略)。

## 从卡片回到原文

[Math 的画布实现](https://github.com/aceddad/LayerWeave/blob/798ff1093d3b53d3061f107da4fa06e204ffad62/apps/layerweave-math/src/layerweave_math/canvas.py)还会显示子层和跨层引用的入口。点击入口时，按原身份取回正文。人和 AI 同时移动卡片时，调用方可以带上读取布局时的 `revision`，发现布局已更新就重新读取。

[截图定位](https://github.com/aceddad/LayerWeave/blob/798ff1093d3b53d3061f107da4fa06e204ffad62/apps/layerweave-math/docs/usage.md#截图与定位)也是同一个思路。AI 拿着截图的 `frame_id` 和像素位置，可以找回对应的对象、代码行或箭头。截图像素只对那一帧有效，长期保存的批注仍指向实际内容。截图、命中判断和绘制由 Math 提供。

接着看[如何给两条引用分别写说明](09-relation-notes.md)。
