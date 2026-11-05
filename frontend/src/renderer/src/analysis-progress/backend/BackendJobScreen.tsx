import { LiveProgress } from './LiveProgress'
import { BatchReceipt } from './BatchReceipt'
import { BackendConfirmationSummary } from '../../analysis-confirmation/backend/BackendConfirmationSummary'
import { AnalysisFooter } from '../../components/AnalysisWizard'
import { AnalysisSteps } from '../../components/AnalysisSteps'
import type { ApiJobFile, ApiJobProgress } from '../../../../shared/api-types.ts'
import { useRef, useState, useSyncExternalStore } from 'react'
import { ArrowLeftIcon, HouseIcon } from 'lucide-react'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Alert, AlertDescription, AlertTitle } from '../../components/ui/alert'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../../components/ui/dialog'
import { allAdmitted, isActive, type BackendJobModel } from './model.ts'
import '../../analysis-confirmation/style.css'
import '../style.css'
import './style.css'
const day=(value:string)=>`${value.slice(0,4)}/${value.slice(4,6)}/${value.slice(6)}`
const when=(value:string)=>{const time=new Date(value);return Number.isNaN(time.getTime())?value:time.toLocaleString('ko-KR',{hour12:false})}
const bytes=(n:number)=>n<1024?`${n} B`:n<1048576?`${(n/1024).toFixed(1)} KiB`:`${(n/1048576).toFixed(1)} MiB`
const fileState:Record<ApiJobFile['state'],string>={pending:'대기',parsed:'읽음',failed:'실패',cancelled:'취소'}
const fileProblem=(file:ApiJobFile)=>file.error||(file.stats&&(file.stats.partial||file.stats.unparsed)?`부분 해석 ${file.stats.partial} · 미해석 ${file.stats.unparsed}`:'—')
export function BackendJobScreen({model,onHome,onBack,onResults,preparation=false,onEdit}:{onEdit?:(step:1|2|3)=>void;preparation?:boolean;model:BackendJobModel;onResults?:(job:ApiJobProgress)=>void;onHome:()=>void;onBack:()=>void}) {
  const state=useSyncExternalStore(model.subscribe,model.snapshot),[cancelOpen,setCancelOpen]=useState(false)
  const cancelButton=useRef<HTMLButtonElement>(null),heading=useRef<HTMLHeadingElement>(null),busy=state.submitting||state.cancelling,job=state.job,choice=model.choice
  const baselineCount=choice?.baselines?.filter(item=>item.baseline_id).length??0
  // -317: 새 분석 창 안에서는 접수 뒤 진행 화면 대신 접수 결과만 잠시 보인다(진행은 홈 작업 목록)
  const submitted=Boolean(state.id||state.batchComplete)
  const receipt=state.batchResults.length?state.batchResults:preparation&&choice&&job?[{date:choice.logs.date,outcome:'accepted' as const,message:'',jobId:job.job_id,job}]:[]
  const jobCount=choice?(choice.logs.dates?.length||1)+(choice.targets||[]).reduce((sum,target)=>sum+target.dates.length,0):0
  const logLabel=choice?`${choice.logs.date} · ${choice.logs.moduleName||choice.logs.moduleId}${choice.targets?.length?` 외 모듈 ${choice.targets.length}개`:''}`:job?`${day(job.target_date)} · ${job.equipment_id} · ${job.pm}`:'작업 조회'
  const profileLabel=choice?.profile_version??job?.profile_version??'프로파일 확인 중'
  const comparisonLabel=choice?(baselineCount?`${baselineCount}개 범위 비교`:'비교 안 함 · 명시적 오류만'):'서버 작업 설정'
  return <main className={`selection-main profile-main backend-job-main ${preparation?'confirmation-main':'progress-main'}`}>{!preparation&&<Button variant="ghost" size="sm" className="backend-job-back" aria-label="돌아가기: 홈" onClick={onHome}><ArrowLeftIcon aria-hidden="true"/>홈</Button>}<h1 ref={heading} className="title-1" tabIndex={-1}>{preparation?'새 분석 · 확인 · 분석 시작':'분석 상태'}</h1>
    {preparation&&(choice||job)&&<AnalysisSteps current={4} logLabel={logLabel} profileLabel={profileLabel} comparisonLabel={comparisonLabel}/>}

    {preparation&&choice&&!state.id&&<><section className="confirmation-intro"><h2 className="title-2">4. 확인 · 분석 시작</h2></section><BackendConfirmationSummary choice={choice} locked={busy||state.uncertain||Boolean(state.suggestedId)} onEdit={onEdit}/></>}
    {!preparation&&choice&&!state.id&&<Card className="selection-panel backend-job-panel" role="region" aria-label="실제 작업 요청 확인"><h2 className="title-3">접수할 선택</h2><dl className="backend-job-facts"><dt>모듈</dt><dd>{choice.logs.moduleId}</dd><dt>로그 날짜</dt><dd>{choice.logs.date}</dd><dt>승인 프로파일</dt><dd>{choice.profile_version}</dd><dt>모드</dt><dd>full</dd><dt>정상 기준</dt><dd>{baselineCount?`선택 기준 ${baselineCount}개 · 수행 시간 비교 요청`:'비교 없음'}</dd><dt>Alarm 미관측 수락</dt><dd>{choice.allow_alarm_unavailable?'예 · 표본 검증에서 명시적 수락':'아니요'}</dd></dl><p className="caption">접수 시점의 설정 고정 · Recipe·실행 범위는 표본만으로 확정하지 않음</p>{!preparation&&<Button disabled={busy||state.uncertain||Boolean(state.suggestedId)} onClick={()=>void model.submit(true)}>{state.submitting?'서버에 접수 중…':'서버에 실제 작업 접수'}</Button>}</Card>}
    {state.error&&<Alert variant="destructive" role="alert"><AlertTitle>작업 요청 확인 필요</AlertTitle><AlertDescription>{state.error}</AlertDescription></Alert>}
    {receipt.length>0&&<BatchReceipt rows={receipt}/>}{preparation&&allAdmitted(state)&&<p role="status" className="caption">접수 완료 · 잠시 후 홈으로 이동</p>}
    {state.uncertain&&<Alert variant="destructive"><AlertTitle>접수 결과 확인 실패</AlertTitle><AlertDescription>응답이 없어도 작업이 생성됐을 수 있음 · 자동 재접수 안 함 · 홈 분석 이력에서 확인</AlertDescription></Alert>}
    {state.suggestedId&&!state.job&&<div><p>서버가 반환한 작업 ID: {state.suggestedId}</p><Button variant="outline" disabled={busy} onClick={()=>void model.resume(state.suggestedId)}>반환된 작업 조회</Button></div>}
    {!preparation&&(state.id||job)&&<Card className="selection-panel progress-panel backend-job-panel" role="region" aria-label="실제 서버 작업 상태"><div className="progress-panel-heading backend-job-toolbar"><div><h2 className="title-2">{logLabel}</h2><p className="caption">프로파일 {profileLabel}</p></div><div className="progress-heading-actions">{!job&&<strong role="status">{state.reading?'작업 상태 조회 중':'작업 상태 미확인'}</strong>}{state.error&&<Button variant="outline" disabled={state.reading||busy} onClick={()=>void model.refresh()}>다시 조회</Button>}</div></div>
      {job&&<><details><summary>작업 정보</summary><dl className="backend-job-facts"><dt>접수</dt><dd>{when(job.created_at)}</dd><dt>시작</dt><dd>{job.started_at?when(job.started_at):'시작 전'}</dd><dt>종료</dt><dd>{job.finished_at?when(job.finished_at):'종료 전'}</dd><dt>작업 ID</dt><dd>{job.job_id}</dd></dl></details>
      {job.status==='queued'&&job.stage==='awaiting_executor'&&<Alert><AlertTitle>실행기 연결 대기</AlertTitle><AlertDescription>접수됨 · 실행기 연결 전이라 분석 시작 전</AlertDescription></Alert>}
      <LiveProgress job={job} stale={Boolean(state.error)}/>

      {state.cancelRequested&&isActive(job)&&<p role="status">취소 요청됨 · 서버 확정 대기</p>}
      {isActive(job)&&<Button ref={cancelButton} variant="outline" disabled={busy||state.cancelRequested} onClick={()=>setCancelOpen(true)}>분석 취소</Button>}
      </>}
    </Card>}
    {!preparation&&job&&<Card className="selection-panel backend-job-panel" role="region" aria-label="실제 파일 처리 상태"><h2 className="title-3">파일 처리 상태</h2>{isActive(job)&&<p className="caption">분석이 끝나면 파일별 결과 표시</p>}
      {state.filesLoading&&<p role="status">파일 처리 목록 조회 중…</p>}{state.filesError&&<p role="alert">{state.filesError} <Button variant="outline" size="sm" disabled={state.filesLoading||state.cancelling} onClick={()=>void model.loadFiles()}>다시 조회</Button></p>}
      {state.files&&<>{state.files.page.provisional&&<p>확정 전 파일 목록</p>}{state.files.items.length>0&&<div className="backend-job-scroll"><table className="sl-table" aria-label="실제 작업 파일 목록"><thead><tr><th>출처</th><th>파일</th><th>종류</th><th>상태</th><th>크기</th><th>행</th><th>문제</th></tr></thead><tbody>{state.files.items.map(file=><tr key={file.file_id}><td>{file.source_root}</td><td>{file.source_file}</td><td>{file.log_type||'—'}</td><td>{fileState[file.state]??file.state}</td><td>{bytes(file.size_bytes)}</td><td>{file.line_count.toLocaleString('ko-KR')}</td><td>{fileProblem(file)}</td></tr>)}</tbody></table></div>}{!state.files.items.length&&<p role="status">처리 파일 없음</p>}</>}
    </Card>}
    {state.notice&&<p role="status">{state.notice}</p>}
    {preparation?<AnalysisFooter className="selection-footer profile-footer wizard-navigation-footer confirmation-footer"><span className="confirmation-footer-rule" aria-hidden="true"/><Button variant="secondary" size="lg" aria-label="이전 · 비교 기준" disabled={busy||state.uncertain||Boolean(state.suggestedId)||submitted} onClick={onBack}>이전</Button>{submitted?<Button size="lg" onClick={onHome}><HouseIcon aria-hidden="true" />홈으로</Button>:<Button size="lg" disabled={busy||state.uncertain||Boolean(state.suggestedId)} onClick={()=>void model.submit(true)}>{state.submitting?'접수 중…':jobCount>1?`분석 ${jobCount}건 시작`:'분석 시작'}</Button>}</AnalysisFooter>:
    <AnalysisFooter className="selection-footer progress-footer"><div className="progress-actions"><Button variant="outline" disabled={busy||state.uncertain||Boolean(state.suggestedId)||model.blocksNew()} onClick={onBack}>새 분석</Button></div><div className="backend-result-action">{job&&!isActive(job)&&onResults&&<Button size="lg" onClick={()=>onResults(structuredClone(job))}>결과 보기</Button>}</div></AnalysisFooter>}
    <Dialog open={cancelOpen} onOpenChange={open=>{if(!state.cancelling)setCancelOpen(open)}}><DialogContent className="backend-job-dialog" showCloseButton={!state.cancelling} onCloseAutoFocus={event=>{event.preventDefault();if(cancelButton.current&&!cancelButton.current.disabled)cancelButton.current.focus();else heading.current?.focus()}}><DialogHeader><DialogTitle>분석 취소</DialogTitle><DialogDescription>진행 중인 분석을 멈춤 · 이미 저장된 근거와 로그 파일은 지우지 않음</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" disabled={state.cancelling} onClick={()=>setCancelOpen(false)}>계속 분석</Button><Button variant="destructive" disabled={state.cancelling} onClick={()=>{setCancelOpen(false);void model.cancel()}}>취소 요청</Button></DialogFooter></DialogContent></Dialog>
  </main>
}
