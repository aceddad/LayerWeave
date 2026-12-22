"""Entry points shared by the wheel, uv and the npm launcher."""

from __future__ import annotations

import argparse
from importlib.metadata import version
import os
from pathlib import Path
import sys


def data_dir():
    if os.name == "nt":
        return (
            Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
            / "LayerWeave"
            / "Math"
        )
    return (
        Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
        / "layerweave-math"
    )


def workbook(path=None):
    explicit = path or os.environ.get("LAYERWEAVE_MATH_DB")
    return Path(explicit).expanduser().resolve() if explicit else data_dir() / "math.sqlite3"


def ensure_book(path=None):
    db = workbook(path)
    if path is None:
        db.parent.mkdir(parents=True, exist_ok=True)
    return db


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    # Keep old stdio configs using "layerweave-math --db FILE" working.
    if args and args[0].startswith("--db"):
        args.insert(0, "mcp")
    if not args:
        args = ["web"]
    parser = argparse.ArgumentParser(
        prog="layerweave-math",
        description="数学与 Lean 工作簿。无参数打开网页。使用 --db 指定已有工作簿。",
    )
    parser.add_argument(
        "-V", "--version", action="version", version="%(prog)s " + version("layerweave-math")
    )
    commands = parser.add_subparsers(dest="command", required=True)
    web = commands.add_parser("web", help="运行本地网页")
    web.add_argument("--sample", type=Path, help="独立示例工作簿")
    web.add_argument("--port", type=int, default=8791)
    web.add_argument(
        "--open", action=argparse.BooleanOptionalAction, default=True, help="启动后自动打开浏览器"
    )
    mcp = commands.add_parser("mcp", help="启动 stdio MCP 服务")
    location = commands.add_parser("path", help="显示工作簿路径，不创建数据库")
    for sub in (web, mcp, location):
        sub.add_argument("--db", type=Path, help="工作簿文件。优先于 LAYERWEAVE_MATH_DB")
    opts = parser.parse_args(args)
    if opts.command == "path":
        print(workbook(opts.db))
        return
    db = ensure_book(opts.db)
    if opts.command == "web":
        from .webapp import serve

        sample = opts.sample
        if not sample and not opts.db and not os.environ.get("LAYERWEAVE_MATH_DB"):
            sample = data_dir() / "sample.sqlite3"
        serve(db, sample, opts.port, opts.open)
        return
    from .__main__ import server
    from .discovery import start
    from .notebook import Notebook

    start(Notebook(db), server)
