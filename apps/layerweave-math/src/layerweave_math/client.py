"""Local stdio client for discovery checks or a host without a native tool picker."""

import argparse
import asyncio
import json
from pathlib import Path
import sys
from time import perf_counter

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .discovery import CATALOG


async def run(db, batch):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-I", "-X", "utf8", "-m", "layerweave_math", "--db", str(db.resolve())],
    )
    t = perf_counter()
    async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
        handshake = await client.initialize()
        tools = await client.list_tools()
        ms = round(1000 * (perf_counter() - t))
        names = [item.name for item in tools.tools]
        expected = json.loads(CATALOG.read_bytes())["tools/list"]["tools"]
        if set(names) != {item["name"] for item in expected}:
            raise RuntimeError("工具目录与安装版本不一致")
        if not batch:
            result = await client.call_tool("outline", {})
            if result.isError:
                raise RuntimeError("目录读取失败")
            print(
                f"LayerWeave Math {handshake.serverInfo.version} · stdio OK · {ms} ms · {len(names)} 个工具"
            )
            print("  ".join(names))
            print(f"工作簿 {db.resolve()} · {len(result.structuredContent['layers'])} 层")
            print("本次检测只确认本地 MCP 通信。若 AI 工具列表未刷新，请开启新会话。")
            return
        requests = json.load(sys.stdin)
        if isinstance(requests, dict):
            requests = [requests]
        if not isinstance(requests, list):
            raise ValueError("请传入请求对象或数组")
        for call in requests:
            if call["tool"] not in names:
                raise ValueError("未找到工具 " + str(call["tool"]))
            result = await client.call_tool(call["tool"], call.get("arguments", {}))
            if result.isError:
                raise ValueError(result.content[0].text)
            print(
                result.model_dump_json(by_alias=True, exclude_none=True)
                if call["tool"] == "canvas_screenshot"
                else json.dumps(result.structuredContent, ensure_ascii=False),
                flush=True,
            )


def main():
    parser = argparse.ArgumentParser(
        description="检测 LayerWeave Math，或通过官方 MCP 客户端执行本地 JSON 请求"
    )
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument(
        "--batch", action="store_true", help="从标准输入读 JSON，逐项调用，首个错误时停止"
    )
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("工作簿不存在，请先启动网页建立工作簿")
    asyncio.run(run(args.db, args.batch))


if __name__ == "__main__":
    main()
