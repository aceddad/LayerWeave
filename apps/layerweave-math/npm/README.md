# LayerWeave Math

A local math and Lean 4 notebook with a web canvas and a stdio MCP server. The npm launcher includes the matching Python wheel and the prebuilt web UI. It uses the LayerWeave launcher to prepare uv and a separate Python tool environment on first use.

支持 Windows x64 和 Node.js 20+。首次运行联网准备 Python 环境与依赖，之后复用缓存。截图功能需要 Microsoft Edge。

## 直接体验

```powershell
npx --yes layerweave-math@latest
```

## 安装或更新

```powershell
npm install --global layerweave-math@latest
layerweave-math
```

- `layerweave-math web --no-open` 启动本地网页服务。
- `layerweave-math path` 查看当前工作簿位置。工作簿保存在安装目录之外。
- `layerweave-math mcp` 启动 MCP 服务。使用 `--db` 或 `LAYERWEAVE_MATH_DB` 指定文件。已有源码版工作簿请指定原文件路径。
- `layerweave-math --version` 查看版本。

## MCP

```json
{"mcpServers":{"layerweave_math":{"command":"npx","args":["--yes","layerweave-math@latest","mcp"]}}}
```

[使用指南](https://github.com/aceddad/LayerWeave/blob/math-mcp/apps/layerweave-math/docs/usage.md) · [源码](https://github.com/aceddad/LayerWeave/tree/math-mcp/apps/layerweave-math)

本应用基于 LayerWeave 的 `main` 分支开发。
