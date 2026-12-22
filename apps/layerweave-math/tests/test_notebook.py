from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from layerweave.support import api
from layerweave.tool.builtin.usage.validation.recheck import recheck
from layerweave_math import Notebook


class NotebookTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "math.sqlite3"
        self.book = b = Notebook(self.path)
        self.group = b.create_layer("组合数学")["id"]
        self.problem = b.create_layer("自然数", self.group, "题目")["id"]
        self.proof = b.add_object(
            self.problem,
            "例子",
            "example : 1 = 1 := by\r\n  rfl",
            "lean",
            ["证明", "证明"],
            {"file": "Demo.lean", "n": 2},
        )["id"]

    def test_load_kernel_and_validate(self):
        b = self.book
        b.annotate(self.proof, "反身性", line_start=2)
        with closing(api.open_database(self.path)) as db:
            obj = api.load_object(db, b.pid, self.proof)
            self.assertEqual(obj.information["tags"], ["证明"])
            result = recheck(db, b.pid)
            self.assertEqual(result["issues"], [])
            changes = api.read_changes(db)["changes"]
            self.assertEqual(changes[-1]["operation_id"], changes[-2]["operation_id"])
            self.assertEqual(changes[-1]["kind"], "bind")
            self.assertEqual(changes[-2]["kind"], "object")

    def test_rollback_if_bind_fails(self):
        b = self.book
        with patch.object(b, "_bind", side_effect=RuntimeError("bind failed")):
            with self.assertRaises(RuntimeError):
                b.annotate(self.proof, "应回滚")
        self.assertEqual(Notebook(self.path).outline()["annotation_count"], 0)
        self.assertEqual(b.search(query="回滚")["total"], 0)

    def test_scope_and_replies(self):
        b = self.book
        q = b.annotate(self.proof, "为什么？", ["问题"], 2)
        answer = b.annotate(q["id"], "因为两边相同。")
        other = b.annotate(self.group, "项目说明")
        self.assertEqual(b.search(layer_id=self.problem, resolved=False)["items"], [q, answer])
        self.assertEqual(b.search(layer_id=self.group, recursive=False)["items"], [other])
        self.assertEqual(b.search(layer_id=self.group, tag="问题")["items"], [q])
        self.assertEqual(b.read_item(q["id"])["annotations"], [answer])
        b.edit_item(q["id"], resolved=True)
        self.assertEqual(b.search(resolved=True)["total"], 1)
        self.assertEqual(b.search(layer_id=self.group, resolved=False)["total"], 2)

    def test_version_conflict_anchor_and_repair(self):
        b = self.book
        old = b.read_item(self.proof)
        note = b.annotate(self.proof, "反身性", line_start=2)
        b.edit_item(
            self.proof,
            expected_version=old["version"],
            text="-- 例子\n" + old["text"],
            metadata={"n": 4},
        )
        again = Notebook(self.path)
        current = again.read_item(self.proof)
        self.assertEqual(current["metadata"], {"file": "Demo.lean", "n": 4})
        self.assertEqual(again.search(stale=True)["total"], 1)
        self.assertEqual(current["annotations"][0]["anchor"]["quote"], "  rfl")
        with self.assertRaisesRegex(ValueError, "已修改"):
            again.edit_item(self.proof, expected_version=old["version"], text="覆盖")
        self.assertEqual(again.read_item(self.proof), current)
        fixed = again.edit_item(note["id"], line_start=3, resolved=True)
        self.assertFalse(fixed["stale"])
        self.assertEqual(again.search(stale=True)["total"], 0)

    def test_search_pages_and_kinds(self):
        b = self.book
        b.add_object(self.problem, "符号", "∀ n : ℕ", "我的类型", ["符号"])
        self.assertEqual(b.search("demo.LEAN")["total"], 1)
        self.assertEqual(b.search("∀", tag="符号", kind="我的类型")["total"], 1)
        page = b.search(limit=1)
        self.assertEqual(page["total"], 2)
        self.assertEqual(page["next_offset"], 1)
        self.assertEqual(b.search(offset=1)["items"][0]["kind"], "我的类型")
        self.assertIsNone(b.search(offset=1)["next_offset"])

    def test_moves_rollback_and_links(self):
        b = self.book
        layer = b.create_layer("另一个项目")["id"]
        note = b.annotate(self.proof, "随对象移动")
        link = b.link(layer, self.proof, "引用")
        self.assertFalse(b.link(layer, self.proof, "引用")["created"])
        self.assertEqual(b.read_item(self.proof)["links"][0]["link_id"], link["link_id"])
        b.edit_item(self.proof, destination_id=layer)
        self.assertEqual(b.search(layer_id=self.problem)["total"], 0)
        self.assertEqual(b.search(layer_id=layer, kind="annotation")["items"], [note])
        with self.assertRaisesRegex(ValueError, "成环"):
            b.edit_item(self.group, destination_id=self.problem, name="必须回滚")
        self.assertEqual(b.read_item(self.group)["name"], "组合数学")
        b.edit_item(layer, destination_id=self.problem)
        b.edit_item(self.problem, destination_id=0)
        self.assertIsNone(b.read_item(self.problem)["parent_id"])
        with closing(api.open_database(self.path)) as db:
            self.assertEqual(recheck(db, b.pid)["issues"], [])

    def test_lean_order_and_map(self):
        b = self.book
        plain = b.add_object(self.problem, "草稿", "中文正文")
        a = b.add_object(self.problem, "先", "-- A\n", "lean")
        b.edit_item(self.proof, position=10)
        b.annotate(self.proof, "不可混入")
        result = b.lean_source(layer_id=self.problem)
        self.assertEqual(result["source"], "-- A\n\nexample : 1 = 1 := by\n  rfl\n")
        self.assertEqual(
            [(r["line_start"], r["line_end"]) for r in result["spans"]], [(1, 1), (3, 4)]
        )
        self.assertEqual(result, b.lean_source(object_ids=[a["id"], self.proof]))
        self.assertEqual(result["spans"][1]["version"], b.read_item(self.proof)["version"])
        with self.assertRaises(ValueError):
            b.lean_source(object_ids=[self.proof, plain["id"]])
        with self.assertRaises(ValueError):
            b.lean_source(layer_id=self.group)

    def test_invalid_inputs(self):
        b = self.book
        actions = [
            lambda: b.annotate(self.group, "备注", line_start=1),
            lambda: b.annotate(self.proof, "备注", line_start=2, line_end=1),
            lambda: b.annotate(self.proof, "备注", line_start=3),
            lambda: b.annotate(999, "备注"),
            lambda: b.add_object(b.notes, "无效", "隐藏"),
            lambda: b.add_object(self.problem, "无效", "伪造", "annotation"),
            lambda: b.link(self.proof, self.problem, "annotates"),
            lambda: b.edit_item(self.problem, resolved=True),
            lambda: b.edit_item(self.proof, position=0),
            lambda: b.edit_item(self.proof, destination_id=0),
            lambda: b.search(limit=0),
        ]
        for action in actions:
            with self.subTest(action=action), self.assertRaises(ValueError):
                action()
        self.assertEqual(b.search()["total"], 1)

    def test_reclassify_without_losing_notes(self):
        b = self.book
        note = b.annotate(self.proof, "补充", line_start=1)
        b.edit_item(self.proof, kind="草稿")
        self.assertEqual(b.search(kind="lean")["total"], 0)
        self.assertEqual(b.read_item(self.proof)["annotations"], [note])
        b.edit_item(self.proof, kind="lean")
        with self.assertRaises(ValueError):
            b.edit_item(note["id"], kind="lean")
        self.assertEqual(b.search(kind="lean")["total"], 1)

    def test_concurrent_appends(self):
        b = self.book
        with ThreadPoolExecutor(max_workers=4) as pool:
            writes = list(pool.map(lambda i: b.add_object(self.problem, str(i), "α"), range(8)))
        self.assertEqual(sorted(r["position"] for r in writes), list(range(2, 10)))
        self.assertEqual(len({r["id"] for r in writes}), 8)

    def test_other_project_untouched(self):
        path = api.initialize_database(self.path.with_name("other.sqlite3"))
        with closing(api.open_database(path)) as db, api.transaction(db) as tx:
            tx.create("project", {"name": "其他项目"})
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            Notebook(path)
        self.assertEqual(path.read_bytes(), before)
