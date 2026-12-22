"""Editable examples for the viewing workspace, separate from the user's workbook."""

from pathlib import Path
from tempfile import TemporaryDirectory

from .notebook import Notebook


def populate(b: Notebook):
    def layer(title, parent=None):
        return b.create_layer(title, parent)["id"]

    def obj(parent, title, body, kind="text", tags=None, **metadata):
        return b.add_object(parent, title, body, kind, tags, metadata)["id"]

    nat = layer("自然数与归纳法")
    topic = layer("自然数求和公式", nat)
    eq = obj(
        topic,
        "命题",
        r"\sum_{k=1}^{n} k = 1 + 2 + \cdots + n = \frac{n(n+1)}{2}",
        "latex",
        ["数学归纳法", "自然数"],
    )
    idea = obj(
        topic,
        "证明思路",
        (
            r"对 $n$ 使用数学归纳法。当 $n=0$ 时，空和为 $0$，等式成立。"
            "\n"
            r"假设命题对 $n$ 成立，在两边同时加上 $n+1$，整理后即可得到下一项。"
        ),
    )
    lean = obj(
        topic,
        "Lean 证明",
        """def sumTo : Nat → Nat
  | 0 => 0
  | n + 1 => sumTo n + (n + 1)

theorem sum_formula (n : Nat) : 2 * sumTo n = n * (n + 1) := by
  induction n with
  | zero => rfl
  | succ n ih =>
    rw [sumTo, Nat.mul_add, ih]
    rw [Nat.succ_mul n, Nat.mul_succ n (n + 1)]
    omega""",
        "lean",
        ["Lean 4"],
        declaration="sum_formula",
    )
    b.link(lean, eq, "形式化")
    b.link(lean, idea, "采用思路")
    question = b.annotate(
        lean, "这里为什么要把等式两边都乘以 2？这样能避开自然数除法吗？", ["待复习"], 5
    )
    b.annotate(
        question["id"], "对。先证明两倍的和等于相邻两数之积，归纳步只需要处理加法和乘法。", ["提示"]
    )
    b.annotate(
        idea,
        "也可以把首尾两项配对，每一对的和都是 $n+1$。奇数项时，记得单独处理中间一项。",
        ["另一种思路"],
    )
    left = layer("加法左零元", nat)
    obj(left, "命题", r"\forall n \in \mathbb{N},\quad 0+n=n", "latex", ["数学归纳法"])
    obj(left, "归纳思路", "自然数加法对第二个参数递归。归纳步只需在归纳假设两边同时取后继。")
    proof = obj(
        left,
        "Lean 证明",
        """theorem zeroAddStep (n : Nat) : 0 + n = n := by
  induction n with
  | zero => rfl
  | succ k ih =>
    exact congrArg Nat.succ ih""",
        "lean",
        ["Lean 4"],
    )
    b.annotate(proof, "试着比较 n + 0 和 0 + n，哪一个可以直接用 rfl？", ["练习"])
    comm = layer("加法交换律", nat)
    obj(comm, "命题", r"\forall m,n\in\mathbb{N},\quad m+n=n+m", "latex", ["自然数"])
    obj(comm, "证明思路", "对第二个加数归纳。起点需要左零元，归纳步利用后继与加法的关系。")
    c = obj(
        comm,
        "Lean 证明",
        """theorem swapAdd (m n : Nat) : m + n = n + m := by
  induction n with
  | zero => exact (Nat.zero_add m).symm
  | succ n ih => rw [Nat.add_succ, Nat.succ_add, ih]""",
        "lean",
        ["Lean 4"],
    )
    b.link(c, proof, "相关引理")
    seq = layer("数列与极限")
    series = layer("等差数列求和", seq)
    obj(series, "命题", r"\sum_{k=1}^{n} a_k = \frac{n(a_1+a_n)}{2}", "latex", ["数列"])
    obj(
        series,
        "倒序相加",
        r"将数列正向、反向各写一遍，逐列相加。由于公差固定，每列之和都是 $a_1+a_n$。",
    )
    b.link(series, eq, "推广")
    geometric = layer("等比数列求和", seq)
    obj(geometric, "命题", r"\sum_{k=0}^{n-1}q^k=\frac{1-q^n}{1-q},\qquad q\ne1", "latex", ["数列"])
    obj(geometric, "错位相减", r"把原式乘以公比 $q$，再与原式相减。中间各项抵消，只留下 $1-q^n$。")
    limit = layer("单调有界定理", seq)
    obj(limit, "命题", "有上界的单调递增实数列收敛到它的上确界。", "text", ["实分析"])
    obj(
        limit,
        "证明思路",
        r"设上确界为 $a$。对任意 $\varepsilon>0$，有某项 $a_N>a-\varepsilon$。由单调性，所有 $n\geq N$ 都满足 $a-\varepsilon<a_n\leq a$。",
    )
    inequalities = layer("基础不等式")
    amgm = layer("均值不等式", inequalities)
    obj(amgm, "命题", r"\frac{a+b}{2}\geq\sqrt{ab},\qquad a,b\geq0", "latex", ["不等式"])
    obj(amgm, "证明思路", r"展开 $(\sqrt a-\sqrt b)^2\geq 0$，再移项。等号当且仅当 $a=b$ 时成立。")
    algebra = layer("线性代数")
    rank = layer("秩与零度", algebra)
    obj(rank, "命题", r"\dim V = \dim \ker T + \dim \operatorname{im} T", "latex", ["线性映射"])
    obj(
        rank,
        "证明思路",
        r"设 $T:V\to W$ 为线性映射，$V$ 有限维。将核的一组基扩充为 $V$ 的基。新增基向量在 $T$ 下的像构成像空间的一组基。",
    )


def example(path: Path):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as temp:
            draft = Path(temp) / "example.sqlite3"
            populate(Notebook(draft))
            if not path.exists():
                draft.rename(path)
    return Notebook(path)
