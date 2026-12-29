"""Resolve references in one snapshot. Neither sketch edges nor titles update the database."""

from layerweave.support.api import read_record, read_snapshot

from .parser import _key, _positive, parse_diagram


def _lookup(connection, project_id, number, kind=None):
    """An untyped reference searches only the two built-in members, never tool tables."""
    for candidate in (kind,) if kind else ("layer", "object"):
        row = read_record(connection, candidate, project_id=project_id, id=number)
        if row is not None:
            return candidate, row
    return kind, None


def _entity(connection, owner, number, issues, kind=None):
    key = _key(owner, number)
    kind, row = _lookup(connection, owner, number, kind)
    node = {"key": key, "project_id": owner, "kind": kind, "id": number}
    if row is None:
        # An invalid typed endpoint can share its number with a valid entity of another kind.
        if kind:
            node["key"] = kind + ":" + key
        issues.append({"code": "missing_reference", "key": node["key"], "kind": kind,
                       "message": f"找不到 {kind or '层或对象'} {key}"})
        return {**node, "title": key, "status": "missing"}
    return {**node, "title": row["name"] or key, "status": "found",
            "name": row["name"], "config_ref": row["config_ref"]}


def resolve_diagram(connection, graph, *, project_id=None):
    """Resolve a parse result or source text. Keep the original diagram reusable."""
    if isinstance(graph, str):
        graph = parse_diagram(graph, project_id=project_id)
    elif not isinstance(graph, dict) or "nodes" not in graph or "source" not in graph:
        raise ValueError("请提供 source 文本或 parse_diagram 的返回值")
    elif project_id is not None:
        _positive(project_id, "project_id")
        # Parsing with the owner coalesces #7 and 1#7, including explicit labels.
        graph = parse_diagram(graph["source"], project_id=project_id)
    nodes, issues = [], []
    with read_snapshot(connection):
        for card in graph["nodes"]:
            if card["kind"] == "sketch":
                nodes.append(dict(card))
                continue
            if card["project_id"] is None:
                raise ValueError(f"{card['key']} 需要 project_id，或使用 项目号#编号")
            node = _entity(connection, card["project_id"], card["id"], issues)
            if "label" in card:
                node.update(title=card["label"], label=card["label"])
            nodes.append(node)
    return {**graph, "nodes": nodes, "edges": [dict(e) for e in graph["edges"]], "issues": issues}
