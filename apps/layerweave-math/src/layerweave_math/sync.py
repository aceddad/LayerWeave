"""Transactional reconciliation of externally named objects and owned edges."""

from __future__ import annotations
from typing import Any
from pydantic import BaseModel, ConfigDict, PositiveInt, Field
from layerweave.support import api

from .notebook import ANNOTATES, required, object_kind, clean_tags
from .research import update_evidence_fields
from .research import OWNED, DAGS, setup, tool_rows, edges, edge_key, check_cycles, digest


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    stable_id: str
    layer_id: PositiveInt
    name: str
    text: str
    kind: str = "text"
    tags: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    position: PositiveInt | None = None
    existing_id: PositiveInt | None = None


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source: str
    target: str
    relation: str


def sync_info(item, namespace, old):
    if "stable_id" in item.metadata and item.metadata["stable_id"] != item.stable_id:
        raise ValueError("metadata.stable_id 和 stable_id 必须一致")
    before = old.get("sync", {})
    managed = before.get("keys", [])
    attrs = {k: v for k, v in old.get("metadata", {}).items() if k not in managed}
    attrs.update(item.metadata)
    attrs["stable_id"] = item.stable_id
    tags = [t for t in old.get("tags", []) if t not in before.get("tags", [])]
    supplied = clean_tags(item.tags)
    info = {
        **old,
        "kind": object_kind(item.kind),
        "text": item.text,
        "metadata": attrs,
        "tags": clean_tags(tags + supplied),
        "sync": {
            "namespace": namespace,
            "stable_id": item.stable_id,
            "keys": sorted(item.metadata),
            "tags": supplied,
        },
    }
    return update_evidence_fields(old, info)


