"""Layer-local reference drawings. Arrows point from the referrer to its target."""

from __future__ import annotations

from collections import defaultdict
from contextlib import closing
from heapq import heappop, heappush
import json
import re
from typing import Any, Literal

from layerweave.support import api

from .layered import draw, TooManyBends

from .research import Evidence, edge_key

Direction = Literal["both", "incoming", "outgoing"]
Layout = Literal["auto", "down", "right", "list"]


KIND = "math_references"
SPEC = {
    KIND: {
        "id_source": "provided",
        "fields": {
            "source": {"type": "TEXT", "default": ""},
            "revision": {"type": "INTEGER", "default": 0},
        },
        "logical_references": [{"fields": ["project_id", "id"], "kind": "layer"}],
        "exchange": {"on_copy": "skip"},
    }
}

# The first seven slots are distinct hues. Later sets also use a dash pattern.
PALETTE = ["#D83F46", "#DB681B", "#A98004", "#21844C", "#07878E", "#3065DC", "#8847CD"]
DASH = ["", "10 4", "3 4", "12 4 3 4", "8 3 2 3 2 3"]
NODE = re.compile(
    r'(?P<id>#[1-9][0-9]*|[^\W\d][\w-]*?)(?:\s*\[\s*+(?P<title>"(?:[^"\\]|\\.)*"|[^\]"\n]*+)\s*\])?(?=\s*(?:-->|$))'
)
LABEL = re.compile(r'\s*\|\s*+("(?:[^"\\]|\\.)*"|[^|\n]*+)\s*\|')
REAL = re.compile(r"(?:[nN]|#)([1-9][0-9]*)$")


def assemble(state):
    nodes = {}

    def add(entry, kind):
        i = entry["id"]
        title = entry["name"]
        if kind == "annotation":
            title = (
                ("回复" if entry["target_id"] in note_ids else "批注")
                + " · #"
                + str(entry["target_id"])
                + (f" · 第 {entry['anchor']['line_start']} 行" if entry.get("anchor") else "")
            )
        nodes[i] = {"id": i, "symbol": f"n{i}", "title": title, "kind": kind}

    note_ids = {n["id"] for n in state["notes"]}
    for o in state["objects"]:
        add(o, o["kind"])
    for other in state["portals"]:
        add(other, "portal")
    for n in state["notes"]:
        add(n, "annotation")
    arcs = [(e["source"]["id"], e["target"]["id"], e["relation"]) for e in state["links"]]
    arcs.extend(
        (n["id"], n["target_id"], "回复" if n["target_id"] in note_ids else "批注")
        for n in state["notes"]
    )
    layer = state["layer"]
    arcs.extend((layer["id"], c["id"], "包含") for c in state["portals"] if c.get("child"))
    if not nodes or any(layer["id"] in (a, b) for a, b, _ in arcs):
        add(layer, "layer")
    return nodes, arcs


def automatic(nodes, arcs):
    """Place referrers before targets, keeping the original order as a tie-breaker.
    Break ordinary cycles deterministically without discarding or reversing an arrow.
    """
    incoming = {i: 0 for i in nodes}
    outgoing = {i: [] for i in nodes}
    for a, b, _ in arcs:
        # Notes point to their targets but should not push the proof below its commentary.
        if a != b and nodes[a]["kind"] != "annotation":
            incoming[b] += 1
            outgoing[a].append(b)
    rank = {i: k for k, i in enumerate(nodes)}
    queue = []
    for i in nodes:
        heappush(queue, (incoming[i], rank[i], i))
    order = []
    while queue:
        count, _, i = heappop(queue)
        if incoming.get(i) != count:
            continue
        del incoming[i]
        order.append(nodes[i])
        for j in outgoing[i]:
            if j in incoming:
                incoming[j] -= 1
                heappush(queue, (incoming[j], rank[j], j))
    return order


def source_for(cards, arcs):
    def q(s):
        return (
            json.dumps(s, ensure_ascii=False)
            .replace("\u2028", r"\u2028")
            .replace("\u2029", r"\u2029")
        )

    rows = ["flowchart TD"]
    rows.extend(f"n{n['id']}[{q(n['title'])}]" for n in cards)
    rows.extend(f"n{a} -->|{q(label)}| n{b}" for a, b, label in arcs)
    return "\n".join(rows)


