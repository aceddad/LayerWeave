import sys
import tempfile
import unittest
from pathlib import Path

from httpx import AsyncClient, ASGITransport
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from layerweave_math.webapp import create_app


class WebTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "math.sqlite3"
        app = create_app(self.db, self.db.with_name("sample.sqlite3"))
        self.web = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://127.0.0.1:8791",
            headers={"X-LayerWeave": "math"},
        )
        self.addAsyncCleanup(self.web.aclose)

    async def call(self, op, space="main", **args):
        result = await self.web.post(f"/api/{space}/{op}", json=args)
        result.raise_for_status()
        return result.json()

    async def test_separate_sample(self):
        self.assertIn("LayerWeave Math", (await self.web.get("/")).text)
        self.assertEqual((await self.call("outline"))["layers"], [])
        index = await self.call("outline", "sample")
        lid = next(layer["id"] for layer in index["layers"] if layer["name"] == "自然数求和公式")
        page = await self.call("show", "sample", layer_id=lid)
        self.assertEqual(len(page["objects"]), 3)
        self.assertEqual(len(page["links"]), 3)
        self.assertEqual(len(page["notes"]), 3)
        self.assertIn(
            "sum_formula", (await self.call("lean_source", "sample", layer_id=lid))["source"]
        )

    async def test_browser_mcp_round_trip(self):
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-X", "utf8", "-m", "layerweave_math", "--db", str(self.db)],
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
            await client.initialize()
            start = await self.call("cursor")
            layer = (await client.call_tool("create_layer", {"name": "自然数"})).structuredContent
            obj = await self.call(
                "add_object",
                layer_id=layer["id"],
                name="自反",
                kind="lean",
                text="example : 1 = 1 := by\n  rfl",
            )
            note = (
                await client.call_tool(
                    "annotate", {"target_id": obj["id"], "text": "来自 MCP", "line_start": 2}
                )
            ).structuredContent
            page = await self.call("show", layer_id=layer["id"])
            self.assertGreater(page["cursor"], start["cursor"])
            self.assertEqual(page["notes"][0]["id"], note["id"])
            await self.call(
                "edit_item",
                item_id=obj["id"],
                text="example : 1 = 1 := rfl",
                expected_version=obj["version"],
            )
            stale = (await client.call_tool("search", {"stale": True})).structuredContent
            self.assertEqual(stale["items"][0]["id"], note["id"])
            conflict = await self.web.post(
                "/api/main/edit_item",
                json={"item_id": obj["id"], "text": "旧稿", "expected_version": obj["version"]},
            )
            self.assertEqual(conflict.status_code, 400)

    async def test_reject_unknown_method_host_or_origin(self):
        for headers, code in [
            ({"host": "unrelated.invalid"}, 400),
            ({"origin": "http://example.invalid"}, 403),
            ({"x-layerweave": ""}, 403),
        ]:
            r = await self.web.post(
                "/api/main/create_layer", json={"name": "禁止写入"}, headers=headers
            )
            self.assertEqual(r.status_code, code)
        self.assertEqual((await self.web.post("/api/main/_get", json={})).status_code, 404)
        self.assertEqual(
            (await self.web.post("/api/main/create_layer", json={"name": 5})).status_code, 422
        )
        self.assertEqual((await self.call("outline"))["layers"], [])
