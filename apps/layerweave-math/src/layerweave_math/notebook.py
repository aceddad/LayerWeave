"""One local workbook per database. Only LayerWeave's public API touches storage."""

from __future__ import annotations

from contextlib import closing, contextmanager
from hashlib import sha256
import json
from pathlib import Path
from typing import Any

from layerweave.support import api
from .research import update_evidence_fields, remember_relations, setup, RELATIONS, proof_relation
from .research import DAGS, Evidence, check_cycles, edge_key, edges, current_tags

PROJECT = "layerweave-math/v1"
NOTES = "layerweave-math/annotations"
ANNOTATES = "annotates"
AXIS = {"unit": "序号", "precision": 1}


def required(value, field):
    if not value.strip():
        raise ValueError(f"{field} 不能为空")
    return value.strip()


def clean_tags(tags):
    return list(dict.fromkeys(required(t, "标签") for t in (tags or [])))


def object_kind(value):
    kind = required(value, "kind")
    if kind == "annotation":
        raise ValueError("请用 annotate 创建批注")
    return kind


def version(row):
    fields = {k: v for k, v in row.items() if k not in ("bind", "objects")}
    return sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()[:16]


def layer_fields(name, parent, description):
    return dict(
        type="text",
        config_ref="layers/text.toml",
        name=required(name, "层名"),
        father=parent,
        axis=AXIS if parent is None else None,
        tips=description,
    )


def make_anchor(target, start, end):
    if start is None and end is None:
        return None
    if "information" not in target:
        raise ValueError("只有对象正文支持行号")
    end = end if end is not None else start
    lines = target["information"]["text"].splitlines()
    if start is None or not 1 <= start <= end <= len(lines):
        raise ValueError(f"请提供有效的行号范围，正文共 {len(lines)} 行，首行为 1")
    return {"line_start": start, "line_end": end, "quote": "\n".join(lines[start - 1 : end])}


def preview(text):
    return text[:120] + ("…" if len(text) > 120 else "")


def row_type(row):
    return "object" if "information" in row else "layer"


