import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import zlib from 'node:zlib'
import { decodeGameRecord } from '../electron/main/state/game-record-codec.js'

const projectRoot = path.resolve(import.meta.dirname, '..')
const packageJson = JSON.parse(fs.readFileSync(path.join(projectRoot, 'package.json'), 'utf8'))
const examplePath = path.join(projectRoot, 'examples', 'example-record.mjstudio')

assert.ok(fs.existsSync(examplePath), 'the public example record is missing')
const encoded = fs.readFileSync(examplePath)
const decoded = encoded[0] === 0x1f && encoded[1] === 0x8b ? zlib.gunzipSync(encoded) : encoded
const record = JSON.parse(decoded.toString('utf8'))
assert.equal(record.formatVersion, 3, 'the public example must use the current Studio record format')
assert.ok(Object.keys(record.game?.nodes || {}).length > 0, 'the public example has no game nodes')
assert.ok(
  Object.values(record.game?.nodes || {}).some((node) => Object.keys(node.analysisCache || {}).length),
  'the public example has no cached decision analysis',
)
assert.ok(
  Object.values(record.game?.nodes || {}).some((node) => Object.keys(node.opponentAnalysisCache || {}).length),
  'the public example has no cached opponent analysis',
)

const serialized = JSON.stringify(record)
for (const forbidden of ['Mortal', 'Akagi', 'New All', '凤桌', 'Users\\\\', 'Programs\\\\']) {
  assert.equal(serialized.includes(forbidden), false, `the public example contains private source text: ${forbidden}`)
}

const packagedExample = packageJson.build?.extraFiles?.find((entry) => (
  entry.from === 'release/example-record.mjstudio'
  && entry.to === 'records/example-record.mjstudio'
))
assert.ok(packagedExample, 'the Windows package does not place the example in its default records folder')

if (process.argv.includes('--staged')) {
  const bytes = fs.readFileSync(path.join(projectRoot, packagedExample.from))
  assert.equal(bytes.toString('ascii', 0, 8), 'MJSTBLK2')
  const staged = decodeGameRecord(bytes)
  let count = 0
  for (const [id, node] of Object.entries(record.game.nodes)) {
    const target = staged.game.nodes[id]
    for (const field of ['analysisCache', 'opponentAnalysisCache']) {
      const keys = Object.keys(node[field] || {}).sort()
      assert.deepEqual(Object.keys(target[field] || {}).sort(), keys, `Unexpected ${field} at ${id}`)
      for (const key of keys) {
        const before = node[field][key]
        const after = target[field][key]
        if (field === 'analysisCache') {
          assert.deepEqual(after, before, `Decision changed at ${id}`)
        } else {
          // Raw output numbers use the native codec's precision. The displayed
          // predictions and available output types must still match the source.
          assert.deepEqual(after.predictions, before.predictions, `Predictions changed at ${id}`)
          assert.deepEqual(Object.keys(after.outputs).sort(), Object.keys(before.outputs).sort())
        }
      }
      count += keys.length
      delete node[field]
      delete target[field]
    }
  }
  assert.deepEqual(staged, record, 'packing must not alter authored content or metadata')
  console.log(`Verified ${Object.keys(record.game.nodes).length} nodes and ${count} analysis entries (${bytes.length} bytes).`)
}

console.log('Release inputs: public example record and package destination passed.')
