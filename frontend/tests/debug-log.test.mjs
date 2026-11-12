import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { DEBUG_LOG_ENV, debugLog, errorFields, startDebugLog } from '../src/main/debug-log.ts'
import { BackendController } from '../src/main/backend-controller.ts'

// -556: the main process writes the same program-only JSON lines as the backend, never screen or log data.
const MARK = 'SECRETMARK'
const folder = mkdtempSync(join(process.env.SHERLOG_TEST_TMP || tmpdir(), 'sherlog-debug-'))
const rows = () => readdirSync(folder).filter(name => /^sherlog-debug-\d{8}\.log$/.test(name))
  .flatMap(name => readFileSync(join(folder, name), 'utf8').trim().split('\n')).filter(Boolean).map(line => JSON.parse(line))

test('nothing is written before the folder is set; then one JSON line per event and the folder reaches children', () => {
  debugLog('before_start')
  assert.deepEqual(readdirSync(folder), [])
  startDebugLog(folder)
  assert.equal(process.env[DEBUG_LOG_ENV], folder)
  debugLog('app_start', { version: '0.1.0' })
  const [row] = rows()
  assert.equal(row.ev, 'app_start')
  assert.equal(row.proc, 'electron')
  assert.match(row.t, /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}[+-]\d\d:\d\d$/)
})

test('errors keep type, system code and file positions, never the message or the folder', () => {
  const error = new Error(`${MARK} D:\\${MARK}\\sequence_08.log`)
  error.code = 'ENOTFOUND'
  error.stack = `Error: ${MARK} line one\n${MARK} line two\n    at connect (C:\\Users\\someone\\AppData\\Local\\Programs\\SHERLOG\\resources\\app.asar\\out\\main\\index.js:12:34)\n    at file:///C:/Users/someone/x/${MARK}.js:1:2`
  const fields = errorFields(error)
  assert.deepEqual(fields.frames, [['connect', 'index.js', 12, 34], ['', `${MARK}.js`, 1, 2]])
  assert.equal(fields.code, 'ENOTFOUND')
  assert.ok(!JSON.stringify(fields.frames[0]).includes('someone'))
  assert.ok(!JSON.stringify({ ...fields, frames: [] }).includes(MARK))
})

test('the backend controller logs start, failures and state changes but not successful polling reads', async () => {
  const directory = mkdtempSync(join(process.env.SHERLOG_TEST_TMP || tmpdir(), 'sherlog-bridge-'))
  const controller = new BackendController({ command: process.execPath, args: [resolve('tests/backend-fixture.cjs'), 'normal', join(directory, 'capture.json')],
    cwd: process.cwd(), resultDirectory: directory, startupMs: 5000, shutdownMs: 300 })
  try {
    assert.equal((await controller.invoke('listJobs', {})).error.code, 'BACKEND_NOT_READY')
    assert.equal((await controller.start()).state, 'ready')
    assert.equal((await controller.invoke('getHealth', {})).ok, true)
    assert.equal((await controller.invoke('getHealth', { url: `http://${MARK}` })).error.code, 'VALIDATION_ERROR')
    await controller.stop()
  } finally { rmSync(directory, { recursive: true, force: true }) }
  const events = rows()
  assert.ok(events.some(row => row.ev === 'backend_ready' && row.code === null))
  const requests = events.filter(row => row.ev === 'request')
  // Not-ready polling is left out; a local error has no backend request ID to match.
  assert.deepEqual(requests.map(row => [row.op, row.ok, row.code, row.request_id]), [['getHealth', false, 'VALIDATION_ERROR', null]])
  assert.ok(events.some(row => row.ev === 'backend_exit' && row.stopping === true))
  assert.ok(!readdirSync(folder).some(name => readFileSync(join(folder, name), 'utf8').includes(MARK)))
  rmSync(folder, { recursive: true, force: true })
})
