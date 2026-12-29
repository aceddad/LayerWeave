"""Read-only public operations. Data creation and editing use the normal save interfaces."""

from layerweave.support.api import Loader, read_record, read_snapshot

from .graph import from_bindings
from .layout import check_layout, layout_diagram
from .parser import FORMAT, _positive, parse_diagram
from .resolver import resolve_diagram


def _present(graph, layout, sizes, compact):
    if not compact:
        return layout_diagram(graph, layout=layout, sizes=sizes)
    check_layout(layout)
    if layout != "auto":
        graph["layout"] = layout
    graph.pop("source", None)
    return graph


def _stored(connection, project_id, object_id):
    _positive(project_id, "project_id")
    _positive(object_id, "object_id")
    row = read_record(connection, "object", project_id=project_id, id=object_id)
    if row is None:
        raise ValueError(f"找不到编排对象 {project_id}#{object_id}")
    config = Loader().load(row["config_ref"], "object")
    if "objects/data.toml" not in config["_lineage"]:
        raise ValueError("object_id 需要指向 Data 或其派生对象")
    info = row["information"]
    data = info.get("data") if isinstance(info, dict) else None
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError(f"information.data.format 需要 {FORMAT}")
    if not isinstance(data.get("source"), str):
        raise ValueError("information.data.source 需要关系图文本")
    return data


def read_diagram(connection=None, project_id=None, object_id=None, *, source=None,
                 layout="auto", sizes=None, compact=False):
    """Preview source without a database, resolve live names, or read a saved Data diagram."""
    if (source is None) == (object_id is None):
        raise ValueError("请选择 source 或 object_id 其中一项")
    if connection is None:
        if object_id is not None:
            raise ValueError("读取 Data 对象需要 database 和 project_id")
        graph = parse_diagram(source, project_id=project_id)
    else:
        with read_snapshot(connection):
            if object_id is not None:
                data = _stored(connection, project_id, object_id)
                source = data["source"]
                if layout == "auto":
                    layout = data.get("layout", "auto")
            graph = resolve_diagram(connection, parse_diagram(source, project_id=project_id))
    graph["origin"] = "source" if object_id is None else "data"
    if object_id is not None:
        graph["diagram"] = {"project_id": project_id, "id": object_id}
    return _present(graph, layout, sizes, compact)


def generate_diagram(connection, project_id, id, *, direction="outgoing", max_depth=3,
                     max_nodes=100, max_edges=300, relations=None, layout="auto",
                     sizes=None, compact=False):
    """Generate a bounded graph from native binds. Never interpret the contents of a node."""
    check_layout(layout)
    with read_snapshot(connection):
        graph = from_bindings(connection, project_id, id, direction=direction, max_depth=max_depth,
                              max_nodes=max_nodes, max_edges=max_edges, relations=relations,
                              layout=layout, compact=compact)
    graph["origin"] = "bind"
    return _present(graph, layout, sizes, compact)
