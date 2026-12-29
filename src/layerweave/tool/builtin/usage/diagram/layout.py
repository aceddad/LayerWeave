"""Compute board rectangles and orthogonal routes without rendering or mutating inputs."""

from collections import defaultdict
from heapq import heappop, heappush
from math import ceil

from ._layered import TooManyBends, draw


def check_layout(layout):
    if layout not in ("auto", "down", "right", "list"):
        raise ValueError("layout 可选 auto、down、right、list")


def _list(nodes, edges):
    # Assign separate endpoint ports, reusing a side lane after its last endpoint.
    ports = defaultdict(list)
    for edge in edges:
        for side in ("source", "target"):
            ports[edge[side]].append((edge, side))
    top = 0
    for node in nodes:
        ends = ports[node["key"]]
        node["height"] = max(node["height"], (len(ends) + 1) * 16)
        node["y"] = top
        for j, (edge, side) in enumerate(ends, 1):
            edge[side + "_y"] = top + j * node["height"] / (len(ends) + 1)
        top += node["height"] + 20
    active, free = [], []
    lanes = 0
    for edge in sorted(edges, key=lambda e: min(e["source_y"], e["target_y"])):
        lo, hi = sorted((edge["source_y"], edge["target_y"]))
        while active and active[0][0] < lo:
            heappush(free, heappop(active)[1])
        if free:
            lane = heappop(free)
        else:
            lane = lanes
            lanes += 1
        heappush(active, (hi, lane))
        edge["lane"] = lane
    gutter = lanes * 24 + (20 if lanes else 0)
    for edge in edges:
        x = gutter - 32 - edge.pop("lane") * 24
        y, end = edge.pop("source_y"), edge.pop("target_y")
        edge["points"] = [[gutter, y], [x, y], [x, end], [gutter, end]]
    for node in nodes:
        node["x"] = gutter
    return {"width": gutter + max(node["width"] for node in nodes), "height": top - 20}


def layout_diagram(graph, *, layout="auto", sizes=None):
    """sizes maps node keys to minimum width/height. Actual sizes include room for ports."""
    check_layout(layout)
    if layout == "auto":
        layout = graph.get("layout", "down")
    sizes = {} if sizes is None else sizes
    if not isinstance(sizes, dict):
        raise ValueError("sizes 需要按节点 key 提供尺寸字典")
    nodes = [dict(node) for node in graph["nodes"]]
    edges = [dict(edge) for edge in graph["edges"]]
    result = {**graph, "layout": layout, "nodes": nodes, "edges": edges}
    result.pop("fallback", None)
    if not nodes:
        return {**result, "width": 0, "height": 0}
    for node in nodes:
        size = sizes.get(node["key"], {})
        if not isinstance(size, dict):
            raise ValueError("每个节点尺寸需要 width、height 字典")
        for field, default in (("width", 240), ("height", 80)):
            value = size.get(field, node.get(field, default))
            if type(value) not in (int, float) or not 0 < value <= 10_000_000:
                raise ValueError(f"{node['key']} 的 {field} 需要 0 到一千万之间的正数")
            # A browser can report fractional minimums. Keep all ports on the same half-pixel grid.
            node[field] = ceil(value)
    if layout != "list":
        try:
            result.update(draw(nodes, edges, right=layout == "right"))
            return result
        except TooManyBends:
            result.update(layout="list", fallback="跨层连线过多，已切换列表")
    result.update(_list(nodes, edges))
    result.pop("dense", None)
    return result
