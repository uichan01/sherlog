import { useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ModuleDiscoveryDialog } from '../src/renderer/src/analysis-settings/ModuleDiscoveryDialog'
import { SettingsModel } from '../src/renderer/src/analysis-settings/model.ts'
import { emptyBackendSettings } from '../src/renderer/src/analysis-settings/backendAdapter.ts'
import { explainError } from '../src/renderer/src/components/error-info.ts'
import { createMockDiscovery } from '../src/renderer/src/analysis-settings/mockDiscovery.ts'
import '../../docs/design/tokens.css'
import '../../docs/design/components.css'
import './harness.css'
import '../src/renderer/src/style.css'
if(!window.sherlog)Object.defineProperty(window,'sherlog',{value:{selectFolder:async()=>({status:'selected',path:'C:\\MOCK_ONLY\\Logs'})},configurable:true})
const scenario=new URLSearchParams(location.search).get('scenario')
let requests=0,writes=0
const discover=createMockDiscovery()
const model=new SettingsModel({source:'mock',discoverModules:async(input,signal)=>{requests++;if(scenario==='failure'&&requests===1)throw Error('시연용 조회 실패');if(scenario==='budget'&&requests===1)throw Error(explainError({code:'QUERY_BUDGET_EXCEEDED',message:'로그 경로 조회가 제한 시간 안에 끝나지 않았습니다.',request_id:'demo-1f2e3d',details:[{field:'budget',reason:'path_timeout'}],retryable:true,action:'공유 폴더라면 네트워크 연결을 확인하고 다시 시도하세요. 상위 폴더를 골랐다면 날짜 폴더 하나를 직접 골라 범위를 줄여 보세요.'},undefined,'설정 요청 실패'));return discover(input,signal)},save:async(data,revision)=>{writes++;if(scenario==='save-failure'&&writes===1)throw Error('시연용 저장 실패');return {version:1,source:'mock',revision:revision+1,data:structuredClone(data)}},check:async()=>{throw Error('unused')}},emptyBackendSettings())
function Harness(){const [open,setOpen]=useState(true),[theme,setTheme]=useState('light');return <main style={{padding:24}}><h1>모듈 탐색 목업 시연</h1><p>테스트 전용 합성 후보이며 실제 파일/서버를 사용하지 않습니다.</p><button onClick={()=>{const next=theme==='light'?'dark':'light';setTheme(next);document.documentElement.dataset.theme=next}}>테마 전환</button><button onClick={()=>setOpen(true)}>모듈 탐색 열기</button><pre aria-label="저장 결과">{JSON.stringify({writes,modules:model.snapshot().saved.data.modules})}</pre>{open&&<ModuleDiscoveryDialog settings={model} onClose={()=>setOpen(false)} returnFocus={null}/>}</main>}
createRoot(document.getElementById('root')!).render(<Harness/> )
