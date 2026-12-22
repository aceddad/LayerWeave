"""Deterministic layered drawing in board coordinates, shared by web, MCP and PNG."""

from collections import defaultdict
from heapq import heappop, heappush
from math import sqrt
from itertools import pairwise


class TooManyBends(Exception):
    """Use the bounded list drawing for pathological long-edge expansion."""


def _ranks(ids, edges):
    # Break cycles in the ordering only. Keep every original arrow, including loops.
    rim = defaultdict(list)
    incoming = dict.fromkeys(ids, 0)
    for a, b in edges:
        if a != b:
            incoming[b] += 1
            rim[a].append(b)
    pending = []
    for i, count in incoming.items():
        heappush(pending, (count, i))
    rank = {}
    while pending:
        count, i = heappop(pending)
        if incoming.pop(i, None) is None:
            continue
        rank[i] = len(rank)
        for j in rim[i]:
            if j in incoming:
                incoming[j] -= 1
                heappush(pending, (incoming[j], j))
    before, after = defaultdict(list), defaultdict(list)
    for a, b in edges:
        if a == b:
            continue
        if rank[a] > rank[b]:
            a, b = b, a
        before[b].append(a)
        after[a].append(b)
    level = {}
    for i in rank:
        level[i] = max((level[j] + 1 for j in before[i]), default=0)
    # A short tributary should start beside its destination, even late in a long proof.
    for i in reversed(rank):
        if after[i] and len(before[i]) < len(after[i]):
            level[i] = min(level[j] for j in after[i]) - 1
    return level


def _order(rows, prev, nxt):
    """Alternate barycenter sweeps. Long edges have a place in every crossed row."""
    pos = {i: k for row in rows for k, i in enumerate(row)}
    for _ in range(4):
        for seq, peers in ((rows, prev), (reversed(rows), nxt)):
            for row in seq:

                def weight(i):
                    return sum(pos[j] for j in peers[i]) / len(peers[i]) if peers[i] else pos[i]

                row.sort(key=weight)
                pos.update({i: k for k, i in enumerate(row)})
    return pos


def _align(rows, widths, prev, nxt, gap):
    # Isotonic regression on the excess spacing keeps a chain straight while
    # preventing a densely connected row from squeezing two cards together.
    offsets = {}
    sizes = []
    for row in rows:
        x = 0
        for a, b in zip([None] + row, row):
            if a is not None:
                x += gap if a >= 0 and b >= 0 else 12
            offsets[b] = x + widths[b] / 2
            x += widths[b]
        sizes.append(x)
    total = max(sizes)
    pos = {i: offsets[i] + (total - size) / 2 for row, size in zip(rows, sizes) for i in row}
    for _ in range(6):
        for seq in (range(len(rows)), reversed(range(len(rows)))):
            for k in seq:
                row = rows[k]
                blocks = []
                for i in row:
                    peers = prev[i] + nxt[i]
                    goal = sum(pos[j] for j in peers) / len(peers) if peers else pos[i]
                    delta = goal - offsets[i]
                    n = 1
                    while blocks and blocks[-1][0] > delta / n:
                        val, count = blocks.pop()
                        delta += val * count
                        n += count
                    blocks.append((delta / n, n))
                start = 0
                for val, n in blocks:
                    margin = round(min(total - sizes[k], max(0, val)))
                    for i in row[start : start + n]:
                        pos[i] = offsets[i] + margin
                    start += n
    # Remove tiny doglegs on one-to-one chains when there is room to align.
    for row in rows[1:]:
        for k, i in enumerate(row):
            if len(prev[i]) != 1 or len(nxt[prev[i][0]]) != 1:
                continue
            target = pos[prev[i][0]]
            if k and pos[row[k - 1]] + offsets[i] - offsets[row[k - 1]] > target:
                continue
            if k + 1 < len(row) and pos[row[k + 1]] - offsets[row[k + 1]] + offsets[i] < target:
                continue
            if widths[i] / 2 <= target <= total - widths[i] / 2:
                pos[i] = target
    return pos, total


