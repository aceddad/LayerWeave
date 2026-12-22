"""Layer-scoped canvas projection and optional manual positions."""

from contextlib import closing
import math
from typing import Any

from layerweave.support import api

from .notebook import Notebook
from .references import read_diagram
from .research import Evidence

KIND = "math_canvas"
TABLE = {
    KIND: {
        "id_source": "provided",
        "fields": {
            "positions": {"type": "JSON", "default": {}},
            "revision": {"type": "INTEGER", "default": 0},
        },
        "logical_references": [{"fields": ["project_id", "id"], "kind": "layer"}],
        "exchange": {"on_copy": "skip"},
    }
}


def page(book, layer_id):
    with book._session() as tx:
        return _page(book, layer_id, tx)


def _page(book, layer_id, tx):
    """Read only the open layer, its comment threads and names at link endpoints."""
    layer = book._get(tx, layer_id, "layer")
    objects = api.query_objects(tx.connection, book.pid, layer_id=layer_id)
    rows = [layer, *objects]
    graph = Evidence.read(book, tx)
    items = []
    notes = []
    links = {}
    seen = {row["id"] for row in rows}
    for row in rows:
        view = book._view(tx, row, full=True, graph=graph)
        (notes if row.get("layer") == book.notes else items).append(view)
        for link in book._bindings(tx, row):
            if link["target_project_id"] != book.pid or link["source_project_id"] != book.pid:
                continue
            src, dst = link["source_id"], link["target_id"]
            if link["tips"] == "annotates":
                if dst == row["id"] and src not in seen:
                    seen.add(src)
                    rows.append(book._get(tx, src, "object"))
            elif link["id"] not in links:

                def endpoint(item_id):
                    other = book._get(tx, item_id)
                    return {
                        "id": item_id,
                        "name": other["name"],
                        "layer_id": other.get("layer", item_id),
                    }

                links[link["id"]] = {
                    "id": link["id"],
                    "source": endpoint(src),
                    "target": endpoint(dst),
                    "relation": link["tips"],
                }
    for item in items[1:]:
        item["downstream_count"] = len(graph.reverse[item["id"]])
    children = tx.read("layer", project_id=book.pid, filters={"father": layer_id})
    portals = {
        r["id"]: {"id": r["id"], "name": r["name"], "layer_id": r["id"], "child": True}
        for r in children
    }
    for link in links.values():
        for side in ("source", "target"):
            ref = link[side]
            if ref["id"] not in seen:
                portals.setdefault(ref["id"], ref)
    layout = None
    if KIND in api.table_specs(tx.connection):
        layout = tx.read(KIND, project_id=book.pid, id=layer_id)
    state = {
        "layer": items[0],
        "portals": list(portals.values()),
        "layout": layout["positions"] if layout else {},
        "revision": layout["revision"] if layout else 0,
        "objects": items[1:],
        "notes": notes,
        "links": list(links.values()),
        "cursor": api.change_cursor(tx.connection),
    }
    state["references"] = read_diagram(book, tx, state)
    return state


class Canvas:
    def __init__(self, book: Notebook):
        self.book = book

    def _update(self, layer_id, expected_revision, item_id, point):
        book = self.book
        with closing(api.open_database(book.path)) as db:
            if KIND not in api.table_specs(db):
                api.register_tables(db, TABLE)
        with book._session(write=True) as tx:
            state = _page(book, layer_id, tx)
            rev = state["revision"]
            if expected_revision is not None and rev != expected_revision:
                raise ValueError("画布布局已变化，请刷新后重试")
            positions = {}
            if item_id is not None:
                members = {
                    r["id"] for group in ("objects", "notes", "portals") for r in state[group]
                }
                if item_id not in members and item_id != layer_id:
                    raise ValueError("当前画布中没有这个编号")
                positions = {**state["layout"], str(item_id): point}
            if positions != state["layout"]:
                payload = {"positions": positions, "revision": rev + 1}
                if rev:
                    tx.update(KIND, layer_id, payload, project_id=book.pid)
                else:
                    tx.create(KIND, {"id": layer_id, **payload}, project_id=book.pid)
                rev += 1
            return {"revision": rev, "layout": positions}

    def canvas_move(
        self, layer_id: int, item_id: int, x: float, y: float, expected_revision: int | None = None
    ) -> dict[str, Any]:
        """移动画布卡片左上角到世界坐标 (x,y)，可为负数。建议用截图中的 revision 避免覆盖。保持正文和导出顺序。"""
        if not all(math.isfinite(i) and abs(i) <= 10_000_000 for i in (x, y)):
            raise ValueError("坐标需要是绝对值不超过一千万的有限实数")
        return self._update(layer_id, expected_revision, item_id, {"x": x, "y": y})

    def reset_layout(self, layer_id: int, expected_revision: int) -> dict[str, Any]:
        return self._update(layer_id, expected_revision, None, None)
