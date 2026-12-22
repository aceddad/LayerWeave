"""Arrow direction, disjoint routing and reversible layer diagrams."""

from itertools import combinations, pairwise
from random import Random
from pathlib import Path
import tempfile
import unittest
from layerweave_math import Notebook
from layerweave_math.canvas import Canvas, page
from layerweave_math.references import References, PALETTE, diagram
from layerweave_math.research import Research
from layerweave_math.sample import example


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "math.sqlite3"
        self.b = example(self.path)
        self.g = References(self.b)
        self.state = page(self.b, 3)

    def assertFlow(self, plan):
        nodes = {n["id"]: n for n in plan["nodes"]}
        for n in nodes.values():
            self.assertGreaterEqual(n["x"], 0)
            self.assertGreaterEqual(n["y"], 0)
            self.assertLessEqual(n["x"] + n["w"], plan["width"])
            self.assertLessEqual(n["y"] + n["h"], plan["height"])
        for n, m in combinations(nodes.values(), 2):
            self.assertTrue(
                n["x"] + n["w"] <= m["x"]
                or m["x"] + m["w"] <= n["x"]
                or n["y"] + n["h"] <= m["y"]
                or m["y"] + m["h"] <= n["y"]
            )
        lines = {}
        tips = set()
        for edge in plan["edges"]:
            pts = edge["points"]
            for key, (x, y) in (("source", pts[0]), ("target", pts[-1])):
                n = nodes[edge[key]]
                left, t = n["x"], n["y"]
                r, b = left + n["w"], t + n["h"]
                self.assertTrue((x in (left, r) and t < y < b) or (y in (t, b) and left < x < r))
                self.assertNotIn((x, y), tips)
                tips.add((x, y))
            for (x, y), (u, v) in pairwise(pts):
                self.assertNotEqual(x == u, y == v)
                left, r = sorted((x, u))
                t, b = sorted((y, v))
                for n in nodes.values():
                    self.assertTrue(
                        r <= n["x"]
                        or b <= n["y"]
                        or left >= n["x"] + n["w"]
                        or t >= n["y"] + n["h"],
                        (edge, n),
                    )
                key = ("v", x) if x == u else ("h", y)
                a, z = (t, b) if x == u else (left, r)
                for low, high in lines.setdefault(key, []):
                    self.assertLessEqual(min(z, high), max(a, low), (key, edge, low, high))
                lines[key].append((a, z))

    def test_diamond_with_long_edge(self):
        code = "A --> B --> D\nA --> C --> D\nA --> D\nE --> F\nG"
        p = diagram(self.state, code)
        a, b, d, c = p["nodes"][:4]
        self.assertEqual(b["y"], c["y"])
        self.assertLess(a["y"], b["y"])
        self.assertLess(b["y"], d["y"])
        self.assertFlow(p)
        right = self.g.reference_diagram(3, "flowchart LR\n" + code)
        self.assertEqual(right["layout"], "right")
        self.assertFlow(right)
        self.assertEqual(right["edges"], self.g.reference_diagram(3, code, layout="right")["edges"])

    def test_projection(self):
        p = self.g.reference_diagram(3, layout="right", neighborhood=6)
        self.assertEqual({n["id"] for n in p["nodes"]}, {4, 5, 6, 7})
        self.assertTrue(all(6 in (e["source"], e["target"]) for e in p["edges"]))
        self.assertEqual(p["source"], self.state["references"]["source"])
        self.assertFlow(p)
        with self.assertRaises(ValueError):
            self.g.reference_diagram(3, neighborhood=999)
        self.assertEqual(self.g.reference_diagram(3)["layout"], "down")

    def test_parallel_flows_and_colors(self):
        code = "\n".join(["A --> B"] * 9 + ["B --> C"])
        for layout in ["down", "right"]:
            plan = diagram(self.state, code, layout)
            self.assertFlow(plan)
            es = plan["edges"]
            self.assertEqual([e["color"] for e in es[:7]], PALETTE)
            self.assertTrue(es[7]["dash"])
            self.assertEqual(es[-1]["color"], PALETTE[0])

    def test_mixed_graphs(self):
        rnd = Random(1221)
        for count in (3, 8, 18, 30):
            for mode in ("down", "right"):
                code = "\n".join(
                    f"a{rnd.randrange(count)} --> a{rnd.randrange(count)}" for _ in range(count * 2)
                )
                plan = diagram(self.state, code, mode)
                self.assertFlow(plan)
                self.assertEqual(plan, diagram(self.state, code, mode))

    def assertRoute(self, plan):
        if plan["layout"] != "list":
            return self.assertFlow(plan)
        nodes = {n["id"]: n for n in plan["nodes"]}
        endpoints = set()
        for edge in plan["edges"]:
            for key, port in (("source", "sy"), ("target", "ty")):
                node = nodes[edge[key]]
                self.assertGreater(edge[port], node["y"])
                self.assertLess(edge[port], node["y"] + node["h"])
                self.assertNotIn(edge[port], endpoints)
                endpoints.add(edge[port])
        for e, f in combinations(plan["edges"], 2):
            a, b = sorted((e["sy"], e["ty"]))
            c, d = sorted((f["sy"], f["ty"]))
            if max(a, c) < min(b, d):
                self.assertNotEqual(e["x"], f["x"])
                self.assertNotEqual(e["slot"], f["slot"])
                if plan["lanes"] <= 7:
                    self.assertNotEqual(e["color"], f["color"])

    def test_auto_roundtrip_direction(self):
        plan = self.state["references"]
        self.assertFalse(plan["custom"])
        self.assertRoute(plan)
        arrows = {(e["source"], e["target"], e["relation"]) for e in plan["edges"]}
        self.assertIn((6, 4, "形式化"), arrows)
        self.assertIn((20, 4, "推广"), arrows)
        self.assertIn((7, 6, "批注"), arrows)
        self.assertIn((8, 7, "回复"), arrows)
        preview = self.g.reference_diagram(3, plan["source"])
        self.assertEqual(
            preview["edges"],
            [{k: v for k, v in e.items() if k != "link_id"} for e in plan["edges"]],
        )
        self.assertTrue(all("link_id" not in e for e in preview["edges"]))

    def test_interval_reuse_and_reverse_arrows(self):
        code = "flowchart TD\nA[甲]\nB[乙]\nC[丙]\nD[丁]\nE[戊]\nA --> C\nD --> B\nC --> E"
        plan = diagram(self.state, code, layout="list")
        self.assertRoute(plan)
        self.assertEqual(plan["lanes"], 2)
        self.assertEqual([e["color"] for e in plan["edges"]], [PALETTE[0], PALETTE[1], PALETTE[0]])
        self.assertGreater(plan["edges"][1]["sy"], plan["edges"][1]["ty"])

    def test_palette_overflow_and_multiple_arcs(self):
        code = "\n".join(f"A -->|引用{i}| B" for i in range(9))
        plan = diagram(self.state, code, layout="list")
        self.assertRoute(plan)
        self.assertEqual([e["color"] for e in plan["edges"][:7]], PALETTE)
        self.assertTrue(plan["edges"][7]["dash"])
        self.assertEqual([e["x"] for e in plan["edges"]], list(range(8, 8 + 24 * 9, 24)))
        self.assertEqual(plan, diagram(self.state, code, layout="list"))

    def test_loops_chain_and_unicode(self):
        code = (
            "%% 说明\n甲[命题] -->|引用| 乙[引理] --> 甲\n乙 --> 乙\n乙 -->|第二次| 乙\n乙 --> 丙"
        )
        plan = diagram(self.state, code)
        self.assertEqual(len(plan["edges"]), 5)
        self.assertRoute(plan)
        self.b.link(4, 5, "对照")
        self.b.link(5, 4, "对照")
        self.assertRoute(self.g.reference_diagram(3))

    def test_parse_rejects_invalid_and_keeps_prior_graph(self):
        code = "N6 -->|形式化| #4"
        saved = self.g.save_reference_diagram(3, code, 0)
        self.assertEqual(saved["revision"], 1)
        for wrong in (
            "A -->",
            "flowchart TD\nn999 --> #4",
            "A[甲]\nA[乙]",
            "A -->|| B",
            "A -->|未闭合 B",
            "A[<script>",
        ):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(ValueError, "行"):
                self.g.save_reference_diagram(3, wrong, 1)
        with self.assertRaises(ValueError):
            self.g.save_reference_diagram(3, "A --> B", 0)
        self.assertEqual(self.g.reference_diagram(3)["source"], code)

    def test_persist_without_touching_native_links_notes_order_or_layout(self):
        layer = self.b.read_item(3)
        canvas = Canvas(self.b)
        canvas.canvas_move(3, 6, -12, 105)
        before = Research(self.b).verification_status(6)
        lean = self.b.lean_source(layer_id=3)
        data = self.g.reference_diagram(3, "flowchart TD\nn6 -->|想法| A[试着改写]")
        self.assertEqual(data["revision"], 0)
        self.assertFalse(self.g.reference_diagram(3)["custom"])
        self.g.save_reference_diagram(3, data["source"], 0)
        again = Notebook(self.path)
        self.assertEqual(References(again).reference_diagram(3)["edges"], data["edges"])
        self.assertEqual(Research(again).verification_status(6), before)
        self.assertEqual(page(again, 3)["layout"]["6"]["x"], -12)
        self.assertEqual(again.lean_source(layer_id=3), lean)
        self.assertEqual(again.read_item(3), layer)
        self.assertFalse(self.g.reference_diagram(2)["custom"])
        self.assertEqual(self.g.save_reference_diagram(3, data["source"], 1)["revision"], 1)
        self.g.save_reference_diagram(3, "", 1)
        self.assertEqual(self.g.reference_diagram(3)["edges"], self.state["references"]["edges"])

    def test_missing_binding_never_breaks_reading(self):
        # An unlinked local node may move to another layer later.
        o = self.b.add_object(3, "不再可见", "x")["id"]
        self.g.save_reference_diagram(3, f"n{o} --> n4", 0)
        self.b.edit_item(o, destination_id=2)
        now = page(self.b, 3)
        self.assertIn("problem", now["references"])
        self.assertIn("n" + str(o), now["references"]["source"])
        self.assertEqual(now["objects"], self.state["objects"])
