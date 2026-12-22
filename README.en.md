# LayerWeave Math

[简体中文](README.md) · **English** · [npm](https://www.npmjs.com/package/layerweave-math) · [PyPI](https://pypi.org/project/layerweave-math/) · [User guide in Chinese](apps/layerweave-math/docs/usage.md) · [MIT](LICENSE)

LayerWeave Math is a local notebook for mathematics and Lean 4. Keep a problem statement, LaTeX formulas, proof ideas and Lean source in one layer. Attach comments to individual lines. Read the proof in your browser or let an AI assistant trace references and organize notes in the same workbook over MCP.

## Try it with one command

On Windows x64 with Node.js 20 or later, run the following command. The first launch downloads the Python runtime and dependencies, then opens the [local web app](http://127.0.0.1:8791/).

```powershell
npx --yes layerweave-math@latest
```

In the sample workbook (示例工作簿), open the sum of natural numbers (自然数求和公式). Switch to the reference diagram (引用图) and select the Lean proof (Lean 证明). Follow its arrows to the statement it formalizes and the proof idea it uses. Open the comment on line 5 to see the theorem declaration and the discussion about multiplying both sides by two.

![Reference diagram of a Lean proof with links to the statement, proof idea and a line comment](apps/layerweave-math/docs/references.png)

## Explore a proof from one lemma

- **Find premises.** Select a lemma and choose 筛选 → 它依赖什么. Follow mathematical premises, Lean imports or other relation types for one to three hops.
- **Find uses.** Choose 谁用到了它 to see which results cite the lemma. Select a stored relationship arrow to record where the result is used and cite the source.
- **Return to the source.** Pan and zoom on the infinite canvas. An assistant can map screenshot coordinates to objects, source lines and arrows. Screenshots require Microsoft Edge.
- **Review changes.** Compare research snapshots and trace which conclusions a change may affect. Run Lean builds and replays in your external project. The notebook tracks replay results and human reviews separately.

## Install and update

Choose one method. Both packages include the compiled web app. Run the same command again to update.

| Environment | Install or update |
|---|---|
| Windows x64 with Node.js 20+ | `npm install -g layerweave-math@latest` |
| Python 3.11+ | `python -m pip install --upgrade layerweave-math` |

After installation, run `layerweave-math` to open the app or `layerweave-math path` to find your personal workbook. To open an existing workbook, supply its path.

```powershell
layerweave-math web --db "D:/notes/math.sqlite3"
```

## Connect an AI assistant

After installation, add this configuration to an MCP client that supports stdio.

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

MCP reads and writes your personal workbook by default. Switching to the sample workbook in the browser leaves the MCP connection unchanged. If you opened the database above, set `args` to `["mcp", "--db", "D:/notes/math.sqlite3"]` and substitute the same actual path in both places.

Try a read-only request first.

> Use LayerWeave Math to list the layers and find lemmas cited by multiple results. Pick one and show me which conclusions cite it. Distinguish mathematical premises from background references. Leave my notes unchanged.

[User guide in Chinese](apps/layerweave-math/docs/usage.md) · [Example scripts](apps/layerweave-math/examples/) · [Development and source installation in Chinese](apps/layerweave-math/README.md#从源码运行)

---

This application is built on the `main` branch of LayerWeave. The maintainer leads design and maintenance, with development, testing and documentation assistance from Astra (Codex).
