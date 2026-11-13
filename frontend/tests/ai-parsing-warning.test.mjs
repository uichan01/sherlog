import test from 'node:test'
import assert from 'node:assert/strict'
import {parsingWarnings} from '../src/renderer/src/results/backend/parsingWarnings.ts'

const issue=(code,source_root='PM1')=>({code,source_root,stage:'read'})
const coverage=(overrides={})=>({source_root:'PM1',state:'observed',stats:{ok:10,partial:0,unparsed:0},issues:[],...overrides})

test('file processing failures do not claim a row parsing failure',()=>{
 const warnings=parsingWarnings([coverage({state:'partial',issues:[issue('FILE_OBSERVATION_INCOMPLETE'),issue('FILE_PARSE_FAILED')]})])
 assert.deepEqual(warnings.map(w=>w.kind),['file_processing'])
 assert.match(warnings[0].action,/파일 처리 내역/)
})

test('parsed rows with missing fields or unmatched formats show measured counts only',()=>{
 const warnings=parsingWarnings([coverage({state:'partial',stats:{ok:10,partial:2,unparsed:3},issues:[issue('FILE_PARSE_INCOMPLETE')]})])
 assert.deepEqual(warnings.map(w=>w.kind),['line_parsing'])
 assert.match(warnings[0].description,/부분 파싱 2줄 · 미파싱 3줄/)
 assert.ok(!warnings[0].description.includes('파일 읽기 실패'))
})

test('mixed causes both remain visible without double-counting job issues',()=>{
 const warnings=parsingWarnings([coverage({state:'partial',stats:{partial:2,unparsed:3},issues:[issue('FILE_PARSE_INCOMPLETE'),issue('FILE_PARSE_FAILED')]})],
  [issue('FILE_PARSE_FAILED'),issue('FILE_PARSE_INCOMPLETE')])
 assert.deepEqual(warnings.map(w=>w.kind),['file_processing','line_parsing'])
 assert.match(warnings[1].description,/부분 파싱 2줄 · 미파싱 3줄/)
})

test('old unavailable results do not invent a cause or a zero count',()=>{
 for(const stats of [null,undefined]){
  assert.deepEqual(parsingWarnings([coverage({state:'partial',stats,issues:undefined})]).map(w=>w.kind),['unknown'])
 }
 const rowWarning=parsingWarnings([coverage({state:'partial',stats:null,issues:[issue('FILE_PARSE_INCOMPLETE')]})])
 assert.deepEqual(rowWarning.map(w=>w.kind),['line_parsing'])
 assert.ok(!rowWarning[0].description.includes('0줄'))
})

test('normal, empty and excluded sources do not create log warnings',()=>{
 assert.deepEqual(parsingWarnings(undefined),[])
 assert.deepEqual(parsingWarnings([coverage(),coverage({state:'no_files',stats:null}),
  coverage({source_root:'alarm',state:'out_of_scope',stats:{partial:1},issues:[issue('ROOT_UNAVAILABLE','alarm')]})]),[])
})

test('unknown issue codes remain unspecified even alongside known row problems',()=>{
 const warnings=parsingWarnings([coverage({state:'partial',stats:{partial:1},issues:[issue('OLDER_UNKNOWN_REASON')]})])
 assert.deepEqual(warnings.map(w=>w.kind),['line_parsing','unknown'])
 assert.ok(warnings.every(w=>!w.description.includes('OLDER_UNKNOWN_REASON')))
})

test('root failure in job issues is retained and global AI errors do not become log warnings',()=>{
 assert.deepEqual(parsingWarnings(undefined,[issue('ROOT_ACCESS_DENIED')]).map(w=>w.kind),['file_processing'])
 assert.deepEqual(parsingWarnings([coverage()],[issue('AI_UNAVAILABLE',null)]),[])
})

test('a file excluded by the size limit remains a file processing warning',()=>{
 assert.deepEqual(parsingWarnings([coverage()],[issue('FILE_TOO_LARGE')]).map(w=>w.kind),['file_processing'])
})
