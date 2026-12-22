from contextlib import closing
import asyncio
import base64
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest

from layerweave.support import api
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from layerweave_math import Notebook
from layerweave_math.canvas import Canvas, page
from layerweave_math.sample import example
from layerweave_math.snapshots import Snapshots


class CanvasTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.book = example(Path(tmp.name) / "数学 工作簿.db")
        self.board = Canvas(self.book)

    def test_layout_is_separate_and_persistent(self):
        b = self.book
        before = b.lean_source(layer_id=3)
        data = page(b, 3)
        self.assertEqual(data["revision"], 0)
        self.assertEqual(data["portals"][0]["id"], 20)
        self.assertEqual(len(page(b, 2)["portals"]), 3)
        self.board.canvas_move(3, 4, -220.5, 600, 0)
        self.board.canvas_move(3, 7, 100, 100, 1)
        with self.assertRaises(ValueError):
            self.board.canvas_move(3, 4, 100, 100, 0)
        with self.assertRaises(ValueError):
            self.board.canvas_move(3, 99, 100, 100, 2)
        reopened = Notebook(b.path)
        self.assertEqual(page(reopened, 3)["layout"]["4"], {"x": -220.5, "y": 600})
        self.assertEqual(page(reopened, 2)["layout"], {})
        self.assertEqual(reopened.lean_source(layer_id=3), before)
        self.assertEqual(data["objects"], page(reopened, 3)["objects"])
        self.board.reset_layout(3, 2)
        self.assertEqual(page(reopened, 3)["layout"], {})
        with closing(api.open_database(b.path)) as db:
            self.assertEqual(api.read_changes(db)["changes"][-1]["kind"], "math_canvas")

    def test_input_and_snapshot_validation(self):
        shots = Snapshots(self.book)
        with self.assertRaises(ValueError):
            shots.canvas_locate("missing", 1, 2)
        for kw in [
            {"line": 0},
            {"center_x": 1},
            {"width": 3000},
            {"zoom": 0},
            {"item_id": 6, "center_x": 1, "center_y": 2},
        ]:
            with self.assertRaises(ValueError):
                asyncio.run(shots.canvas_screenshot(3, **kw))
        with self.assertRaises(ValueError):
            shots.capture(3, 0, 0, 1, 600, 480, -1)

    def test_mcp_real_image_and_pick(self):
        asyncio.run(self.exchange())

    async def exchange(self):
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-X", "utf8", "-m", "layerweave_math", "--db", str(self.book.path)],
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
            await client.initialize()

            async def call(name, **kw):
                out = await client.call_tool(name, kw)
                self.assertFalse(out.isError, str(out.content[0])[:400])
                return out.structuredContent

            preview = await call("reference_diagram", layer_id=3, source="n6 -->|形式化| n4")
            self.assertEqual(preview["edges"][0]["target"], 4)
            auto = await call("reference_diagram", layer_id=3)
            self.assertFalse(auto["custom"])
            simple = await call("reference_diagram", layer_id=3, compact=True)
            self.assertNotIn("source", simple)
            link = next(e["link_id"] for e in simple["edges"] if e["relation"] == "形式化")
            note = await call("read_link_note", link_id=link)
            saved = await call(
                "save_link_note",
                link_id=link,
                expected_revision=note["revision"],
                usage="归纳步",
                citation="L5",
            )
            self.assertEqual(saved["usage"], "归纳步")
            self.assertEqual((await call("read_link_note", link_id=link))["citation"], "L5")
            options = dict(
                layer_id=3,
                neighborhood=6,
                direction="outgoing",
                depth=2,
                relations=["形式化", "采用思路"],
                max_nodes=2,
            )
            clipped = await call("canvas_screenshot", detail="references", **options)
            self.assertTrue(clipped["diagram"]["truncated"])
            self.assertEqual(clipped["diagram"]["hidden_nodes"], 1)
            self.assertEqual(
                clipped["diagram"]["arrows"], (await call("reference_diagram", **options))["edges"]
            )
            chart = await call(
                "canvas_screenshot", layer_id=3, detail="references", width=1050, height=880
            )
            self.assertEqual(len(chart["diagram"]["arrows"]), 6)
            for edge in chart["diagram"]["arrows"]:
                x = 525 + (edge["label"][0] - chart["center_x"]) * chart["zoom"]
                y = 440 + (edge["label"][1] - chart["center_y"]) * chart["zoom"]
                picked = await call("canvas_locate", frame_id=chart["frame_id"], x=x, y=y)
                self.assertEqual(picked["reference"]["id"], edge["id"])
                if edge["relation"] == "形式化":
                    self.assertEqual(picked["reference"]["link_id"], link)
            local = await call(
                "canvas_screenshot", layer_id=3, detail="references", layout="right", neighborhood=6
            )
            self.assertEqual(len(local["diagram"]["arrows"]), 3)
            self.assertEqual(local["diagram"]["layout"], "right")
            local_graph = await call(
                "reference_diagram", layer_id=3, layout="right", neighborhood=6
            )
            self.assertEqual(local["diagram"]["arrows"], local_graph["edges"])
            old = await call(
                "canvas_screenshot",
                layer_id=3,
                detail="references",
                layout="list",
                width=1050,
                height=880,
            )
            first = old["diagram"]["arrows"][0]
            x = 525 + (old["diagram"]["node_x"] - 68 - old["center_x"]) * old["zoom"]
            y = 440 + (first["sy"] - old["center_y"]) * old["zoom"]
            picked = await call("canvas_locate", frame_id=old["frame_id"], x=x, y=y)
            self.assertEqual(picked["reference"]["id"], first["id"])
            result = await client.call_tool(
                "canvas_screenshot",
                {"layer_id": 3, "item_id": 6, "line": 5, "width": 960, "height": 640},
            )
            self.assertFalse(result.isError, str(result.content[0])[:400])
            image = result.content[0]
            self.assertEqual(image.type, "image")
            png = base64.b64decode(image.data)
            self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", png[16:24]), (960, 640))
            frame = result.structuredContent
            key = frame["frame_id"]
            hit = await call("canvas_locate", frame_id=key, x=480, y=320)
            self.assertEqual((hit["item_id"], hit["line"], hit["stale"]), (6, 5, False))
            self.assertAlmostEqual(hit["world_x"], frame["center_x"])
            await call(
                "canvas_move",
                layer_id=3,
                item_id=6,
                x=-800,
                y=-30,
                expected_revision=frame["revision"],
            )
            self.assertEqual(page(self.book, 3)["layout"]["6"]["x"], -800)
            old = await call("canvas_locate", frame_id=key, x=480, y=320)
            self.assertTrue(old["stale"])
            self.assertEqual(old["line"], 5)
            new = await call("canvas_screenshot", layer_id=3, center_x=-500, center_y=100, zoom=1)
            code = next(row for row in new["visible"] if row["item_id"] == 6)
            self.assertAlmostEqual(code["box_world"][0], -800, places=2)
            self.assertAlmostEqual(code["box_world"][1], -30, places=2)
            outside = await client.call_tool("canvas_locate", {"frame_id": key, "x": 960, "y": 0})
            self.assertTrue(outside.isError)
