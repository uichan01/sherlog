import test from 'node:test'
import assert from 'node:assert/strict'
import { visitableSteps } from '../src/renderer/src/components/wizardSteps.ts'

const logs = { moduleId: 'm1', date: '20261006' }

test('later steps stay open after going back to ① with the same selection', () => {
  assert.deepEqual(visitableSteps({ logs, logDraft: { ...logs }, profileReady: true, comparisonReady: true }), [true, true, true, true])
})

test('only finished steps open', () => {
  assert.deepEqual(visitableSteps({ logs: null, logDraft: null, profileReady: false, comparisonReady: false }), [true, false, false, false])
  assert.deepEqual(visitableSteps({ logs, logDraft: logs, profileReady: false, comparisonReady: false }), [true, true, false, false])
  assert.deepEqual(visitableSteps({ logs, logDraft: logs, profileReady: true, comparisonReady: false }), [true, true, true, false])
})

test('editing ① to another module or date locks later steps until 다음 confirms it', () => {
  assert.deepEqual(visitableSteps({ logs, logDraft: { ...logs, date: '20261007' }, profileReady: true, comparisonReady: true }), [true, false, false, false])
  assert.deepEqual(visitableSteps({ logs, logDraft: { ...logs, moduleId: 'm2' }, profileReady: true, comparisonReady: true }), [true, false, false, false])
})
