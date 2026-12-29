"""Integration coverage for diagrams, with and without an installed database."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from layerweave.models import Data, DataLayer, Text, TextLayer
from layerweave.support.api import (
    change_cursor, initialize_database, load_object, open_database, read_record,
    save_layer, save_object, table_specs, transaction,
)
from layerweave.tool.builtin.usage.diagram import (
    diagram_information, generate_diagram, parse_diagram, read_diagram,
    remap_diagram, resolve_diagram,
)
from layerweave.tool.builtin.usage.editing.tree_service import copy_subtree, transfer_subtree
from layerweave.tool.builtin.usage.exchange import export_project, import_project
from layerweave.tool.builtin.usage.undo.service import undo_operation


class SyntaxTests(unittest.TestCase):
    def test_unicode_chain_literals_comments_and_normalized_ids(self):
        source = ('%% #7\nflowchart LR\n甲["带 ] 和 \\"引号\\""] -->|"a|b"| n7 --> 3#7\n'
                  '#7[引理]\n2#7 --> 甲\nstand-alone')
        graph = parse_diagram(source, project_id=3)
        self.assertEqual([n["key"] for n in graph["nodes"]], ["甲", "3#7", "2#7", "stand-alone"])
        self.assertEqual(graph["nodes"][0]["title"], '带 ] 和 "引号"')
        self.assertEqual(graph["nodes"][1]["title"], "引理")
        self.assertEqual(graph["edges"][0]["relation"], "a|b")
        self.assertEqual(graph["edges"][1]["source"], graph["edges"][1]["target"])
        self.assertEqual(graph["layout"], "right")
        self.assertTrue(all(e["bind_id"] is None for e in graph["edges"]))
        self.assertNotIn("x", graph["nodes"][0])

    def test_syntax_reports_line_and_rejects_partial_statements(self):
        for error in ("A -->", "A -->|| B", "n0", "0#1", "#0", "#9999999999999999999999",
                      'A["wrong]', 'A["bad\\q"]', "A -->|bad B", "A[x] --> A[y]",
                      "A <--> B", "A --> B; C", "graph BT", "flowchart LR", "click A run()"):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, "第 3 行"):
                parse_diagram("graph TD\n%% 注\n" + error)
        with self.assertRaises(ValueError):
            parse_diagram("%% only comments\n")

    def test_remap_rewrites_only_real_tokens_once(self):
        source = '%% #1\n#1[标题 #1] -->|"n2 #1"| n2 --> A[3#2] --> 9#2'
        mapping = {"object": [{"old_id": 1, "new_id": 2}, {"old_id": 2, "new_id": 3}]}
        with self.assertRaisesRegex(ValueError, "9#2"):
            remap_diagram(source, mapping, project_id=3)
        result = remap_diagram(source, mapping, project_id=3, keep_external=True)
        self.assertEqual(result, '%% #1\n3#2[标题 #1] -->|"n2 #1"| 3#3 --> A[3#2] --> 9#2')
        with self.assertRaisesRegex(ValueError, "project_id"):
            diagram_information("#8 --> X")
        self.assertEqual(diagram_information("A-->B")["data"]["source"], "A-->B")

    def test_offline_cli_and_line_error(self):
        command = [sys.executable, "-X", "utf8", "-B", "-m", "layerweave.tool.builtin.usage.diagram.cli", "read"]
        def run(source):
            return subprocess.run(command + ["--source-file", "-", "--compact"], input=source,
                                  capture_output=True, text=True, encoding="utf-8", timeout=20)
        ok = run("flowchart TD\n甲 --> 乙")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout)["nodes"][0]["title"], "甲")
        invalid = run("A\nB -->")
        self.assertNotEqual(invalid.returncode, 0)
        self.assertIn("第 2 行", invalid.stderr)
        self.assertNotIn("Traceback", invalid.stderr)


class DiagramTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = initialize_database(Path(temp.name) / "test.sqlite3")
        self.c = open_database(self.path)
        self.addCleanup(self.c.close)
        with transaction(self.c) as w:
            self.p, self.q = [w.create("project", {"name": name})["id"] for name in ("甲", "乙")]
        self.layer = self.save(TextLayer(name="项目甲"))
        self.a, self.b, self.d = [self.save(Text(layer=self.layer, name=name,
                                                information={"text": "无需返回的原文"}))
                                  for name in ("结论甲", "引理", "结论乙")]
        self.diagrams = self.save(DataLayer(name="关系图", father=self.layer))
        self.other = self.save(DataLayer(name="项目乙"), self.q)
        self.remote = self.save(Data(layer=self.other, name="同号对象", information={"data": None}), self.q)

    def save(self, obj, project=None):
        result = (save_layer if isinstance(obj, (DataLayer, TextLayer)) else save_object)(
            self.c, project or self.p, obj)
        self.assertTrue(result["ok"], result)
        return obj.id

    def link(self, a, b, label="依赖", project=None, kind="object"):
        with transaction(self.c) as w:
            return w.create("bind", {"source_kind": "object", "source_project_id": self.p,
                                      "source_id": a, "target_kind": kind,
                                      "target_project_id": project or self.p, "target_id": b,
                                      "tips": label})["id"]

    def diagram(self, source, **kwargs):
        return self.save(Data(name="草图", layer=self.diagrams,
                              information=diagram_information(source, project_id=self.p, **kwargs)))

    def test_real_layer_same_numbers_stale_reference_and_editable_label(self):
        self.assertEqual(self.a, self.remote)
        source = f"#{self.layer} --> #{self.a}[显示名] --> {self.q}#{self.remote} --> A --> #900"
        parsed = parse_diagram(source)
        graph = resolve_diagram(self.c, parsed, project_id=self.p)
        root, local, remote, temp, stale = graph["nodes"]
        self.assertEqual(root["kind"], "layer")
        self.assertEqual((local["title"], local["name"]), ("显示名", "结论甲"))
        self.assertNotEqual(local["key"], remote["key"])
        self.assertEqual(remote["name"], "同号对象")
        self.assertEqual(temp["kind"], "sketch")
        self.assertEqual(stale["status"], "missing")
        self.assertEqual(len(graph["issues"]), 1)
        self.assertEqual(graph["edges"][1]["target"], remote["key"])
        self.assertNotIn("无需返回的原文", json.dumps(graph, ensure_ascii=False))
        self.assertEqual(parsed["nodes"][0]["status"], "unresolved")

    def test_data_crud_undo_and_diagram_reference_does_not_expand(self):
        drawing = self.diagram(f"#{self.a} --> A", layout="right")
        second = self.diagram(f"#{drawing} --> B")
        obj = load_object(self.c, self.p, drawing)
        obj.information = diagram_information(f"#{second} --> #{drawing}", project_id=self.p)
        changed = save_object(self.c, self.p, obj)
        cursor = change_cursor(self.c)
        stored = read_diagram(self.c, self.p, drawing)
        self.assertEqual([n["id"] for n in stored["nodes"]], [second, drawing])
        self.assertEqual(stored["origin"], "data")
        self.assertEqual(change_cursor(self.c), cursor)
        self.assertEqual(read_record(self.c, "bind"), [])
        self.assertTrue(undo_operation(self.c, changed["operation_id"])["ok"])
        restored = read_diagram(self.c, self.p, drawing)
        self.assertEqual(restored["layout"], "right")
        self.assertEqual(restored["nodes"][0]["id"], self.a)
        self.assertEqual(read_diagram(self.c, self.p, drawing, layout="list")["layout"], "list")

    def test_wrong_payload_and_bad_input_are_explicit(self):
        for entity in (self.a, 999):
            with self.assertRaises(ValueError):
                read_diagram(self.c, self.p, entity)
        with self.assertRaisesRegex(ValueError, "format"):
            read_diagram(self.c, self.q, self.remote)
        for invalid in (None, 4, {}, []):
            row = self.save(Data(layer=self.diagrams, information={
                "data": {"format": "layerweave.diagram/v1", "source": invalid}}))
            with self.assertRaisesRegex(ValueError, "information.data.source"):
                read_diagram(self.c, self.p, row)
        with self.assertRaises(ValueError):
            read_diagram(self.c, self.p, self.a, source="A")
        with self.assertRaisesRegex(ValueError, "project_id"):
            read_diagram(self.c, source="#1")

    def test_read_only_bind_roundtrip_never_attaches_real_ids_to_sketch(self):
        labels = ['依赖 | "说明"\n次行', "", " 备注 "]
        bind_ids = [self.link(self.a, self.remote, label, project=self.q) for label in labels]
        bind_ids.append(self.link(self.a, self.layer, kind="layer"))
        before = (change_cursor(self.c), table_specs(self.c))
        self.c.execute("PRAGMA query_only = ON")
        graph = generate_diagram(self.c, self.p, self.a, layout="right")
        self.assertEqual([e["bind_id"] for e in graph["edges"]], bind_ids)
        self.assertEqual(len(graph["nodes"]), 3)
        sketch = read_diagram(self.c, self.p, source=graph["source"])
        self.assertEqual([e["relation"] for e in sketch["edges"]], labels + ["依赖"])
        self.assertTrue(all(e["bind_id"] is None for e in sketch["edges"]))
        self.assertEqual(sketch["layout"], "right")
        self.assertEqual([n["key"] for n in sketch["nodes"]], [n["key"] for n in graph["nodes"]])
        self.assertEqual((change_cursor(self.c), table_specs(self.c)), before)

    def test_filter_before_expansion_both_does_not_turn_at_shared_target(self):
        self.link(self.a, self.b)
        self.link(self.d, self.b)
        self.link(self.b, self.layer, "参考", kind="layer")
        graph = generate_diagram(self.c, self.p, self.a, direction="both", relations=["依赖"])
        self.assertEqual([n["id"] for n in graph["nodes"]], [self.a, self.b])
        users = generate_diagram(self.c, self.p, self.b, direction="incoming", compact=True)
        self.assertEqual([n["id"] for n in users["nodes"]], [self.b, self.a, self.d])
        self.assertNotIn("source", users)
        self.assertNotIn("x", users["nodes"][0])
        self.assertNotIn("points", users["edges"][0])
        self.assertEqual(users["edges"][0]["target"], users["nodes"][0]["key"])
        self.assertFalse(generate_diagram(self.c, self.p, self.a, relations=[])["edges"])

    def test_cycles_and_truncation_keep_endpoints(self):
        for a, b in [(self.a, self.b), (self.b, self.a), (self.a, self.a), (self.b, self.d)]:
            self.link(a, b)
        all_edges = generate_diagram(self.c, self.p, self.a, direction="both", max_depth=50)
        self.assertEqual(len(all_edges["edges"]), 4)
        self.assertEqual([n["depth"] for n in all_edges["nodes"]], [0, 1, 2])
        self.assertFalse(all_edges["truncated"])
        for key, value in [("max_nodes", 2), ("max_edges", 1)]:
            graph = generate_diagram(self.c, self.p, self.a, **{key: value})
            self.assertEqual(graph["truncation_reasons"], [key])
            self.assertTrue(graph["truncated"])
            keys = {n["key"] for n in graph["nodes"]}
            self.assertTrue(all({e["source"], e["target"]} <= keys for e in graph["edges"]))
        self.assertFalse(generate_diagram(self.c, self.p, self.a, max_depth=0)["edges"])

    def test_deleted_or_mistyped_bind_target_cannot_become_real_by_number(self):
        self.link(self.a, self.b)
        self.link(self.a, self.layer)  # This number belongs to a layer.
        self.link(self.a, self.layer, kind="layer")
        with transaction(self.c) as w:
            w.delete("object", self.b, project_id=self.p)
        plan = generate_diagram(self.c, self.p, self.a)
        self.assertEqual(len(set(n["key"] for n in plan["nodes"])), 4)
        self.assertIsNone(plan["source"])
        self.assertEqual(len(plan["issues"]), 2)
        self.assertEqual({n["key"] for n in plan["nodes"] if n["status"] == "missing"},
                         {issue["key"] for issue in plan["issues"]})
        self.assertEqual(len(plan["edges"]), 3)

    def test_copy_keeps_source_until_explicit_retargeting(self):
        drawing = self.diagram(f"#{self.layer} -->|#{self.a}| #{self.a} --> A")
        source = read_diagram(self.c, self.p, drawing)["source"]
        for dest in (self.p, self.q):
            copied = (copy_subtree(self.c, self.p, self.layer) if dest == self.p else
                      transfer_subtree(self.c, self.p, self.layer, dest))
            self.assertTrue(copied["ok"], copied)
            mapping = copied["data"]["id_map"]
            ids = {row["old_id"]: row["new_id"] for row in mapping["object"]}
            retained = read_diagram(self.c, dest, ids[drawing])
            self.assertEqual(retained["source"], source)
            self.assertEqual(retained["nodes"][1]["project_id"], self.p)
            new_source = remap_diagram(source, mapping, project_id=self.p, target_project_id=dest)
            self.assertIn(f"-->|#{self.a}| {dest}#{ids[self.a]} ", new_source)
            self.assertIn(f"{dest}#{copied['data']['layer_id']}", new_source)

    def test_exchange_copy_with_existing_number_and_nested_diagram_reference(self):
        drawing = self.diagram(f"#{self.a} --> A")
        second = self.diagram(f"#{drawing} --> B")
        doc = export_project(self.c, self.p, op="add")
        result = import_project(self.c, doc, project_id=self.q)
        self.assertTrue(result["ok"], result)
        mapping = result["data"]["id_map"]
        ids = {row["source"]["id"]: row["target"]["id"] for row in mapping
               if row["source"]["kind"] == "object"}
        obj = load_object(self.c, self.q, ids[second])
        data = obj.information["data"]
        data["source"] = remap_diagram(data["source"], mapping)
        self.save(obj, self.q)
        node = read_diagram(self.c, self.q, obj.id)["nodes"][0]
        self.assertEqual((node["project_id"], node["id"]), (self.q, ids[drawing]))

    def test_database_cli(self):
        drawing = self.diagram(f"#{self.a} --> A")
        self.link(self.a, self.b)
        for mode, args in (("read", ["--object-id", str(drawing)]),
                           ("generate", [str(self.a), "--relations", "依赖"])):
            cmd = [sys.executable, "-X", "utf8", "-B", "-m",
                   "layerweave.tool.builtin.usage.diagram.cli", mode, str(self.path),
                   str(self.p), *args, "--compact"]
            result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(json.loads(result.stdout)["edges"]), 1)
