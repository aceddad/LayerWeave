# LayerWeave Math

A local mathematics and Lean 4 notebook with a web canvas, dependency diagrams, line annotations and a stdio MCP server. The Python package includes the compiled web application. No frontend build is required.

数学和 Lean 工作簿。网页和 AI 可共同读写本机 SQLite 文件。网页已打包，使用时无需安装 Node.js。支持 Python 3.11+，Windows 上的截图与像素定位功能使用 Microsoft Edge。

## 安装和升级

```powershell
python -m pip install --upgrade layerweave-math
layerweave-math
```

也可用 uv 创建独立工具环境。

```powershell
uv tool install layerweave-math
uv tool upgrade layerweave-math
```

## 使用

- `layerweave-math` 启动本地网页，默认打开浏览器，首次创建独立的示例工作簿与个人工作簿。
- `layerweave-math web --no-open --port 8791` 只启动服务。
- `layerweave-math mcp` 启动 stdio 服务。MCP 默认连接个人工作簿。
- `layerweave-math path` 查看当前数据库路径。指定文件时，`--db` 优先于环境变量 `LAYERWEAVE_MATH_DB`。

升级保留原工作簿。若从源码版迁移，请用 `--db` 指向原有的文件，例如 `layerweave-math web --db "D:/notes/math.sqlite3"`。在 AI 客户端中使用相同路径。

```json
{"mcpServers":{"layerweave_math":{"command":"layerweave-math","args":["mcp","--db","D:/notes/math.sqlite3"]}}}
```

[使用指南](https://github.com/aceddad/LayerWeave/blob/math-mcp/apps/layerweave-math/docs/usage.md) · [源码](https://github.com/aceddad/LayerWeave/tree/math-mcp/apps/layerweave-math)

本应用基于 LayerWeave 的 `main` 分支开发。
