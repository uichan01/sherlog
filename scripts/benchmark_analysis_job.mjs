// Measure the real local HTTP analysis path in a fresh results directory per run.
import { execFileSync, spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { mkdtemp, readFile, realpath, rm, stat } from 'node:fs/promises'
import { arch, cpus, platform, release, tmpdir, totalmem } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { createInterface } from 'node:readline'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import { BackendController } from '../frontend/src/main/backend-controller.ts'

const repository = fileURLToPath(new URL('../', import.meta.url))
const windowsJobScript = join(repository, 'scripts', 'benchmark_windows_job.py')
const databaseFiles = ['sherlog.db', 'sherlog.db-wal', 'sherlog.db-shm']
const terminal = new Set(['completed', 'failed', 'cancelled'])
const cancellationStages = ['parsing', 'analysis', 'saving']

function positiveInteger(value, option) {
  const parsed = Number(value)
  if (!Number.isSafeInteger(parsed) || parsed < 1) throw new Error('--' + option + ' must be a positive integer')
  return parsed
}

async function bytes(results) {
  const sizes = await Promise.all(databaseFiles.map(async name => {
    try {
      return (await stat(join(results, name))).size
    } catch (error) {
      if (error.code !== 'ENOENT') throw error
      return 0
    }
  }))
  return Object.fromEntries(databaseFiles.map((name, index) => [name, sizes[index]]))
}

async function prepare(invoke, options, profile) {
  const initial = await invoke('getSettings')
  const logRoot = path_template => ({ path_template, source_type: 'SYNTHETIC', masking_scope: 'synthetic' })
  const saved = await invoke('replaceSettings', {
    if_match: initial.etag,
    body: {
      ...initial.data,
      modules: [{
        module_id: null, equipment_id: 'BENCH', pm: options.pm, aliases: options.alias ?? [],
        root: logRoot(resolve(options['root-template'])), default_profile_version: null, default_baselines: [],
      }],
      alarm_roots: options['alarm-template'] ? { BENCH: logRoot(resolve(options['alarm-template'])) } : {},
    },
  })
  const { module_id } = saved.data.modules[0]
  const created = await invoke('createProfile', { body: { profile: { ...profile, status: 'draft' } } })
  const { profile_version } = created.data
  const query = { profile_version }
  const allow_alarm_unavailable = !options['alarm-template']
  const validated = await invoke('validateProfile', {
    query, if_match: created.etag,
    body: { selection: { module_id, target_date: options.date }, allow_alarm_unavailable },
  })
  if (!validated.data.report.can_proceed) throw new Error('Synthetic input did not pass profile validation')
  await invoke('approveProfile', { query, if_match: validated.etag })
  return { module_id, profile_version, target_date: options.date, mode: 'full', allow_alarm_unavailable }
}

async function measure(invoke, results, body, timeoutMs, pollMs, cancelAt) {
  const storage = { observed_max_bytes: await bytes(results) }
  async function sample() {
    const current = await bytes(results)
    for (const name of databaseFiles) {
      storage.observed_max_bytes[name] = Math.max(storage.observed_max_bytes[name], current[name])
    }
    return current
  }
  const started = performance.now()
  const accepted = await invoke('createJob', { body })
  const admission = performance.now() - started
  if (accepted.status !== 202) throw new Error('createJob did not return 202')
  const path = { job_id: accepted.data.job_id }
  let job
  let cancelStarted, cancelHttp, beforeCancel
  while (true) {
    job = (await invoke('getJob', { path })).data
    if (terminal.has(job.status)) break
    const remaining = timeoutMs - (performance.now() - started)
    if (remaining <= 0) throw new Error('Timed out waiting for analysis')
    if (cancelAt && cancelStarted === undefined && job.stage === cancelAt) {
      beforeCancel = { status: job.status, stage: job.stage, files_done: job.files_done, lines_read: job.lines_read }
      cancelStarted = performance.now()
      const response = await invoke('cancelJob', { path })
      cancelHttp = performance.now() - cancelStarted
      if (response.status !== 202) throw new Error('cancelJob did not return 202 after observing ' + cancelAt)
      if (terminal.has(response.data.status)) {
        job = response.data
        break
      }
      continue
    }
    await sample()
    await delay(Math.min(pollMs, remaining))
  }
  const observed = performance.now()
  const elapsed = observed - started
  if (cancelAt && cancelStarted === undefined) throw new Error('Job reached ' + job.status + ' before observing ' + cancelAt)
  await sample()
  const beforeSummary = performance.now()
  const summary = (await invoke('getJobSummary', { path })).data
  const summaryTime = performance.now() - beforeSummary
  const issueCodes = [...new Set(summary.job.issues.map(issue => issue.code))].sort()
  if (cancelAt) {
    if (job.status !== 'cancelled' || summary.job.status !== 'cancelled' || !issueCodes.includes('USER_CANCELLED')) {
      throw new Error('Expected USER_CANCELLED after requesting cancellation in ' + cancelAt + ', got ' + job.status)
    }
    storage.before_shutdown_bytes = await sample()
    return {
      milliseconds: { admission, cancel_http: cancelHttp, cancel_observed: observed - cancelStarted },
      cancellation: { before_request: beforeCancel, terminal_status: job.status, terminal_stage: job.stage },
      counts: { files: summary.day.file_count, files_done: job.files_done, lines_read: job.lines_read,
        executions: summary.execution_count, incidents: summary.incident_count },
      issue_codes: issueCodes,
      storage,
    }
  }
  if (job.status !== 'completed' || !summary.results_available) {
    throw new Error('Analysis ended as ' + job.status + ' (' + issueCodes.join(', ') + ')')
  }
  const [process] = (await invoke('listExecutions', { path, query: { limit: 1 } })).data.items
  if (!process) throw new Error('Analysis produced no process execution to measure')
  const query = { execution_id: process.execution_id, limit: 100 }
  const beforeFirst = performance.now()
  const first = (await invoke('getTimeline', { path, query })).data
  const firstTime = performance.now() - beforeFirst
  if (!first.items.length) throw new Error('Selected process has an empty timeline')
  let nextTime = null
  if (first.page.next_cursor) {
    const beforeNext = performance.now()
    const next = (await invoke('getTimeline', { path, query: { ...query, cursor: first.page.next_cursor } })).data
    nextTime = performance.now() - beforeNext
    if (!next.items.length) throw new Error('Timeline cursor returned an empty page')
  }
  storage.before_shutdown_bytes = await sample()
  return {
    milliseconds: { admission, analysis_observed: elapsed, summary: summaryTime, timeline_first: firstTime, timeline_next: nextTime },
    counts: {
      files: summary.day.file_count, lines_read: job.lines_read, executions: summary.execution_count,
      incidents: summary.incident_count, timeline_first: first.items.length,
    },
    issue_codes: issueCodes,
    storage,
  }
}

async function resolveRuntime(options, scratch) {
  const source = options.bundle ? resolve(options.bundle, 'app') : join(repository, 'backend')
  const command = options.bundle ? resolve(options.bundle, 'python', 'python.exe')
    : (options.python ? resolve(options.python) : process.env.SHERLOG_PYTHON_EXECUTABLE ?? 'python')
  const expected = ['api/__main__.py', 'api/job_executor.py', 'parsing/engine.py']
  const probe = [
    'import json, sys',
    'from api import __main__, job_executor',
    'from parsing import engine',
    'print(json.dumps([sys.version.split()[0], __main__.__file__, job_executor.__file__, engine.__file__]))',
  ].join('; ')
  const [version, ...loaded] = JSON.parse(execFileSync(command, ['-B', '-X', 'utf8', '-c', probe], {
    cwd: options.bundle ? scratch : source, encoding: 'utf8', timeout: 15_000, windowsHide: true,
  }))
  for (const [index, name] of expected.entries()) {
    if (await realpath(loaded[index]) !== await realpath(join(source, name))) {
      throw new Error('Python imported ' + name + ' from outside the selected backend. Check its import paths.')
    }
  }
  return { command, source, version }
}

async function samplerResponse(promise) {
  const timer = new AbortController()
  try {
    return await Promise.race([promise, delay(10_000, null, { signal: timer.signal }).then(() => {
      throw new Error('Windows resource sampler timed out')
    })])
  } finally {
    timer.abort()
  }
}

async function startSampler(command, cwd, jobName, pid, intervalMs) {
  if (!pid) throw new Error('Backend process ID is unavailable')
  const child = spawn(command, ['-B', '-X', 'utf8', windowsJobScript, 'sample', jobName, String(pid), String(intervalMs)], {
    cwd, windowsHide: true, stdio: ['pipe', 'pipe', 'inherit'],
  })
  child.on('error', () => {}) // A launch failure closes stdout and fails the ready check.
  child.stdin.on('error', () => {})
  const exit = new Promise(resolve => child.once('close', resolve))
  const lines = createInterface({ input: child.stdout })
  const output = lines[Symbol.asyncIterator]()
  async function close() {
    lines.close()
    if (child.exitCode === null && child.signalCode === null) child.kill()
    await samplerResponse(exit)
  }
  try {
    const ready = await samplerResponse(output.next())
    if (ready.value !== 'ready') throw new Error('Windows resource sampler did not start')
  } catch (error) {
    await close()
    throw error
  }
  return async () => {
    child.stdin.end()
    try {
      const result = await samplerResponse(output.next())
      if (await samplerResponse(exit) !== 0 || result.done) throw new Error('Windows resource sampler did not finish')
      return JSON.parse(result.value)
    } finally {
      await close()
    }
  }
}

async function stopBackend(controller, report, temporary, results, scratch) {
  const stopped = await controller.stop()
  if (stopped.state !== 'stopped') throw new Error('Backend did not release its temporary results: ' + temporary)
  try {
    if (report) report.storage.after_shutdown_bytes = await bytes(results)
  } finally {
    const cleanup = await realpath(temporary)
    if (dirname(cleanup) !== scratch) throw new Error('Unexpected temporary results path')
    await rm(cleanup, { recursive: true, force: true })
  }
}

async function runOnce(options, runtime, profile, scratch, timeoutMs, pollMs) {
  const temporary = await mkdtemp(join(scratch, 'sherlog-benchmark-'))
  const results = join(temporary, 'results')
  const cwd = options.bundle ? temporary : runtime.source
  const jobName = options.resourceInterval ? 'Local\\sherlog-benchmark-' + randomUUID() : null
  const controller = new BackendController({
    command: runtime.command,
    args: ['-B', '-X', 'utf8', ...(jobName ? [windowsJobScript, 'serve', jobName] : ['-m', 'api'])],
    cwd,
    resultDirectory: results,
  })
  const invoke = async (operation, input = {}) => {
    const response = await controller.invoke(operation, input)
    if (!response.ok) throw new Error(operation + ' failed (' + response.status + ' ' + response.error.code + ')')
    return response
  }
  let report, stopSampling
  try {
    const status = await controller.start()
    if (status.state !== 'ready') throw new Error('Backend startup failed (' + status.code + ')')
    const body = await prepare(invoke, options, profile)
    if (jobName) stopSampling = await startSampler(runtime.command, cwd, jobName, controller.getProcessId(), options.resourceInterval)
    report = await measure(invoke, results, body, timeoutMs, pollMs, options['cancel-at'])
  } finally {
    try {
      if (stopSampling) {
        const resources = await stopSampling()
        if (report) report.resources = resources
      }
    } finally {
      await stopBackend(controller, report, temporary, results, scratch)
    }
  }
  return report
}

function statistics(runs, metric) {
  const values = runs.map(run => run.milliseconds[metric]).filter(value => value !== null).sort((a, b) => a - b)
  if (!values.length) return null
  const middle = Math.floor(values.length / 2)
  return {
    samples: values.length,
    p50: values.length % 2 ? values[middle] : (values[middle - 1] + values[middle]) / 2,
    p95: values[Math.ceil(values.length * .95) - 1],
    max: values.at(-1),
  }
}

async function main() {
  const { values: options } = parseArgs({ options: {
    help: { type: 'boolean' },
    'root-template': { type: 'string' }, 'alarm-template': { type: 'string' }, date: { type: 'string' },
    pm: { type: 'string', default: 'Module1' }, alias: { type: 'string', multiple: true },
    profile: { type: 'string', default: join(repository, 'backend/parsing/profiles/dummy_etch.json') },
    python: { type: 'string' }, bundle: { type: 'string' }, scratch: { type: 'string', default: tmpdir() },
    runs: { type: 'string', default: '3' }, 'timeout-s': { type: 'string', default: '900' },
    'poll-ms': { type: 'string', default: '250' },
    'cancel-at': { type: 'string' },
    'resource-sample-ms': { type: 'string' },
  } })
  if (options.help) {
    console.log('node --experimental-strip-types scripts/benchmark_analysis_job.mjs --root-template <synthetic-path-with-{날짜}> --date YYYYMMDD')
    console.log('Optional: --alarm-template --pm --alias --profile --python | --bundle --scratch --runs --timeout-s --poll-ms --cancel-at parsing|analysis|saving')
    console.log('Windows worker-tree sampling: --resource-sample-ms <50–60000>')
    return
  }
  if (!options['root-template']?.includes('{날짜}') || !/^\d{8}$/.test(options.date ?? '')) {
    throw new Error('--root-template with {날짜} and --date YYYYMMDD are required')
  }
  if (options.python && options.bundle) throw new Error('Choose --python or --bundle')
  const cancelAt = options['cancel-at']
  if (cancelAt !== undefined && !cancellationStages.includes(cancelAt)) {
    throw new Error('--cancel-at must be parsing, analysis, or saving')
  }
  const repeats = positiveInteger(options.runs, 'runs')
  const timeoutMs = positiveInteger(options['timeout-s'], 'timeout-s') * 1000
  const pollMs = positiveInteger(options['poll-ms'], 'poll-ms')
  if (options['resource-sample-ms'] !== undefined) {
    if (platform() !== 'win32') throw new Error('--resource-sample-ms requires Windows')
    options.resourceInterval = positiveInteger(options['resource-sample-ms'], 'resource-sample-ms')
    if (options.resourceInterval < 50 || options.resourceInterval > 60_000) {
      throw new Error('--resource-sample-ms must be between 50 and 60000')
    }
  }
  const profile = JSON.parse(await readFile(options.profile, 'utf8'))
  const scratch = await realpath(options.scratch)
  const runtime = await resolveRuntime(options, scratch)
  const runs = []
  for (let index = 0; index < repeats; index++) {
    const report = await runOnce(options, runtime, profile, scratch, timeoutMs, pollMs)
    if (!cancelAt && index && (JSON.stringify(report.counts) !== JSON.stringify(runs[0].counts)
        || JSON.stringify(report.issue_codes) !== JSON.stringify(runs[0].issue_codes))) {
      throw new Error('Repeat ' + (index + 1) + ' changed result counts or issue codes')
    }
    runs.push(report)
  }
  const statisticsMs = Object.fromEntries(Object.keys(runs[0].milliseconds).map(metric => [metric, statistics(runs, metric)]))
  console.log(JSON.stringify({
    runtime: options.bundle ? 'windows-bundle' : 'development-python',
    python_version: runtime.version,
    host: { platform: platform(), release: release(), arch: arch(), cpu: cpus()[0]?.model, ram_bytes: totalmem() },
    target_date: options.date, pm: options.pm, profile: profile.name + '-v' + profile.version,
    poll_ms: pollMs, ...(cancelAt ? { cancel_at: cancelAt } : {}), runs, statistics_ms: statisticsMs,
  }, null, 2))
}

main().catch(error => {
  console.error(error.message)
  process.exitCode = 1
})
