import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { RecentPickerDirectory } from '../src/main/recent-picker-directory.ts'

test('reopens in the last selected folder after recreating the store', () => {
  const root = mkdtempSync(join(tmpdir(), 'sherlog-picker-'))
  try {
    const userData = join(root, 'settings')
    const logs = join(root, 'logs', '20261006')
    mkdirSync(logs, { recursive: true })
    const recent = new RecentPickerDirectory(userData)
    assert.equal(recent.get(), undefined)
    recent.remember(logs, true)
    assert.equal(new RecentPickerDirectory(userData).get(), logs)

    const alarm = join(root, 'alarms')
    mkdirSync(alarm)
    const alarmFile = join(alarm, '20261006.log')
    writeFileSync(alarmFile, 'alarm')
    recent.remember(alarmFile, false)
    assert.equal(new RecentPickerDirectory(userData).get(), alarm)

    rmSync(alarmFile)
    rmSync(alarm, { recursive: true })
    assert.equal(new RecentPickerDirectory(userData).get(), root)
  } finally {
    rmSync(root, { recursive: true, force: true })
  }
})
