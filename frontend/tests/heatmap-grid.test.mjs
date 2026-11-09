import test from 'node:test'
import assert from 'node:assert/strict'
import { HEAT_ZOOMS, heatCellSize, heatColumnLabel, labelEvery, rowLabelWidth, shortStepLabel, zoomName } from '../src/renderer/src/results/comparison-api/heatmapPresentation.ts'

// -494: the baseline heatmap is a colour-only grid that first fits the screen, then zooms
const box = { width: 900, height: 500, label: 140, zoom: 1 }

test('fit shows every column within the width, even with many steps, and rows within the height when they fit', () => {
  for (const columns of [6, 30, 80]) {
    const { width } = heatCellSize({ ...box, rows: 8, columns })
    assert.ok(140 + (width + 1) * columns + 1 <= 900, `${columns} columns overflow`)  // 1px lines between cells count too
  }
  assert.equal(heatCellSize({ ...box, rows: 8, columns: 6 }).width, 72)  // a few steps do not become huge tiles
  assert.ok((heatCellSize({ ...box, rows: 12, columns: 6 }).height + 1) * 12 <= 500)
  assert.equal(heatCellSize({ ...box, rows: 200, columns: 6 }).height, 8)  // 200 processes: thin rows, the rest scrolls
})

test('zoom grows cells from the fit size up to a cap and reads as a percentage', () => {
  const fit = heatCellSize({ ...box, rows: 200, columns: 40 })
  const big = heatCellSize({ ...box, rows: 200, columns: 40, zoom: HEAT_ZOOMS.at(-1) })
  assert.ok(big.width > fit.width && big.height > fit.height && big.width <= 160 && big.height <= 64)
  assert.deepEqual(HEAT_ZOOMS.map((_, i) => zoomName(i)), ['100%', '150%', '200%', '300%', '400%'])
})

test('labels thin out like axis ticks when cells are narrower than a label', () => {
  assert.equal(labelEvery(28, 12), 1)
  assert.equal(labelEvery(8, 12), 2)
  assert.equal(labelEvery(0, 22), 22)
})

test('row labels keep the process ID whole within bounds; column heads stay short', () => {
  assert.equal(rowLabelWidth(['PJ1@261008024730']), 148)
  assert.equal(rowLabelWidth([]), 96)
  assert.equal(rowLabelWidth(['x'.repeat(80)]), 260)
  assert.deepEqual([{ key: 'process', occurrence: 1 }, { key: 'step:3:STEPNAME9', occurrence: 1 }, { key: 'step:3:STEPNAME9', occurrence: 2 },
    { key: 'param:submodule2:temperature', occurrence: 1 }, { key: 'param:submodule2:temp', occurrence: 12 }].map(shortStepLabel),
  ['전체', 'S3', 'S3#2', 'temp1', 'temp12'])
})

test('full column names: steps keep number and name, sensor parameters show owner, name and the observation in the process', () => {
  assert.deepEqual([{ key: 'process', occurrence: 1 }, { key: 'step:3:STEPNAME9', occurrence: 2 }, { key: 'param:submodule2:temp', occurrence: 3 },
    { key: 'param:temp', occurrence: 1 }].map(heatColumnLabel), ['공정 전체', 'Step 3 · STEPNAME9 (#2)', 'submodule2 temp #3', 'temp #1'])
})