class Sync:
    def __init__(self, book):
        self.book = book

    def sync_objects(
        self,
        namespace: str,
        objects: list[Item],
        links: list[Link] | None = None,
        dry_run: bool = True,
        prune_links: bool = False,
        expected_cursor: int | None = None,
        dag_relations: list[str] | None = None,
    ) -> dict[str, Any]:
        """按 namespace + stable_id 同步。先预览，再传 dry_run=false 和预览 cursor。links 的 source/target 是同一命名空间的 stable_id。prune_links 仅停用本来源创建且本次完整清单缺失的边，保留手工关系与批注。不删除缺失对象。existing_id 用于认领旧对象。"""
        ns = required(namespace, "namespace")
        objects = [Item.model_validate(o) for o in objects]
        if links is None and prune_links:
            raise ValueError("停用关系需要完整 links 清单")
        links = [Link.model_validate(link) for link in links or []]
        if not dry_run and prune_links and expected_cursor is None:
            raise ValueError("停用关系前请预览并传入 expected_cursor")
        if not dry_run and links:
            setup(self.book, OWNED)
        with self.book._session(write=not dry_run) as tx:
            cursor = api.change_cursor(tx.connection)
            if expected_cursor is not None and expected_cursor != cursor:
                raise ValueError("工作簿已变化，请重新预览同步差异")
            rows = {
                r["id"]: r
                for r in tx.read("object", project_id=self.book.pid)
                if r["layer"] != self.book.notes
            }
            ids = {}
            unclaimed = set()
            for i, r in rows.items():
                origin = r["information"].get("sync")
                if not origin:
                    local_key = r["information"]["metadata"].get("stable_id")
                    if isinstance(local_key, str):
                        unclaimed.add((r["layer"], local_key))
                if origin and origin["namespace"] == ns:
                    k = origin["stable_id"]
                    if k in ids:
                        raise ValueError(f"已有多个 {k}，请先核对身份")
                    ids[k] = i
            layers = {r["id"] for r in tx.read("layer", project_id=self.book.pid)} - {
                self.book.notes
            }
            incoming = set()
            changed = []
            new = []
            pending = []
            adopted = set()
            for number, item in enumerate(objects, 1):
                k = required(item.stable_id, "stable_id")
                if k != item.stable_id or k in incoming:
                    raise ValueError(f"外部编号重复或含首尾空格 {k}")
                incoming.add(k)
                if item.layer_id not in layers:
                    raise ValueError(f"层 #{item.layer_id} 不存在")
                i = ids.get(k)
                if item.existing_id is not None:
                    if i is not None and item.existing_id != i:
                        raise ValueError(f"{k} 已对应另一个编号")
                    if i is None:
                        i = item.existing_id
                        if i not in rows or i in adopted or rows[i]["information"].get("sync"):
                            raise ValueError("待认领对象不存在或已被其他来源占用")
                        old_key = rows[i]["information"]["metadata"].get("stable_id")
                        if old_key is not None and old_key != k:
                            raise ValueError("旧对象的 stable_id 不匹配")
                        adopted.add(i)
                if i is None and (item.layer_id, k) in unclaimed:
                    raise ValueError(f"同层有未认领的 stable_id {k}，请先使用 existing_id 明确认领")
                old = rows.get(i, {})
                info = sync_info(item, ns, old.get("information", {}))
                payload = dict(
                    name=required(item.name, "name"), layer=item.layer_id, information=info
                )
                if item.position is not None:
                    payload.update(begin=float(item.position), end=float(item.position))
                ids[k] = i if i is not None else -number
                if not old:
                    new.append(k)
                else:
                    fields = [
                        field
                        for field in payload
                        if digest(old.get(field)) != digest(payload[field])
                    ]
                    if not fields:
                        continue
                    changed.append(
                        {
                            "stable_id": k,
                            "id": i,
                            "fields": [f for f in fields if f != "information"]
                            + [
                                key
                                for key in info
                                if digest(info[key]) != digest(old["information"].get(key))
                            ],
                        }
                    )
                pending.append((k, item, payload))
            desired = {}
            for link in links:
                src, dst, rel = link.source, link.target, required(link.relation, "关系")
                if rel == ANNOTATES:
                    raise ValueError("批注只能通过 annotate 建立")
                if src not in ids or dst not in ids:
                    raise ValueError(f"缺少关系端点 {src} → {dst}")
                desired[ids[src], ids[dst], rel] = (src, dst, rel)
            actual = {edge_key(e): e["id"] for e in edges(self.book, tx)}
            retired = []
            if prune_links:
                for rec in tool_rows(self.book, tx, OWNED):
                    key = tuple(rec["key"])
                    if (
                        rec["namespace"] == ns
                        and rec["active"]
                        and key not in desired
                        and actual.get(key) == rec["id"]
                    ):
                        retired.append(rec["id"])
                        del actual[key]
            add = [k for k in desired if k not in actual]
            check_cycles(actual, add, set(DAGS) | set(dag_relations or []))
            if not dry_run:
                for k, item, payload in pending:
                    i = ids[k]
                    if i < 0:
                        row = self.book._add(
                            tx,
                            item.layer_id,
                            payload["name"],
                            payload["information"],
                            item.position,
                        )
                        ids[k] = row["id"]
                        rows[row["id"]] = row
                    else:
                        tx.update("object", i, payload, project_id=self.book.pid)
                for lid in retired:
                    tx.delete("bind", lid)
                    tx.update(OWNED, lid, {"active": 0}, project_id=self.book.pid)
                for k in add:
                    src, dst, rel = desired[k]
                    edge = self.book._bind(tx, rows[ids[src]], rows[ids[dst]], rel)
                    tx.create(
                        OWNED,
                        {
                            "id": edge["id"],
                            "namespace": ns,
                            "active": 1,
                            "key": list(edge_key(edge)),
                        },
                        project_id=self.book.pid,
                    )
            return {
                "dry_run": dry_run,
                "namespace": ns,
                "cursor": api.change_cursor(tx.connection),
                "created": len(new),
                "updated": len(changed),
                "unchanged": len(objects) - len(pending),
                "links_created": len(add),
                "links_retired": len(retired),
                "new_keys": new,
                "changes": changed,
                "new_links": [list(desired[k]) for k in add],
                "retired_link_ids": retired,
                "ids": {k: i for k, i in ids.items() if k in incoming and i > 0},
            }
