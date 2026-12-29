# 用法十 · 一处改动，哪些内容需要复查

「加法的单调性」补了一个适用条件。日志能查到引理改了哪几个字，写讲义的人还需要一份清单，列出哪些结论曾用到它、具体用在哪里。用对象身份和依赖关系，可以把两件事接起来。[返回扩展指南](README.md)

## 先区分直接改动和间接影响

沿用[关系说明](09-relation-notes.md)中的例子，加上一条背景参考。箭头从使用者指向依据。

```text
前 n 项和的上界 ──数学前提──→ 加法的单调性
分段求和估计   ──数学前提──→ 加法的单调性
阅读笔记       ──背景参考──→ 加法的单调性
```

本例只沿「数学前提」追踪。引理本身是直接改动，两条结论列入复查清单，阅读笔记不随之列入。点开一条路径，还可以读对应关系的用途和出处。列入清单表示值得检查，结论是否仍然成立要看实际复核结果。

## 从当前引理反查一层

已知 `connection` 是打开的连接，`project_id` 和 `lemma_id` 指向现有引理。这里约定 `bind.tips` 中的「数学前提」表示参与复查的依赖。只读本项目内指向它的对象。

```python
from layerweave.support.api import read_bindings, read_record, read_snapshot


def direct_users(connection, project_id, lemma_id):
    with read_snapshot(connection):
        incoming = read_bindings(connection, "object", project_id, lemma_id,
                                 direction="incoming")
        users = []
        for edge in incoming:
            if edge["tips"] != "数学前提" or edge["source_kind"] != "object":
                continue
            if edge["source_project_id"] != project_id:
                continue
            row = read_record(connection, "object", project_id=project_id,
                              id=edge["source_id"])
            users.append({
                "object_id": edge["source_id"], "bind_id": edge["id"],
                "name": row["name"] if row else None,
            })
        return users
```

函数按关联返回，保留每一个说明入口。引用者被移除时，结果仍保留编号供排查。若应用有多级依赖，可以逐层反查，把新遇到的对象加入队列。每一步先筛选允许传播影响的关系，再继续展开。用完整身份去重，首次到达时记下经过的关联，就能还原一条最短路径。

## 比较两个时间点时保留两份关系

只查当前图有一个盲点。上周「分段求和估计」还引用这条引理，今天已经换了依据。此时再从旧引理反查，就看不到这次替换了。

上例的 `read_snapshot` 让一组查询读到同一时刻的数据。要在下周回看今天的依据，应用还需要把这次读到的内容保存为比较点。

1. **保存比较点。** 在同一个读取快照内取得对象身份、与业务有关的内容摘要、依赖关系和 `change_cursor`。需要长期比较时，由应用把摘要和关系存进自己的工具表。
2. **找出直接变化。** 比较两次记录，区分正文修改、增删依赖和说明编辑。需要知道期间发生过哪些操作时，再读[增量日志](05-incremental-reading.md)。两次正文相同，也可能中间改过又撤销了。
3. **分别追踪两张图。** 在旧图和新图中各自查路径，并给结果标明来源。假如旧图只有「甲 → 乙」，新图只有「乙 → 丙」，把边合并后会得到一条从未同时存在的「甲 → 乙 → 丙」。
4. **交给人或工具复查。** 展示受影响的条目、原因和路径。改了出处的排版是否需要复查，由应用定义。知道某条依赖发生变化，并不能代替实际验证。

## Math 怎么使用这份清单

[LayerWeave Math 的比较实现](https://github.com/aceddad/LayerWeave/blob/798ff1093d3b53d3061f107da4fa06e204ffad62/apps/layerweave-math/src/layerweave_math/timeline.py)用 `save_research_snapshot` 保存命名比较点，用 `research_diff` 比较两次快照或最近快照与当前工作簿。它保存的是摘要，恢复原始正文仍需工作簿或备份。

[Math 的核验规则](https://github.com/aceddad/LayerWeave/blob/798ff1093d3b53d3061f107da4fa06e204ffad62/apps/layerweave-math/src/layerweave_math/research.py)区分数学前提、源码导入、核验证据和普通参考。只改关系说明不会改变证明的核验依据。人工复核意见与外部 Lean 重放结果分别记录。这些判断、比较接口和状态都由 Math 实现。

换成小说项目，人物设定改了，可以沿「剧情依赖」找出要回看的章节，保留「灵感参考」供阅读。仍然使用同一套记录和关联，哪些关系影响后续内容由创作工具决定。
