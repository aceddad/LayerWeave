#!/usr/bin/env node
import { readFile, access } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { cacheRoot, prepareUv, forward } from 'layerweave/lib/launch.mjs'

async function launch(args) {
  const { version } = JSON.parse(await readFile(new URL('../package.json', import.meta.url), 'utf8'))
  if (args.length === 1 && ['--version', '-V'].includes(args[0])) {
    console.log('layerweave-math ' + version)
    return 0
  }
  const wheel = fileURLToPath(new URL('../wheel/layerweave_math-' + version + '-py3-none-any.whl', import.meta.url))
  await access(wheel)
  const uv = await prepareUv()
  const root = cacheRoot()
  const env = {
    ...process.env,
    PYTHONUTF8: '1',
    UV_CACHE_DIR: process.env.UV_CACHE_DIR || join(root, 'uv'),
    UV_PYTHON_INSTALL_DIR: process.env.UV_PYTHON_INSTALL_DIR || join(root, 'python'),
  }
  return forward(uv, ['tool', 'run', '--no-config', '--python', '3.11', '--from', wheel, 'layerweave-math', ...args], env)
}

try {
  process.exitCode = await launch(process.argv.slice(2))
} catch (error) {
  console.error('LayerWeave Math: ' + error.message)
  process.exitCode = 1
}
