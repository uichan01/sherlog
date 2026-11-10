import test from 'node:test'
import assert from 'node:assert/strict'
import { columnGroup, heatCellSize, heatColumnLabel, labelEvery, rowLabelWidth, shortStepLabel } from '../src/renderer/src/results/comparison-api/heatmapPresentation.ts'

// -494: the baseline heatmap is a colour-only grid that always fits the screen width
const box = { width: 900, height: 500, label: 140 }

test('every column fits the width, even with many items, and rows fit the height when they can', () => {
  for (const columns of [6, 30, 80]) {
    const { width } = heatCellSize({ ...box, rows: 8, columns })
    assert.ok(140 + (width + 1) * columns + 1 <= 900, `${columns} columns overflow`)  // 1px lines between cells count too
  }
  assert.equal(heatCellSize({ ...box, rows: 8, columns: 6 }).width, 72)  // a few items do not become huge tiles
  assert.ok((heatCellSize({ ...box, rows: 12, columns: 6 }).height + 1) * 12 <= 500)
  assert.equal(heatCellSize({ ...box, rows: 200, columns: 6 }).height, 8)  // 200 processes: thin rows, the rest scrolls
})

test('labels thin out like axis ticks when cells are narrower than a label', () => {
  assert.equal(labelEvery(28, 12), 1)
  assert.equal(labelEvery(8, 12), 2)
  assert.equal(labelEvery(0, 22), 22)
})

test('row labels keep the process ID whole within bounds', () => {
  assert.equal(rowLabelWidth(['PJ1@261008024730']), 148)
  assert.equal(rowLabelWidth([]), 96)
  assert.equal(rowLabelWidth(['x'.repeat(80)]), 260)
})

test('column heads are two lines: a group over each run of columns and a number per cell, so no name reads as its neighbour', () => {
  const columns = [{ key: 'process', occurrence: 1 }, { key: 'step:3:STEPNAME9', occurrence: 1 }, { key: 'step:3:STEPNAME9', occurrence: 2 },
    { key: 'param:submodule2:temp', occurrence: 1 }, { key: 'param:submodule2:temp', occurrence: 12 }]
  assert.deepEqual(columns.map(columnGroup), ['공정', 'Step', 'Step', 'submodule2 temp', 'submodule2 temp'])
  assert.deepEqual(columns.map(shortStepLabel), ['전체', '3', '3·2', '1', '12'])
})

test('full column names: steps keep number and name, sensor parameters show owner, name and the observation in the process', () => {
  assert.deepEqual([{ key: 'process', occurrence: 1 }, { key: 'step:3:STEPNAME9', occurrence: 2 }, { key: 'param:submodule2:temp', occurrence: 3 },
    { key: 'param:temp', occurrence: 1 }].map(heatColumnLabel), ['공정 전체', 'Step 3 · STEPNAME9 (#2)', 'submodule2 temp #3', 'temp #1'])
})
