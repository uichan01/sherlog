import { useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ProfileDetailsDialog } from '../src/renderer/src/parsing-profile/backend/ProfileDetailsDialog'
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '../src/renderer/src/components/ui/dialog'
import builtin from '../../backend/parsing/profiles/dummy_etch.json'
import '../../docs/design/tokens.css'
import '../../docs/design/components.css'
import './harness.css'
import '../src/renderer/src/style.css'
import '../src/renderer/src/parsing-profile/style.css'
import '../src/renderer/src/parsing-profile/backend/style.css'
// -575 view check only: the app's built-in rules, no server or files. The details dialog opens over a picker dialog as in the app.
const profile = { ...builtin, name: '기본' } as never
const row = { profile_version: '기본-v11', name: '기본', version: 11, status: 'approved', source: 'manual', log_types: ['sequence', 'submodule', 'alarm'], can_proceed: null, builtin: 'latest' } as const
function Harness() {
  const [picker, setPicker] = useState(true), [details, setDetails] = useState(false), [theme, setTheme] = useState('light'), opener = useRef<HTMLButtonElement | null>(null)
  return <main style={{ padding: 24 }}><h1>프로파일 세부 목업</h1>
    <button onClick={() => { const next = theme === 'light' ? 'dark' : 'light'; setTheme(next); document.documentElement.dataset.theme = next }}>테마 전환</button>
    <button onClick={() => setPicker(true)}>프로파일 선택 열기</button>
    <Dialog open={picker} onOpenChange={setPicker}><DialogContent className="backend-profile-dialog profile-picker-dialog" aria-describedby={undefined}>
      <DialogHeader><DialogTitle>프로파일 선택</DialogTitle></DialogHeader><button onClick={event => { opener.current = event.currentTarget; setDetails(true) }}>기본 v11 세부 보기</button>
    </DialogContent></Dialog>
    <ProfileDetailsDialog row={details ? row : null} load={async id => ({ profile_version: id, profile, validation: null, generation: {} }) as never}
      selected={false} busy={false} returnFocus={opener} onSelect={() => { setDetails(false); setPicker(false) }} onClose={() => setDetails(false)} /></main>
}
createRoot(document.getElementById('root')!).render(<Harness />)
