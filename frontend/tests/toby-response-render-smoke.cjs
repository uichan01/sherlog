// Render saved public responses through the real component, without a DB or
// new LLM calls. Useful for nullable roles in pre-v3 result databases.
const { readFileSync } = require('node:fs')
const { resolve } = require('node:path')
const assert = require('node:assert/strict')
const React = require('react')
const { renderToStaticMarkup } = require('react-dom/server')
const { createServer } = require('vite')
const escapeHtml = value => String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#x27;')
const files = process.argv.slice(2)
if (!files.length) throw Error('Pass one or more saved public analysis JSON files')
;(async () => {
  const server = await createServer({ configFile: resolve(__dirname, '../vite.web.config.ts'), server: { middlewareMode: true }, logLevel: 'error' })
  try {
    const { AiAnalysisResult } = await server.ssrLoadModule('/src/results/backend/AiAnalysisResult.tsx')
    for (const file of files) {
      const saved = JSON.parse(readFileSync(file, 'utf8')), analysis = saved.value ?? saved, response = analysis.response
      assert.equal(response.engine, 'toby')
      const html = renderToStaticMarkup(React.createElement(AiAnalysisResult, { analysis, response, onEvidence: () => {}, logWarnings: [{kind:'unknown', title:'로그 처리 상태 확인 필요', description:'이전 결과', action:'파일 처리 내역을 확인하세요.', sources:[]}] }))
      const t = response.toby
      // -562: the summary leads; the full candidate list folds away only when there is more than one
      if (t.cause_candidates.length > 1) assert.ok(html.includes(`원인 후보 ${t.cause_candidates.length}개`))
      assert.ok(html.includes('1. 원인 요약') && html.includes('2. 판단 근거'))
      if (!t.first_observed_signal_id) assert.ok(html.includes('사건과 연결된 첫 신호 미확인'))
      if (!t.primary_event_id) assert.ok(html.includes('우선 조사 위치 미확인'))
      if (t.last_observed_event_id) {
        const source = t.sources.find(source => source.event_id === t.last_observed_event_id)
        assert.ok(html.includes('마지막 관측 위치'))
        assert.ok(html.includes(`${source.source_file}:${source.line_no}`))
      }
      if (!t.retrieval_history) assert.ok(html.includes('조회 기록 없음'))
      assert.equal((html.match(/role="status"/g) ?? []).length, t.selected_observation?.batch_summary ? 2 : 1)
      for (const source of t.sources) assert.ok(html.includes(escapeHtml(`${source.source_file}:${source.line_no}`)))
      for (const candidate of t.cause_candidates) assert.ok(html.includes(escapeHtml(candidate.description)))
      for (const finding of t.findings.filter(item => item.event_id === t.anchor_event_id && !t.cause_candidates.some(c => c.lead_event_id === item.event_id))) {
        assert.ok(html.includes(escapeHtml(finding.description)))
      }
      const firstPage = t.selected_observation?.metrics.slice(0, 20) ?? []
      for (const metric of firstPage) assert.ok(html.includes(escapeHtml(metric.summary)))
      for (const explanation of t.selected_observation?.explanations.filter(e => firstPage.some(m => m.item_id === e.item_id)) ?? []) assert.ok(html.includes(escapeHtml(explanation.explanation)))
      if (t.selected_observation?.metrics.length) assert.ok(html.includes('편차 수치 비교표'))
      assert.ok(html.includes('분석 한계') && html.includes('분석 정보'))
      console.log(JSON.stringify({ status: 'passed', file, candidates: t.cause_candidates.length, unfinished: Boolean(t.last_observed_event_id), mode: 'saved-public-response-render-only' }))
    }
  } finally { await server.close() }
})().catch(error => { console.error(String(error)); process.exitCode = 1 })
