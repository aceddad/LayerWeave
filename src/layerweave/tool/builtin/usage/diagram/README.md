# 关系编排 diagram

把一段关系简写排成卡片和箭头，或从一个层、对象出发，沿已有的 `bind` 取出关系图。工具返回 JSON，画布由调用方绘制。两个命令都只读，草图用现有的 [Data 对象](../../../../configs/objects/README.md#通用数据-data) 保存。[返回使用入口](../README.md)

## 先看一个例子

小禾认识阿远。写第二章时，想试试让两人在下一站重逢。可以保留已有的人物记录，先在图中放一个临时地点。

```text
flowchart LR
#12 -->|认识| #15
#12 -->|也许会去| Station[下一站]
#15 -->|等候| Station
```

这里的 12、15 是示意编号。实际调用时换成查询得到的编号。没有项目时可以先用别名试排。

```sh
python -X utf8 -m layerweave.tool.builtin.usage.diagram.cli read --source "A[小禾] -->|认识| B[阿远]"
```

想直接试一遍建项目、查真实关联、保存草图和重开读取，在源码根目录运行 [examples/diagram.py](../../../../../../examples/diagram.py)。它使用临时库，运行结束后清理。

```sh
python -X utf8 -B examples/diagram.py
```

## 按任务选入口

| 需要什么 | Python 入口 | 数据来源 |
|---|---|---|
| 试排简写 | `read_diagram(source=source)` | 离线，保留待解析的引用 |
| 带上真实名称预览 | `read_diagram(connection, project_id, source=source)` | 在同一读取快照里查层和对象 |
| 打开已保存的图 | `read_diagram(connection, project_id, object_id)` | 从 Data 读取当前编排 |
| 查真实关系 | `generate_diagram(connection, project_id, id)` | 沿起点的真实 bind 展开 |

Python 入口统一从 `layerweave.tool.builtin.usage.diagram` 导入。表中 `connection` 是已经打开的数据库连接。命令行用已有数据库路径代替连接，默认输出 JSON。下面的项目和实体编号都是示意值。

```sh
python -X utf8 -m layerweave.tool.builtin.usage.diagram.cli read DATABASE 1 --source-file story.mmd
python -X utf8 -m layerweave.tool.builtin.usage.diagram.cli read DATABASE 1 --object-id 8 --compact
python -X utf8 -m layerweave.tool.builtin.usage.diagram.cli generate DATABASE 1 12 --direction incoming --max-depth 2
python -X utf8 -m layerweave.tool.builtin.usage.diagram.cli generate DATABASE 1 12 --relations 认识 参与 --layout right
```

`--source-file` 读取 UTF-8 文本，传 `-` 从标准输入读。传入 `--source`、`--source-file` 或 `--object-id` 其中一个即可。完整参数见各子命令的 `--help`，也可查询 `command_help(["read_diagram", "generate_diagram"])`。

## 简写范围

采用 Mermaid 流程图的一小部分写法，另加 LayerWeave 的实体引用。含 `#12` 的文本供本工具解析。每行写一个节点或一条链，空行和以 `%%` 开头的注释行会被跳过。

| 写法 | 含义 |
|---|---|
| `flowchart TD`、`graph TB`、`flowchart LR` | 可选首行。TD 和 TB 纵排，LR 横排，默认纵排 |
| `A[小禾]`、`Station`、`地点[下一站]` | 图内别名，重复使用同一别名就回到同一卡片 |
| `#12`、`n12` | 当前项目的层或对象。两者共用编号，临时别名避开 n 加数字的写法 |
| `2#15` | 同一数据库内项目 2 的实体 15 |
| `#12[主人公]` | 只在图中覆盖标题，原记录的名字仍在 `name` 中 |
| `A --> B --> C`、`A -->\|认识\| B` | 有向连线，可成环、并行或自连。省略关系时用「引用」 |
| `A["站台 ] 出口"]` | 标题或关系包含分隔符时，可用 JSON 双引号字符串转义 |

示意的关系标签在源码中直接写作 `-->|认识|`。标题冲突、缺少箭头目标或不支持的语法会报告行号。这里只解析文本，前端按普通文本展示标题与关系。

## 把结果交给画布或 AI

- `nodes` 中的 `key` 在图内唯一。临时节点用别名，实体通常用 `项目号#编号`。跨项目时用完整身份 `kind / project_id / id` 打开原记录。离线的实体引用为 `unresolved`，查不到的引用为 `missing`，详情在 `issues`。
- `edges` 的 `source`、`target` 都指向节点的 `key`。用 `title` 显示卡片，用 `relation` 显示箭头文字。即使两端都指向真实对象，手写的线也只有 `bind_id=null`。只有从数据库生成的关系带真实 `bind_id`。
- 默认给出画布 `width / height`、每张卡的左上角 `x / y` 和实际 `width / height`。按 `points` 中的 `[x, y]` 顺序画折线，在最后一点放箭头。坐标从左上角开始，向右、向下为正。平移、缩放、文字测量和选中状态由上层管理。
- `compact=True` 省去源码和几何数据，跳过排版。适合 AI 先看结构，再按编号取正文。引用另一张 Data 图只显示该对象，点击进入时再读下一张图。

布局可以独立运行。下面先让应用得到节点，再把测量过的最小尺寸传回。尺寸向上取整，默认 240 × 80，连线较多时会为端口留出空间。以返回的实际尺寸为准。

```python
from layerweave.tool.builtin.usage.diagram import parse_diagram, layout_diagram

graph = parse_diagram("A[小禾] -->|认识| B[阿远]")
plan = layout_diagram(graph, layout="right", sizes={"A": {"width": 320, "height": 96}})
print(plan["nodes"][0]["title"], plan["edges"][0]["points"])
```

需要分步查库时，在解析与布局之间调用 `resolve_diagram(connection, graph, project_id=project_id)`，把它返回的图交给 `layout_diagram`。尺寸按解析后的 `key` 指定。`auto` 沿用 Data 的布局偏好或首行方向，可显式指定 `down`、`right`、`list`。跨层折线过多时会切换为列表，并给出 `fallback`。分层算法沿用 [LayerWeave Math 的实现](https://github.com/aceddad/LayerWeave/blob/798ff1093d3b53d3061f107da4fa06e204ffad62/apps/layerweave-math/src/layerweave_math/layered.py)，本包可以独立使用。

## 从真实关联生成可编辑的草图

`generate_diagram` 以指定层或对象为起点，只追踪标准 `bind`。层的父子关系和对象归属不会自动变成连线。关系文字取自 `bind.tips`，可以用 `relations` 按原文筛选后再展开。

`outgoing` 查它指向谁，`incoming` 查谁指向它。`both` 分别沿这两个方向走。若甲和乙都引用丙，从甲看前提不会借道丙再找到乙。需要每一步都允许换方向时，见 [walk_relations](../GUIDE.md#沿关联展开)。

默认展开三步，最多 100 个节点、300 条边。数量限制使结果不完整时检查 `truncated` 和 `truncation_reasons`。起点不存在会报告错误。已删除的端点保留占位卡片，异常的实体种类会报告问题。存在失效关系时 `source` 为 `None`，避免把错误的端点转成同号的其他内容。

从正常结果取出 `source` 后可以直接编辑。它只覆盖本次实际读到的范围。再用 `read_diagram` 打开时，箭头全部作为草图处理。要查看数据库中的最新关联，请重新生成。

## 保存和复制

已打开的 `connection`、已有项目 `project_id`、数据层 `layer_id` 和本项目的实体编号 `item_id` 由调用方提供。

```python
from layerweave.models import Data
from layerweave.support.api import save_object
from layerweave.tool.builtin.usage.diagram import diagram_information, read_diagram

info = diagram_information(f"#{item_id} -->|待定| A[下一站]", project_id=project_id)
draft = Data(layer=layer_id, name="第二章构思", information=info)
saved = save_object(connection, project_id, draft)
if saved["ok"]:
    preview = read_diagram(connection, project_id, draft.id, compact=True)
```

`diagram_information` 生成普通的 `information` 字典，只在准备保存时把相对引用补全。例如项目 1 的对象 12 会写成下面这样。直接使用 [CRUD](../CRUD.md) 时也可以填同样的数据。

```json
{"data":{"format":"layerweave.diagram/v1","source":"1#12 -->|待定| A[下一站]","layout":"auto"}}
```

通用复制接口原样保留 `information`。同一库内，完整引用继续指向原项目。手填的相对引用随承载 Data 的项目解释，复制后可能指向同号的不同内容。跨库时，项目号也只在各自的库里有效。

需要让引用跟随副本时，拿[交换导入](../exchange/README.md)或[子树复制](../SUBTREES.md)的 `result["data"]["id_map"]` 显式转换。下面的 `source` 为复制前的编排文本，`old_project` 和 `new_project` 为来源和目标编号。

```python
from layerweave.tool.builtin.usage.diagram import remap_diagram

new_source = remap_diagram(source, result["data"]["id_map"],
                           project_id=old_project, target_project_id=new_project)
```

映射只改节点引用，保留注释、标题、关系文字与别名。没有映射时默认指出缺少的编号。确认仍要指向原库内的外部对象时，可传 `keep_external=True`。函数返回新文本，调用方用现有接口更新副本的 `information.data.source`。需要复制与改写一起撤销时，见[事务内组合](../../../../../../docs/build-with-layerweave/04-composing-tools.md)。
