import { appendFileSync, mkdirSync, statSync } from 'node:fs'
import { basename, join } from 'node:path'

// -556: program-only debug log, the same JSON lines as backend/parsing/debug_log.py in the same daily file.
// Codes, counts, durations and versions only: never log text, paths, file names, AI address/key/prompt/response
// or error messages.
export const DEBUG_LOG_ENV = 'SHERLOG_DEBUG_LOG_DIR'
const MAX_BYTES = 20 * 1024 * 1024
const CODE = /^[A-Za-z][A-Za-z0-9_.-]{0,63}$/
type Value = string | number | boolean | null | undefined | Value[] | { [key: string]: Value }
let directory: string | null = null

/** The backend and every child it starts inherit the folder through the environment. */
export function startDebugLog(folder: string): void {
  directory = folder
  process.env[DEBUG_LOG_ENV] = folder
}

export function code(value: unknown): string {
  return typeof value === 'string' && CODE.test(value) ? value : 'other'
}

function stamp(now: Date): { text: string, day: string } {
  const offset = -now.getTimezoneOffset()
  const local = new Date(now.getTime() + offset * 60_000).toISOString().slice(0, 23)
  const minutes = Math.abs(offset)
  const zone = `${offset < 0 ? '-' : '+'}${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`
  return { text: local + zone, day: local.slice(0, 10).replaceAll('-', '') }
}

export function debugLog(event: string, fields: Record<string, Value> = {}): void {
  if (!directory) return
  try {
    const now = stamp(new Date())
    const line = JSON.stringify({ t: now.text, pid: process.pid, proc: 'electron', ev: event, ...fields }) + '\n'
    const file = join(directory, `sherlog-debug-${now.day}.log`)
    mkdirSync(directory, { recursive: true })
    let size = 0
    try { size = statSync(file).size } catch { /* no file yet */ }
    if (size + Buffer.byteLength(line) > MAX_BYTES) return
    appendFileSync(file, line)
  } catch { /* Debug logging must never change what the app does. */ }
}

/** Error type, system error codes and stack positions (function, file name, line, column); never the message. */
export function errorFields(error: unknown): Record<string, Value> {
  if (!(error instanceof Error)) return { type: typeof error }
  const frames = (error.stack ?? '').split('\n').flatMap(line => {
    const found = /^\s+at (?:(.+?) \()?(.+?):(\d+):(\d+)\)?$/.exec(line)
    // The install folder can hold the Windows user name: keep the file name only.
    return found ? [[found[1] ?? '', basename(found[2].replace(/\\/g, '/')), Number(found[3]), Number(found[4])]] : []
  }).slice(0, 20)
  const cause = (error as { cause?: unknown }).cause
  return { type: code(error.name), code: systemCode(error), frames,
    cause: cause instanceof Error ? { type: code(cause.name), code: systemCode(cause) } : null }
}

function systemCode(error: Error): string | null {
  const value = (error as { code?: unknown }).code
  return value == null ? null : code(value)
}