def _tracks(routes):
    """Independent horizontal tracks only where spans intersect. Outer bends first."""
    used = []

    def key(route):
        _, x, y = route
        return (x >= y, -x if x < y else x, -abs(x - y))

    for index, x, y in sorted(routes, key=key):
        if x == y:
            continue
        lo, hi = sorted((x, y))
        for track, intervals in enumerate(used):
            if all(hi + 24 < a or b + 24 < lo for a, b, _ in intervals):
                break
        else:
            track = len(used)
            used.append([])
        used[track].append((lo, hi, index))
    return {idx: k for k, track in enumerate(used) for _, _, idx in track}, max(1, len(used))


def _bypass(routes, tracks, span):
    """If two legs would coincide, bend the upper one before entering the gap."""
    occupied = {x for _, x, y in routes} | {y for _, x, y in routes}
    result = {}
    for e, x, y in routes:
        if x == y or not any(
            j != e and abs(x - v) < 7 and tracks.get(j, 0) < tracks[e] for j, _, v in routes
        ):
            continue
        # Stay within the clearance reserved by _tracks, even when two
        # neighbouring lines both have to detour.
        candidates = [
            x + d
            for d in (10, -10, 9, -9, 8, -8, 7, -7, 6, -6, 11, -11, 5, -5)
            if 2 <= x + d <= span - 2
        ]
        q = max(candidates, key=lambda v: min(abs(v - u) for u in occupied))
        result[e] = q
        occupied.add(q)
    return result


def _simplify(points):
    out = []
    for p in points:
        if out and p == out[-1]:
            continue
        if len(out) > 1 and any(out[-2][i] == out[-1][i] == p[i] for i in (0, 1)):
            out.pop()
        out.append(p)
    return out


def _component(ids, pairs, cards, edges, right, dense, budget):
    levels = _ranks(ids, pairs.values())
    rows = [[] for _ in range(max(levels.values()) + 1)]
    for i in ids:
        rows[levels[i]].append(i)
    prev, nxt, loops = defaultdict(list), defaultdict(list), defaultdict(list)
    paths = {}
    virtual = 0
    for e, (a, b) in pairs.items():
        if a == b:
            loops[a].append(e)
            continue
        if levels[a] > levels[b]:
            a, b = b, a
        path = [a]
        for j in range(levels[a] + 1, levels[b]):
            virtual -= 1
            if -virtual > budget:
                raise TooManyBends
            rows[j].append(virtual)
            path.append(virtual)
        path.append(b)
        paths[e] = path
        for i, j in pairwise(path):
            nxt[i].append(j)
            prev[j].append(i)

    order = _order(rows, prev, nxt)
    pitch = (14 if dense else 30) if right else (20 if dense else 76)
    width, height = (192, 54) if dense else (246, 76)
    breadth, depth = (height, width) if right else (width, height)
    sizes = {
        i: max(breadth, (max(len(prev[i]), len(nxt[i])) - 1) * pitch + (32 if right else 84))
        for i in ids
    }
    for i in ids:
        depth = max(depth, len(loops[i]) * 32 + 16)
    widths = {i: sizes[i] + (50 + 18 * len(loops[i]) if loops[i] else 0) for i in ids}
    widths.update({i: 6 for i in range(virtual, 0)})
    centers, span = _align(rows, widths, prev, nxt, 20 if dense else 36)
    starts = defaultdict(list)
    finishes = defaultdict(list)
    for e, path in paths.items():
        starts[path[0]].append((order[path[1]], e))
        finishes[path[-1]].append((order[path[-2]], e))

    def ports(ends):
        out = {}
        for i, hits in ends.items():
            x = centers[i] - (widths[i] - sizes[i]) / 2
            for k, (_, e) in enumerate(sorted(hits)):
                out[e] = x + (k - (len(hits) - 1) / 2) * pitch
        return out

    start, end = ports(starts), ports(finishes)
    gaps = [[] for _ in rows[:-1]]
    for e, path in paths.items():
        for k, (a, b) in enumerate(pairwise(path)):
            gaps[levels[path[0]] + k].append(
                (e, start[e] if a >= 0 else centers[a], end[e] if b >= 0 else centers[b])
            )

    def xy(u, v):
        return [v, u] if right else [u, v]

    top = 0
    routes = defaultdict(list)
    for k, row in enumerate(rows):
        for i in row:
            if i < 0:
                continue
            x = centers[i] - widths[i] / 2
            cards[i].update(zip(("x", "y", "w", "h"), xy(x, top) + xy(sizes[i], depth)))
            for j, e in enumerate(loops[i]):
                u = x + sizes[i]
                v = top + depth / 2
                delta = 10 + 16 * j
                rail = u + 36 + 18 * j
                edges[e].update(
                    points=[
                        xy(u, v - delta),
                        xy(rail, v - delta),
                        xy(rail, v + delta),
                        xy(u, v + delta),
                    ]
                )
        top += depth
        if k == len(gaps):
            break
        tracks, n = _tracks(gaps[k])
        # Reserve an unobstructed label area at the sending end, including for back edges.
        lead, tail = (26, 24) if dense else ((86, 22) if right else (44, 24))
        reverse = any(pairs[e][0] == paths[e][-1] for e, _, _ in gaps[k])
        if reverse:
            tail = lead
        step = 14 if dense else 18
        bypass = _bypass(gaps[k], tracks, span)
        # The detours have independent tracks and bend inside the same empty gap.
        offsets = {e: top + lead + j * step for j, e in enumerate(bypass)}
        if bypass:
            lead += len(bypass) * step
        bottom = top + lead + tail + (n - 1) * step
        for e, x, y in gaps[k]:
            turn = top + lead + tracks.get(e, 0) * step
            routes[e].append(xy(x, top))
            if e in bypass:
                routes[e].extend([xy(x, offsets[e]), xy(bypass[e], offsets[e])])
                x = bypass[e]
            routes[e].extend([xy(x, turn), xy(y, turn), xy(y, bottom)])
        top = bottom
    for e, route in routes.items():
        if paths[e][0] != pairs[e][0]:
            route.reverse()
        edges[e]["points"] = _simplify(route)
    return xy(span, top), -virtual


