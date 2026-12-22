import asyncio
from pathlib import Path
import sys
import tempfile
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def roundtrip(path):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-I", "-X", "utf8", "-m", "layerweave_math", "--db", str(path)],
    )

    async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
        await client.initialize()
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        assert len(tools) == 24, tools
        assert tools["canvas_screenshot"].annotations.readOnlyHint
        assert tools["read_item"].annotations.readOnlyHint
        assert tools["edit_item"].annotations.destructiveHint
        assert "self" not in tools["search"].inputSchema["properties"]

        async def call(tool_name, **kwargs):
            reply = await client.call_tool(tool_name, kwargs)
            assert not reply.isError, reply
            assert reply.structuredContent is not None, reply
            return reply.structuredContent

        assert (await call("outline"))["layers"] == []
        root = await call("create_layer", name="代数")
        lid = root["id"]
        lean = await call(
            "add_object",
            layer_id=lid,
            name="自反性",
            kind="lean",
            text="example (n : Nat) : n = n := by\n  rfl",
            tags=["等式"],
        )
        obj = lean["id"]
        await call("link", source_id=obj, target_id=lid, relation="属于")
        note = await call("annotate", target_id=obj, text="用了哪条规则？", line_start=2)
        found = await call("search", layer_id=lid, resolved=False)
        assert found["items"] == [note], found
        assert "rfl" in (await call("lean_source", layer_id=lid))["source"]
        invalid = await client.call_tool(
            "annotate", {"target_id": obj, "text": "行号无效", "line_start": 3}
        )
        assert invalid.isError
        assert tools["research_diff"].annotations.readOnlyHint
        assert not tools["set_review"].annotations.readOnlyHint
        base = await call("save_research_snapshot", name="首次")
        assert (await call("list_research_snapshots"))["snapshots"] == [base]
        item = await call("read_item", item_id=obj)
        assert item["annotations"] == [note]
        await call(
            "edit_item",
            item_id=obj,
            expected_version=item["version"],
            text="example (n : Nat) : n = n := rfl",
        )

    async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
        await client.initialize()
        diff = await call("research_diff", since_id=base["id"])
        assert diff["counts"]["changed"] == 1 and diff["items"][0]["id"] == obj
        state = await call("verification_status", item_id=obj)
        await call(
            "set_review",
            item_id=obj,
            expected_review_token=state["review_token"],
            decision="confirmed",
            note="临时测试",
        )
        assert (await call("verification_status", item_id=obj))["manual_status"] == "confirmed"
        result = await client.call_tool("search", {"stale": True})
        assert not result.isError, result
        rows = result.structuredContent["items"]
        assert len(rows) == 1 and rows[0]["id"] == note["id"], rows


class StdioTests(unittest.TestCase):
    def test_client_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            asyncio.run(asyncio.wait_for(roundtrip(Path(folder) / "数学 笔记.sqlite3"), timeout=60))
