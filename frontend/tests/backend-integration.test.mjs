// Real Node controller -> production Python CLI -> DATA -> BE 2 -> SQLite.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, mkdirSync, realpathSync, rmSync, writeFileSync } from 'node:fs'
import { request as httpRequest } from 'node:http'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { BackendController } from '../src/main/backend-controller.ts'

const day = '20261006'
const interruptedDay = '20261008'
const errorLine = 'ts=2026-10-06 18:00:01.125|ERR Synthetic'

function profile() {
  const rules = [{ id: 'ok', regex: '^OK (?P<value>[A-Za-z0-9]+)$', template: 'OK <*>', event_type: 'info' }]
  const logTypes = ['sequence', 'submodule', 'alarm'].map(log_type => ({
    log_type, file_patterns: ['^' + log_type + '[.]log$'],
    header: { regex: '^ts=(?P<ts>[^|]+)[|]', ts_format: '%Y-%m-%d %H:%M:%S.%f' },
    rules,
  }))
  const submodule = logTypes[1]
  submodule.process_file_patterns = submodule.file_patterns
  submodule.process_type_map = { PROC: 'PROC' }
  submodule.rules = [
    ...rules,
    { id: 'run', regex: '^(?P<submodule>PROC) RUN$', template: 'PROC RUN', event_type: 'process_run' },
    { id: 'end', regex: '^(?P<submodule>PROC) END (?P<status>ABORTED)$',
      template: 'PROC END <*>', event_type: 'process_end' },
    { id: 'err', regex: '^ERR (?P<error>.+)$', template: 'ERR <*>', event_type: 'error', level: 'ERROR' },
    // Only the interruption input uses this bounded per-file worker timeout.
    { id: 'slow', regex: '^SLOW (a+)+$', template: 'SLOW <*>', event_type: 'info' },
  ]
  return { name: 'bridge-synthetic', version: 1, status: 'draft', source: 'manual', log_types: logTypes }
}

async function until(read, done, description) {
  const deadline = performance.now() + 15_000
  let last
  do {
    last = await read()
    if (done(last)) return last
    await delay(25)
  } while (performance.now() < deadline)
  assert.fail(description + ': ' + JSON.stringify(last))
}

async function exportCsv(controller, jobId, executionId) {
  const run = controller.run
  const query = new URLSearchParams({ execution_id: executionId })
  return new Promise((resolve, reject) => {
    const request = httpRequest({
      hostname: '127.0.0.1', port: run.port,
      path: '/api/jobs/' + encodeURIComponent(jobId) + '/timeline?' + query,
      headers: { 'X-Sherlog-Session': run.token, Accept: 'text/csv' },
    }, response => {
      const chunks = []
      response.on('data', chunk => chunks.push(chunk))
      response.on('error', reject)
      response.on('end', () => resolve({
        status: response.statusCode, type: response.headers['content-type'],
        body: Buffer.concat(chunks).toString('utf8'),
      }))
    })
    request.on('error', reject)
    request.setTimeout(10_000, () => request.destroy(new Error('CSV response timed out')))
    request.end()
  })
}