def draw(cards, edges, right=False):
    """Pack disconnected proof families separately. No additional runtime needed."""
    dense = len(cards) > 14 or len(edges) > 18
    indices = {n["id"]: k for k, n in enumerate(cards)}
    neighbors = defaultdict(set)
    links = defaultdict(dict)
    for e, edge in enumerate(edges):
        a, b = indices[edge["source"]], indices[edge["target"]]
        neighbors[a].add(b)
        neighbors[b].add(a)
        links[a][e] = (a, b)
    components = []
    seen = set()
    budget = 12000
    for i in range(len(cards)):
        if i in seen:
            continue
        stack = [i]
        seen.add(i)
        ids = []
        while stack:
            u = stack.pop()
            ids.append(u)
            for v in neighbors[u] - seen:
                seen.add(v)
                stack.append(v)
        ids.sort()
        pairs = {e: ab for u in ids for e, ab in links[u].items()}
        (w, h), cost = _component(ids, pairs, cards, edges, right, dense, budget)
        budget -= cost
        components.append((w, h, ids, pairs))
    space = 32
    limit = max(
        max(w for w, _, _, _ in components),
        sqrt(1.65 * sum((w + space) * (h + space) for w, h, _, _ in components)),
    )
    x = y = row_height = width = 0
    for w, h, ids, pairs in sorted(components, key=lambda part: -part[1]):
        if x and x + w > limit:
            x = 0
            y += row_height + space
            row_height = 0
        for i in ids:
            cards[i]["x"] += x
            cards[i]["y"] += y
        for e, (a, b) in pairs.items():
            edge = edges[e]
            edge["points"] = [[u + x, v + y] for u, v in edge["points"]]
            p, q = edge["points"][:2]
            axis = int(not right)
            edge["lo"], edge["hi"] = sorted([p[axis], edge["points"][-1][axis]])
            if not dense and a != b:
                d = (46 if right else 21) * (1 if q[axis] > p[axis] else -1)
                edge["label"] = [p[0] + d * right, p[1] + d * (not right)]
            edge["x"], edge["sy"] = p
            edge["ty"] = edge["points"][-1][1]
        width = max(width, x + w)
        row_height = max(row_height, h)
        x += w + space
    return dict(width=width, height=y + row_height, dense=dense)
