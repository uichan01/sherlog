import { test } from 'node:test'
import assert from 'node:assert/strict'
import { DESIGN_PREVIEW_KEY, createDesignPreview, restoreDesignPreview, saveDesignPreview, validDesignPreview } from '../src/renderer/src/mock-preview.ts'

function memoryStorage() {
  const values = new Map()
  return {
    getItem: key => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: key => values.delete(key),
    values
  }
}

test('design preview supplies populated mock result screens', () => {
  const preview = createDesignPreview()
  assert.equal(validDesignPreview(preview), true)
  assert.equal(preview.result.snapshot.resultAvailable, true)
  assert.equal(preview.result.request.selection.choices[0].recipe, 'TEST_RCP_03')
})

test('design preview persists the selected result section across reloads', () => {
  const storage = memoryStorage(), preview = createDesignPreview()
  preview.section = 'comparison'; preview.screen = 'results'
  saveDesignPreview(storage, preview)
  assert.deepEqual(restoreDesignPreview(storage), preview)
  assert.ok(storage.values.has(DESIGN_PREVIEW_KEY))
})

test('invalid or stale design preview is ignored', () => {
  const storage = memoryStorage(), preview = createDesignPreview()
  preview.result.snapshot.requestKey = 'stale'
  storage.setItem(DESIGN_PREVIEW_KEY, JSON.stringify(preview))
  assert.equal(restoreDesignPreview(storage), null)
  storage.setItem(DESIGN_PREVIEW_KEY, '{')
  assert.equal(restoreDesignPreview(storage), null)
})
