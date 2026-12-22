"""A loopback-only browser client for the same Notebook used by stdio MCP."""

import argparse
from pathlib import Path
import threading
from urllib.parse import urlsplit
import webbrowser

from layerweave.support import api
from pydantic import validate_call, ValidationError, ConfigDict
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
import uvicorn

from .notebook import Notebook
from .references import References, Layout, Direction
from .link_notes import LinkNotes
from .sample import example
from .research import Research
from .timeline import Timeline
from .canvas import page, Canvas
from .snapshots import Snapshots


def workspace_api(book):
    def show(layer_id: int):
        return page(book, layer_id)

    def cursor():
        with book._session() as tx:
            return {"cursor": api.change_cursor(tx.connection)}

    board = Canvas(book)
    timeline = Timeline(book)
    diagrams = References(book)
    notes = LinkNotes(book)

    def reference_diagram(
        layer_id: int,
        source: str | None = None,
        layout: Layout = "auto",
        neighborhood: int | None = None,
        relations: list[str] | None = None,
        direction: Direction = "both",
        depth: int = 1,
        max_nodes: int | None = None,
        compact: bool = False,
    ):
        # Partial lines are expected while typing. Keep the last valid preview visible.
        try:
            return diagrams.reference_diagram(
                layer_id,
                source,
                layout,
                neighborhood,
                relations,
                direction,
                depth,
                max_nodes,
                compact,
            )
        except ValueError as exc:
            if source is None:
                raise
            return {"problem": str(exc)}

    methods = [
        reference_diagram,
        diagrams.save_reference_diagram,
        notes.read_link_note,
        notes.save_link_note,
        Snapshots(book).capture,
        Research(book).verification_status,
        Research(book).research_report,
        timeline.list_research_snapshots,
        timeline.research_diff,
        timeline.save_research_snapshot,
        timeline.set_review,
        board.canvas_move,
        board.reset_layout,
        show,
        cursor,
        book.outline,
        book.search,
        book.read_item,
        book.lean_source,
        book.create_layer,
        book.add_object,
        book.edit_item,
        book.annotate,
        book.link,
    ]
    return {
        m.__name__: validate_call(m, config=ConfigDict(strict=True, extra="forbid"))
        for m in methods
    }


def create_app(db: Path, sample: Path | None = None):
    if sample and db.resolve() == sample.resolve():
        raise ValueError("示例与个人工作簿需要不同的文件路径")
    books = {"main": workspace_api(Notebook(db))}
    if sample:
        books["sample"] = workspace_api(example(sample))

    async def dispatch(request: Request):
        origin = request.headers.get("origin")
        if (
            request.headers.get("x-layerweave") != "math"
            or request.headers.get("content-type", "").split(";")[0] != "application/json"
            or (origin and urlsplit(origin).netloc != request.headers.get("host"))
        ):
            return JSONResponse({"error": "仅接受本地工作簿页面的请求"}, 403)
        name = request.path_params["method"]
        space = request.path_params["space"]
        if name == "spaces":
            return JSONResponse({"spaces": list(books)})
        method = books.get(space, {}).get(name)
        if method is None:
            return JSONResponse({"error": "工作簿或操作不存在"}, 404)
        try:
            data = await request.json()
            if not isinstance(data, dict):
                raise ValueError("请求参数必须为对象")
            result = await run_in_threadpool(method, **data)
            return JSONResponse(result, headers={"Cache-Control": "no-store"})
        except ValidationError:
            return JSONResponse({"error": "请检查参数和数据类型"}, 422)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, 400)

    static = Path(__file__).parent / "static"
    return Starlette(
        routes=[
            Route("/api/{space}/{method}", dispatch, methods=["POST"]),
            Mount("/", app=StaticFiles(directory=static, html=True)),
        ],
        middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])],
    )


def main():
    parser = argparse.ArgumentParser(description="启动本地 LayerWeave Math 工作簿")
    parser.add_argument("--db", type=Path)
    parser.add_argument("--sample", type=Path, help="独立示例数据库，仅在首次打开时填入例题")
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument("--open", action="store_true", help="启动后打开浏览器")
    args = parser.parse_args()
    from .cli import ensure_book

    serve(ensure_book(args.db), args.sample, args.port, args.open)


def serve(db, sample, port, open_browser):
    app = create_app(db, sample)
    if open_browser:
        threading.Timer(1.3, webbrowser.open, args=(f"http://127.0.0.1:{port}/",)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)


if __name__ == "__main__":
    main()
