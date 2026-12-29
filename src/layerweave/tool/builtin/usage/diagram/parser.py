"""Parse a small flowchart language. Only node tokens can refer to stored entities."""

import json
import re


FORMAT = "layerweave.diagram/v1"
_HEADERS = re.compile(r"(?:flowchart|graph)\s+(TD|TB|LR)")
_SYMBOL = re.compile(r"(?:(?:[0-9]+)?#[0-9]+|[^\W\d](?:\w|-(?!->))*)")
_REFERENCE = re.compile(r"(?:([0-9]+)?#|[nN])([0-9]+)")
_QUOTED = json.JSONDecoder()


def _positive(value, field):
    if type(value) is not int or not 0 < value <= 2**63 - 1:
        raise ValueError(f"{field} 需要正整数编号")
    return value


def _number(digits):
    if digits.startswith("0") or len(digits) > 19:
        raise ValueError("编号应是无前导零的正整数")
    return _positive(int(digits), "实体引用")


def _key(project_id, number):
    return f"{project_id}#{number}" if project_id is not None else f"#{number}"


def _label(line, start, end):
    """Read a plain label or a JSON string, including escaped delimiters."""
    pos = start + 1
    while pos < len(line) and line[pos].isspace():
        pos += 1
    if line.startswith('"', pos):
        try:
            value, pos = _QUOTED.raw_decode(line, pos)
        except ValueError as error:
            raise ValueError("引号内请使用 JSON 字符串转义") from error
        while pos < len(line) and line[pos].isspace():
            pos += 1
        if not line.startswith(end, pos):
            raise ValueError(f"引号后缺少 {end}")
    else:
        stop = line.find(end, pos)
        if stop < 0:
            raise ValueError(f"缺少 {end}")
        value = line[pos:stop].strip()
        if not value or '"' in value:
            raise ValueError("请填写标签，含引号的文字请用 JSON 字符串")
        pos = stop
    if (end == "]" and not value.strip()) or any(0xD800 <= ord(c) <= 0xDFFF for c in value):
        raise ValueError("标题为空或标签包含无效字符")
    return value, pos + 1


def _parse(source, project_id, replacements=None):
    if not isinstance(source, str):
        raise ValueError("source 需要关系图文本")
    if project_id is not None:
        _positive(project_id, "project_id")
    nodes, edges = {}, []
    direction = None
    offset = 0
    for line_no, line in enumerate(source.split("\n"), 1):
        base = offset
        offset += len(line) + 1
        text = line.strip()
        if not text or text.startswith("%%"):
            continue
        try:
            header = _HEADERS.fullmatch(text)
            if header:
                if direction or nodes:
                    raise ValueError("方向只在开头声明一次")
                direction = "right" if header[1] == "LR" else "down"
                continue
            pos, last = 0, None
            while True:
                while pos < len(line) and line[pos].isspace():
                    pos += 1
                match = _SYMBOL.match(line, pos)
                if not match:
                    raise ValueError("请使用 A[名称] -->|关系| B、#12 或 2#15")
                symbol = match[0]
                ref = _REFERENCE.fullmatch(symbol)
                if ref:
                    owner = _number(ref[1]) if ref[1] else project_id
                    number = _number(ref[2])
                    key = _key(owner, number)
                    if replacements is not None:
                        replacements.append((base + pos, base + match.end(), owner, number))
                    node = nodes.setdefault(key, {
                        "key": key, "kind": None, "project_id": owner, "id": number,
                        "title": key, "status": "unresolved",
                    })
                else:
                    key = symbol
                    node = nodes.setdefault(key, {"key": key, "title": key, "kind": "sketch"})
                pos = match.end()
                while pos < len(line) and line[pos].isspace():
                    pos += 1
                if line.startswith("[", pos):
                    title, pos = _label(line, pos, "]")
                    if "label" in node and node["label"] != title:
                        raise ValueError(f"{key} 的标题与前面的声明不同")
                    node.update(label=title, title=title)
                if last is not None:
                    edges.append({"source": last, "target": key, "relation": relation, "bind_id": None})
                while pos < len(line) and line[pos].isspace():
                    pos += 1
                if pos == len(line):
                    break
                if not line.startswith("-->", pos):
                    raise ValueError("节点间需要 -->，横排用 flowchart LR")
                pos += 3
                while pos < len(line) and line[pos].isspace():
                    pos += 1
                relation = "引用"
                if line.startswith("|", pos):
                    relation, pos = _label(line, pos, "|")
                last = key
        except ValueError as error:
            raise ValueError(f"第 {line_no} 行：{error}") from error
    if not nodes:
        raise ValueError("请至少放置一个节点")
    return {"source": source, "layout": direction or "down", "nodes": list(nodes.values()),
            "edges": edges, "issues": []}


def parse_diagram(source, *, project_id=None):
    """Parse aliases and references without touching a database or computing a layout."""
    return _parse(source, project_id)


def _rewrite(source, project_id, mapping, keep_external):
    spans = []
    _parse(source, project_id, spans)
    start, parts = 0, []
    for left, right, owner, number in spans:
        if owner is None:
            raise ValueError("保存相对引用时请指定 project_id")
        identity = owner, number
        if identity not in mapping and not keep_external:
            raise ValueError(f"没有 {_key(*identity)} 的目标编号，请补充映射或明确保留外部引用")
        parts.extend((source[start:left], _key(*mapping.get(identity, identity))))
        start = right
    parts.append(source[start:])
    result = "".join(parts)
    if mapping:
        _parse(result, None)  # Two mapped references may now have conflicting labels.
    return result


def diagram_information(source, *, project_id=None, layout="auto"):
    """Return a Data.information dictionary with qualified references. No writes."""
    from .layout import check_layout

    check_layout(layout)
    pinned = _rewrite(source, project_id, {}, True)
    return {"data": {"format": FORMAT, "source": pinned, "layout": layout}}


def remap_diagram(source, id_map, *, project_id=None, target_project_id=None, keep_external=False):
    """Retarget tokens once, using exchange or subtree id_map. Return text without saving."""
    mapping = {}

    def add(a, b, c, d):
        old = _positive(a, "来源项目"), _positive(b, "来源编号")
        new = _positive(c, "目标项目"), _positive(d, "目标编号")
        if mapping.setdefault(old, new) != new:
            raise ValueError(f"{_key(*old)} 对应多个目标")
    if isinstance(id_map, dict):
        # copy_subtree / transfer_subtree / transfer_objects
        for kind in ("layer", "object"):
            for item in id_map.get(kind, []):
                add(project_id, item["old_id"], target_project_id if target_project_id is not None
                    else project_id, item["new_id"])
    else:
        # import_project also maps keys without an old numeric ID and unrelated tool records.
        for item in id_map:
            old, new = item["source"], item["target"]
            if old["kind"] in ("layer", "object") and old.get("id") is not None:
                if old["kind"] != new["kind"]:
                    raise ValueError("映射前后的实体种类应相同")
                add(old.get("project_id") or project_id, old["id"], new["project_id"], new["id"])
    return _rewrite(source, project_id, mapping, keep_external)
