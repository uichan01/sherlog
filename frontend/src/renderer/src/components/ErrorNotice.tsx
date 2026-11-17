import { useState } from 'react'
import { errorInfo, errorReference } from './error-info.ts'
import './error-notice.css'

/** -570: the error in one line, and only on request what to do next, the server's wording and the code to report. */
export function ErrorNotice({ text, className = '', announce = true }: { text: string; className?: string; announce?: boolean }) {
  const [copied, setCopied] = useState(false)
  if (!text) return null
  const info = errorInfo(text)
  const reference = info ? errorReference(info) : ''
  const copy = () => void navigator.clipboard?.writeText(reference).then(() => setCopied(true), () => setCopied(false))
  return <div role={announce ? 'alert' : undefined} className={`error-notice ${className}`.trim()}>
    <p className="error-notice-title">{text}</p>
    {info && <details className="error-notice-more" onToggle={() => setCopied(false)}>
      <summary>자세히</summary>
      {info.action && <p><b>다음에 할 일</b> {info.action}</p>}
      {info.message && <p><b>원인</b> {info.message}</p>}
      {info.reasons.length > 0 && <ul>{info.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>}
      <p className="error-notice-reference"><code>{reference}</code>
        <button type="button" onClick={copy}>{copied ? '복사됨' : '복사'}</button></p>
    </details>}
  </div>
}
