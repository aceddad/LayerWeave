"""python -X utf8 -B examples/diagram.py — 从真实引用生成一张可以独立修改的 Data 草图。"""

from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from layerweave.models import Data, DataLayer
from layerweave.support.api import (
    change_cursor, initialize_database, open_database, save_layer_in_session,
    save_object, save_object_in_session, transaction,
)
from layerweave.tool.builtin.usage.diagram import (
    diagram_information, generate_diagram, read_diagram,
)


def build(connection):
    with transaction(connection) as write:
        project = write.create("project", {"name": "故事"})["id"]
        layer = save_layer_in_session(write, project, DataLayer(name="人物与关系"))["id"]

        def add(name):
            return save_object_in_session(write, project, Data(
                layer=layer, name=name, information={"data": {"身份": "旅客"}},
            ))["id"]

        a, b = add("小禾"), add("阿远")
        write.create("bind", {
            "source_project_id": project, "source_kind": "object", "source_id": a,
            "target_project_id": project, "target_kind": "object", "target_id": b,
            "tips": "认识",
        })
    return project, layer, a


def main():
    with TemporaryDirectory(prefix="layerweave-diagram-") as folder:
        path = initialize_database(Path(folder) / "story.sqlite3")
        with closing(open_database(path)) as connection:
            project, layer, a = build(connection)
            live = generate_diagram(connection, project, a, layout="right")
            print("真实关系", live["edges"][0]["bind_id"], live["edges"][0]["relation"])
            # 给已有内容加一条假设，像保存其他 Data 一样保存草图。
            source = live["source"] + f"\n#{a} -->|也许会去| Station[下一站]"
            draft = Data(layer=layer, name="第二章构思",
                         information=diagram_information(source, project_id=project))
            result = save_object(connection, project, draft)
            if not result["ok"]:
                raise RuntimeError(result["error"])

        with closing(open_database(path)) as connection:
            cursor = change_cursor(connection)
            plan = read_diagram(connection, project, draft.id, sizes={"Station": {"width": 320}})
            for node in plan["nodes"]:
                print(node["title"], "左上角", (node["x"], node["y"]))
            for edge in plan["edges"]:
                print(edge["source"], edge["relation"], edge["target"], edge["points"])
            assert len(plan["edges"]) == 2 and all(e["bind_id"] is None for e in plan["edges"])
            after = generate_diagram(connection, project, a, compact=True)
            assert len(after["edges"]) == 1
            assert after["edges"][0]["bind_id"] == live["edges"][0]["bind_id"]
            assert cursor == change_cursor(connection)
            print("草图里有两条线，真实关联仍只有一条。")


if __name__ == "__main__":
    main()
