"""CLI for offline sketches, Data drawings and live bind graphs. JSON on stdout."""

import argparse
from contextlib import closing, nullcontext
import json
from pathlib import Path
import sqlite3
import sys

from layerweave.support.api import open_database
from layerweave.support.commands import help_examples

from .service import generate_diagram, read_diagram


def main():
    parser = argparse.ArgumentParser(description="LayerWeave 关系编排，输出 JSON，仅读取",
                                     epilog=help_examples(COMMANDS),
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for action, spec in zip(("read", "generate"), COMMANDS):
        sub = commands.add_parser(action, help=spec["summary"], epilog=help_examples([spec]),
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
        props = spec["input_schema"]["properties"]
        optional = {"nargs": "?"} if action == "read" else {}
        sub.add_argument("database", type=Path, help=props["database"]["description"], **optional)
        sub.add_argument("project_id", type=int, help=props["project_id"]["description"], **optional)
        sub.add_argument("--layout", choices=props["layout"]["enum"], default="auto",
                         help=props["layout"]["description"])
        sub.add_argument("--compact", action="store_true", help=props["compact"]["description"])
        sub.add_argument("--sizes", type=json.loads, help=props["sizes"]["description"])
        if action == "read":
            inputs = sub.add_mutually_exclusive_group(required=True)
            inputs.add_argument("--object-id", type=int, help=props["object_id"]["description"])
            inputs.add_argument("--source", help=props["source"]["description"])
            inputs.add_argument("--source-file", help="UTF-8 文本路径，- 从标准输入读取")
        else:
            sub.add_argument("id", type=int, help=props["id"]["description"])
            sub.add_argument("--direction", choices=props["direction"]["enum"], default="outgoing",
                             help=props["direction"]["description"])
            sub.add_argument("--relations", nargs="*", help=props["relations"]["description"])
            for key in ("max_depth", "max_nodes", "max_edges"):
                sub.add_argument("--" + key.replace("_", "-"), type=int,
                                 default=props[key]["default"], help=props[key]["description"])
    args = vars(parser.parse_args())
    action = args.pop("command")
    path = args.pop("database")
    filename = args.pop("source_file", None)
    try:
        if path is not None and not path.is_file():
            parser.error("数据库不存在，请指定已有数据库或省略路径离线预览")
        if filename is not None:
            args["source"] = (sys.stdin.read() if filename == "-"
                              else Path(filename).read_text(encoding="utf-8-sig"))
        call = read_diagram if action == "read" else generate_diagram
        with closing(open_database(path)) if path else nullcontext() as connection:
            plan = call(connection, **args)
        print(json.dumps(plan, ensure_ascii=False, allow_nan=False, indent=2))
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"编排失败：{error}\n")
    return 0


COMMANDS = [
    {
        "name": "read_diagram", "aliases": ["diagram"],
        "summary": "预览关系简写，或读取 Data 编排，输出幕布节点和连线",
        "entrypoint": "layerweave.tool.builtin.usage.diagram:read_diagram",
        "cli": "python -X utf8 -m layerweave.tool.builtin.usage.diagram.cli",
        "keywords": ["关系图", "Mermaid", "草图", "编排", "画布"],
        "read_only": True,
        "returns": "origin、nodes、edges、issues。edges 的 source/target 指向节点 key，草图 bind_id 为空。",
        "examples": [
            {"cli": 'python -X utf8 -m layerweave.tool.builtin.usage.diagram.cli read --source "A[结论] -->|依据| B[材料]"'},
            {"cli": 'python -X utf8 -m layerweave.tool.builtin.usage.diagram.cli read DATABASE 1 --source "#12 --> 2#15"'},
            {"cli": "python -X utf8 -m layerweave.tool.builtin.usage.diagram.cli read DATABASE 1 --object-id 8 --compact"},
        ],
        "notes": ["source 与 object_id 二选一。离线预览不查编号。#12 或 n12 指定本项目实体，2#15 指定项目 2 的实体。",
                  "仅预览或读取。保存可把 diagram_information 的返回值交给 Data 的 information。"],
        "input_schema": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "database": {"type": "string", "description": "已有数据库，省略时离线预览"},
                "project_id": {"type": "integer", "description": "相对引用及 Data 所属项目编号"},
                "object_id": {"type": "integer", "description": "保存编排的 Data 对象编号，需要数据库和项目"},
                "source": {"type": "string", "description": "简写文本，可与数据库一起传入解析引用"},
                "layout": {"type": "string", "enum": ["auto", "down", "right", "list"],
                           "default": "auto", "description": "默认沿用保存的布局或文本方向"},
                "sizes": {"type": "object", "description": "按节点 key 指定最小尺寸的 JSON，如 {\"A\":{\"width\":300}}"},
                "compact": {"type": "boolean", "default": False, "description": "省略原文和坐标，跳过布局计算"},
            },
            "oneOf": [{"required": ["source"], "not": {"required": ["object_id"]}},
                      {"required": ["database", "project_id", "object_id"], "not": {"required": ["source"]}}],
        },
        "cli_only": ["command", "source_file"],
    },
    {
        "name": "generate_diagram",
        "summary": "从层或对象沿真实 bind 生成关系图及可编辑简写",
        "entrypoint": "layerweave.tool.builtin.usage.diagram:generate_diagram",
        "cli": "python -X utf8 -m layerweave.tool.builtin.usage.diagram.cli",
        "keywords": ["关系图", "依赖", "引用", "幕布"],
        "read_only": True, "context": ["database", "project_id"],
        "returns": "nodes、edges、issues、truncated、truncation_reasons。真实边带 bind_id，失效引用会报告。",
        "examples": [
            {"cli": "python -X utf8 -m layerweave.tool.builtin.usage.diagram.cli generate DATABASE 1 12 --direction incoming --max-depth 2 --compact"},
            {"cli": "python -X utf8 -m layerweave.tool.builtin.usage.diagram.cli generate DATABASE 1 12 --relations 依赖 引用 --layout right"},
        ],
        "notes": ["沿真实箭头追踪，both 分别向前、向后走。先按 tips 原文筛选，再展开。未指定关系时保留全部。",
                  "把 source 重新读作简写时，所有箭头都作为草图处理。"],
        "input_schema": {
            "type": "object", "required": ["database", "project_id", "id"], "additionalProperties": False,
            "properties": {
                "database": {"type": "string", "description": "已有 SQLite 数据库"},
                "project_id": {"type": "integer", "description": "起点项目编号"},
                "id": {"type": "integer", "description": "起点层或对象编号"},
                "direction": {"type": "string", "enum": ["outgoing", "incoming", "both"],
                              "default": "outgoing", "description": "沿出向、入向或分别沿两个方向展开"},
                "max_depth": {"type": "integer", "minimum": 0, "default": 3, "description": "步数，0 只看起点"},
                "max_nodes": {"type": "integer", "minimum": 1, "default": 100, "description": "含起点的节点上限"},
                "max_edges": {"type": "integer", "minimum": 1, "default": 300, "description": "关联上限"},
                "relations": {"type": "array", "items": {"type": "string"}, "description": "按 tips 原文选择，空列表只看起点"},
                "layout": {"type": "string", "enum": ["auto", "down", "right", "list"],
                           "default": "auto", "description": "默认纵排，也可横排或按列表排列"},
                "sizes": {"type": "object", "description": "按节点 key 指定最小尺寸的 JSON"},
                "compact": {"type": "boolean", "default": False, "description": "省略原文和坐标，跳过布局计算"},
            },
        },
        "cli_only": ["command"],
    },
]


if __name__ == "__main__":
    raise SystemExit(main())
