import { readdir, readFile } from 'node:fs/promises'
const { version } = JSON.parse(await readFile('package.json', 'utf8'))
const wheels = await readdir('wheel')
if (wheels.length !== 1 || wheels[0] !== 'layerweave_math-' + version + '-py3-none-any.whl') {
  throw new Error('Prepare the matching wheel with scripts/distributions.py before packing.')
}
