// Synthetic child used only by backend-controller tests. Never a production fallback.
const { createServer } = require('node:http')
const { createInterface } = require('node:readline')
const { createHash } = require('node:crypto')
const { writeFileSync } = require('node:fs')
const [mode, capture] = process.argv.slice(2)
const input = createInterface({ input: process.stdin })
let token, server
const hash = value => createHash('sha256').update(value).digest('hex')
input.on('line', line => {
  if (!token) {
    const bootstrap = JSON.parse(line); token = bootstrap.session
    if (mode === 'exit') return process.exit(1)
    server = createServer((request, response) => {
      if (capture) writeFileSync(capture, JSON.stringify({ sessionHash: hash(token), headerHash: hash(request.headers['x-sherlog-session'] || ''), argv: process.argv, pid: process.pid, url: request.url, ai: bootstrap.ai ?? null }))
      response.setHeader('Content-Type', 'application/json')
      if (mode === 'health-failed') { response.statusCode = 503; return response.end('{}') }
      if (request.url === '/api/health') return response.end(JSON.stringify({ status: 'ok' }))
      if ((request.url === '/api/jobs/synthetic' && request.method === 'DELETE') ||
          (request.url === '/api/settings' && mode === 'unexpected-no-content')) {
        response.statusCode = 204; return response.end()
      }
      if (request.url === '/api/settings') return // Hold until cancellation/crash.
      if (request.url === '/api/profiles/proposals') { request.on('close', () => { if (capture) writeFileSync(capture + '.closed', 'proposal') }); return } // -528: hold until the app cancels
      response.statusCode = 404
      response.end(JSON.stringify({ error: { code: 'RESOURCE_NOT_FOUND', message: 'synthetic', request_id: 'synthetic', details: [], retryable: false } }))
    }).listen(0, '127.0.0.1', () => {
      if (mode === 'no-ready') return
      if (mode === 'malformed') return console.log('PRIVATE_RAW_DIAGNOSTIC')
      console.log(JSON.stringify({ type: 'ready', port: server.address().port }))
      if (mode === 'duplicate') console.log(JSON.stringify({ type: 'ready', port: server.address().port }))
    })
  } else if (mode !== 'hung-stop') server.close(() => process.exit(0))
})
input.on('close', () => { if (mode !== 'hung-stop') server?.close(() => process.exit(0)) })
