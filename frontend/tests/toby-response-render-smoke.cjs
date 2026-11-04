// Render saved public responses through the real component, without a DB or
// new LLM calls. Useful for nullable roles in pre-v3 result databases.
const { readFileSync } = require('node:fs')
const { resolve } = require('node:path')
const assert = require('node:assert/strict')
const React = require('react')
const { renderToStaticMarkup } = require('react-dom/server')
const { createServer } = require('vite')
const files = process.argv.slice(2)
if (!files.length) throw Error('Pass one or more saved public analysis JSON files')
;(async () => {
  const server = await createServer({ configFile: resolve(__dirname, '../vite.web.config.ts'), server: { middlewareMode: true }, logLevel: 'error' })
  try {
    const { AiAnalysisResult } = await server.ssrLoadModule('/src/results/backend/AiAnalysisResult.tsx')
    for (const file of files) {
      const saved = JSON.parse(readFileSync(file, 'utf8')), analysis = saved.value ?? saved, response = analysis.response
      assert.equal(response.engine, 'toby')
      const html = renderToStaticMarkup(React.createElement(AiAnalysisResult, { analysis, response, onEvidence: () => {}, onRefresh: () => {}, refreshing: false }))
      const t = response.toby
      assert.ok(html.includes(`원인 후보 ${t.cause_candidates.length}개`))
      if (!t.first_observed_signal_id) assert.ok(html.includes('사건과 연결된 첫 신호 미확인'))
      if (!t.primary_event_id) assert.ok(html.includes('우선 조사 위치 미확인'))
      if (t.last_observed_event_id) {
        const source = t.sources.find(source => source.event_id === t.last_observed_event_id)
        assert.ok(html.includes('마지막 관측 위치') && html.includes('PC 종료 원인을 뜻하지 않습니다'))
        assert.ok(html.includes(`${source.source_file}:${source.line_no}`))
      }
      if (!t.retrieval_history) assert.ok(html.includes('조회 기록이 저장되어 있지 않습니다'))
      assert.ok(html.includes('근거 강도와 근거 수는 원인일 확률이 아닙니다'))
      console.log(JSON.stringify({ status: 'passed', file, candidates: t.cause_candidates.length, unfinished: Boolean(t.last_observed_event_id), mode: 'saved-public-response-render-only' }))
    }
  } finally { await server.close() }
})().catch(error => { console.error(String(error)); process.exitCode = 1 })