test('real Python bridge reads actual analysis and recovers active jobs', { timeout: 90_000 }, async () => {
  const scratch = realpathSync(process.env.SHERLOG_TEST_TMP || tmpdir())
  const directory = mkdtempSync(join(scratch, 'sherlog-real-'))
  const root = join(directory, 'logs')
  const logs = join(root, day)
  mkdirSync(logs, { recursive: true })
  writeFileSync(join(logs, 'sequence.log'), 'ts=2026-10-06 18:00:01.000|OK A\n')
  writeFileSync(join(logs, 'submodule.log'), [
    'ts=2026-10-06 18:00:00.000|PROC RUN', errorLine, 'ts=2026-10-06 18:00:02.000|PROC END ABORTED', '',
  ].join('\n'))

  const bundle = process.env.SHERLOG_BACKEND_BUNDLE
  const controller = new BackendController({
    command: bundle ? resolve(bundle, 'python', 'python.exe') : process.env.SHERLOG_PYTHON_EXECUTABLE || 'python',
    args: ['-B', '-X', 'utf8', '-m', 'api'],
    cwd: bundle ? directory : resolve('../backend'),
    resultDirectory: join(directory, 'results'),
  })
  const invoke = async (op, input = {}) => {
    const result = await controller.invoke(op, input)
    assert.equal(result.ok, true, op + ': ' + JSON.stringify(result))
    return result
  }
  const checkError = async (op, input, status, code) => {
    const result = await controller.invoke(op, input)
    assert.equal(result.ok, false)
    assert.equal(result.status, status, JSON.stringify(result))
    assert.equal(result.error.code, code)
  }
  const getJob = async path => (await invoke('getJob', { path })).data
  const waitForJob = (path, status) => until(() => getJob(path), job => job.status === status, 'Expected ' + status)
  try {
    assert.equal((await controller.start()).state, 'ready')
    assert.deepEqual((await invoke('getHealth')).data, { status: 'ok' })
    const initial = await invoke('getSettings')
    assert.ok(initial.etag)
    const discoveryRoot = join(directory, 'discover')
    const discoveryDay = join(discoveryRoot, day, 'PM1')
    mkdirSync(discoveryDay, { recursive: true })
    writeFileSync(join(discoveryDay, 'Submodule1_10.log'),
      '[2026/10/06 10:00:00.000][Module1] [Submodule1] ===> Run F1 mode.\n')
    const discovery = (await invoke('discoverModules', { body: { selected_path: discoveryRoot } })).data
    assert.equal(discovery.state, 'found')
    assert.equal(discovery.modules[0].folder, 'PM1')
    assert.deepEqual(discovery.modules[0].log_names[0].evidence,
      [{ source_file: '20261006/PM1/Submodule1_10.log', line_no: 1 }])
    assert.deepEqual((await invoke('getSettings')).data, initial.data)

    const settings = { ...initial.data, modules: [{
      module_id: null, equipment_id: 'bridge-EQ', pm: 'Module1', aliases: [],
      root: { path_template: join(root, '{날짜}'), source_type: 'SYNTHETIC', masking_scope: 'synthetic' },
      default_profile_version: null, default_baselines: [],
    }] }
    const saved = await invoke('replaceSettings', { body: settings, if_match: initial.etag })
    assert.notEqual(saved.etag, initial.etag)
    const { module_id } = saved.data.modules[0]
    await checkError('replaceSettings', { body: saved.data, if_match: initial.etag }, 412, 'EDIT_CONFLICT')
    const files = (await invoke('listCatalogFiles', { query: { module_id, target_date: day } })).data
    assert.equal(files.total_files, 2)

    const created = await invoke('createProfile', { body: { profile: profile() } })
    const profile_version = created.data.profile_version
    const validation = await invoke('validateProfile', {
      query: { profile_version }, if_match: created.etag,
      body: { selection: { module_id, target_date: day }, allow_alarm_unavailable: true },
    })
    assert.equal(validation.data.report.can_proceed, true, JSON.stringify(validation.data.report))
    const approved = await invoke('approveProfile', { query: { profile_version }, if_match: validation.etag })
    assert.equal(approved.data.profile.status, 'approved')
    const startJob = async target_date => {
      const result = await invoke('createJob', {
        body: { module_id, target_date, profile_version, mode: 'full', baselines: [], allow_alarm_unavailable: true },
      })
      assert.equal(result.status, 202)
      return { job_id: result.data.job_id }
    }

    const path = await startJob(day)
    assert.equal((await waitForJob(path, 'completed')).progress, 100)
    const summary = (await invoke('getJobSummary', { path })).data
    assert.equal(summary.results_available, true)
    assert.equal(summary.execution_count, 1)
    const [execution] = (await invoke('listExecutions', { path })).data.items
    const { execution_id } = execution
    const detail = (await invoke('getExecution', { path: { ...path, execution_id } })).data
    assert.equal(detail.pairing_status, 'paired')
    assert.equal(detail.end_status, 'ABORTED')
    const timeline = (await invoke('getTimeline', { path, query: { execution_id } })).data
    assert.equal(timeline.page.provisional, false)
    const errors = timeline.items.filter(item => item.event.event_type === 'error')
    assert.equal(errors.length, 1)
    const event = errors[0].event
    assert.deepEqual([event.source_file, event.line_no, event.ts],
      ['20261006/submodule.log', 2, '2026-10-06T18:00:01.125'])
    const query = { event_id: event.event_id }
    assert.deepEqual((await invoke('getEvent', { path, query })).data.record.event, event)
    const source = (await invoke('getSource', { path, query: { ...query, before: 0, after: 0 } })).data
    assert.deepEqual(source.lines, [{ line_no: 2, text: errorLine, is_target: true }])
    const overview = (await invoke('getTimelineOverview', { path, query: { execution_id } })).data
    assert.equal(overview.bins.reduce((count, bin) => count + bin.events, 0), timeline.items.length)
    const csv = await exportCsv(controller, path.job_id, execution_id)
    assert.equal(csv.status, 200)
    assert.equal(csv.type, 'text/csv; charset=utf-8')
    assert.equal(csv.body.charCodeAt(0), 0xfeff)
    assert.ok(csv.body.includes(event.event_id) && csv.body.includes(',ERR Synthetic\r\n'))

    const incidents = (await invoke('listIncidents', { path })).data.items
    const incident = incidents.find(item => item.candidate_type === 'error')
    assert.ok(incident)
    const incidentPath = { ...path, incident_id: incident.incident_id }
    const evidence = (await invoke('getIncident', { path: incidentPath })).data.evidence
    assert.ok(evidence.some(item => item.record.event.event_id === event.event_id))
    const ai = { path: incidentPath, body: { purpose: 'selection' } }
    await checkError('createAnalysis', ai, 409, 'AI_DISABLED')
    const current = await invoke('getSettings')
    await invoke('replaceSettings', {
      if_match: current.etag, body: { ...current.data, defaults: { ...current.data.defaults, ai_enabled: true } },
    })
    await checkError('createAnalysis', ai, 503, 'AI_UNAVAILABLE')
    assert.deepEqual((await invoke('listAnalyses', { path: incidentPath })).data.items, [])
    const judgment = { path: incidentPath, body: { action: 'note', note: '사용자 검토 완료' } }
    const feedback = await invoke('appendFeedback', judgment)
    assert.equal(feedback.status, 201)
    assert.equal(feedback.data.note, judgment.body.note)
    assert.deepEqual((await invoke('appendFeedback', judgment)).data, feedback.data)
    assert.deepEqual((await invoke('getIncident', { path: incidentPath })).data.incident.feedback, [feedback.data])

    const slowLogs = join(root, interruptedDay)
    mkdirSync(slowLogs, { recursive: true })
    writeFileSync(join(slowLogs, 'submodule.log'),
      'ts=2026-10-08 18:00:00.000|PROC RUN\nts=2026-10-08 18:00:01.000|SLOW ' + 'a'.repeat(40) + 'b\n')
    const startParsing = async () => {
      const job = await startJob(interruptedDay)
      await until(async () => (await invoke('listJobFiles', { path: job })).data.items,
        items => items.some(file => file.state === 'pending'), 'Expected a file in the parsing stage')
      return job
    }
    const cancelled = await startParsing()
    await checkError('getJobSummary', { path: cancelled }, 409, 'JOB_NOT_TERMINAL')
    assert.equal((await invoke('cancelJob', { path: cancelled })).status, 202)
    await waitForJob(cancelled, 'cancelled')
    const cancelledSummary = (await invoke('getJobSummary', { path: cancelled })).data
    assert.ok(cancelledSummary.job.issues.some(issue => issue.code === 'USER_CANCELLED'))

    const interrupted = await startParsing()
    controller.run.child.kill('SIGKILL')
    await until(() => controller.getStatus(), status => status.state === 'failed', 'Expected process exit')
    assert.equal((await controller.restart()).state, 'ready')
    assert.equal((await getJob(interrupted)).status, 'failed')
    const interruptedSummary = (await invoke('getJobSummary', { path: interrupted })).data
    assert.ok(interruptedSummary.job.issues.some(issue => issue.code === 'PROCESS_INTERRUPTED'))

    const quitting = await startParsing()
    assert.equal((await controller.stop()).state, 'stopped')
    assert.equal((await controller.start()).state, 'ready')
    assert.equal((await getJob(quitting)).status, 'cancelled')
    const stoppedSummary = (await invoke('getJobSummary', { path: quitting })).data
    assert.ok(stoppedSummary.job.issues.some(issue => issue.code === 'APP_SHUTDOWN'))
    assert.deepEqual((await invoke('getJobSummary', { path })).data, summary)
    // Paging cursors are signed for a server session and expire; saved evidence is stable.
    const stableSource = ({ before_cursor, after_cursor, ...evidence }) => evidence
    assert.deepEqual(stableSource((await invoke('getSource', { path, query: { ...query, before: 0, after: 0 } })).data), stableSource(source))
    const history = (await invoke('listJobs', { query: { status: 'cancelled' } })).data
    assert.deepEqual(new Set(history.items.map(item => item.job_id)), new Set([cancelled.job_id, quitting.job_id]))
    const removed = await invoke('deleteJob', { path: quitting })
    assert.equal(removed.status, 204)
    assert.equal(removed.data, null)
    await checkError('getJob', { path: quitting }, 404, 'RESOURCE_NOT_FOUND')
  } finally {
    await controller.stop()
    assert.equal(dirname(realpathSync(directory)), scratch)
    rmSync(directory, { recursive: true, force: true })
  }
})
