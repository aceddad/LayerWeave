"""Render exactly the bundled board. No user browser, arbitrary URLs or file I/O."""

import asyncio
import base64
from collections import OrderedDict
from contextlib import closing
import json
import math
from pathlib import Path
import secrets
from concurrent.futures import ThreadPoolExecutor, Future
from .references import reference_page, Layout, Direction
from typing import Any, Literal
from urllib.parse import urlsplit

from layerweave.support import api
from mcp.types import CallToolResult, ImageContent, TextContent

from .canvas import page


STATIC = Path(__file__).parent / "static"
RENDERERS = ThreadPoolExecutor(max_workers=2, thread_name_prefix="board-snapshot")
ORIGIN = "http://canvas.invalid"

# Hit regions come from the same DOM frame as the pixels, including the actual font metrics.
RECTANGLES = """(board) => {
 const rect = el => {
   const {x,y,width,height} = el.getBoundingClientRect()
   return [x,y,width,height]
 }
 const cards = [...board.querySelectorAll('[data-card]')]
 return {
  detail:board.dataset.detail, center_x:+board.dataset.centerX, center_y:+board.dataset.centerY,zoom:+board.dataset.zoom,
  cards:cards.map(el=>({
    item_id:+el.dataset.card, name:el.dataset.name,kind:el.dataset.kind,
    verification:el.dataset.state||null,pending:+el.dataset.pending,box_px:rect(el),z:+el.style.zIndex,
    lines:[...el.querySelectorAll('[data-line]')].map(line=>[+line.dataset.line,...rect(line)])
  })).sort((a,b)=>a.z-b.z)
 }
}"""


def render(scene, aim, width, height):
    # Return the pixels before Edge finishes closing its temporary profile.
    result = Future()

    def run():
        try:
            _render(scene, aim, width, height, result)
        except Exception as exc:
            if not result.done():
                result.set_exception(exc)

    RENDERERS.submit(run)
    return result.result(timeout=60)


def _render(scene, aim, width, height, result):
    from playwright.sync_api import sync_playwright, Error as BrowserError

    def serve(route):
        url = urlsplit(route.request.url)
        if url.scheme != "http" or url.netloc != "canvas.invalid":
            return route.abort()
        if url.path == "/_scene":
            return route.fulfill(json={"page": scene, "aim": aim})
        relative = "index.html" if url.path == "/_snapshot" else url.path.lstrip("/")
        asset = (STATIC / relative).resolve()
        if not asset.is_relative_to(STATIC.resolve()) or not asset.is_file():
            return route.abort()
        return route.fulfill(path=asset)

    try:
        with sync_playwright() as engine:
            browser = engine.chromium.launch(
                channel="msedge", headless=True, args=["--disable-lcd-text"], timeout=15000
            )
            try:
                view = browser.new_page(
                    viewport={"width": width, "height": height},
                    device_scale_factor=1,
                    service_workers="block",
                )
                view.set_default_timeout(15000)
                view.route("**/*", serve)
                view.goto(ORIGIN + "/_snapshot")
                board = view.locator('.board[data-ready="true"]')
                board.wait_for()
                if error := board.get_attribute("data-error"):
                    raise ValueError(error)
                meta = board.evaluate(RECTANGLES)
                image = view.screenshot(type="png", animations="disabled", scale="css")
                result.set_result((image, meta))
            finally:
                browser.close()
    except BrowserError as e:
        raise ValueError(
            "无法渲染画布，请确认本机可使用 Microsoft Edge 并已安装完整前端资源。"
        ) from e


def visible(box, w, h):
    x, y, bw, bh = box
    return x < w and y < h and x + bw > 0 and y + bh > 0


def contains(box, x, y):
    a, b, w, h = box
    return a <= x < a + w and b <= y < b + h


def arrow_at(diagram, x, y):
    """Hit-test the numbered arrow and its two labels, in board units."""
    if diagram.get("layout", "list") != "list":
        for edge in reversed(diagram["arrows"]):
            if "label" in edge:
                u, v = edge["label"]
                if abs(x - u) <= 34 and abs(y - v) <= 11:
                    return edge
            pts = edge["points"]
            for (u, v), (a, b) in zip(pts, pts[1:]):
                if min(u, a) - 5 <= x <= max(u, a) + 5 and min(v, b) - 5 <= y <= max(v, b) + 5:
                    return edge
        return None
    end = diagram["node_x"]
    if x > end:
        return None
    for edge in reversed(diagram["arrows"]):
        left = edge["x"]
        if x < left - 5:
            continue
        a, b = edge["sy"], edge["ty"]
        if end - 113 <= x <= end - 23 and abs(y - a) <= 12:
            return edge
        if end - 49 <= x <= end and abs(y - b) <= 10:
            return edge
        if x >= left + 7 and min(abs(y - a), abs(y - b)) <= 5:
            return edge
        if abs(x - left) <= 5 and min(a, b) + 5 <= y <= max(a, b) - 5:
            return edge
    return None


