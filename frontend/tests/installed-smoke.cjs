// 설치된 SHERLOG(B안 embeddable Python)를 그대로 띄워 S15P31B107-99 PoC 완료 기준을 확인한다.
// Windows 전용. 네트워크를 끊고 Python이 없는 PC에서: node tests/installed-smoke.cjs "<설치 폴더>"
const { _electron: electron, expect } = require('@playwright/test')
const { existsSync, mkdirSync, rmSync, writeFileSync } = require('node:fs')
const { execFileSync, spawnSync } = require('node:child_process')
const { dirname, join, resolve } = require('node:path')
const assert = require('node:assert/strict')

const installDir = resolve(process.argv[2] || '')
const exe = join(installDir, 'SHERLOG.exe')
const data = join(dirname(installDir), '테스트 데이터')
const step = message => console.log('PASS:', message)

// 설치 폴더의 python.exe로 뜬 프로세스만 (다른 Python은 무시)
function owned() {
  // PowerShell 5는 콘솔 코드페이지(CP949)로 출력해 한글 경로가 깨진다 → UTF-8로 고정
  const script = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Select-Object ProcessId,ExecutablePath | ConvertTo-Json -Compress"
  const out = execFileSync('powershell', ['-NoProfile', '-Command', script], { encoding: 'utf8' }).trim()
  return (out ? [].concat(JSON.parse(out)) : []).filter(p => (p.ExecutablePath || '').toLowerCase().startsWith(installDir.toLowerCase()))
}

async function until(check, label, ms = 10000) {
  for (const end = Date.now() + ms; Date.now() < end; await new Promise(r => setTimeout(r, 200))) if (check()) return
  throw new Error('시간 초과: ' + label)
}

let desktop
;(async () => {
  assert.ok(existsSync(exe), '설치 폴더에 SHERLOG.exe가 없어요: ' + exe)
  assert.ok(existsSync(join(installDir, 'resources', 'python', 'python.exe')), '설치본에 resources/python이 없어요')
  const system = spawnSync('python', ['-c', 'print(1)'], { encoding: 'utf8' })
  console.log(system.status === 0 ? 'WARN: 이 PC에 Python이 있어요 (조건 1은 Python 없는 PC에서 다시)' : 'PASS: 이 PC에서 python 명령이 동작하지 않음 (Python 없음)')
  assert.deepEqual(owned(), [], '시작 전에 설치본 python.exe가 이미 떠 있어요. 앱을 모두 닫고 다시 실행하세요')

  rmSync(data, { recursive: true, force: true })
  const day = join(data, '로그 폴더', '20261006'); mkdirSync(day, { recursive: true })
  for (const kind of ['sequence', 'submodule']) writeFileSync(join(day, kind + '.log'), 'ts=2026-10-06 18:00:00|OK A\n')
  const env = { ...process.env }; delete env.ELECTRON_RUN_AS_NODE; delete env.SHERLOG_PYTHON_EXECUTABLE
  desktop = await electron.launch({ executablePath: exe, args: ['--user-data-dir=' + join(data, '사용자 데이터')], env })
  const page = await desktop.firstWindow()
  const call = async (op, input = {}) => {
    const result = await page.evaluate(([op, input]) => window.sherlog.backend[op](input), [op, input])
    assert.equal(result.ok, true, op + ' 실패: ' + JSON.stringify(result))
    return result
  }
  const status = () => page.evaluate(() => window.sherlog.backend.getConnectionStatus())

  await expect.poll(status, { timeout: 30000 }).toMatchObject({ state: 'ready' })
  const first = owned()
  assert.ok(first.length >= 1, '백엔드가 설치본 python.exe로 뜨지 않았어요')
  step(`백엔드 연결 — ${first[0].ExecutablePath}`)
  assert.deepEqual((await call('getHealth')).data, { status: 'ok' })

  const initial = await call('getSettings')
  const settings = { ...initial.data, default_pm: 'Module1', modules: [{ pm: 'Module1', default_profile_version: null, default_baselines: [],
    root: { path_template: join(data, '로그 폴더', '{날짜}'), source_type: 'SYNTHETIC', masking_scope: 'synthetic' } }] }
  await call('replaceSettings', { body: settings, if_match: initial.etag })
  step('설정 저장 (한글 · 공백 경로)')

  const files = await call('listCatalogFiles', { query: { pm: 'Module1', target_date: '20261006' } })
  assert.equal(files.data.total_files, 2)
  step('로그 목록 작업자(catalog_worker) — 파일 2개')

  const profile = { name: 'installed-smoke', version: 1, status: 'draft', source: 'manual', log_types: ['sequence', 'submodule', 'alarm'].map(log_type => ({
    log_type, file_patterns: ['^' + log_type + '[.]log$'], header: { regex: '^ts=(?P<ts>[^|]+)[|]', ts_format: '%Y-%m-%d %H:%M:%S' },
    rules: [{ id: 'ok', regex: '^OK (?P<value>[A-Za-z0-9]+)$', template: 'OK <*>', event_type: 'info' }] })) }
  const created = await call('createProfile', { body: { profile } })
  const version = created.data.profile_version
  const validation = await call('validateProfile', { query: { profile_version: version }, if_match: created.etag,
    body: { selection: { pm: 'Module1', target_date: '20261006' }, allow_alarm_unavailable: true } })
  assert.equal(validation.data.report.can_proceed, true, JSON.stringify(validation.data.report))
  await call('approveProfile', { query: { profile_version: version }, if_match: validation.etag })
  step('프로파일 검증 작업자(profile_probe_worker) · 승인 — 스키마 · 데이터 파일 로딩')

  const body = { pm: 'Module1', target_date: '20261006', profile_version: version, mode: 'full', baselines: [], allow_alarm_unavailable: false }
  const job = (await call('createJob', { body })).data
  assert.equal((await call('cancelJob', { path: { job_id: job.job_id } })).data.status, 'cancelled')
  step('분석 작업 생성 → 취소')

  const before = owned().map(p => p.ProcessId)
  assert.equal((await page.evaluate(() => window.sherlog.backend.restart())).state, 'ready')
  await until(() => owned().every(p => !before.includes(p.ProcessId)), '재시작 전 python.exe 정리')
  assert.equal((await call('getSettings')).data.modules[0].root.path_template, settings.modules[0].root.path_template)
  step('백엔드 재시작 — 이전 프로세스 정리, 설정 유지')

  const crashed = (await call('createJob', { body })).data
  for (const p of owned()) process.kill(p.ProcessId)
  await expect.poll(status, { timeout: 10000 }).toMatchObject({ state: 'failed' })
  assert.equal((await page.evaluate(() => window.sherlog.backend.restart())).state, 'ready')
  assert.equal((await call('getJob', { path: { job_id: crashed.job_id } })).data.status, 'failed')
  step('백엔드 강제 종료 → 실패 표시 → 다시 연결, 중단된 작업은 failed')

  await desktop.close(); desktop = null
  await until(() => owned().length === 0, '앱 종료 후 python.exe 정리')
  step('앱 종료 — 설치본 python.exe 0개')
  console.log('\n전체 통과. 화면 확인(사람)과 결과를 MR !92에 남겨 주세요.')
})().catch(error => { console.error('FAIL:', error.message || error); process.exitCode = 1 }).finally(async () => {
  await desktop?.close()
  rmSync(data, { recursive: true, force: true })
})