class Notebook:
    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser().resolve()
        fresh = not self.path.exists() or self.path.stat().st_size == 0
        if fresh:
            api.initialize_database(self.path)
        with closing(api.open_database(self.path)) as db, api.transaction(db) as tx:
            projects = tx.read("project")
            if not projects and fresh:
                project = tx.create("project", {"name": "数学工作簿", "tips": PROJECT})
                notes = tx.create(
                    "layer", layer_fields("批注", None, NOTES), project_id=project["id"]
                )
            else:
                if len(projects) != 1 or projects[0]["tips"] != PROJECT:
                    raise ValueError("请选择新的文件路径或已有的 LayerWeave Math 工作簿")
                project = projects[0]
                roots = tx.read("layer", project_id=project["id"], filters={"tips": NOTES})
                if len(roots) != 1:
                    raise ValueError("批注层缺失或重复，请检查工作簿")
                notes = roots[0]
        self.pid = project["id"]
        self.notes = notes["id"]

    @contextmanager
    def _session(self, *, write=False):
        with closing(api.open_database(self.path)) as db, api.transaction(db, writing=write) as tx:
            yield tx

    def _get(self, tx, item_id, entity=None):
        # Native project IDs for layers and objects share a counter.
        if item_id is None or item_id <= 0 or item_id == self.notes:
            raise ValueError(f"无效的内容编号 {item_id}")
        for table in [entity] if entity else ["object", "layer"]:
            row = tx.read(table, project_id=self.pid, id=item_id)
            if row is not None:
                return row
        raise ValueError(f"找不到 {entity or '层或对象'} #{item_id}")

    def _add(self, tx, layer, name, info, position=None):
        if position is None:
            slots = api.read_layer_positions(tx.connection, self.pid, layer)["objects"]
            position = int(max((x["begin"] for x in slots), default=0)) + 1
        if position < 1:
            raise ValueError("序号从 1 开始")
        return tx.create(
            "object",
            {
                "layer": layer,
                "name": required(name, "对象名称"),
                "begin": position,
                "end": position,
                "config_ref": "objects/text.toml",
                "information": info,
            },
            project_id=self.pid,
        )

    def _bind(self, tx, src, dst, relation):
        return tx.create(
            "bind",
            {
                "source_kind": row_type(src),
                "source_project_id": self.pid,
                "source_id": src["id"],
                "target_kind": row_type(dst),
                "target_project_id": self.pid,
                "target_id": dst["id"],
                "tips": relation,
            },
        )

    def _bindings(self, tx, row, direction="both"):
        return api.read_bindings(
            tx.connection, row_type(row), self.pid, row["id"], direction=direction
        )

    def _target(self, tx, note):
        links = [
            link
            for link in self._bindings(tx, note, "outgoing")
            if link["tips"] == ANNOTATES and link["target_project_id"] == self.pid
        ]
        if len(links) != 1:
            raise ValueError(f"批注 #{note['id']} 缺少唯一的标注目标")
        return self._get(tx, links[0]["target_id"], links[0]["target_kind"])

    def _view(self, tx, row, *, full=False, graph=None):
        result = {
            "id": row["id"],
            "name": row["name"],
            "version": version(row),
            "entity": row_type(row),
        }
        if "information" not in row:
            return dict(result, parent_id=row["father"], description=row["tips"])
        info = row["information"]
        result.update(kind=info["kind"], tags=info["tags"])
        if full:
            result.update(text=info["text"], metadata=info["metadata"])
        else:
            result["preview"] = preview(info["text"])
        if row["layer"] != self.notes:
            if info.get("sync"):
                result["identity"] = {k: info["sync"][k] for k in ("namespace", "stable_id")}
            basic = dict(result, layer_id=row["layer"], position=int(row["begin"]))
            return graph.attach(basic) if graph is not None else basic
        target = self._target(tx, row)
        result.update(target_id=target["id"], resolved=info["resolved"], stale=False)
        if a := info.get("anchor"):
            lines = target["information"]["text"].splitlines()
            result["stale"] = a["line_end"] > len(lines) or (
                "\n".join(lines[a["line_start"] - 1 : a["line_end"]]) != a["quote"]
            )
            result["anchor"] = a if full else {**a, "quote": preview(a["quote"])}
        return result

    def outline(self) -> dict[str, Any]:
        """列出工作簿的层、父层编号、直属对象数量和批注总数，不展开正文。"""
        with self._session() as tx:
            index = api.read_project_index(tx.connection, self.pid)
            layers = [
                {
                    "id": r["id"],
                    "parent_id": r["father"],
                    "name": r["name"],
                    "object_count": r["object_count"],
                }
                for r in index["layers"]
                if r["id"] != self.notes
            ]
            count = next(r["object_count"] for r in index["layers"] if r["id"] == self.notes)
            return {"layers": layers, "annotation_count": count}

    def create_layer(
        self, name: str, parent_id: int | None = None, description: str = ""
    ) -> dict[str, Any]:
        """创建项目组、题目、证明路线等任意层。省略 parent_id 时新建根层。"""
        if description == NOTES:
            raise ValueError("保留的内部描述")
        with self._session(write=True) as tx:
            if parent_id is not None:
                self._get(tx, parent_id, "layer")
            row = tx.create(
                "layer", layer_fields(name, parent_id, description), project_id=self.pid
            )
            return self._view(tx, row)

    def add_object(
        self,
        layer_id: int,
        name: str,
        text: str,
        kind: str = "text",
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        position: int | None = None,
    ) -> dict[str, Any]:
        """在层中保存对象。metadata.stable_id 在同一层内防止重复新增。增量更新请用 sync_objects。kind 可为 lean、text、latex 等。"""
        info = dict(
            kind=object_kind(kind), text=text, tags=clean_tags(tags), metadata=metadata or {}
        )
        with self._session(write=True) as tx:
            self._get(tx, layer_id, "layer")
            if "stable_id" in info["metadata"]:
                key = info["metadata"]["stable_id"]
                if not isinstance(key, str) or not key.strip() or key != key.strip():
                    raise ValueError("stable_id 需要非空字符串且不能含首尾空格")
                matched = [
                    r
                    for r in api.query_objects(tx.connection, self.pid, layer_id=layer_id)
                    if r["information"]["metadata"].get("stable_id") == key
                ]
                if matched:
                    old = matched[0]
                    if (
                        len(matched) != 1
                        or old["name"] != name.strip()
                        or any(old["information"].get(k) != v for k, v in info.items())
                        or (position is not None and old["begin"] != position)
                    ):
                        raise ValueError(
                            f"stable_id 已存在，不能重复新增。请核对对象 #{old['id']} 后使用 edit_item 或 sync_objects"
                        )
                    return self._view(tx, old)
            return self._view(tx, self._add(tx, layer_id, name, info, position))

    def annotate(
        self,
        target_id: int,
        text: str,
        tags: list[str] | None = None,
        line_start: int | None = None,
        line_end: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """给层、对象或批注添加独立批注。可选行号从 1 开始，包含末行。保留原文摘录，过期时标记 stale。"""
        required(text, "批注")
        with self._session(write=True) as tx:
            target = self._get(tx, target_id)
            info = dict(
                kind="annotation",
                text=text,
                tags=clean_tags(tags),
                resolved=False,
                anchor=make_anchor(target, line_start, line_end),
                metadata=metadata or {},
            )
            note = self._add(tx, self.notes, "批注", info)
            self._bind(tx, note, target, ANNOTATES)
            return self._view(tx, note)

    def link(
        self, source_id: int, target_id: int, relation: str, acyclic: bool = False
    ) -> dict[str, Any]:
        """重复关联复用 ID。核验依赖不能指向批注或从批注发出。数学前提、Lean 导入默认检查环。其他关系只在本次指定 acyclic=true 时检查同名边。"""
        relation = required(relation, "relation")
        if proof_relation(relation):
            setup(self, RELATIONS)
        if relation == ANNOTATES:
            raise ValueError("请用 annotate 创建标注关系")
        with self._session(write=True) as tx:
            src, dst = self._get(tx, source_id), self._get(tx, target_id)
            if proof_relation(relation) and self.notes in (src.get("layer"), dst.get("layer")):
                raise ValueError(
                    "批注和回复不能作为核验依赖端点。请关联原对象，或用 annotate 添加批注。"
                )
            for edge in self._bindings(tx, src, "outgoing"):
                if (
                    edge["target_project_id"] == self.pid
                    and edge["target_id"] == target_id
                    and edge["tips"] == relation
                ):
                    return {"link_id": edge["id"], "created": False}
            if acyclic or relation in DAGS:
                check_cycles(
                    map(edge_key, edges(self, tx)), [(source_id, target_id, relation)], {relation}
                )
            remember_relations(self, tx, src, dst, relation)
            edge = self._bind(tx, src, dst, relation)
            return {"link_id": edge["id"], "created": True}

    def read_item(self, item_id: int) -> dict[str, Any]:
        """读层或对象全文、双向关联与直接批注摘要。读层还返回子层和按序排列的直属对象摘要。"""
        with self._session() as tx:
            row = self._get(tx, item_id)
            graph = Evidence.read(self, tx)
            result = self._view(tx, row, full=True, graph=graph)
            if row_type(row) == "layer":
                children = tx.read("layer", project_id=self.pid, filters={"father": item_id})
                result["children"] = [{"id": r["id"], "name": r["name"]} for r in children]
                result["objects"] = [
                    self._view(tx, obj, graph=graph)
                    for obj in api.query_objects(tx.connection, self.pid, layer_id=item_id)
                ]
            result.update(links=[], annotations=[])
            for edge in self._bindings(tx, row):
                incoming = edge["target_id"] == item_id
                other = "source" if incoming else "target"
                if edge[other + "_project_id"] != self.pid:
                    continue
                other_id = edge[other + "_id"]
                if edge["tips"] == ANNOTATES:
                    if incoming:
                        result["annotations"].append(
                            self._view(tx, self._get(tx, other_id, "object"))
                        )
                    continue
                result["links"].append(
                    {
                        "link_id": edge["id"],
                        "relation": edge["tips"],
                        "item_id": other_id,
                        "direction": "incoming" if incoming else "outgoing",
                    }
                )
            return result

    def _scoped_objects(self, tx, layer_id, recursive, include_notes):
        if layer_id is None:
            return api.query_objects(tx.connection, self.pid)
        root = self._get(tx, layer_id, "layer")
        if recursive:
            layers = api.read_project_details(tx.connection, self.pid, layer_id=layer_id)["layers"]
            rows = [obj for layer in layers for obj in layer["objects"]]
        else:
            layers = [root]
            rows = api.query_objects(tx.connection, self.pid, layer_id=layer_id)
        # Annotations live in their own root. Follow incoming binds including replies.
        if include_notes:
            queue = [*layers, *rows]
            seen = {r["id"] for r in queue}
            for target in queue:
                for edge in self._bindings(tx, target, "incoming"):
                    if (
                        edge["tips"] == ANNOTATES
                        and edge["source_project_id"] == self.pid
                        and edge["source_id"] not in seen
                    ):
                        note = self._get(tx, edge["source_id"], "object")
                        seen.add(note["id"])
                        rows.append(note)
                        queue.append(note)
        return rows

    def search(
        self,
        query: str = "",
        layer_id: int | None = None,
        recursive: bool = True,
        kind: str | None = None,
        tag: str | None = None,
        resolved: bool | None = None,
        stale: bool | None = None,
        offset: int = 0,
        limit: int = 30,
        verification: str | None = None,
    ) -> dict[str, Any]:
        """检索标题、正文、标签和元数据。verification 可为 stale、incomplete、snapshot、passed、failed、unverified。resolved 或 stale 只查批注。"""
        if offset < 0 or not 1 <= limit <= 100:
            raise ValueError("offset 至少为 0，limit 应在 1 到 100 之间")
        with self._session() as tx:
            rows = self._scoped_objects(tx, layer_id, recursive, kind in (None, "annotation"))
            graph = (
                Evidence.read(self, tx)
                if kind != "annotation" and resolved is None and stale is None
                else None
            )
            items = []
            total = 0
            needle = query.casefold()
            for row in rows:
                info = row["information"]
                if kind is not None and info["kind"] != kind:
                    continue
                state = graph.state(row["id"]) if graph and row["layer"] != self.notes else None
                if verification is not None and state != verification:
                    continue
                if tag is not None and tag not in current_tags(info, state):
                    continue
                if resolved is not None and info.get("resolved") != resolved:
                    continue
                if needle:
                    fields = [
                        row["name"],
                        info["text"],
                        *current_tags(info, state),
                        json.dumps(info["metadata"], ensure_ascii=False),
                    ]
                    if not any(needle in field.casefold() for field in fields):
                        continue
                view = None
                if stale is not None:
                    if row["layer"] != self.notes:
                        continue
                    view = self._view(tx, row)
                    if view["stale"] != stale:
                        continue
                if offset <= total < offset + limit:
                    items.append(view or self._view(tx, row, graph=graph))
                total += 1
            return {
                "total": total,
                "items": items,
                "next_offset": (offset + limit if total > offset + limit else None),
            }

    def edit_item(
        self,
        item_id: int,
        expected_version: str | None = None,
        name: str | None = None,
        kind: str | None = None,
        text: str | None = None,
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        destination_id: int | None = None,
        position: int | None = None,
        description: str | None = None,
        resolved: bool | None = None,
        line_start: int | None = None,
        line_end: int | None = None,
    ) -> dict[str, Any]:
        """局部修改。建议传读取时的 version 作为 expected_version。层可改名、说明、父层（destination_id=0 移到根）。对象可改名、类型、正文、标签、元数据、所属层和序号。标签整体替换，元数据按键合并。批注可改 resolved 或重新指定行号。"""
        with self._session(write=True) as tx:
            row = self._get(tx, item_id)
            if expected_version is not None and expected_version != version(row):
                raise ValueError("内容已修改，请重新 read_item 后再编辑")
            patch = {}
            if name is not None:
                patch["name"] = required(name, "名称")
            if destination_id is not None and destination_id != 0:
                self._get(tx, destination_id, "layer")
            if row_type(row) == "layer":
                if any(
                    v is not None
                    for v in (kind, text, tags, metadata, position, resolved, line_start, line_end)
                ):
                    raise ValueError("层仅支持 name、description 和 destination_id")
                if description is not None:
                    if description == NOTES:
                        raise ValueError("保留的内部描述")
                    patch["tips"] = description
                if destination_id is not None:
                    patch.update(
                        father=destination_id or None, axis=None if destination_id else AXIS
                    )
            else:
                if description is not None:
                    raise ValueError("description 仅用于层")
                info = dict(row["information"])
                if kind is not None:
                    if row["layer"] == self.notes:
                        raise ValueError("批注不能改为普通对象")
                    info["kind"] = object_kind(kind)
                if row["layer"] == self.notes:
                    if destination_id is not None or position is not None:
                        raise ValueError("批注由关联定位，不能移动或排序")
                    if resolved is not None:
                        info["resolved"] = resolved
                    if line_start is not None or line_end is not None:
                        info["anchor"] = make_anchor(self._target(tx, row), line_start, line_end)
                    if text is not None:
                        required(text, "批注")
                elif any(v is not None for v in (resolved, line_start, line_end)):
                    raise ValueError("resolved 和行号仅用于批注")
                if text is not None:
                    info["text"] = text
                if tags is not None:
                    info["tags"] = clean_tags(tags)
                if metadata is not None:
                    if "stable_id" in metadata and metadata["stable_id"] != info["metadata"].get(
                        "stable_id"
                    ):
                        raise ValueError("不能通过编辑元数据改写稳定编号，请通过 sync_objects 认领")
                    info["metadata"] = {**info["metadata"], **metadata}
                update_evidence_fields(row["information"], info)
                if destination_id is not None:
                    if not destination_id:
                        raise ValueError("对象必须属于某个层")
                    patch["layer"] = destination_id
                if position is not None:
                    if position < 1:
                        raise ValueError("序号从 1 开始")
                    patch.update(begin=position, end=position)
                patch["information"] = info
            if patch:
                tx.update(row_type(row), item_id, patch, project_id=self.pid)
            return self._view(tx, self._get(tx, item_id), graph=Evidence.read(self, tx))

    def lean_source(
        self, layer_id: int | None = None, object_ids: list[int] | None = None
    ) -> dict[str, Any]:
        """按层内顺序拼接直属 lean 对象，或指定跨层 object_ids 顺序。二选一。返回源码及行号映射，不执行，不自动补依赖。"""
        if (layer_id is None) == (object_ids is None):
            raise ValueError("请只提供 layer_id 或 object_ids 之一")
        with self._session() as tx:
            if layer_id is not None:
                rows = [
                    r
                    for r in self._scoped_objects(tx, layer_id, False, False)
                    if r["information"]["kind"] == "lean"
                ]
            else:
                rows = [self._get(tx, i, "object") for i in object_ids]
            if not rows:
                raise ValueError("没有选中 Lean 代码对象")
            parts, spans = [], []
            line = 1
            for row in rows:
                info = row["information"]
                if info["kind"] != "lean":
                    raise ValueError(f"#{row['id']} 不是 Lean 对象")
                code = info["text"].replace("\r\n", "\n").replace("\r", "\n")
                if not code.endswith("\n"):
                    code += "\n"
                end = line + code.count("\n") - 1
                spans.append(
                    {
                        "id": row["id"],
                        "name": row["name"],
                        "version": version(row),
                        "line_start": line,
                        "line_end": end,
                    }
                )
                parts.append(code)
                line = end + 2
            return {"source": "\n".join(parts), "spans": spans}
