"""Restoration, legacy compatibility, immutable windows, shortest impact traces."""

from pathlib import Path
import tempfile
from unittest import TestCase

from layerweave_math import Notebook
from layerweave_math.research import Research, sha
from layerweave_math.timeline import Timeline
from layerweave_math.sync import Sync


class TimelineTests(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.book = Notebook(self.folder / "trial.sqlite3")
        self.t = Timeline(self.book)
        self.r = Research(self.book)
        self.layer = self.book.create_layer("主张")["id"]
        self.files = self.book.create_layer("源码")["id"]
        self.sync = Sync(self.book).sync_objects
        self.data = [
            dict(
                stable_id=n,
                layer_id=self.layer if n == "A" else self.files,
                name=n,
                text=n,
                kind="lean",
                metadata={"archived_sha256": sha(n)},
            )
            for n in "ABCD"
        ]
        self.links = [
            dict(source=a, target=b, relation="Lean 导入")
            for a, b in [("A", "B"), ("B", "C"), ("C", "D"), ("A", "C")]
        ]
        self.ids = self.sync("src", self.data, self.links, dry_run=False)["ids"]

    def test_five_probes(self):
        # Same initial graph, distinct writers. No replay receipt in any case.
        for index, (edit, has_hash, renew) in enumerate(
            [(1, 0, 0), (0, 0, 0), (1, 1, 0), (0, 1, 0), (0, 1, 1)]
        ):
            with self.subTest(edit=edit, known=has_hash, renew=renew):
                b = Notebook(self.folder / f"case{index}.db")
                r = Research(b)
                sync = Sync(b).sync_objects
                lid = b.create_layer("试题")["id"]
                data = [{**o, "layer_id": lid} for o in self.data[:2]]
                if not has_hash:
                    data[1]["metadata"] = {}
                ids = sync("test", data, self.links[:1], dry_run=False)["ids"]
                a, bid = ids["A"], ids["B"]
                base = r.verification_status(a)
                self.assertEqual(base["status"], "snapshot" if has_hash else "incomplete")
                self.assertEqual(base["missing_dependencies"], [] if has_hash else [bid])
                for text in ("modified", "B"):
                    if edit:
                        b.edit_item(bid, text=text)
                    else:
                        data[1]["text"] = text
                        if renew:
                            data[1]["metadata"] = {"archived_sha256": sha(text)}
                        sync("test", data, self.links[:1], dry_run=False)
                    after = Research(Notebook(b.path)).verification_status(a)
                    if text == "modified":
                        self.assertEqual(after["status"], "stale")
                        self.assertEqual(after["source_status"], "match")
                        self.assertEqual(after["dependency_status"], "changed")
                        self.assertEqual(r.research_report()["states"], {"stale": 2})
                    else:
                        self.assertEqual(after["snapshot"], base["snapshot"])
                        self.assertEqual(after["status"], base["status"])
                        self.assertEqual(after["replay_status"], "missing")
                        self.assertEqual(after["restored_upstream"], [bid])
                        self.assertNotIn("stale", r.research_report()["states"])

    def test_edge_only_change_and_restoration(self):
        t = self.t
        ids = self.ids
        t.save_research_snapshot("开始")
        self.sync(
            "src",
            [],
            self.links[:2] + self.links[3:],
            False,
            True,
            t.list_research_snapshots()["cursor"],
        )
        status = self.r.verification_status(ids["C"])
        self.assertEqual(status["relation_changes"]["removed"], [(ids["D"], "Lean 导入")])
        self.assertEqual(status["status"], "stale")
        self.assertEqual(status["source_status"], "match")
        self.assertEqual(status["dependency_status"], "changed")
        diff = t.research_diff()
        self.assertEqual(diff["total"], 3)
        self.assertEqual(diff["roots"][0]["id"], ids["C"])
        self.assertEqual(diff["items"][0]["relations"]["removed"], [(ids["D"], "Lean 导入")])
        self.sync("src", [], self.links, dry_run=False)
        self.assertEqual(self.r.research_report()["states"], {"snapshot": 4})
        self.assertEqual(t.research_diff()["counts"]["restored"], 3)

    def test_shortest_path_and_scope(self):
        start = self.t.save_research_snapshot("起始")
        self.book.edit_item(self.ids["D"], text="D2")
        changed = self.t.save_research_snapshot("变化")
        report = self.t.research_diff(start["id"], changed["id"])
        self.assertEqual(report["counts"]["changed"], 1)
        self.assertEqual(report["counts"]["impacted"], 3)
        limited = self.t.research_diff(start["id"], changed["id"], layer_id=self.layer)
        self.assertEqual(limited["total"], 1)
        self.assertEqual(limited["roots"][0]["id"], self.ids["D"])
        row = limited["items"][0]
        self.assertEqual(row["stable_id"], "A")
        self.assertEqual(row["paths"][0]["nodes"], [self.ids[k] for k in "ACD"])
        self.assertEqual(
            self.r.verification_status(self.ids["A"])["paths"][0]["nodes"], row["paths"][0]["nodes"]
        )
        self.book.edit_item(self.ids["D"], text="D")
        restored = self.t.save_research_snapshot("恢复")
        again = Timeline(Notebook(self.book.path))
        self.assertEqual(again.research_diff(start["id"], changed["id"]), report)
        self.assertEqual(
            again.research_diff(changed["id"], restored["id"])["counts"]["restored"], 4
        )
        self.assertEqual(again.research_diff(start["id"])["counts"]["restored"], 4)
        self.assertEqual(again.research_diff()["total"], 0)
        self.assertEqual(len(again.list_research_snapshots()["snapshots"]), 3)

    def test_manual_decision_independent_and_guarded(self):
        i = self.ids["A"]
        state = self.r.verification_status(i)
        with self.assertRaises(ValueError):
            self.t.set_review(i, state["review_token"], "waived", "  ")
        self.t.set_review(i, state["review_token"], "confirmed", "手工检查")
        with self.assertRaises(ValueError):
            self.t.set_review(i, state["review_token"], "confirmed", "重复提交")
        curr = self.r.verification_status(i)
        self.assertEqual(
            (curr["manual_status"], curr["replay_status"], curr["status"]),
            ("confirmed", "missing", "snapshot"),
        )
        self.book.edit_item(self.ids["D"], text="D2")
        new = self.r.verification_status(i)
        self.assertEqual(new["manual_status"], "pending")
        self.t.set_review(i, new["review_token"], "waived", "本周暂缓")
        after = self.r.verification_status(i)
        self.assertEqual(
            (after["status"], after["manual_status"], after["replay_status"]),
            ("stale", "waived", "missing"),
        )
        self.assertEqual(len(after["review_history"]), 2)

    def test_replay_must_match_and_never_created_on_restore(self):
        i = self.ids["A"]
        s = self.r.verification_status(i)
        self.r.record_verification(i, s["snapshot"], "fixture", "test.log", sha("test"), "passed")
        self.book.edit_item(self.ids["D"], text="D changed")
        self.assertEqual(self.r.verification_status(i)["replay_status"], "stale")
        self.book.edit_item(self.ids["D"], text="D")
        now = self.r.verification_status(i)
        self.assertEqual((now["replay_status"], len(now["history"])), ("passed", 1))
        self.assertEqual(self.r.verification_status(self.ids["D"])["replay_status"], "missing")

    def test_snapshot_guard_paging_and_non_proof_links(self):
        a = self.t.save_research_snapshot("before")
        with self.assertRaises(ValueError):
            self.t.save_research_snapshot("bad", a["cursor"])
        self.book.link(self.ids["D"], self.ids["A"], "对照")
        self.assertEqual(self.r.research_report()["states"], {"snapshot": 4})
        self.book.add_object(self.files, "new", "新对象")
        self.book.annotate(self.ids["A"], "批注")
        r = self.t.research_diff(limit=1)
        self.assertEqual(r["counts"]["added"], 1)
        self.assertEqual(r["next_offset"], 1)
        self.assertEqual(r["counts"]["impacted"], 0)
        with self.assertRaises(ValueError):
            self.t.research_diff(a["id"], a["id"])

    def test_review_basis_change_across_layers(self):
        for kind, relation in (("lean", "Lean 导入"), ("text", "核验入口")):
            for decision in ("confirmed", "waived"):
                for remove in (False, True):
                    name = f"{kind}-{decision}-{remove}"
                    with self.subTest(case=name):
                        book = Notebook(self.folder / (name + ".db"))
                        research = Research(book)
                        timeline = Timeline(book)
                        sync = Sync(book).sync_objects
                        front = book.create_layer("A 层")["id"]
                        back = book.create_layer("B 层")["id"]
                        a = dict(stable_id="A", name="A", kind=kind, text="A", layer_id=front)
                        b = dict(
                            stable_id="B", name="B", kind="lean", text="def b := 1", layer_id=back
                        )
                        archive = {"archived_sha256": sha(b["text"])}
                        b["metadata"] = archive if remove else {}
                        batch = dict(
                            namespace=name,
                            objects=[a, b],
                            links=[dict(source="A", target="B", relation=relation)],
                        )
                        ids = sync(**batch, dry_run=False)["ids"]
                        aid, bid = ids["A"], ids["B"]
                        state = research.verification_status(aid)
                        timeline.set_review(aid, state["review_token"], decision, "测试用例")
                        old = research.verification_status(aid)
                        start = timeline.save_research_snapshot("期初")["id"]
                        b["metadata"] = {} if remove else archive
                        sync(**batch, dry_run=False)
                        new = research.verification_status(aid)
                        self.assertEqual(old["snapshot"], new["snapshot"])
                        self.assertNotEqual(old["review_basis"], new["review_basis"])
                        self.assertEqual(new["manual_status"], "pending")
                        if not remove:
                            self.assertEqual(old["status"], new["status"])
                        end = timeline.save_research_snapshot("期末")["id"]
                        for until in (None, end):
                            for scope in (None, front):
                                diff = timeline.research_diff(start, until, scope)
                                self.assertEqual(diff["total"], 2 if scope is None else 1)
                                self.assertEqual(diff["counts"]["impacted"], 1)
                                self.assertEqual(diff["counts"]["changed"], int(scope is None))
                                self.assertEqual([r["id"] for r in diff["roots"]], [bid])
                                impact = next(row for row in diff["items"] if row["id"] == aid)
                                self.assertEqual(impact["change"], "impacted")
                                self.assertEqual(
                                    (impact["before_review"], impact["after_review"]),
                                    (decision, "pending"),
                                )
                                self.assertEqual(
                                    [p["nodes"] for p in impact["paths"]], [[aid, bid]]
                                )
                                self.assertEqual(impact["paths"][0]["relations"], [relation])
                        self.assertEqual(timeline.research_diff(end)["total"], 0)

    def test_legacy_flag_is_not_sticky(self):
        i = self.ids["D"]
        with self.book._session(write=True) as tx:
            row = tx.read("object", id=i, project_id=self.book.pid)
            info = {**row["information"], "unbound_review": True}
            for value in ("modified", "D"):
                tx.update(
                    "object", i, {"information": {**info, "text": value}}, project_id=self.book.pid
                )
        self.assertEqual(self.r.research_report()["states"], {"snapshot": 4})
        self.assertTrue(self.r.verification_status(i)["restored"])
