import './web-backend' // 반드시 첫 import: 미리보기 API 연결판에서 App보다 먼저 window.sherlog를 만든다
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import { BackendConnectionNotice } from './components/BackendConnectionNotice'
import 'pretendard/dist/web/variable/pretendardvariable.css'
import './shadcn.css'
import '../../../../docs/design/tokens.css'
import '../../../../docs/design/components.css'
import './style.css'

createRoot(document.getElementById('root')!).render(<StrictMode><App /><BackendConnectionNotice /></StrictMode>)
