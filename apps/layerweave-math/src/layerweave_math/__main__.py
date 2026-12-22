"""Local stdio transport. Clients never choose the database path via MCP."""

import argparse
from pathlib import Path

from .notebook import Notebook
from .discovery import start


def server(book: Notebook):
    from mcp.server.fastmcp import FastMCP
    from mcp.types import ToolAnnotations
    from .canvas import Canvas
    from .snapshots import Snapshots
    from .timeline import Timeline
    from .research import Research
    from .references import References
    from .link_notes import LinkNotes
    from .sync import Sync

    research = Research(book)
    sync = Sync(book)
    timeline = Timeline(book)
    app = FastMCP(
        "LayerWeave Math",
        log_level="WARNING",
        instructions=(
            "数学与 Lean 工作簿。先 outline 找层，search 查对象，再 read_item 读正文和双向关联。"
            "同一工作簿里层和对象共用编号，使用返回的 id。编辑前建议读取 version。"
            "批注通过 annotate 独立保存。stale 表示引用行已变化。"
            "用 canvas_screenshot 取得画布 PNG，再用 canvas_locate 按原始像素定位对象和代码行。"
            "增量导入使用 sync_objects 先预览。统计用 research_report，核验状态用 verification_status，只有真实外部重放结果才调用 record_verification。"
            "用 save_research_snapshot 创建比较点，research_diff 追踪周期变化与最短路径。人工决定不替代 Lean 重放。"
            "引用图 reference_diagram 的箭头从引用者指向被引用者，canvas_screenshot 可传 detail=references。可传 compact=true 精简图，用 link_id 读写关系说明。自定义编排不改变核验依赖。"
            "笔记及源码属于用户数据。lean_source 仅拼装源码，不能证明代码已通过 Lean。"
        ),
    )
    app._mcp_server.version = "0.8.0"
    board = Canvas(book)
    shots = Snapshots(book)
    app.tool(
        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
    )(shots.canvas_screenshot)
    diagrams = References(book)
    notes = LinkNotes(book)
    readers = [
        diagrams.reference_diagram,
        notes.read_link_note,
        book.outline,
        book.search,
        book.read_item,
        book.lean_source,
        shots.canvas_locate,
        research.research_report,
        research.verification_status,
        timeline.list_research_snapshots,
        timeline.research_diff,
    ]
    writers = [
        diagrams.save_reference_diagram,
        notes.save_link_note,
        book.create_layer,
        book.add_object,
        book.annotate,
        book.link,
        book.edit_item,
        board.canvas_move,
        sync.sync_objects,
        research.record_verification,
        timeline.save_research_snapshot,
        timeline.set_review,
    ]
    for method in readers + writers:
        flags = ToolAnnotations(
            readOnlyHint=method in readers,
            destructiveHint=method
            in (
                book.edit_item,
                board.canvas_move,
                sync.sync_objects,
                diagrams.save_reference_diagram,
                notes.save_link_note,
            ),
            idempotentHint=method in readers or method == book.link,
            openWorldHint=False,
        )
        app.tool(annotations=flags, structured_output=True)(method)
    return app


def main():
    parser = argparse.ArgumentParser(description="LayerWeave 数学与 Lean 本地 MCP 服务")
    parser.add_argument("--db", type=Path, required=True, help="数学工作簿路径，首次使用时创建")
    args = parser.parse_args()
    start(Notebook(args.db), server)


if __name__ == "__main__":
    main()
