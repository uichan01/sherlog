import test from 'node:test'
import assert from 'node:assert/strict'
import {createServer} from 'vite'
import react from '@vitejs/plugin-react'
import React from 'react'
import {renderToStaticMarkup} from 'react-dom/server'
import {parsingWarnings} from '../src/renderer/src/results/backend/parsingWarnings.ts'

const server=await createServer({configFile:false,plugins:[react()],server:{middlewareMode:true,hmr:false,watch:null}})
let AiParsingWarning,AiAnalysisResult,ErrorNotice
try{
 ;({AiParsingWarning}=await server.ssrLoadModule('/src/renderer/src/results/backend/AiParsingWarning.tsx'))
 ;({AiAnalysisResult}=await server.ssrLoadModule('/src/renderer/src/results/backend/AiAnalysisResult.tsx'))
 ;({ErrorNotice}=await server.ssrLoadModule('/src/renderer/src/components/ErrorNotice.tsx'))
}finally{await server.close()}
const warnings=parsingWarnings([{source_root:'PM1',state:'partial',stats:{partial:2,unparsed:1},
 issues:[{code:'FILE_PARSE_FAILED',stage:'read',source_root:'PM1'}]}])
const response={engine:'legacy',suspected_points:[],selection_evidence_refs:[],evidence:[],observed_facts:[],
 next_checks:[],limitations:[],usage:{input_tokens:null,output_tokens:null}}
const analysis={analysis_id:'a',job_id:'j',incident_id:'i',validation:{},requested_at:null,finished_at:null}

test('the same two log warnings appear before and after a stored legacy AI result',()=>{
 const before=renderToStaticMarkup(React.createElement(AiParsingWarning,{warnings,onDetails:()=>{}}))
 const after=renderToStaticMarkup(React.createElement(AiAnalysisResult,{analysis,response,logWarnings:warnings,onEvidence:()=>{},onLogDetails:()=>{}}))
 for(const text of ['로그 파일 처리 미완료','로그 줄 해석 미완료','부분 파싱 2줄','미파싱 1줄','파일 처리 내역 보기']){
  assert.ok(before.includes(text),text);assert.ok(after.includes(text),text)
 }
 assert.ok(after.includes('AI 원인 분석 결과'))
})

test('connection failure and log warnings have separate labels and roles',()=>{
 const html=renderToStaticMarkup(React.createElement(React.Fragment,null,
  React.createElement(AiParsingWarning,{warnings}),React.createElement(ErrorNotice,{text:'AI 응답 시간 초과'})))
 assert.ok(html.includes('aria-label="분석 로그 경고"'))
 assert.ok(html.includes('role="status"'));assert.ok(html.includes('role="alert"'))
 assert.ok(html.includes('시간'));assert.ok(html.includes('로그 줄 해석 미완료'))
})

test('no warning card is rendered for normal logs',()=>{
 assert.equal(renderToStaticMarkup(React.createElement(AiParsingWarning,{warnings:[]})),'')
})
