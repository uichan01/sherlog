import { useEffect, useState } from 'react'
import { isDesktop, selectFolder } from './platform'

function initialTheme(): 'light' | 'dark' {
  try {
    const saved = localStorage.getItem('sherlog.theme')
    if (saved === 'light' || saved === 'dark') return saved
  } catch { /* 저장소 사용 불가 시 시스템 설정 */ }
  return matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

export default function App() {
  const [theme, setTheme] = useState(initialTheme)
  const [path, setPath] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    document.documentElement.style.colorScheme = theme
    try { localStorage.setItem('sherlog.theme', theme) } catch { /* 테마 전환은 유지 */ }
  }, [theme])

  async function chooseFolder() {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const result = await selectFolder()
      if (result.status === 'selected') {
        setPath(result.path)
        setNotice(isDesktop ? '폴더를 선택했어요.' : '미리보기용 목업 경로를 표시했어요.')
      } else if (result.status === 'cancelled') {
        setNotice('선택을 취소했어요. 기존 경로는 유지돼요.')
      } else { setError(result.message) }
    } catch {
      setError('폴더 선택 요청을 처리하지 못했어요. 다시 선택해 주세요.')
    } finally { setBusy(false) }
  }

  return <>
    <header className="setup-appbar">
      <span className="sl-logo">SHERLOG</span>
      <button className="sl-btn" onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}>
        {theme === 'light' ? '다크 테마로 전환' : '라이트 테마로 전환'}
      </button>
    </header>
    <main className="setup-main">
      <h1 className="title-1">로그 폴더 선택</h1>
      <p className="setup-description">분석할 로그가 저장된 폴더를 선택해 주세요.</p>
      {!isDesktop && <p className="setup-preview" role="note">브라우저 미리보기 · 폴더 선택 버튼은 목업 경로를 표시해요. 실제 폴더 선택은 데스크톱 앱에서 사용할 수 있어요.</p>}
      <section className="setup-panel" aria-labelledby="folder-title">
        <h2 id="folder-title" className="title-2">로그 폴더</h2>
        <div className="setup-folder-row">
          <div className="sl-field setup-path">
            <label htmlFor="folder-path">{isDesktop ? '선택한 경로' : '목업 경로'}</label>
            <div className="sl-input"><input id="folder-path" className="mono-2" readOnly value={path} placeholder="아직 선택한 폴더가 없어요" /></div>
          </div>
          <button className="sl-btn sl-btn--primary" disabled={busy} onClick={chooseFolder}>
            {busy ? '폴더 선택 중…' : isDesktop ? '폴더 선택' : '목업 폴더 선택'}
          </button>
        </div>
        <p className="sl-help">원본 로그는 변경하지 않아요. 선택한 경로는 앱을 닫으면 초기화돼요.</p>
        <p role="status" aria-live="polite" className="setup-notice">{notice}</p>
        {error && <p role="alert" className="setup-error">{error}</p>}
      </section>
    </main>
  </>
}
