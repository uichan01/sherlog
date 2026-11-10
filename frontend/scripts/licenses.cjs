const fs = require('node:fs')
const path = require('node:path')
const root = path.resolve(__dirname, '..')
const lock = JSON.parse(fs.readFileSync(path.join(root, 'package-lock.json'), 'utf8'))
const rows = Object.entries(lock.packages).filter(([p]) => p).sort(([a], [b]) => a.localeCompare(b)).map(([p, v]) => {
  const directory = path.join(root, p)
  const notices = fs.existsSync(directory)
    ? fs.readdirSync(directory).filter(name => /^(licen[sc]e|copying|notice)([.-]|$)/i.test(name)).join(', ')
    : 'optional / 설치되지 않음'
  return `| ${p.replace(/^node_modules\//, '')} | ${v.version || ''} | ${v.license || '메타데이터 없음 — 원문 확인 필요'} | ${notices || '패키지 원문 확인 필요'} |`
})
fs.writeFileSync(path.join(root, 'THIRD_PARTY_LICENSES.md'), '# Third-party dependency licenses\n\n`npm run licenses:report`로 package-lock.json 선언과 설치본 고지 파일 목록을 기록한다. 법적 검토나 모든 고지 원문을 대신하지 않는다. optional 의존성은 현재 OS에 설치되지 않을 수 있다. 배포물의 Electron LICENSE·LICENSES.chromium.html과 각 라이브러리 고지를 유지한다. Playwright는 개발 검증용이며 앱에 포함하지 않는다.\n\n| Package path | Version | Declared license | Installed notice files |\n| --- | --- | --- | --- |\n' + rows.join('\n') + '\n\n## Vendored shadcn/ui source\n\nButton, Card, Badge, Alert, Radio Group, Tooltip and Dialog are adapted from the official new-york-v4 registry at https://ui.shadcn.com/r/styles/new-york-v4/. Copyright and MIT license: [SHADCN_UI_LICENSE.md](licenses/SHADCN_UI_LICENSE.md). Local changes map styles to SHERLOG tokens, remove component shadows and set the default button type.\n')
