# LayerWeave Math

**简体中文** · [English](README.en.md) · [npm](https://www.npmjs.com/package/layerweave-math) · [PyPI](https://pypi.org/project/layerweave-math/) · [使用指南](apps/layerweave-math/docs/usage.md) · [MIT](LICENSE)

LayerWeave Math 是一个本地数学与 Lean 4 工作簿。把一道题的命题、LaTeX 公式、证明思路和 Lean 源码放在同一层，给具体的代码行写批注。你可以在网页里读证明，也可以让 AI 通过 MCP 在同一份工作簿里追踪引用、整理笔记。

## 一条命令体验

在装有 Node.js 20+ 的 Windows x64 电脑上运行以下命令。首次启动会联网准备 Python 环境和依赖，并自动打开[本机网页](http://127.0.0.1:8791/)。

```powershell
npx --yes layerweave-math@latest
```

打开「示例工作簿」中的「自然数求和公式」，点「引用图」并选中「Lean 证明」。沿箭头可以找到它形式化的命题和采用的证明思路。打开第 5 行的批注，还能看到关于定理声明的讨论，了解为什么要将等式两边同时乘以 2。

![自然数求和公式的引用图，Lean 证明指向命题和证明思路，行批注指向证明](apps/layerweave-math/docs/references.png)

## 从一个引理看整段证明

- **查找前提**　选中引理，点「筛选」→「它依赖什么」，按数学前提、Lean 导入等关系向外展开一至三层。
- **查找引用者**　选「谁用到了它」，从引理反查相关结论。点一条真实关系的箭头，记录用在何处和具体出处。
- **回到原文**　在无限画布上缩放、定位。AI 也能通过截图坐标找到对象、代码行或箭头。截图功能需要 Microsoft Edge。
- **跟踪修改**　保存研究快照，比较两次快照之间的变化及影响路径。Lean 编译和重放在外部工程中进行，工作簿分别记录重放结果与人工复核意见。

## 安装与更新

任选一种方式。两个包都带有编译好的网页，更新时重复相同的命令即可。

| 环境 | 安装或更新 |
|---|---|
| Windows x64，Node.js 20+ | `npm install -g layerweave-math@latest` |
| Python 3.11+ | `python -m pip install --upgrade layerweave-math` |

安装后运行 `layerweave-math` 打开网页，运行 `layerweave-math path` 查看个人工作簿的位置。已有工作簿可以直接打开。

```powershell
layerweave-math web --db "D:/notes/math.sqlite3"
```

## 连接 AI

安装后，在支持 stdio 的 MCP 客户端中添加以下配置。

```json
{
  "mcpServers": {
    "layerweave_math": {
      "command": "layerweave-math",
      "args": ["mcp"]
    }
  }
}
```

MCP 默认读写个人工作簿。网页切换到示例工作簿时，MCP 仍连接原文件。若网页指定了上面的数据库，请将配置中的 `args` 改为 `["mcp", "--db", "D:/notes/math.sqlite3"]`，并在两处使用同一个实际路径。

可以先让 AI 做一次只读查询。

> 请用 LayerWeave Math 列出工作簿目录，找出被多处引用的引理。挑一个，告诉我哪些结论用到了它，并区分数学前提和背景参考。不要修改笔记。

[使用指南](apps/layerweave-math/docs/usage.md) · [示例脚本](apps/layerweave-math/examples/) · [从源码运行与开发](apps/layerweave-math/README.md#从源码运行)

---

本应用基于 LayerWeave 的 `main` 分支开发。项目由维护者主导设计与维护，Astra（Codex）协助开发、测试和文档整理。
