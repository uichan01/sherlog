// Default-executor integration supersedes the historical awaiting_executor-only smoke.
// Deterministic no-executor/transport/cancel races remain covered by job-api.test.mjs.
require('./live-executor-smoke.cjs')
