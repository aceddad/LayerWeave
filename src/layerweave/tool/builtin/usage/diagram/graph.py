"""Read native binds in direction-preserving breadth-first order."""

from collections import deque
import json

from layerweave.support.api import read_bindings

from .parser import _key, _positive
from .resolver import _entity


def _endpoint(edge, side):
    return tuple(edge[f"{side}_{field}"] for field in ("kind", "project_id", "id"))


def _source(nodes, edges, layout):
    # Titles are looked up again on read. Do not freeze a stale name in a display override.
    lines = ["flowchart LR" if layout == "right" else "flowchart TD"]
    lines.extend(n["key"] for n in nodes)
    for edge in edges:
        label = json.dumps(edge["relation"], ensure_ascii=False)
        lines.append(f'{edge["source"]} -->|{label}| {edge["target"]}')
    return "\n".join(lines)


def from_bindings(connection, project_id, id, *, direction, max_depth, max_nodes, max_edges,
                  relations, layout, compact):
    _positive(project_id, "project_id")
    _positive(id, "id")
    if direction not in ("both", "outgoing", "incoming"):
        raise ValueError("direction 可选 outgoing、incoming、both")
    for key, value, low in (("max_depth", max_depth, 0), ("max_nodes", max_nodes, 1),
                            ("max_edges", max_edges, 1)):
        if type(value) is not int or value < low:
            raise ValueError(f"{key} 需要不小于 {low} 的整数")
    if relations is not None and (not isinstance(relations, (list, tuple))
                                  or not all(isinstance(r, str) for r in relations)):
        raise ValueError("relations 需要关系名称列表")
    allowed = None if relations is None else set(relations)
    issues = []
    start = _entity(connection, project_id, id, issues)
    if start["status"] != "found":
        raise ValueError(f"找不到起点 {start['key']}，请指定项目中的层或对象")
    root = start["kind"], project_id, id
    nodes = {root: {**start, "depth": 0}}
    edges = {}
    reasons = set()
    directions = ("outgoing", "incoming") if direction == "both" else (direction,)
    # Queue each direction separately. In A -> B <- C, A does not depend on C.
    pending = deque((root, side, 0) for side in directions)
    seen = {(root, side) for side in directions}
    while pending:
        current, side, depth = pending.popleft()
        if depth >= max_depth:
            continue
        for edge in read_bindings(connection, *current, direction=side):
            if allowed is not None and edge["tips"] not in allowed:
                continue
            if edge["id"] not in edges and len(edges) >= max_edges:
                reasons.add("max_edges")
                pending.clear()
                break
            a, b = _endpoint(edge, "source"), _endpoint(edge, "target")
            other = b if side == "outgoing" else a
            if other not in nodes:
                if len(nodes) >= max_nodes:
                    reasons.add("max_nodes")
                    continue
                kind, owner, number = other
                if kind not in ("object", "layer") or any(type(i) is not int or i < 1 for i in (owner, number)):
                    issues.append({"code": "invalid_endpoint", "bind_id": edge["id"],
                                   "message": "关联端点需要有效的层或对象身份，已跳过此线"})
                    continue
                node = _entity(connection, owner, number, issues, kind)
                nodes[other] = {**node, "depth": depth + 1}
            edges[edge["id"]] = {"source": nodes[a]["key"], "target": nodes[b]["key"],
                                 "relation": edge["tips"], "bind_id": edge["id"]}
            if (other, side) not in seen and nodes[other]["status"] == "found":
                seen.add((other, side))
                pending.append((other, side, depth + 1))
    result = {"nodes": list(nodes.values()), "edges": list(edges.values()), "issues": issues,
              "truncated": bool(reasons), "truncation_reasons": sorted(reasons),
              "layout": "down" if layout == "auto" else layout}
    if not compact:
        # A missing typed endpoint cannot be expressed by an untyped #id without ambiguity.
        result["source"] = None if issues else _source(result["nodes"], result["edges"], layout)
    return result
