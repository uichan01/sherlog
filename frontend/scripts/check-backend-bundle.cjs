const { readFileSync, readdirSync, lstatSync } = require('node:fs')
const { resolve, join, relative, sep } = require('node:path')
const { createHash } = require('node:crypto')
const root = resolve(__dirname, '../..')
const bundle = join(root, '.build/windows/backend')
const hash = path => createHash('sha256').update(readFileSync(path)).digest('hex')
function files(directory, base = directory) {
  return readdirSync(directory).sort().flatMap(name => {
    const path = join(directory, name), stat = lstatSync(path)
    if (stat.isSymbolicLink()) throw new Error('Backend bundle/source cannot contain symlinks.')
    return stat.isDirectory() ? files(path, base) : [relative(base, path).split(sep).join('/')]
  })
}
function verify(bundleDirectory = bundle) {
  const manifest = JSON.parse(readFileSync(join(bundleDirectory, 'manifest.json'), 'utf8'))
  if (manifest.format !== 1 || manifest.target !== 'win32-x64') throw new Error('Expected Windows x64 backend bundle.')
  const sourcePaths = ['deploy/windows/python-runtime.json', 'deploy/windows/requirements.lock', '.python-version',
    'backend/requirements.txt', 'backend/requirements.lock', 'scripts/build_windows_backend.py']
  for (const name of ['api', 'parsing', 'storage', 'analysis']) {
    for (const path of files(join(root, 'backend', name))) {
      if (/\.(py|json|sql)$/.test(path) && !path.split('/').some(part => ['__pycache__', 'examples'].includes(part)) && !path.endsWith('bench.py')) {
        sourcePaths.push(`backend/${name}/${path}`)
      }
    }
  }
  sourcePaths.push('ai/__init__.py')
  for (const name of readdirSync(join(root, 'ai/toby')).sort()) {
    if (name.endsWith('.py') && lstatSync(join(root, 'ai/toby', name)).isFile()) {
      sourcePaths.push(`ai/toby/${name}`)
    }
  }
  const inventory = files(bundleDirectory).filter(path => path !== 'manifest.json')
  for (const [paths, expected, base] of [[sourcePaths, manifest.inputs, root], [inventory, manifest.files, bundleDirectory]]) {
    if (JSON.stringify([...paths].sort()) !== JSON.stringify(Object.keys(expected).sort()) ||
        paths.some(path => hash(join(base, path)) !== expected[path])) {
      throw new Error('Backend bundle is stale or damaged. Run scripts/build_windows_backend.py again.')
    }
  }
  return { target: manifest.target, python: manifest.python.version, files: inventory.length }
}
module.exports = context => {
  if (context.electronPlatformName !== 'win32' || context.arch !== 1) throw new Error('Only Windows x64 packaging is configured.')
  verify()
}
module.exports.verify = verify
if (require.main === module) console.log(JSON.stringify(verify()))