class Snapshots:
    def __init__(self, book):
        self.book = book
        self.frames = OrderedDict()

    def _take(
        self,
        layer_id,
        item_id,
        line,
        center_x,
        center_y,
        zoom,
        width,
        height,
        expected_cursor=None,
        highlight_id=None,
        highlight_line=None,
        detail="auto",
        layout="auto",
        neighborhood=None,
        relations=None,
        direction="both",
        depth=1,
        max_nodes=None,
    ):
        if not (320 <= width <= 2560 and 240 <= height <= 1800):
            raise ValueError("截图宽度范围 320–2560，高度范围 240–1800")
        if (center_x is None) != (center_y is None) or (
            center_x is not None and item_id is not None
        ):
            raise ValueError("须同时指定 center_x 和 center_y，不能与 item_id 同用")
        if any(
            v is not None and not (math.isfinite(v) and abs(v) <= 20_000_000)
            for v in (center_x, center_y)
        ):
            raise ValueError("画布中心坐标超出范围")
        if zoom is not None and not 0.00001 <= zoom <= 4:
            raise ValueError("缩放比例须在 0.00001 到 4 之间，1 为原始比例")
        if line is not None and (item_id is None or line <= 0):
            raise ValueError("请指定 Lean 对象 item_id 和从 1 开始的行号")
        if detail not in ("auto", "overview", "summary", "detail", "references"):
            raise ValueError("无效的画布密度")
        if line is not None:
            detail = "detail"
        state = (
            reference_page(
                self.book, layer_id, layout, neighborhood, relations, direction, depth, max_nodes
            )
            if detail == "references"
            else page(self.book, layer_id)
        )
        if expected_cursor is not None and state["cursor"] != expected_cursor:
            raise ValueError("工作簿已更新，请等待画布刷新后再截图")
        aim = dict(item_id=item_id, line=line, center_x=center_x, center_y=center_y, zoom=zoom)
        aim.update(detail=detail, highlight_id=highlight_id, highlight_line=highlight_line)
        img, meta = render(state, aim, width, height)
        frame_id = secrets.token_hex(8)
        cards = meta.pop("cards")
        rows = [state["layer"], *state["objects"], *state["notes"]]
        versions = {row["id"]: row["version"] for row in rows}
        targets = {note["id"]: note["target_id"] for note in state["notes"]}
        if meta["detail"] == "references":
            spec = state["references"]
            meta["diagram"] = {
                "revision": spec["revision"],
                "custom": spec["custom"],
                "lanes": spec["lanes"],
                "layout": spec["layout"],
                "neighborhood": spec["neighborhood"],
                **{
                    k: spec[k]
                    for k in (
                        "direction",
                        "relations",
                        "depth",
                        "truncated",
                        "max_nodes",
                        "hidden_nodes",
                        "total_nodes",
                    )
                },
                "node_x": spec["nodes"][0]["x"] if spec["nodes"] else 0,
                "symbols": {str(n["id"]): n["symbol"] for n in spec["nodes"]},
                "arrows": [
                    {
                        k: v
                        for k, v in e.items()
                        if k
                        in {
                            "id",
                            "source",
                            "target",
                            "relation",
                            "color",
                            "slot",
                            "dash",
                            "x",
                            "sy",
                            "ty",
                            "points",
                            "label",
                            "link_id",
                        }
                    }
                    for e in spec["edges"]
                ],
            }
            if spec.get("problem"):
                meta["diagram"]["warning"] = spec["problem"]
        headers = []
        hits = []
        for card in cards:
            if not visible(card["box_px"], width, height):
                continue
            lines = [(n, box) for n, *box in card.pop("lines") if visible(box, width, height)]
            card.pop("z")
            x, y, w, h = card["box_px"]
            z = meta["zoom"]
            card["box_world"] = [
                meta["center_x"] + (x - width / 2) / z,
                meta["center_y"] + (y - height / 2) / z,
                w / z,
                h / z,
            ]
            if card["item_id"] in versions:
                card["version"] = versions[card["item_id"]]
            if lines:
                card["visible_lines"] = [lines[0][0], lines[-1][0]]
                if card["item_id"] == item_id and line is not None:
                    card["focus_line_px"] = dict(lines).get(line)
            if card["item_id"] in targets:
                card["target_id"] = targets[card["item_id"]]
            headers.append(card)
            hits.append((card, lines))
        info = dict(
            frame_id=frame_id,
            layer_id=layer_id,
            layer=state["layer"]["name"],
            cursor=state["cursor"],
            revision=state["revision"],
            width=width,
            height=height,
            **meta,
            boxes="左上角 x,y,宽,高；px 为原图像素，world 为画布坐标。",
            visible=headers,
        )
        if "diagram" in info:
            # SVG puts arrows attached to the selected card on the topmost paint layer.
            focus = highlight_id or item_id
            if focus:
                info["diagram"]["arrows"].sort(key=lambda e: focus in (e["source"], e["target"]))
        return base64.b64encode(img).decode("ascii"), info, hits

    def capture(
        self,
        layer_id: int,
        center_x: float,
        center_y: float,
        zoom: float,
        width: int,
        height: int,
        expected_cursor: int,
        highlight_id: int | None = None,
        highlight_line: int | None = None,
        detail: Literal["auto", "overview", "summary", "detail", "references"] = "auto",
        layout: Layout = "auto",
        neighborhood: int | None = None,
        relations: list[str] | None = None,
        direction: Direction = "both",
        depth: int = 1,
        max_nodes: int | None = None,
    ):
        png, _, _ = self._take(
            layer_id,
            None,
            None,
            center_x,
            center_y,
            zoom,
            width,
            height,
            expected_cursor,
            highlight_id,
            highlight_line,
            detail,
            layout,
            neighborhood,
            relations,
            direction,
            depth,
            max_nodes,
        )
        return {"png": png}

    async def canvas_screenshot(
        self,
        layer_id: int,
        item_id: int | None = None,
        line: int | None = None,
        center_x: float | None = None,
        center_y: float | None = None,
        zoom: float | None = None,
        width: int = 1280,
        height: int = 800,
        detail: Literal["auto", "overview", "summary", "detail", "references"] = "auto",
        layout: Layout = "auto",
        neighborhood: int | None = None,
        relations: list[str] | None = None,
        direction: Direction = "both",
        depth: int = 1,
        max_nodes: int | None = None,
    ) -> CallToolResult:
        """取得本层画布的 PNG 与坐标表。detail 为 auto、overview、summary、detail、references（引用图）。引用图的 layout 可用 down、right、list，neighborhood 可指定焦点。支持与 reference_diagram 相同的 relations、direction、depth 和 max_nodes，检查 diagram.truncated。长源码默认折叠，指定 line 时强制展开。item_id 聚焦卡片，line 聚焦 Lean 行；也可给世界中心与 zoom。保留 frame_id 用于 canvas_locate。无需网页已打开。"""
        data, info, hits = await asyncio.to_thread(
            self._take,
            layer_id,
            item_id,
            line,
            center_x,
            center_y,
            zoom,
            width,
            height,
            detail=detail,
            layout=layout,
            neighborhood=neighborhood,
            relations=relations,
            direction=direction,
            depth=depth,
            max_nodes=max_nodes,
        )
        self.frames[info["frame_id"]] = (info, hits)
        while len(self.frames) > 24:
            self.frames.popitem(last=False)
        return CallToolResult(
            content=[
                ImageContent(type="image", data=data, mimeType="image/png"),
                TextContent(type="text", text=json.dumps(info, ensure_ascii=False)),
            ],
            structuredContent=info,
        )

    def canvas_locate(self, frame_id: str, x: float, y: float) -> dict[str, Any]:
        """传同一 MCP 会话最近 24 张截图之一的 frame_id 和原图左上角起算的像素 x,y。返回世界坐标、命中卡片及 Lean 行号。引用图还可命中 reference 箭头；负数仅为自定义图内符号。stale 时请重新截图。"""
        if frame_id not in self.frames:
            raise ValueError("截图已过期或不属于当前会话，请重新截图")
        info, hits = self.frames[frame_id]
        w, h = info["width"], info["height"]
        if not (0 <= x < w and 0 <= y < h):
            raise ValueError(f"像素超出原图 {w} × {h}")
        with closing(api.open_database(self.book.path)) as db:
            stale = api.change_cursor(db) != info["cursor"]
        result = {
            "frame_id": frame_id,
            "stale": stale,
            "layer_id": info["layer_id"],
            "world_x": info["center_x"] + (x - w / 2) / info["zoom"],
            "world_y": info["center_y"] + (y - h / 2) / info["zoom"],
            "item_id": None,
            "line": None,
        }
        for card, lines in reversed(hits):
            if contains(card["box_px"], x, y):
                result.update(
                    item_id=card["item_id"] if card["item_id"] > 0 else None,
                    diagram_node=card["item_id"] if card["item_id"] < 0 else None,
                    kind=card["kind"],
                    name=card["name"],
                    line=next((n for n, box in lines if contains(box, x, y)), None),
                )
                break
        else:
            if "diagram" in info:
                result["reference"] = arrow_at(
                    info["diagram"], result["world_x"], result["world_y"]
                )
        return result
