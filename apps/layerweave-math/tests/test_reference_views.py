"""Arithmetic reference fixture, with real cross-layer sync and revision checks."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from layerweave_math import Notebook
from layerweave_math.link_notes import LinkNotes
from layerweave_math.research import Research
from layerweave_math.references import References
from layerweave_math.sync import Sync
from layerweave_math.timeline import Timeline

MATH = "数学前提"
ENTRY = "核验入口"
BACKGROUND = "背景参考"


class ViewTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "feedback.db"
        self.book = Notebook(self.path)
        self.layer = self.book.create_layer("研究")["id"]
        other = self.book.create_layer("源码")["id"]
        names = "M6 M7 M5 M4 M2 T F4 F11 F12 F13 F14".split()
        self.objects = [
            dict(
                stable_id=n,
                name=n,
                layer_id=other if n in ("M4", "T") else self.layer,
                kind="lean" if n == "T" else "text",
                text="example : True := by trivial" if n == "T" else n,
            )
            for n in names
        ]
        triples = [
            ("M6", "M5", MATH),
            ("M6", "M4", MATH),
            ("M7", "M5", MATH),
            ("M5", "M2", BACKGROUND),
            ("M4", "T", ENTRY),
        ]
        triples.extend(
            (i, "F11", MATH if i != "F14" else BACKGROUND) for i in ("F4", "F12", "F13", "F14")
        )
        self.links = [dict(source=a, target=b, relation=r) for a, b, r in triples]
        self.ids = self.sync(self.links)["ids"]
        self.notes = LinkNotes(self.book)
        self.g = References(self.book)

    def sync(self, links):
        client = Sync(self.book)
        plan = client.sync_objects("fixture", self.objects, links, prune_links=True)
        return client.sync_objects(
            "fixture",
            self.objects,
            links,
            dry_run=False,
            prune_links=True,
            expected_cursor=plan["cursor"],
        )

    def plan(self, n, **opts):
        return self.g.reference_diagram(self.layer, neighborhood=self.ids[n], **opts)

    def test_native_note_lifetime(self):
        before = Research(self.book).verification_status(self.ids["M6"])
        Timeline(self.book).save_research_snapshot("before")
        ids = {e["source"]: e["link_id"] for e in self.plan("M5", direction="incoming")["edges"]}
        self.assertEqual(len(ids), 2)
        for source, link in ids.items():
            self.assertEqual(self.notes.read_link_note(link)["revision"], 0)
            self.notes.save_link_note(link, 0, f"用于 #{source} 的上界", "第 4 节")
            self.notes.save_link_note(link, 1, citation="§5.1")
            with self.assertRaisesRegex(ValueError, "更新"):
                self.notes.save_link_note(link, 1, "旧编辑")
        self.assertEqual(before, Research(self.book).verification_status(self.ids["M6"]))
        self.assertEqual(Timeline(self.book).research_diff()["items"], [])
        self.book = Notebook(self.path)
        self.notes = LinkNotes(self.book)
        self.g = References(self.book)
        for mode in ("list", "down", "right"):
            result = self.sync(self.links)
            self.assertEqual((result["links_created"], result["links_retired"]), (0, 0))
            for edge in self.plan("M5", layout=mode, direction="incoming")["edges"]:
                self.assertEqual(ids[edge["source"]], edge["link_id"])
                note = self.notes.read_link_note(edge["link_id"])
                self.assertEqual(note["usage"], f"用于 #{edge['source']} 的上界")
                self.assertEqual((note["revision"], note["citation"]), (2, "§5.1"))
        self.assertEqual(
            before["snapshot"], Research(self.book).verification_status(self.ids["M6"])["snapshot"]
        )
        retired = ids[self.ids["M6"]]
        self.sync(self.links[1:])
        with self.assertRaises(ValueError):
            self.notes.save_link_note(retired, 2, "误写")
        self.sync(self.links)
        fresh = next(
            e
            for e in self.plan("M5", direction="incoming")["edges"]
            if e["source"] == self.ids["M6"]
        )
        self.assertNotEqual(fresh["link_id"], retired)
        self.assertEqual(self.notes.read_link_note(fresh["link_id"])["usage"], "")

    def test_filter_before_expansion(self):
        for layout in ("list", "right", "down"):
            plan = self.plan(
                "M6", direction="outgoing", depth=2, relations=[MATH, ENTRY], layout=layout
            )
            self.assertEqual(
                {n["title"]: n["distance"] for n in plan["nodes"]},
                {"M6": 0, "M4": 1, "M5": 1, "T": 2},
            )
            self.assertEqual(
                next(n for n in plan["nodes"] if n["title"] == "T")["layer_name"], "源码"
            )
            self.assertEqual(len(plan["edges"]), 3)
            self.assertIn(BACKGROUND, plan["available_relations"])
        all_nodes = self.plan("M6", depth=2)
        self.assertEqual({n["title"] for n in all_nodes["nodes"]}, {"M6", "M4", "M5", "M2", "T"})
        self.assertEqual(len(self.plan("M6", depth=3, relations=[ENTRY])["nodes"]), 1)
        for depth in [0, 4]:
            with self.assertRaises(ValueError):
                self.plan("M6", depth=depth)

    def test_background_filter_and_limit(self):
        for relations, count in ((None, 4), ([MATH], 3), ([BACKGROUND], 1), ([], 0)):
            data = self.plan("F11", direction="incoming", relations=relations, compact=True)
            self.assertEqual(len(data["edges"]), count)
            self.assertNotIn("source", data)
            self.assertNotIn("x", data["nodes"][0])
            self.assertIn("status", data["nodes"][0])
            self.assertEqual(any(n["title"] == "F14" for n in data["nodes"]), count in (1, 4))
        small = self.plan("F11", max_nodes=2)
        self.assertTrue(small["truncated"])
        self.assertEqual((small["hidden_nodes"], small["total_nodes"]), (3, 5))
        self.assertIn(self.ids["F11"], [n["id"] for n in small["nodes"]])
        self.assertEqual(len(small["edges"]), 1)
        self.assertFalse(self.plan("F11", max_nodes=5)["truncated"])
        self.assertEqual(self.g.reference_diagram(self.layer, relations=["不存在"])["nodes"], [])

    def test_full_list_and_capped_layout(self):
        for k in range(80):
            i = self.book.add_object(self.layer, f"Paper {k}", "...")["id"]
            self.book.link(i, self.ids["F11"], BACKGROUND)
        view = self.plan("F11", direction="incoming")
        self.assertEqual((view["total_nodes"], view["hidden_nodes"]), (85, 5))
        entire = self.plan("F11", direction="incoming", layout="list")
        self.assertFalse(entire["truncated"])
        self.assertEqual(len(entire["edges"]), 84)
        self.assertEqual(len(set(e["link_id"] for e in entire["edges"])), 84)

    def test_cycles_diamond_and_custom_isolation(self):
        def link(a, b):
            return self.book.link(self.ids[a], self.ids[b], BACKGROUND)

        link("M4", "M2")
        link("M2", "M6")
        data = self.plan("M6", depth=3, direction="outgoing")
        self.assertEqual(len(data["edges"]), 6)
        self.assertEqual([n["distance"] for n in data["nodes"] if n["title"] == "M2"], [2])
        code = f"n{self.ids['M6']} -->|数学前提| n{self.ids['M5']}"
        self.g.save_reference_diagram(self.layer, code, 0)
        custom = self.plan("M6", depth=3)
        self.assertEqual(len(custom["edges"]), 1)
        self.assertNotIn("link_id", custom["edges"][0])
        self.assertEqual(len(self.plan("M6", source="", depth=3, direction="outgoing")["edges"]), 6)
