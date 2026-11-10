import type { Plugin } from 'vite'

export function rendererSupport(): Plugin[] {
  return [
    {
      name: 'sherlog-system-fonts',
      enforce: 'pre',
      transform(code, id) {
        if (id.replaceAll('\\', '/').endsWith('/docs/design/tokens.css')) {
          // 공유 토큰 원본은 유지하고, 아직 번들하지 않은 폰트 선언만 제거한다.
          return code.replace(/@font-face\s*\{[^}]*\}/g, '')
        }
      }
    },
    {
      name: 'sherlog-development-csp',
      apply: 'serve',
      // React Refresh의 개발용 inline preamble만 허용. 배포 HTML에는 적용하지 않는다.
      transformIndexHtml(html) {
        return html.replace("script-src 'self';", "script-src 'self' 'unsafe-inline';")
      }
    }
  ]
}
