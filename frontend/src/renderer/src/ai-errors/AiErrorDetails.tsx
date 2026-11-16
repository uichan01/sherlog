import {useState} from 'react'
import {Button} from '../components/ui/button'
import {diagnosticCopy,type AiDiagnostic} from './diagnostics.ts'
import './ai-errors.css'

export function AiErrorDetails({info,analysisId}:{info:AiDiagnostic;analysisId?:string}){
  const [copied,setCopied]=useState('')
  async function copy(){try{await navigator.clipboard.writeText(diagnosticCopy(info,analysisId));setCopied('오류 상세를 복사했습니다.')}catch{setCopied('복사하지 못했습니다. 아래 오류 상세를 선택해 복사하세요.')}}
  return <div className="ai-error-details" role="alert">
    <strong>{info.title}</strong><p>{info.description}</p><p><b>확인할 일</b> · {info.action}</p>
    {/* -604: the cause in one line and a short code, visible without opening the details */}
    {info.summary?.map(line=><p key={line} className="ai-error-summary">{line}</p>)}
    <details><summary>오류 상세 · {info.stage}</summary><pre>{diagnosticCopy(info,analysisId)}</pre><Button size="sm" variant="outline" onClick={()=>void copy()}>오류 상세 복사</Button>{copied&&<p role="status">{copied}</p>}</details>
  </div>
}
