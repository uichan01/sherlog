import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import 'pretendard/dist/web/variable/pretendardvariable.css'
import './shadcn.css'
import '../../../../docs/design/tokens.css'
import '../../../../docs/design/components.css'
import './style.css'

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
