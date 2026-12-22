import asyncio
import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from layerweave_math import Notebook
from layerweave_math.__main__ import server
from layerweave_math.discovery import CATALOG, build_catalog
from layerweave_math.research import Research, sha
from layerweave_math.sync import Sync


class ResearchTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.b = Notebook(Path(folder.name) / "work.db")
        self.sync = Sync(self.b).sync_objects
        self.r = Research(self.b)
        self.layer = self.b.create_layer("项目")["id"]
        self.obj = [
            dict(
                stable_id=k,
                name=k,
                layer_id=self.layer,
                kind="lean",
                text=f"def {k} := 1",
                position=j + 1,
            )
            for j, k in enumerate("ABC")
        ]
        self.edges = [
            dict(source="A", target="B", relation="Lean 导入"),
            dict(source="B", target="C", relation="Lean 导入"),
        ]

    def install(self):
        return self.sync("src", self.obj, self.edges, dry_run=False)["ids"]

    def receipt(self, item, result="passed"):
        token = self.r.verification_status(item)["snapshot"]
        return self.r.record_verification(
            item, token, "test toolchain", "fixture.log", sha("report"), result
        )

    def test_cached_tools_match_sdk(self):
        self.assertEqual(
            json.loads(CATALOG.read_bytes()), asyncio.run(build_catalog(server(self.b)))
        )

    def test_legacy_add_idempotence_and_adoption(self):
        def add(t):
            return self.b.add_object(self.layer, "A", t, metadata={"stable_id": "A"})

        a = add("one")
        self.assertEqual(a, add("one"))
        with self.assertRaisesRegex(ValueError, "已存在"):
            add("two")
        with self.assertRaisesRegex(ValueError, "existing_id"):
            self.install()
        self.obj[0]["existing_id"] = a["id"]
        self.assertEqual(self.install()["A"], a["id"])

    def test_repeat_sync_metadata_ownership_and_dry_run(self):
        self.obj[0]["metadata"] = {"obsolete": "remove"}
        before = self.b.path.read_bytes()
        preview = self.sync("src", self.obj, self.edges)
        self.assertEqual(self.b.path.read_bytes(), before)
        self.assertEqual((preview["created"], preview["links_created"]), (3, 2))
        ids = self.install()
        cursor = self.r.research_report()["cursor"]
        again = self.sync("src", self.obj, self.edges, dry_run=False)
        self.assertEqual(
            (again["created"], again["updated"], again["links_created"], again["cursor"]),
            (0, 0, 0, cursor),
        )
        first = ids["A"]
        note = self.b.annotate(first, "人工注释", line_start=1)
        self.b.edit_item(first, metadata={"human": "keep"})
        self.obj[0].update(text="def A := 2", metadata={"new": True})
        res = self.sync("src", self.obj, self.edges, dry_run=False)
        self.assertEqual(res["updated"], 1)
        r = self.b.read_item(first)
        self.assertEqual(r["metadata"], {"stable_id": "A", "new": True, "human": "keep"})
        self.assertEqual(r["annotations"][0]["id"], note["id"])
        self.assertTrue(r["annotations"][0]["stale"])
        self.assertEqual(self.sync("src", self.obj, self.edges)["updated"], 0)

    def test_only_owned_links_retired(self):
        ids = self.install()
        manual = self.b.link(ids["A"], ids["C"], "对照")["link_id"]
        self.sync("other", self.obj, self.edges, dry_run=False)
        preview = self.sync("src", [], [], prune_links=True)
        self.assertEqual(preview["links_retired"], 2)
        with self.assertRaises(ValueError):
            self.sync("src", [], [], False, True)
        self.b.annotate(ids["A"], "保留")
        with self.assertRaises(ValueError):
            self.sync("src", [], [], False, True, preview["cursor"])
        pr = self.sync("src", [], [], prune_links=True)
        self.sync("src", [], [], False, True, pr["cursor"])
        self.assertEqual(self.b.read_item(ids["A"])["links"][0]["link_id"], manual)
        self.assertEqual(self.r.research_report()["by_relation"], {"对照": 1, "Lean 导入": 2})
        self.assertEqual(self.r.research_report()["open_notes"], 1)
        self.assertEqual(self.sync("src", self.obj, self.edges, dry_run=False)["links_created"], 2)

    def test_atomicity_invalid_and_cyclic_graphs(self):
        loop = [*self.edges, dict(source="C", target="A", relation="Lean 导入")]
        with self.assertRaisesRegex(ValueError, "成环"):
            self.sync("src", self.obj, loop, dry_run=False)
        with self.assertRaises(ValueError):
            self.sync("src", self.obj[:1], self.edges, dry_run=False)
        with self.assertRaises(ValueError):
            self.sync("src", self.obj * 2)
        with patch.object(self.b, "_bind", side_effect=RuntimeError("interrupted")):
            with self.assertRaises(RuntimeError):
                self.install()
        self.assertEqual(self.b.search()["total"], 0)
        ids = self.install()
        with self.assertRaises(ValueError):
            self.b.link(ids["C"], ids["A"], "Lean 导入")
        self.b.link(ids["C"], ids["A"], "对照")
        self.b.link(ids["A"], ids["C"], "对照")
        self.assertEqual(self.r.research_report()["internal_links"], 4)

    def test_closure_history_and_toolchain(self):
        ids = self.install()
        a, c = ids["A"], ids["C"]
        first = self.receipt(a)
        self.b.link(a, c, "对照")
        self.b.annotate(a, "批注")
        self.assertEqual(self.r.verification_status(a)["status"], "passed")
        self.assertEqual(self.r.verification_status(a, toolchain="other")["status"], "stale")
        self.assertEqual(
            self.r.verification_status(a, report_sha256=sha("changed"))["status"], "stale"
        )
        self.assertEqual(self.r.verification_status(c)["downstream"], [a, ids["B"]])
        Notebook(self.b.path).edit_item(c, text="def C := 3")
        status = self.r.verification_status(a)
        self.assertEqual(status["status"], "stale")
        self.assertNotEqual(status["dependency_sha256"], first["dependency_sha256"])
        self.assertEqual(status["source_sha256"], first["source_sha256"])
        with self.assertRaisesRegex(ValueError, "重新核验"):
            self.r.record_verification(a, first["snapshot"], "test", "t", sha("old"), "passed")
        self.receipt(a, "failed")
        self.receipt(a)
        again = Research(Notebook(self.b.path)).verification_status(a)
        self.assertEqual(
            [row["result"] for row in again["history"]], ["passed", "failed", "passed"]
        )
        self.assertEqual(again["history"][-1], first)
        self.b.link(a, c, "数学前提")
        self.assertEqual(self.b.read_item(a)["verification"], "stale")

    def test_body_change_keeps_line_but_invalidates_claim(self):
        code = "theorem eq : 1 = 1 := by\n  rfl"
        md = {"archived_sha256": sha(code), "audit": "previous"}
        a = self.b.add_object(self.layer, "源码", code, "lean", metadata=md)["id"]
        claim = self.b.add_object(self.layer, "结论", "one", tags=["已核验快照"], metadata=md)["id"]
        self.b.link(claim, a, "核验入口")
        note = self.b.annotate(a, "声明", line_start=1)
        self.assertEqual(self.b.read_item(claim)["verification"], "snapshot")
        self.b.edit_item(a, text=code.replace("rfl", "sorry"))
        self.assertFalse(self.b.read_item(note["id"])["stale"])
        self.assertEqual(self.b.search(verification="stale")["total"], 2)
        self.assertEqual(self.b.search(tag="已核验快照")["total"], 0)
        stale = self.b.read_item(claim)
        self.assertNotIn("audit", stale["metadata"])
        self.assertEqual(stale["archived_metadata"]["audit"], "previous")
        self.assertEqual(self.r.research_report()["evidence_targets"][str(claim)], [a])