def parse(source, available):
    """A small inert flowchart subset. No HTML, directives, file access or eval."""
    if len(source) > 250_000:
        raise ValueError("编排文本超过 250000 字符")
    cards = {}
    edges = []
    symbols = {}
    named = {}
    for number, raw in enumerate(source.split("\n"), 1):
        if len(raw) > 4096:
            raise ValueError(f"第 {number} 行过长，请拆分为多行")
        row = raw.strip()
        if (
            not row
            or row.startswith("%%")
            or row
            in {"flowchart TD", "graph TD", "flowchart TB", "graph TB", "flowchart LR", "graph LR"}
        ):
            continue

        def fail(msg):
            raise ValueError(f"第 {number} 行：{msg}")

        def label(s):
            s = s.strip()
            if s.startswith('"'):
                try:
                    s = json.loads(s)
                except ValueError:
                    fail("引号内的文字格式不正确")
            if not s.strip() or any(0xD800 <= ord(ch) <= 0xDFFF for ch in s):
                fail("名称或关系不能为空或包含无效字符")
            return s.strip()

        last = None
        relation = "引用"
        while row:
            match = NODE.match(row)
            if not match:
                fail("请使用 A[名称] -->|引用| B[名称] 或 n6 --> n4")
            symbol, decl = match["id"], match["title"]
            m = REAL.fullmatch(symbol)
            if m:
                if len(m[1]) > 16:
                    fail("编号过长")
                node = int(m[1])
                if node not in available:
                    fail(f"本层找不到 #{node}，请使用可见编号或字母别名")
            else:
                node = symbols.setdefault(symbol, -len(symbols) - 1)
            if node not in cards:
                cards[node] = (
                    dict(available[node])
                    if m
                    else {"id": node, "symbol": symbol, "title": symbol, "kind": "sketch"}
                )
            if decl is not None:
                title = label(decl)
                if node in named and named[node] != title:
                    fail("同一节点给出了不同名称")
                named[node] = title
                cards[node]["title"] = title
            if last is not None:
                edges.append((last, node, relation))
            if len(cards) > 800 or len(edges) > 2400:
                fail("单份自定义图最多 800 个节点和 2400 条箭头")
            row = row[match.end() :].strip()
            if not row:
                break
            if not row.startswith("-->"):
                fail("缺少 -->")
            row = row[3:].lstrip()
            token = LABEL.match(row)
            if token:
                relation = label(token[1])
                row = row[token.end() :].lstrip()
            else:
                relation = "引用"
            if not row:
                fail("箭头后缺少目标")
            last = node
    if not cards:
        raise ValueError("请至少放置一个节点")
    return list(cards.values()), edges


