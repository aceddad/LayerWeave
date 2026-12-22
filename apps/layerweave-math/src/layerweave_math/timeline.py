"""Named research checkpoints and repeatable, causally attributed comparisons."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any, Literal

from layerweave.support import api

from .research import (
    CHECKPOINT,
    REVIEW,
    Evidence,
    Origins,
    archive,
    digest,
    identity,
    routes,
    setup,
    tool_rows,
)


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def freeze(book, tx):
    graph = Evidence.read(book, tx)
    layers = {layer["id"]: layer["father"] for layer in tx.read("layer", project_id=book.pid)}
    notes = defaultdict(list)
    targets = {
        e["source_id"]: e["target_id"]
        for e in tx.read("bind", filters={"source_project_id": book.pid, "tips": "annotates"})
    }
    for r in tx.read("object", project_id=book.pid, filters={"layer": book.notes}):
        k = r["id"]
        seen = set()
        while k in targets and k not in seen:
            seen.add(k)
            k = targets[k]
        notes[k].append((r["id"], digest(r["information"])))
    items = {}
    for i, r in graph.rows.items():
        info = r["information"]
        status = graph.assess(i)
        layer = r["layer"]
        path = []
        while layer is not None and layer not in path:
            path.append(layer)
            layer = layers.get(layer)
        items[str(i)] = {
            **identity(r),
            "scope": path,
            "status": status["status"],
            "manual": status["manual_status"],
            "source": graph.own[i][0],
            "context": graph.own[i][2],
            "archive": archive(info),
            "refs": [list(x) for x in graph.adj.get(i, ())],
            "notes": digest(sorted(notes[i])),
            "receipt": graph.history[i][-1]["record_id"] if graph.history[i] else None,
            "review": graph.review_log[i][-1]["id"] if graph.review_log[i] else None,
            "snapshot": graph.snapshot(i)["snapshot"],
            "touched": graph.origins.last_change.get(i, 0),
            "restored": status["restored"],
            "tags": info["tags"],
        }
    return {
        "cursor": api.change_cursor(tx.connection),
        "clock": timestamp(),
        "name": "当前工作簿",
        "payload": items,
        "id": None,
    }


def overview(row):
    return {k: row[k] for k in ("id", "name", "clock", "cursor")} | {
        "object_count": len(row["payload"])
    }


def label(row):
    return {k: row[k] for k in ("id", "name", "kind", "layer_id", "stable_id", "namespace")}


def paths_to(i, before, after, roots, old_graph, new_graph):
    # Never cross from an old edge to a new edge halfway along a path.
    found = routes(i, new_graph, roots) if i in after else {}
    for p in found.values():
        p["graph"] = "after"
    if i in before:
        for target, route in routes(i, old_graph, roots).items():
            if target not in found or len(route["nodes"]) < len(found[target]["nodes"]):
                found[target] = {**route, "graph": "before"}
    for route in found.values():
        lookup = before if route["graph"] == "before" else after
        route["labels"] = [lookup[j]["name"] for j in route["nodes"]]
    return sorted(found.values(), key=lambda r: (len(r["nodes"]), r["root_id"]))


def checked_endpoint(book, tx, start, finish):
    """Validate old round-trip hints without rewriting recorded observations.

    0.5.1 included edges to annotations in touched. A later valid or invalid
    change must not mask a genuine edit and restoration in the same window.
    """
    a, b = start["payload"], finish["payload"]
    candidates = {
        k
        for k in a.keys() & b.keys()
        if b[k]["touched"] > start["cursor"] and a[k]["snapshot"] == b[k]["snapshot"]
    }
    if not candidates:
        return finish
    members = {int(k) for k in a.keys() | b.keys()}
    window = Origins(book, tx, members, after_cursor=start["cursor"], until_cursor=finish["cursor"])
    payload = dict(b)
    for k in candidates:
        payload[k] = {**b[k], "touched": window.last_change.get(int(k), 0)}
    return {**finish, "payload": payload}


def compare(start, finish, layer_id, offset, limit):
    before = {int(k): v for k, v in start["payload"].items()}
    after = {int(k): v for k, v in finish["payload"].items()}
    scope = set(before) | set(after)
    if layer_id is not None:
        scope = {
            i
            for i in scope
            if layer_id in before.get(i, {}).get("scope", [])
            or layer_id in after.get(i, {}).get("scope", [])
        }
    old_graph = {i: r["refs"] for i, r in before.items()}
    new_graph = {i: r["refs"] for i, r in after.items()}
    fields = {}
    kinds = {}
    roots = set()
    for i in sorted(set(before) | set(after)):
        a, b = before.get(i), after.get(i)
        if not a or not b:
            kinds[i] = "added" if b else "removed"
            fields[i] = [kinds[i]]
            roots.add(i)
            continue
        delta = [
            key
            for key in (
                "source",
                "kind",
                "context",
                "archive",
                "refs",
                "receipt",
                "review",
                "notes",
                "name",
                "scope",
                "tags",
                "stable_id",
                "namespace",
            )
            if a[key] != b[key]
        ]
        proof_change = bool(
            set(delta) & {"source", "kind", "context", "archive", "refs", "receipt"}
        )
        returned = (b["restored"] and not a["restored"] and proof_change) or (
            b["touched"] > start["cursor"] and b["snapshot"] == a["snapshot"] and not proof_change
        )
        if proof_change or returned:
            kinds[i] = "restored" if returned else "changed"
            roots.add(i)
        elif delta:
            kinds[i] = "changed"
        fields[i] = delta or (["restored"] if returned else [])
    # A source can change and be restored between two snapshots. Show its
    # dependents as restored too, even though both endpoint hashes match.
    reverse = defaultdict(set)
    for graph in (new_graph, old_graph):
        for node, targets in graph.items():
            for j, _ in targets:
                reverse[j].add(node)
    recovered = set(i for i in roots if kinds[i] == "restored")
    queue = list(recovered)
    for i in queue:
        for j in reverse[i] - recovered:
            recovered.add(j)
            queue.append(j)
    rows = []
    affected = defaultdict(list)
    for i in sorted(scope):
        a, b = before.get(i), after.get(i)
        direct = kinds.get(i)
        # The same decision can expire when an upstream archive changes.
        # Its effective status affects inclusion, never the set of direct roots.
        changed = (
            a
            and b
            and (
                a["snapshot"] != b["snapshot"]
                or a["status"] != b["status"]
                or a["manual"] != b["manual"]
            )
        )
        if not direct and not changed and i not in recovered:
            continue
        paths = paths_to(i, before, after, roots, old_graph, new_graph) if roots else []
        if not direct and not changed and not paths:
            continue
        if not direct:
            direct = (
                "restored"
                if (
                    not changed
                    or (a["status"] == "stale" and b["status"] != "stale")
                    or (a["manual"] == "pending" and b["manual"] in {"confirmed", "waived"})
                )
                and any(kinds[p["root_id"]] == "restored" for p in paths)
                else "impacted"
            )
        for path in paths:
            affected[path["root_id"]].append(i)
        row = {
            **label(b or a),
            "change": direct,
            "fields": fields[i],
            "before": a["status"] if a else None,
            "after": b["status"] if b else None,
            "before_review": a["manual"] if a else None,
            "after_review": b["manual"] if b else None,
            "paths": paths,
        }
        if "refs" in fields[i]:
            prior = {tuple(p) for p in a["refs"]}
            current = {tuple(p) for p in b["refs"]}
            row["relations"] = {
                "added": sorted(current - prior),
                "removed": sorted(prior - current),
            }
        rows.append(row)
    ordered = sorted(rows, key=lambda r: (r["id"] not in roots, r["id"]))
    totals = Counter(r["change"] for r in rows)
    return {
        "since": overview(start),
        "until": overview(finish),
        "total": len(rows),
        "counts": {k: totals[k] for k in ("added", "changed", "removed", "restored", "impacted")},
        "roots": [
            {**label(after.get(i) or before[i]), "change": kinds[i], "count": len(v), "ids": v}
            for i, v in sorted(affected.items())
        ],
        "items": ordered[offset : offset + limit],
        "next_offset": offset + limit if offset + limit < len(rows) else None,
    }


class Timeline:
    def __init__(self, book):
        self.book = book

    def save_research_snapshot(
        self, name: str, expected_cursor: int | None = None
    ) -> dict[str, Any]:
        """保存全库的命名比较点，记录摘要、对象编号和依赖，不修改正文或核验结论。"""
        if not name.strip():
            raise ValueError("请填写快照名称")
        setup(self.book, CHECKPOINT)
        with self.book._session(write=True) as tx:
            if expected_cursor is not None and api.change_cursor(tx.connection) != expected_cursor:
                raise ValueError("工作簿已变化，请重新查看后保存")
            point = freeze(self.book, tx)
            point.pop("id")
            point["name"] = name.strip()
            return overview(tx.create(CHECKPOINT, point, project_id=self.book.pid))

    def list_research_snapshots(self) -> dict[str, Any]:
        """按新到旧列出已保存的快照和工作簿游标。"""
        with self.book._session() as tx:
            rows = tool_rows(self.book, tx, CHECKPOINT)
            return {
                "snapshots": [
                    overview(r) for r in sorted(rows, key=lambda r: r["id"], reverse=True)
                ],
                "cursor": api.change_cursor(tx.connection),
            }

    def research_diff(
        self,
        since_id: int | None = None,
        until_id: int | None = None,
        layer_id: int | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> dict[str, Any]:
        """默认比较最近快照与现在。可指定两个快照和递归层范围。按源分组，返回新增、变化、恢复、移除和受影响对象及最短路径。人工状态变化单独比较，见 before_review 和 after_review。restored 只说明恢复至期初或原始依据，after=stale 仍需复核。"""
        if not 1 <= limit <= 500 or offset < 0:
            raise ValueError("limit 为 1 到 500，offset 不能为负")
        with self.book._session() as tx:
            points = {r["id"]: r for r in tool_rows(self.book, tx, CHECKPOINT)}
            if since_id is None:
                since_id = max(
                    (k for k in points if until_id is None or k < until_id), default=None
                )
            if since_id not in points or (until_id is not None and until_id not in points):
                raise ValueError("快照不存在，请先保存或选择有效快照")
            if until_id is not None and until_id <= since_id:
                raise ValueError("结束快照必须晚于起始快照")
            if layer_id is not None:
                self.book._get(tx, layer_id, "layer")
            end = points[until_id] if until_id is not None else freeze(self.book, tx)
            if until_id is not None:
                end = checked_endpoint(self.book, tx, points[since_id], end)
            return compare(points[since_id], end, layer_id, offset, limit)

    def set_review(
        self,
        item_id: int,
        expected_review_token: str,
        decision: Literal["confirmed", "waived", "pending"],
        note: str,
    ) -> dict[str, Any]:
        """仅按用户明确的人工决定登记确认、豁免或重新待办，不改变 Lean 结果。先取 verification_status 的 review_token，须填写理由。"""
        if decision not in ("confirmed", "waived", "pending") or not note.strip():
            raise ValueError("请选择复核决定，并说明理由")
        setup(self.book, REVIEW)
        with self.book._session(write=True) as tx:
            graph = Evidence(self.book, tx)
            state = graph.describe(item_id)
            if state["review_token"] != expected_review_token:
                raise ValueError("对象、依赖或复核记录已变化，请重新打开核验记录")
            review = {
                "snapshot": state["snapshot"],
                "basis": state["review_basis"],
                "receipt_id": state["latest"]["record_id"] if state["latest"] else None,
                "decision": decision,
                "note": note.strip(),
                "recorded_at": timestamp(),
            }
            record = tx.create(
                REVIEW, {"item_id": item_id, "review": review}, project_id=self.book.pid
            )
            return {"item_id": item_id, "id": record["id"], **review}
