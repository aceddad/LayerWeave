# LayerWeave Math

**0.8.1** · [中文使用指南](docs/usage.md) · [LayerWeave 内核](../../README.md) · [MIT](../../LICENSE)

用层管理题目与项目，在同一页放置文字、LaTeX、Lean 4 源码和行批注。网页与 stdio MCP 服务共用一份本地 SQLite 工作簿。引用图可以从一个引理出发追踪前提或引用者，画布截图可按原图像素反查对象、源码行与箭头。

![自然数求和证明的引用关系](docs/references.png)

## 安装与升级

普通使用者可通过 Python 或 npm 安装。两个包都包含编译好的网页。Windows x64 上使用 Node.js 20+ 时，启动器会自动准备 Python 环境。首次运行需要联网。二选一即可。

| 方式 | 安装与更新 |
|---|---|
| Python 3.11+ | `python -m pip install --upgrade layerweave-math` |
| npm | `npm install -g layerweave-math@latest` |

运行 `layerweave-math` 打开网页，`layerweave-math mcp` 启动 stdio 服务。无需全局安装即可用 `npx --yes layerweave-math@latest` 体验。通过 `layerweave-math path` 查看工作簿位置。Windows 默认保存在用户的 `%LOCALAPPDATA%\LayerWeave\Math` 下，更新不会覆盖笔记。已有工作簿请在网页和 MCP 两处使用相同的 `--db` 绝对路径或设置 `LAYERWEAVE_MATH_DB`。

```toml
[mcp_servers.layerweave_math]
command = "layerweave-math"
args = ["mcp"]
```

开发者可以按以下步骤从源码构建。

## 从源码运行

在 Windows PowerShell 中使用 Python 3.11+、uv、Node.js 22.12+ 和 npm。截图和浏览器回归使用本机 Microsoft Edge。首次安装需要访问依赖源。

```powershell
git clone --branch math-mcp https://github.com/aceddad/LayerWeave.git
Set-Location LayerWeave/apps/layerweave-math
npm.cmd --prefix web ci
npm.cmd --prefix web run build
uv venv --python 3.11 .venv
uv pip install --python .venv/Scripts/python.exe ../.. .
New-Item -ItemType Directory -Force data | Out-Null
.venv/Scripts/python.exe -I -X utf8 -m layerweave_math.webapp --db data/math.sqlite3 --sample data/sample.sqlite3 --port 8791 --open
```

打开 [本机页面](http://127.0.0.1:8791/)，选择示例工作簿中的「自然数求和公式」。点「引用图」查看 Lean 证明、命题、思路与批注之间的箭头。切换到「我的工作簿」即可建立自己的题目。示例库与个人库独立。

前端由 Vite 写入 `src/layerweave_math/static/`，构建后再安装 Python 包。上面的安装命令同时使用仓库根目录的内核和当前目录的应用。网页仅监听本机回环地址。

## 连接 MCP

在客户端的 stdio 配置中填写 Python 解释器和工作簿的绝对路径。以下以 TOML 为例，将两个路径替换为实际安装路径。

```toml
[mcp_servers.layerweave_math]
command = "C:/projects/LayerWeave/apps/layerweave-math/.venv/Scripts/python.exe"
args = ["-I", "-X", "utf8", "-m", "layerweave_math", "--db", "C:/projects/LayerWeave/apps/layerweave-math/data/math.sqlite3"]
```

服务可直接读写指定的工作簿。网页切换工作簿不会改变 MCP 的连接目标。连接测试库时，将 `--db` 改成测试库路径。只向信任的客户端授予访问权。

在另一个 PowerShell 窗口中进入应用目录，检查已创建的工作簿能否经 stdio 打开。

```powershell
.venv/Scripts/python.exe -I -X utf8 -m layerweave_math.client --db data/math.sqlite3
```

[使用指南](docs/usage.md) 介绍关系说明、增量同步、截图定位、Lean 核验和周期差异。导出源码或匹配指纹均不能证明 Lean 编译通过。

## 开发与测试

从本目录运行。开发时将应用切换为可编辑安装。调整工具签名或描述后运行 `scripts/catalog.py` 更新随包提供的工具目录。修改前端后重新运行构建。

```powershell
uv pip install --python .venv/Scripts/python.exe -e .
.venv/Scripts/python.exe -I -X utf8 scripts/catalog.py
.venv/Scripts/python.exe -I -X utf8 -m unittest discover -s tests -v
npm.cmd --prefix web test
```

网页开发服务器使用 `npm.cmd --prefix web run dev`，将 API 代理至本机 8791 端口。浏览器回归使用临时工作簿。构建发行包前先构建网页，再运行 `uv build --wheel`。应用源码、内核和测试分别位于 [src/layerweave_math](src/layerweave_math/)、[仓库根目录](../../) 和 [tests](tests/)。