def _color(edges):
    active = []
    free = []
    peak = 0
    for edge in sorted(edges, key=lambda e: (e["lo"], e["hi"] != e["lo"], -e["hi"], e["id"])):
        # Endpoints at the same row have separate ports (upper, loop, lower).
        # A loop in the row must coexist with other loops in that row.
        start = edge["lo"] * 2 + (edge["lo"] != edge["hi"])
        while active and active[0][0] <= start:
            _, slot = heappop(active)
            heappush(free, slot)
        if free:
            slot = heappop(free)
        else:
            slot = peak
            peak += 1
        heappush(active, (edge["hi"] * 2 + (edge["lo"] == edge["hi"]), slot))
        edge.update(slot=slot, color=PALETTE[slot % 7], dash=DASH[(slot // 7) % len(DASH)])
    return peak


def _list(cards, arcs, link_ids=None):
    """Color ordered intervals, then allocate separate, equally spaced line ports."""
    rank = {n["id"]: i for i, n in enumerate(cards)}
    ports = {i: [] for i in rank}
    edges = []
    for j, (a, b, label) in enumerate(arcs):
        lo, hi = sorted((rank[a], rank[b]))
        edges.append(dict(id=j + 1, source=a, target=b, relation=label, lo=lo, hi=hi))
    _attach_ids(edges, link_ids)
    peak = _color(edges)
    for edge in edges:
        slot = edge["slot"]
        for own, other, which in (
            (edge["source"], edge["target"], "sy"),
            (edge["target"], edge["source"], "ty"),
        ):
            # Closest lane meets the upper half first. Reverse for the lower half.
            diff = rank[other] - rank[own]
            key = (0, -slot) if diff < 0 else (2, slot) if diff > 0 else (1, slot)
            ports[own].append((key, edge["id"], which))
    spacing = 24
    gutter = 130 + max(0, peak - 1) * spacing if peak else 0
    y = 0
    for card in cards:
        hits = sorted(ports[card["id"]])
        h = max(84, 32 * len(hits) + 18)
        card.update(x=gutter, y=y, w=456, h=h)
        for k, (_, j, which) in enumerate(hits):
            edges[j - 1][which] = y + h / 2 + (k - (len(hits) - 1) / 2) * 32
        y += h + 20
    edges.sort(key=lambda e: (min(e["sy"], e["ty"]), e["slot"]))
    for j, e in enumerate(edges, 1):
        e["id"] = j
        e["x"] = e["slot"] * spacing + 8
        e.pop("lo")
        e.pop("hi")
    return {"nodes": cards, "edges": edges, "lanes": peak, "width": gutter + 456, "height": y - 20}


def _attach_ids(edges, link_ids):
    if link_ids is not None:
        for edge, link_id in zip(edges, link_ids, strict=True):
            if link_id is not None:
                edge["link_id"] = link_id


def _arrange(cards, arcs, source, layout, neighborhood, link_ids=None):
    if layout == "auto":
        layout = (
            "right" if re.search(r"(?m)^[ \t]*(?:flowchart|graph) LR[ \t\r]*$", source) else "down"
        )
    if layout not in ("down", "right", "list"):
        raise ValueError("未知引用图布局")
    if neighborhood is not None:
        if not any(n["id"] == neighborhood for n in cards):
            raise ValueError("引用图中没有这个节点")
        if link_ids is not None:
            link_ids = [i for i, arc in zip(link_ids, arcs, strict=True) if neighborhood in arc[:2]]
        arcs = [(a, b, label) for a, b, label in arcs if neighborhood in (a, b)]
        visible = {neighborhood} | {i for a, b, _ in arcs for i in (a, b)}
        cards = [n for n in cards if n["id"] in visible]
    meta = dict(source=source, layout=layout, neighborhood=neighborhood)
    if not cards:
        return {
            **meta,
            "width": 1,
            "height": 1,
            "nodes": [],
            "edges": [],
            "lanes": 0,
            "dense": False,
        }
    if layout != "list":
        edges = [
            dict(id=j, source=a, target=b, relation=label)
            for j, (a, b, label) in enumerate(arcs, 1)
        ]
        try:
            _attach_ids(edges, link_ids)
            dims = draw(cards, edges, right=layout == "right")
        except TooManyBends:
            meta.update(layout="list", fallback="跨层连线过多，已切换列表")
        else:
            lanes = _color(edges)
            for e in edges:
                del e["lo"], e["hi"]
            return {**meta, **dims, "nodes": cards, "edges": edges, "lanes": lanes}
    return {**meta, **_list(cards, arcs, link_ids)}


def _walk(arcs, focus, direction, depth):
    """Run two independent BFS passes. Never turn around at a shared premise."""
    steps = {focus: 0}
    used = set()
    for side in (0, 1):
        if direction == ("incoming" if side == 0 else "outgoing"):
            continue
        adj = defaultdict(list)
        for index, arc in enumerate(arcs):
            adj[arc[side]].append((arc[1 - side], index))
        seen = {focus}
        layer = [focus]
        for distance in range(1, depth + 1):
            following = []
            for i in layer:
                for j, index in adj[i]:
                    used.add(index)
                    if j not in seen:
                        seen.add(j)
                        following.append(j)
                        steps[j] = min(steps.get(j, distance), distance)
            layer = following
            if not layer:
                break
    return steps, [arc for k, arc in enumerate(arcs) if k in used]


def _decorate(book, tx, state, current):
    """Local layout keeps native bind identities separate from visual sequence numbers."""
    graph = Evidence.read(book, tx)
    layers = {layer["id"]: layer["name"] for layer in tx.read("layer", project_id=book.pid)}
    for n in current["nodes"]:
        i = n["id"]
        if i <= 0:
            continue
        lid = (
            graph.rows[i]["layer"]
            if i in graph.rows
            else (i if i in layers else state["layer"]["id"])
        )
        n.update(layer_id=lid, layer_name=layers.get(lid, ""))
        if i in graph.rows:
            n["status"] = graph.state(i)
    current.update(
        available_relations=sorted({e["relation"] for e in current["edges"]}),
        relations=None,
        direction="both",
        depth=1,
        max_nodes=None,
        hidden_nodes=0,
        truncated=False,
        total_nodes=len(current["nodes"]),
    )
    return current


def _query(book, tx, current, layout, neighborhood, relations, direction, depth, max_nodes):
    if not 1 <= depth <= 3 or direction not in ("both", "outgoing", "incoming"):
        raise ValueError("请选择一至三层和有效的展开方向")
    if max_nodes is not None and not 1 <= max_nodes <= 800:
        raise ValueError("max_nodes 范围为 1 至 800")
    if neighborhood is None and (depth != 1 or direction != "both"):
        raise ValueError("指定方向或多层展开时请传 neighborhood 焦点编号")
    if relations is not None:
        relations = list(dict.fromkeys(relations))
    if (
        neighborhood is None
        and relations is None
        and max_nodes is None
        and layout in ("auto", current["layout"])
    ):
        return current
    focus = neighborhood
    nodes = {n["id"]: dict(n) for n in current["nodes"]}
    arcs = [(e["source"], e["target"], e["relation"], e.get("link_id")) for e in current["edges"]]
    graph = Evidence.read(book, tx)
    layers = {layer["id"]: layer["name"] for layer in tx.read("layer", project_id=book.pid)}
    if focus is not None and not current["custom"]:
        # Only pull ordinary native edges across layer boundaries; a sketch stays local.
        existing = {a[3] for a in arcs}
        for link in graph.links:
            a, b, r = edge_key(link)
            if link["id"] in existing:
                continue
            if all(i in graph.rows or i in layers for i in (a, b)):
                arcs.append((a, b, r, link["id"]))
    if focus is not None:
        if focus not in nodes and (
            current["custom"]
            or (focus not in graph.rows and focus not in layers)
            or focus == book.notes
        ):
            raise ValueError("引用图中没有这个节点")
        _, available = _walk(arcs, focus, direction, depth)
        available_relations = sorted({r for _, _, r, _ in available})
    else:
        available_relations = current["available_relations"]
    if relations is not None:
        allowed = set(relations)
        arcs = [arc for arc in arcs if arc[2] in allowed]
    distances = {}
    if focus is not None:
        distances, arcs = _walk(arcs, focus, direction, depth)
        # Prefer the nearest nodes if a view is capped. Preserve prior order within a level.
        ids = sorted(distances, key=distances.get)
        if max_nodes is None and layout != "list":
            max_nodes = 80
    elif relations is not None:
        endpoints = {i for a, b, _, _ in arcs for i in (a, b)}
        ids = [i for i in nodes if i in endpoints]
    else:
        ids = list(nodes)
    keep = set(ids[:max_nodes])
    hidden = len(ids) - len(keep)
    for i in ids[:max_nodes]:
        if i not in nodes:
            row = graph.rows.get(i)
            lid = row["layer"] if row else i
            nodes[i] = dict(
                id=i,
                title=row["name"] if row else layers[i],
                symbol=f"n{i}",
                kind="portal",
                layer_id=lid,
                layer_name=layers[lid],
                status=graph.state(i) if row else None,
            )
        if i in distances:
            nodes[i]["distance"] = distances[i]
    cards = [n for i, n in nodes.items() if i in keep]
    visible = [arc for arc in arcs if arc[0] in keep and arc[1] in keep]
    spec = _arrange(
        cards, [a[:3] for a in visible], current["source"], layout, None, [a[3] for a in visible]
    )
    result = {
        **current,
        **spec,
        "neighborhood": focus,
        "direction": direction,
        "depth": depth,
        "relations": relations,
        "available_relations": available_relations,
        "max_nodes": max_nodes,
        "total_nodes": len(ids),
        "hidden_nodes": hidden,
        "truncated": hidden > 0,
    }
    if not spec.get("fallback"):
        result.pop("fallback", None)
    return result


def reference_page(
    book,
    layer_id,
    layout="auto",
    neighborhood=None,
    relations=None,
    direction="both",
    depth=1,
    max_nodes=None,
    source=None,
):
    """HTTP, stdio, layout and PNG see a single consistent workbook snapshot."""
    from .canvas import _page

    with book._session() as tx:
        state = _page(book, layer_id, tx)
        current = state["references"]
        if source is not None:
            current = _decorate(
                book,
                tx,
                state,
                {
                    **diagram(state, source),
                    "custom": bool(source.strip()),
                    "revision": current["revision"],
                },
            )
        state["references"] = _query(
            book, tx, current, layout, neighborhood, relations, direction, depth, max_nodes
        )
        return state


def _compact(plan):
    def fields(row, keys):
        return {key: row[key] for key in keys if key in row}

    return {
        **fields(
            plan,
            (
                "custom",
                "revision",
                "layout",
                "neighborhood",
                "depth",
                "direction",
                "relations",
                "available_relations",
                "total_nodes",
                "hidden_nodes",
                "truncated",
                "problem",
                "max_nodes",
                "fallback",
            ),
        ),
        "nodes": [
            fields(n, ("id", "symbol", "title", "layer_id", "kind", "status", "distance"))
            for n in plan["nodes"]
        ],
        "edges": [
            fields(e, ("id", "link_id", "source", "target", "relation")) for e in plan["edges"]
        ],
    }


def diagram(state, source="", layout="auto", neighborhood=None):
    available, arcs = assemble(state)
    link_ids = None
    if source.strip():
        cards, arcs = parse(source, available)
    else:
        cards = automatic(available, arcs)
        source = source_for(cards, arcs)
        link_ids = [link["id"] for link in state["links"]] + [None] * (
            len(arcs) - len(state["links"])
        )
    return _arrange(cards, arcs, source, layout, neighborhood, link_ids)


def read_diagram(book, tx, state):
    entry = None
    if KIND in api.table_specs(tx.connection):
        entry = tx.read(KIND, project_id=book.pid, id=state["layer"]["id"])
    source = entry["source"] if entry else ""
    try:
        result = diagram(state, source)
    except ValueError as exc:
        # A linked object may have moved. Never let an obsolete view block the sheet.
        result = {**diagram(state), "problem": str(exc), "source": source}
    if source and result.get("problem"):
        for edge in result["edges"]:
            edge.pop("link_id", None)
    return _decorate(
        book,
        tx,
        state,
        {**result, "custom": bool(source), "revision": entry["revision"] if entry else 0},
    )


class References:
    def __init__(self, book):
        self.book = book

    def reference_diagram(
        self,
        layer_id: int,
        source: str | None = None,
        layout: Layout = "auto",
        neighborhood: int | None = None,
        relations: list[str] | None = None,
        direction: Direction = "both",
        depth: int = 1,
        max_nodes: int | None = None,
        compact: bool = False,
    ) -> dict[str, Any]:
        """读引用图，source 可预览简写，空串为自动图。layout 为 down/right/list 或 auto。compact=true 精简返回。relations 按原名筛选后，从 neighborhood 出发按 direction 展开 depth 1–3 层。outgoing 它依赖什么，incoming 谁用到了它，both 两边都看。局部分层图默认最多 80 项，可调 max_nodes 至 800，list 不传上限可看全部。truncated 表示有隐藏项。真实关系用 link_id 读写说明，临时边和负编号仅供画图。"""
        state = reference_page(
            self.book,
            layer_id,
            layout,
            neighborhood,
            relations,
            direction,
            depth,
            max_nodes,
            source,
        )
        plan = state["references"]
        return {
            **(_compact(plan) if compact else plan),
            "layer_id": layer_id,
            "cursor": state["cursor"],
        }

    def save_reference_diagram(
        self, layer_id: int, source: str, expected_revision: int
    ) -> dict[str, Any]:
        """只保存本层的自定义引用图，不能创建或删除实际依赖。传空字符串恢复自动图。先用 reference_diagram 获取 revision。"""
        from .canvas import _page

        if not source.strip():
            source = ""
        with closing(api.open_database(self.book.path)) as db:
            if KIND not in api.table_specs(db):
                api.register_tables(db, SPEC)
        with self.book._session(write=True) as tx:
            state = _page(self.book, layer_id, tx)
            current = state["references"]
            rev = current["revision"]
            if rev != expected_revision:
                raise ValueError("引用图已更新，请重新读取再保存")
            if source:
                diagram(state, source)
            if source != (current["source"] if current["custom"] else ""):
                payload = {"source": source, "revision": rev + 1}
                if rev:
                    tx.update(KIND, layer_id, payload, project_id=self.book.pid)
                else:
                    tx.create(KIND, {"id": layer_id, **payload}, project_id=self.book.pid)
                rev += 1
            return {"layer_id": layer_id, "revision": rev, "custom": bool(source)}
