"""The public layout contract used by a canvas, independent of any rendering engine."""

from copy import deepcopy
from itertools import combinations, pairwise
from random import Random
import unittest

from layerweave.tool.builtin.usage.diagram import layout_diagram, parse_diagram, read_diagram


class LayoutTests(unittest.TestCase):
    def assert_drawing(self, plan):
        rectangles = {}
        for node in plan["nodes"]:
            x, y = node["x"], node["y"]
            end_x, end_y = x + node["width"], y + node["height"]
            self.assertTrue(0 <= x < end_x <= plan["width"] and 0 <= y < end_y <= plan["height"])
            rectangles[node["key"]] = x, y, end_x, end_y
        for (x, y, r, b), (x2, y2, r2, b2) in combinations(rectangles.values(), 2):
            self.assertTrue(r <= x2 or r2 <= x or b <= y2 or b2 <= y)
        for edge in plan["edges"]:
            line = edge["points"]
            self.assertGreaterEqual(len(line), 2)
            for key, (x, y) in ((edge["source"], line[0]), (edge["target"], line[-1])):
                left, top, right, bottom = rectangles[key]
                self.assertTrue((x in (left, right) and top < y < bottom)
                                or (y in (top, bottom) and left < x < right), (edge, key))
            for (x, y), (u, v) in pairwise(line):
                self.assertNotEqual(x == u, y == v)
                self.assertTrue(0 <= x <= plan["width"] and 0 <= y <= plan["height"])
                for left, top, right, bottom in rectangles.values():
                    self.assertTrue(max(x,u) <= left or min(x,u) >= right or
                                    max(y,v) <= top or min(y,v) >= bottom, edge)

    def test_variable_card_sizes_loops_parallel_edges_and_long_edges(self):
        graph = parse_diagram("A --> B --> D\nA --> C --> D\nA --> D\nB --> B\nB --> B\nA --> C\nE\nF --> G")
        original = deepcopy(graph)
        sizes = {"B": {"height": 310, "width": 110}, "C": {"width": 560, "height": 70}}
        for mode in ("right", "down", "list"):
            plan = layout_diagram(graph, layout=mode, sizes=sizes)
            self.assert_drawing(plan)
            nodes = {n["key"]: n for n in plan["nodes"]}
            for key, dims in sizes.items():
                for name, value in dims.items():
                    self.assertGreaterEqual(nodes[key][name], value)
            self.assertEqual(len({str(e["points"]) for e in plan["edges"]}), len(graph["edges"]))
            self.assertEqual(graph, original)
            self.assertEqual(layout_diagram(graph, layout=mode, sizes=sizes), plan)

    def test_mixed_cycles_and_components(self):
        rng = Random(1221)
        for count in (4, 16, 30):
            src = "\n".join(f"a{rng.randrange(count)} --> a{rng.randrange(count)}"
                            for _ in range(2 * count))
            sizes = {f"a{i}": {"width": rng.uniform(80, 400), "height": rng.uniform(40, 180)}
                     for i in range(count)}
            for mode in ("right", "down", "list"):
                self.assert_drawing(read_diagram(source=src, layout=mode, sizes=sizes))

    def test_list_fallback_preserves_edges_when_long_routes_exceed_budget(self):
        source = "\n".join([f"a{i} --> a{i+1}" for i in range(165)]
                           + [f"a{i} --> a165" for i in range(164)])
        graph = read_diagram(source=source)
        self.assertEqual(graph["layout"], "list")
        self.assertIn("fallback", graph)
        self.assertEqual(len(graph["edges"]), 329)
        self.assert_drawing(graph)

    def test_sizes_are_per_key_and_bad_layout_is_explicit(self):
        for size in (-1, 0, float("inf"), True):
            with self.assertRaisesRegex(ValueError, "width"):
                read_diagram(source="A", sizes={"A": {"width": size}})
        with self.assertRaisesRegex(ValueError, "layout"):
            read_diagram(source="A", layout="diagonal")
