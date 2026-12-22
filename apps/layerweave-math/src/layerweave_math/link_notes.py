"""Independent metadata for native binds. Drawing IDs are never used as storage keys."""

from contextlib import closing
from typing import Any

from layerweave.support import api

from .research import edge_key

KIND = "math_link_note"
SPEC = {
    KIND: {
        "id_source": "provided",
        "fields": {
            "binding": "JSON",
            "usage": "TEXT",
            "citation": "TEXT",
            "revision": "INTEGER",
        },
        "exchange": {"on_copy": "skip"},
    }
}


class LinkNotes:
    def __init__(self, book):
        self.book = book

    def _read(self, tx, link_id):
        book = self.book
        edge = tx.read("bind", id=link_id) if link_id > 0 else None
        if (
            not edge
            or edge["tips"] == "annotates"
            or edge["source_project_id"] != book.pid
            or edge["target_project_id"] != book.pid
        ):
            raise ValueError("找不到有效的真实关系，请刷新引用图")
        key = list(edge_key(edge))
        record = None
        if KIND in api.table_specs(tx.connection):
            record = tx.read(KIND, project_id=book.pid, id=link_id)
        if record and record["binding"] != key:
            raise ValueError("关系编号对应的端点已变化，请刷新引用图")

        def endpoint(i):
            row = book._get(tx, i)
            return {"id": i, "title": row["name"], "layer_id": row.get("layer", i)}

        return dict(
            link_id=link_id,
            source=endpoint(key[0]),
            target=endpoint(key[1]),
            relation=key[2],
            usage=record["usage"] if record else "",
            citation=record["citation"] if record else "",
            revision=record["revision"] if record else 0,
        )

    def read_link_note(self, link_id: int) -> dict[str, Any]:
        """用真实 link_id 读关系两端、关系类型、用在何处 usage、出处 citation 和说明 revision。图内 id 不能替代 link_id。"""
        with self.book._session() as tx:
            return self._read(tx, link_id)

    def save_link_note(
        self,
        link_id: int,
        expected_revision: int,
        usage: str | None = None,
        citation: str | None = None,
    ) -> dict[str, Any]:
        """更新真实关系说明，先用 read_link_note 读 revision。usage 表示用在何处，citation 可填章节、文件行号或声明。省略字段保留原文，空字符串清空。不改变核验依据。"""
        if usage is None and citation is None:
            raise ValueError("请填写用在何处或出处")
        if len(usage or "") > 8000 or len(citation or "") > 2000:
            raise ValueError("用在何处最多 8000 字，出处最多 2000 字")
        with closing(api.open_database(self.book.path)) as db:
            if KIND not in api.table_specs(db):
                api.register_tables(db, SPEC)
        with self.book._session(write=True) as tx:
            data = self._read(tx, link_id)
            if data["revision"] != expected_revision:
                raise ValueError("这条关系的说明已更新，请重新读取再保存")
            values = {
                "usage": data["usage"] if usage is None else usage.strip(),
                "citation": data["citation"] if citation is None else citation.strip(),
            }
            if all(data[k] == v for k, v in values.items()):
                return data
            values["revision"] = expected_revision + 1
            if expected_revision:
                tx.update(KIND, link_id, values, project_id=self.book.pid)
            else:
                tx.create(
                    KIND,
                    dict(
                        id=link_id,
                        binding=[data["source"]["id"], data["target"]["id"], data["relation"]],
                        **values,
                    ),
                    project_id=self.book.pid,
                )
            return {**data, **values}
