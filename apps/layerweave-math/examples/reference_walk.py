"""Build a sample graph of arithmetic lemmas in a new workbook."""

import argparse
from pathlib import Path

from layerweave_math import Notebook
from layerweave_math.link_notes import LinkNotes


def build(path):
    if path.exists():
        raise FileExistsError("请指定新的示例库路径")
    book = Notebook(path)
    layer = book.create_layer("研究条目")["id"]
    source = book.create_layer("Lean 源码")["id"]
    names = {
        "M5": "加法的单调性",
        "M6": "前 n 项和的上界",
        "M7": "分段求和估计",
        "M4": "归纳步骤",
        "M2": "自然数的序关系",
        "T": "同时加一",
        "F11": "偶数的定义",
        "F4": "偶数之和",
        "F12": "偶数之积",
        "F13": "偶数的平方",
        "F14": "奇数判定",
    }
    ids = {}
    for code, name in names.items():
        ids[code] = book.add_object(
            source if code in {"M4", "T"} else layer,
            code + " · " + name,
            "theorem step_le (a b : Nat) (h : a ≤ b) : a + 1 ≤ b + 1 := by\n  exact Nat.succ_le_succ h"
            if code == "T"
            else "引用图演示 · " + name,
            kind="lean" if code == "T" else "text",
        )["id"]

    def bind(a, b, relation="数学前提", usage="", citation=""):
        link = book.link(ids[a], ids[b], relation)
        if usage:
            LinkNotes(book).save_link_note(link["link_id"], 0, usage, citation)

    bind("M6", "M5", usage="在归纳步中，把前 n 项和的上界与下一项的上界相加。")
    bind("M6", "M4")
    bind(
        "M7",
        "M5",
        usage="把两段和各自的上界相加，得到总和的上界。",
        citation="分段求和估计 · 合并上界",
    )
    bind("M5", "M2", "背景参考")
    bind("M4", "T", "核验入口")
    bind("F4", "F11", usage="把两个偶数分别写成 2a 和 2b，再将和写成 2(a + b)。")
    bind("F12", "F11")
    bind("F13", "F11")
    bind("F14", "F11", "背景参考")
    return layer, ids


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    print(build(parser.parse_args().path))
