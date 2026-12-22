"""Build a standalone sample without touching the user's notebook."""

import json
from pathlib import Path
import sys

from layerweave_math import Notebook


def seed(book):
    group = book.create_layer("自然数与归纳法", description="项目组。收集小引理和它们的用法。")
    problem = book.create_layer("为什么 0 + n = n？", group["id"])
    question = book.add_object(
        problem["id"], "命题", r"\forall n \in \mathbb{N},\quad 0+n=n", "latex", ["自然数"]
    )
    idea = book.add_object(
        problem["id"],
        "归纳思路",
        "自然数加法对第二个参数递归。零的情形直接化简。归纳步只需在归纳假设两边同时取后继。",
        "text",
        ["方法", "归纳法"],
    )
    proof = book.add_object(
        problem["id"],
        "左零元",
        """theorem zeroAddStep (n : Nat) : 0 + n = n := by
  induction n with
  | zero => rfl
  | succ k ih =>
    exact congrArg Nat.succ ih""",
        "lean",
        ["归纳法"],
        {"declaration": "zeroAddStep"},
    )
    book.link(proof["id"], question["id"], "形式化")
    book.link(proof["id"], idea["id"], "采用思路")
    note = book.annotate(
        proof["id"],
        "这里把 ih 两边同时取后继。左边为何能与目标按定义相等？",
        ["待复习", "定义相等"],
        line_start=5,
    )
    book.annotate(note["id"], "展开 0 + Nat.succ k，就得到 Nat.succ (0 + k)。", ["提示"])
    book.annotate(problem["id"], "试着比较 n + 0 和 0 + n，哪一个可以直接使用 rfl？", ["练习"])
    use = book.create_layer("应用：消去两次左加零", group["id"])
    result = book.add_object(
        use["id"],
        "复用左零元",
        """theorem doubleZeroAdd (n : Nat) : 0 + (0 + n) = n := by
  exact (zeroAddStep (0 + n)).trans (zeroAddStep n)""",
        "lean",
        ["复用"],
        {"declaration": "doubleZeroAdd"},
    )
    book.link(result["id"], proof["id"], "依赖")
    return book.lean_source(object_ids=[proof["id"], result["id"]])


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    db = folder / "example.sqlite3"
    lean = folder / "ZeroAdd.lean"
    if db.exists() or lean.exists():
        raise SystemExit("请选用空的示例目录，避免覆盖已有文件")
    source = seed(Notebook(db))
    lean.write_text(source["source"], encoding="utf-8", newline="\n")
    print(json.dumps(source["spans"], ensure_ascii=False, indent=2))
