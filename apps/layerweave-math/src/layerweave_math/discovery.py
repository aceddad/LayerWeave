"""Serve the SDK-generated catalog before importing the full MCP runtime.

No tool is executed here. Unexpected input, non-catalog operations, cancellation
and all calls are handed to the SDK using the original initialize exchange.
"""

import json
from pathlib import Path
import sys

CATALOG = Path(__file__).with_name("catalog.json")


async def build_catalog(app):
    from mcp.shared.version import SUPPORTED_PROTOCOL_VERSIONS

    options = app._mcp_server.create_initialization_options()
    # The app registers tools only. Never cache a changing resource or prompt catalog.
    assert not (
        await app.list_resources()
        or await app.list_resource_templates()
        or await app.list_prompts()
    )
    return {
        "versions": SUPPORTED_PROTOCOL_VERSIONS,
        "initialize": {
            "capabilities": options.capabilities.model_dump(
                mode="json", by_alias=True, exclude_none=True
            ),
            "serverInfo": {"name": options.server_name, "version": options.server_version},
            "instructions": options.instructions,
        },
        "tools/list": {
            "tools": [
                t.model_dump(mode="json", by_alias=True, exclude_none=True)
                for t in await app.list_tools()
            ]
        },
        "prompts/list": {"prompts": []},
        "resources/list": {"resources": []},
        "resources/templates/list": {"resourceTemplates": []},
        "ping": {},
    }


def start(book, create_server):
    if not CATALOG.exists():
        return create_server(book).run(transport="stdio")
    catalog = json.loads(CATALOG.read_bytes())
    replay = []
    initialized = False
    init_id = None
    while raw := sys.stdin.buffer.readline():
        try:
            packet = json.loads(raw)
        except (ValueError, UnicodeError):
            packet = None
        if not isinstance(packet, dict) or packet.get("jsonrpc") != "2.0":
            break
        method = packet.get("method")
        params = packet.get("params", {})
        if not isinstance(params, dict):
            break
        if (
            method == "notifications/initialized"
            and init_id is not None
            and not initialized
            and "id" not in packet
        ):
            initialized = True
            replay.append(raw)
            continue
        if type(packet.get("id")) not in (str, int):
            break
        if (
            method == "initialize"
            and init_id is None
            and params.get("protocolVersion") in catalog["versions"]
            and isinstance(params.get("capabilities"), dict)
            and isinstance(params.get("clientInfo"), dict)
        ):
            init_id = packet["id"]
            replay.append(raw)
            result = {**catalog["initialize"], "protocolVersion": params["protocolVersion"]}
        elif (
            initialized
            and method
            in ("tools/list", "resources/list", "resources/templates/list", "prompts/list", "ping")
            and not params.get("cursor")
        ):
            result = catalog[method]
        else:
            break
        reply = {"jsonrpc": "2.0", "id": packet["id"], "result": result}
        sys.stdout.buffer.write(json.dumps(reply, ensure_ascii=False).encode() + b"\n")
        sys.stdout.buffer.flush()
    else:
        return
    replay.append(raw)
    import anyio
    from mcp.server.stdio import stdio_server

    class Incoming:
        async def __aiter__(self):
            for packet in replay:
                yield packet
            async for line in anyio.wrap_file(sys.stdin.buffer):
                yield line

    class Outgoing:
        suppress = init_id is not None

        async def write(self, line):
            if self.suppress and json.loads(line).get("id") == init_id:
                self.suppress = False
                return
            sys.stdout.buffer.write(line.encode())

        async def flush(self):
            sys.stdout.buffer.flush()

    async def run():
        service = create_server(book)._mcp_server
        async with stdio_server(stdin=Incoming(), stdout=Outgoing()) as (read, write):
            await service.run(read, write, service.create_initialization_options())

    anyio.run(run)
