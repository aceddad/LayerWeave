"""Read the example created by demo.py through a short-lived stdio client and print Markdown."""

import asyncio
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

FOLDER = Path(__file__).resolve().parents[1] / "output" / "example"


async def preview():
    db = FOLDER / "example.sqlite3"
    if not db.is_file():
        raise FileNotFoundError(db)
    params = StdioServerParameters(
        command=sys.executable, args=["-I", "-X", "utf8", "-m", "layerweave_math", "--db", str(db)]
    )
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()

        async def call(tool, **kw):
            result = await session.call_tool(tool, kw)
            if result.isError:
                raise RuntimeError(result.content)
            return result.structuredContent

        index = await call("outline")
        group, problem, application = index["layers"]
        layer = await call("read_item", item_id=problem["id"])
        equation, idea, proof = layer["objects"]
        practice = layer["annotations"][0]
        code = await call("read_item", item_id=proof["id"])
        pending = await call("search", layer_id=group["id"], tag="待复习", resolved=False)
        note = await call("read_item", item_id=pending["items"][0]["id"])
        reply = note["annotations"][0]
        reuse = next(
            e for e in code["links"] if e["direction"] == "incoming" and e["relation"] == "依赖"
        )
        other = await call("read_item", item_id=reuse["item_id"])
        source = await call("lean_source", object_ids=[proof["id"], other["id"]])
        assert source["source"] == (FOLDER / "ZeroAdd.lean").read_text(encoding="utf-8")
        return f"""# {group["name"]}

下文来自示例工作簿的 MCP 读回结果。两个题目共用一个引理。编号由 LayerWeave 生成。

## {problem["name"]}

**命题**　${equation["preview"]}$

**{idea["name"]}**　{idea["preview"]}

```lean
{code["text"]}
```

**对象 #{proof["id"]} · 第 {note["anchor"]["line_start"]} 行**　{"、".join(note["tags"])}

> `{note["anchor"]["quote"].strip()}`
>
> {note["text"]}
>
> **回复**　{reply["preview"]}

**整题练习**　{practice["preview"]}

## {application["name"]}

对象 #{other["id"]} 通过「{reuse["relation"]}」指向 #{proof["id"]}。从引理也能反查到这次使用。

```lean
{other["text"]}
```

## 下次从哪里接着看

| 想做的事 | 工具调用 |
|---|---|
| 查这个项目里待复习的未解决批注 | `search(layer_id={group["id"]}, tag="待复习", resolved=false)` |
| 看原文、引用关系与批注 | `read_item(item_id={proof["id"]})` |
| 读批注的回复 | `read_item(item_id={note["id"]})` |
| 只读出两段 Lean 代码 | `lean_source(object_ids=[{proof["id"]}, {other["id"]}])` |

[合并后的 Lean 源文件](ZeroAdd.lean) 中，第 1 至 5 行来自对象 #{proof["id"]}，第 7 至 8 行来自对象 #{other["id"]}。文字和批注保留在工作簿内。

[返回使用指南](../../docs/usage.md)
"""


if __name__ == "__main__":
    print(asyncio.run(preview()))
