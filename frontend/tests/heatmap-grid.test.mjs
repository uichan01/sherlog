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

test('-545: alarms and lines never seen in the baseline read as one list, most frequent first; only -545 warnings get a sentence', async () => {
  const { newFindings, newFindingWarning } = await import('../src/renderer/src/results/comparison-api/heatmapPresentation.ts')
  const rows = newFindings({
    new_alarms: [{ pm: 'PM1', alarm_id: '160697', count: 2, processes: 2, job_id: 'j', event_id: 'a:1' }, { pm: null, alarm_id: null, count: 1, processes: 1, job_id: 'j', event_id: 'a:2' }],
    new_events: [{ pm: 'PM1', submodule: 'Sub13', level: 'ERROR', template: 'Vacuum Error <*>', count: 3, processes: 1, job_id: 'j', event_id: 'e:1' },
                 { pm: 'PM1', submodule: null, level: 'WARN', template: 'slow <*>', count: 2, processes: 1, job_id: 'j', event_id: 'e:2' }],
  })
  assert.deepEqual(rows.map(x => [x.kind, x.title, x.context, x.count]), [
    ['ERROR', 'Vacuum Error <*>', 'PM1 / Sub13', 3], ['알람', '알람 160697', 'PM1', 2], ['WARN', 'slow <*>', 'PM1', 2], ['알람', '알람 ID 미기록', 'PM 미기록', 1]])
  assert.deepEqual(newFindings({}), [])  // a response from before -545
  assert.equal(newFindingWarning('low_sample_count:process#1'), null)
  assert.match(newFindingWarning('samples_deleted:2'), /2개/)
  assert.match(newFindingWarning('alarm_unobserved:baseline'), /정상 표본/)
  assert.equal(newFindingWarning('samples_unavailable'), null)  // the empty list already says it
  assert.match(newFindingWarning('new_events_truncated:612'), /612종/)
})
