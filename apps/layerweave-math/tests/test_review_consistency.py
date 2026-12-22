"""0.5.1 regressions: adoption, auxiliary relationships and restored-but-stale."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from layerweave.support import api
from layerweave_math import Notebook
from layerweave_math.research import CHECKPOINT, Research, sha
from layerweave_math.sync import Sync
from layerweave_math.timeline import Timeline, freeze


class ReviewConsistency(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "research.db"
        self.book = Notebook(self.path)
        self.layer = self.book.create_layer("研究")["id"]
        self.timeline = Timeline(self.book)
        self.sync = Sync(self.book).sync_objects

    def manual(self, pinned=True):
        code = "def b : Nat := 1\n"
        items = []
        for name, kind, text in [
            ("A", "text", "结论"),
            ("B", "lean", code),
            ("C", "lean", "def c := 1"),
        ]:
            obj = dict(
                name=name,
                text=text,
                kind=kind,
                layer_id=self.layer,
                metadata={"stable_id": name, "archived_sha256": sha(code if name == "A" else text)},
            )
            item = self.book.add_object(**obj)
            items.append(dict(**obj, stable_id=name, existing_id=item["id"]))
        a, b, c = [item["existing_id"] for item in items]
        if pinned:
            self.book.link(a, b, "核验入口")
        else:
            # Emulate a legacy notebook with no manual pin table.
            with self.book._session(write=True) as tx:
                self.book._bind(tx, self.book._get(tx, a), self.book._get(tx, b), "核验入口")
        return a, b, c, items, [dict(source="A", target="B", relation="核验入口")]

    def test_adopt_and_repeat_preserves_pin_and_decision(self):
        a, b, _, items, links = self.manual()
        start = Research(self.book).verification_status(a)
        self.timeline.set_review(a, start["review_token"], "confirmed", "核对过原文")
        before = Research(self.book).verification_status(a)
        self.timeline.save_research_snapshot("手工登记")
        self.assertEqual(before["status"], "snapshot")
        for n in range(2):
            plan = self.sync("demo", items, links)
            result = self.sync("demo", items, links, dry_run=False, expected_cursor=plan["cursor"])
            self.assertEqual((result["links_created"], result["links_retired"]), (0, 0))
            if n:
                self.assertEqual(result["updated"], 0)
            after = Research(Notebook(self.path)).verification_status(a)
            for key in (
                "snapshot",
                "status",
                "dependencies",
                "relation_changes",
                "dependency_status",
                "manual_status",
                "restored",
                "reasons",
            ):
                self.assertEqual(after[key], before[key], key)
        self.assertEqual(after["dependencies"], [b])
        diff = self.timeline.research_diff()
        self.assertFalse(diff["roots"])
        self.assertTrue(all(r["fields"] == ["namespace"] for r in diff["items"]))

    def test_adopt_without_pin_and_change_edges(self):
        a, b, c, items, links = self.manual(False)
        baseline = self.timeline.save_research_snapshot("旧库")
        result = self.sync(
            "demo",
            items,
            [*links, dict(source="A", target="C", relation="数学前提")],
            dry_run=False,
        )
        self.assertEqual(result["links_created"], 1)
        status = Research(Notebook(self.path)).verification_status(a)
        self.assertEqual(status["status"], "stale")
        self.assertEqual(status["relation_changes"], {"added": [(c, "数学前提")], "removed": []})
        result = self.sync(
            "demo", [], [], dry_run=False, prune_links=True, expected_cursor=result["cursor"]
        )
        self.assertEqual(result["links_retired"], 1)
        after = Research(Notebook(self.path)).verification_status(a)
        self.assertEqual(after["dependencies"], [b])
        self.assertEqual(after["status"], "snapshot")
        self.assertTrue(after["restored"])
        self.assertEqual(self.timeline.research_diff(baseline["id"])["counts"]["restored"], 1)

    def test_real_change_at_adoption_preserves_manual_edge_and_retires_owned(self):
        a, b, c, items, links = self.manual()
        prior = [
            dict(layer_id=self.layer, kind="lean", name=k, text=k, stable_id=k) for k in ("D", "E")
        ]
        self.sync(
            "demo", prior, [dict(source="D", target="E", relation="Lean 导入")], dry_run=False
        )
        desired = [*links, dict(source="A", target="C", relation="数学前提")]
        plan = self.sync("demo", items, desired, prune_links=True)
        self.assertEqual((plan["links_created"], plan["links_retired"]), (1, 1))
        done = self.sync("demo", items, desired, False, True, plan["cursor"])
        research = Research(Notebook(self.path))
        self.assertEqual(
            research.verification_status(a)["relation_changes"],
            {"added": [(c, "数学前提")], "removed": []},
        )
        self.assertEqual(research.verification_status(a)["dependencies"], [b, c])
        self.assertEqual(research.research_report()["by_relation"], {"核验入口": 1, "数学前提": 1})
        self.assertEqual(done["links_retired"], 1)

    def test_existing_manual_mismatch_cannot_be_laundered_by_adoption(self):
        a, _, c, items, links = self.manual()
        self.book.link(a, c, "数学前提")
        previous = Research(self.book).verification_status(a)
        self.sync("demo", items, links, dry_run=False)
        now = Research(Notebook(self.path)).verification_status(a)
        self.assertEqual(now["status"], "stale")
        self.assertEqual(now["relation_changes"], previous["relation_changes"])

    def graph(self):
        items = [
            dict(
                layer_id=self.layer,
                name=k,
                kind="lean",
                text=k,
                stable_id=k,
                metadata={"archived_sha256": sha(k)},
            )
            for k in "ABC"
        ]
        links = [dict(source="A", target=k, relation="Lean 导入") for k in "BC"]
        ids = self.sync("example", items, links, dry_run=False)["ids"]
        return tuple(ids[k] for k in "ABC")

    def test_notes_and_replies_cannot_be_proof_dependencies(self):
        a, b, _ = self.graph()
        n = self.book.annotate(a, "note")["id"]
        reply = self.book.annotate(n, "reply")["id"]
        self.timeline.save_research_snapshot("before")
        cursor = self.timeline.list_research_snapshots()["cursor"]
        for src, dst in ((b, n), (n, b), (b, reply), (reply, b)):
            for rel in ("Lean 导入", "数学前提", "核验入口", "依赖", "形式化"):
                with (
                    self.subTest(src=src, dst=dst, rel=rel),
                    self.assertRaisesRegex(ValueError, "批注"),
                ):
                    self.book.link(src, dst, rel)
        self.assertEqual(self.timeline.list_research_snapshots()["cursor"], cursor)
        self.assertEqual(self.timeline.research_diff()["total"], 0)
        self.assertEqual(self.book.read_item(n)["annotations"][0]["id"], reply)
        self.assertTrue(self.book.link(n, b, "对照")["created"])
        self.assertEqual(self.timeline.research_diff()["total"], 0)

    def test_legacy_note_edge_is_not_a_round_trip_even_in_old_snapshot(self):
        a, b, _ = self.graph()
        note = self.book.annotate(a, "note")["id"]
        start = self.timeline.save_research_snapshot("before")["id"]
        with self.book._session(write=True) as tx:
            self.book._bind(tx, self.book._get(tx, b), self.book._get(tx, note), "Lean 导入")
        self.assertEqual(self.timeline.research_diff(start)["total"], 0)
        self.assertEqual(Research(self.book).research_report()["cross_scope"], {})
        self.assertFalse(Research(self.book).verification_status(b)["restored"])
        with self.book._session(write=True) as tx:
            point = freeze(self.book, tx)
            point.pop("id")
            point["payload"][str(b)]["touched"] = api.change_cursor(tx.connection)
            point["payload"][str(b)]["restored"] = True
            end = tx.create(CHECKPOINT, point, project_id=self.book.pid)["id"]
        self.assertEqual(Timeline(Notebook(self.path)).research_diff(start, end)["total"], 0)
        self.book.edit_item(b, text="changed")
        self.book.edit_item(b, text="B")
        later = self.timeline.save_research_snapshot("real restoration")["id"]
        self.assertEqual(self.timeline.research_diff(start, later)["counts"]["restored"], 2)
        self.assertEqual(self.timeline.research_diff(start, end)["total"], 0)

    def test_restoration_does_not_clear_an_existing_blocker(self):
        a, b, c = self.graph()
        self.book.edit_item(c, text="unresolved")
        start = self.timeline.save_research_snapshot("pending")["id"]
        self.book.edit_item(b, text="temporary")
        self.book.edit_item(b, text="B")
        result = self.timeline.research_diff(start)
        row = next(row for row in result["items"] if row["id"] == a)
        self.assertEqual(
            (row["change"], row["before"], row["after"]), ("restored", "stale", "stale")
        )
        self.assertEqual(Research(self.book).verification_status(a)["root_ids"], [c])
