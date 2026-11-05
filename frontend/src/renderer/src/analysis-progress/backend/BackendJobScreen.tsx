import { LiveProgress } from './LiveProgress'
import { BatchReceipt } from './BatchReceipt'
import { ANALYSIS_START_CONSENT, BackendConfirmationSummary } from '../../analysis-confirmation/backend/BackendConfirmationSummary'
import { AnalysisFooter } from '../../components/AnalysisWizard'
import { AnalysisSteps } from '../../components/AnalysisSteps'
import type { ApiJobProgress } from '../../../../shared/api-types.ts'
import { useRef, useState, useSyncExternalStore } from 'react'
import { HouseIcon } from 'lucide-react'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Alert, AlertDescription, AlertTitle } from '../../components/ui/alert'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../../components/ui/dialog'
import { isActive, jobStatus, type BackendJobModel } from './model.ts'
import '../../analysis-confirmation/style.css'
import '../style.css'
import './style.css'
export function BackendJobScreen({model,onHome,onBack,onResults,preparation=false,onEdit}:{onEdit?:(step:1|2|3)=>void;preparation?:boolean;model:BackendJobModel;onResults?:(job:ApiJobProgress)=>void;onHome:()=>void;onBack:()=>void}) {
  const state=useSyncExternalStore(model.subscribe,model.snapshot),[accepted,setAccepted]=useState(false),[cancelOpen,setCancelOpen]=useState(false),[id,setId]=useState('')
  const cancelButton=useRef<HTMLButtonElement>(null),heading=useRef<HTMLHeadingElement>(null),busy=state.submitting||state.cancelling,job=state.job,choice=model.choice
  const baselineCount=choice?.baselines?.filter(item=>item.baseline_id).length??0
  const logLabel=choice?`${choice.logs.date} · ${choice.logs.moduleId}`:job?`${job.target_date} · ${job.equipment_id}`:'작업 조회'
  const profileLabel=choice?.profile_version??job?.profile_version??'프로파일 확인 중'
  const comparisonLabel=choice?(baselineCount?`${baselineCount}개 범위 비교`:'비교 안 함 · 명시적 오류만'):'서버 작업 설정'
  return <main className={`selection-main profile-main backend-job-main ${preparation?'confirmation-main':'progress-main'}`}><h1 ref={heading} className="title-1" tabIndex={-1}>{preparation?'새 분석 · 확인 · 분석 시작':choice?'새 분석 · 분석 진행':'분석 진행'}</h1>
    {(choice||job)&&<AnalysisSteps current={preparation?4:'complete'} logLabel={logLabel} profileLabel={profileLabel} comparisonLabel={comparisonLabel}/>}

    {preparation&&choice&&!state.id&&<><section className="confirmation-intro"><h2 className="title-2">4. 확인 · 분석 시작</h2><p className="caption">고른 설정을 확인해요. 바꿀 곳이 있으면 해당 단계로 돌아갈 수 있어요.</p></section><BackendConfirmationSummary choice={choice} accepted={accepted} onAccept={setAccepted} locked={busy||state.uncertain||Boolean(state.suggestedId)} onEdit={onEdit}/></>}
    {!preparation&&choice&&!state.id&&<Card className="selection-panel backend-job-panel" role="region" aria-label="실제 작업 요청 확인"><h2 className="title-3">접수할 선택</h2><dl className="backend-job-facts"><dt>모듈</dt><dd>{choice.logs.moduleId}</dd><dt>로그 날짜</dt><dd>{choice.logs.date}</dd><dt>승인 프로파일</dt><dd>{choice.profile_version}</dd><dt>모드</dt><dd>full</dd><dt>정상 기준</dt><dd>{baselineCount?`선택 기준 ${baselineCount}개 · 수행 시간 비교 요청`:'비교 없음'}</dd><dt>Alarm 미관측 수락</dt><dd>{choice.allow_alarm_unavailable?'예 · 표본 검증에서 명시적 수락':'아니요'}</dd></dl><p className="caption">서버가 접수 시점의 설정을 고정해요. Recipe·실행 범위는 표본 결과만으로 확정하지 않아요.</p><label className="sl-check"><input type="checkbox" checked={accepted} disabled={busy||state.uncertain} onChange={event=>setAccepted(event.target.checked)}/>{ANALYSIS_START_CONSENT}</label>{!preparation&&<Button disabled={!accepted||busy||state.uncertain||Boolean(state.suggestedId)} onClick={()=>void model.submit(accepted)}>{state.submitting?'서버에 접수 중…':'서버에 실제 작업 접수'}</Button>}</Card>}
    {state.error&&<Alert variant="destructive" role="alert"><AlertTitle>실제 작업 요청 확인 필요</AlertTitle><AlertDescription>{state.error}</AlertDescription></Alert>}
    {state.batchResults.length>0&&<BatchReceipt rows={state.batchResults}/>}
    {state.uncertain&&<Alert variant="destructive"><AlertTitle>접수 결과를 확인하지 못했어요</AlertTitle><AlertDescription>응답이 없어도 서버에 작업이 생성됐을 수 있어요. 자동 재접수하지 않아요. 알고 있는 작업 ID로 상태를 확인해 주세요. 홈의 분석 이력에서 접수된 작업을 확인할 수 있어요.</AlertDescription></Alert>}
    {state.suggestedId&&!state.job&&<div><p>서버가 반환한 작업 ID: {state.suggestedId}</p><Button variant="outline" disabled={busy} onClick={()=>void model.resume(state.suggestedId)}>반환된 작업 조회</Button></div>}
    {(state.id||job)&&<Card className="selection-panel progress-panel backend-job-panel" role="region" aria-label="실제 서버 작업 상태"><div className="progress-panel-heading backend-job-toolbar"><div><h2 className="title-2">분석 진행</h2><p className="caption">{logLabel} · {profileLabel}</p></div><div className="progress-heading-actions"><strong role="status">{job?jobStatus[job.status]:state.reading?'작업 상태 조회 중':'작업 상태 미확인'}</strong><Button variant="outline" disabled={state.reading||busy} onClick={()=>void model.refresh()}>서버 상태 다시 조회</Button></div></div><p className="mono-2 backend-job-id">작업 ID: {state.id}</p>
      {job&&<><details><summary>작업 정보</summary><dl className="backend-job-facts"><dt>모듈·날짜</dt><dd>{job.equipment_id} · {job.pm} · {job.target_date}</dd><dt>프로파일</dt><dd>{job.profile_version}</dd><dt>모드</dt><dd>{job.mode}</dd><dt>서버 단계</dt><dd>{job.stage||'미제공'}</dd><dt>생성</dt><dd>{job.created_at}</dd><dt>시작</dt><dd>{job.started_at||'아직 시작하지 않음'}</dd><dt>종료</dt><dd>{job.finished_at||'종료 전'}</dd></dl></details>
      {job.status==='queued'&&job.stage==='awaiting_executor'&&<Alert><AlertTitle>실행기 연결 대기</AlertTitle><AlertDescription>작업 접수는 완료됐지만 실제 분석은 시작하지 않았어요. 시간이 지나도 임의로 진행률을 올리거나 완료 처리하지 않아요.</AlertDescription></Alert>}
      <LiveProgress job={job} stale={Boolean(state.error)}/>

      <p className="caption">상태는 1.5초 간격으로 중복 없이 조회하며 종료 상태에서는 자동 조회를 멈춰요. 연결 오류 때는 마지막 확인값을 유지하고 다시 조회할 수 있어요.</p>
      {state.cancelRequested&&isActive(job)&&<p role="status">취소 요청됨 · 서버 확정 대기</p>}
      <Button ref={cancelButton} variant="outline" disabled={!isActive(job)||busy||state.cancelRequested} onClick={()=>setCancelOpen(true)}>실제 작업 취소</Button>
      {!isActive(job)&&<p role="status">서버 종료 상태: {job.status}. 저장된 결과만 조회하며 없는 데이터는 빈 상태로 안내해요.</p>}
      </>}
    </Card>}
    {job&&<Card className="selection-panel backend-job-panel" role="region" aria-label="실제 파일 처리 상태"><div className="backend-job-toolbar"><h2 className="title-3">파일 처리 상태</h2><Button variant="outline" disabled={state.filesLoading||state.cancelling} onClick={()=>void model.loadFiles()}>파일 처리 상태 조회</Button></div><p className="caption">상태 폴링과 분리한 조회예요. 표에는 현재 페이지 항목만 표시하며 전체 파일 수는 서버 작업 집계를 사용해요.</p>
      {state.filesLoading&&<p role="status">파일 처리 목록 조회 중…</p>}{state.filesError&&<p role="alert">{state.filesError} 첫 페이지부터 파일 처리 상태를 다시 조회해 주세요.</p>}
      {state.files&&<>{state.files.page.provisional&&<p>아직 확정 전인 파일 목록이에요.</p>}<div className="backend-job-scroll"><table className="sl-table" aria-label="실제 작업 파일 목록"><thead><tr><th>출처</th><th>파일</th><th>종류</th><th>상태</th><th>크기 byte</th><th>읽은 위치</th><th>관측 행</th><th>통계·오류</th></tr></thead><tbody>{state.files.items.map(file=><tr key={file.file_id}><td>{file.source_root}</td><td>{file.source_file}</td><td>{file.log_type||'미분류'}</td><td>{file.state}</td><td>{file.size_bytes}</td><td>{file.read_offset}</td><td>{file.line_count}</td><td><details><summary>상세</summary><pre>{JSON.stringify({stats:file.stats,error:file.error},null,2)}</pre></details></td></tr>)}</tbody></table></div>{!state.files.items.length&&<p role="status">현재 조회된 처리 파일 없음. {job.files_total===null?'실행기가 파일 목록을 확정하지 않았어요.':'빈 페이지이며 실제 전체 파일이 0개라는 뜻과 구분해요.'}</p>}<div className="backend-job-toolbar"><Button variant="outline" disabled={state.filesLoading||!state.files.page.previous_cursor} onClick={()=>void model.loadFiles(state.files!.page.previous_cursor!)}>이전 처리 파일 페이지</Button><Button variant="outline" disabled={state.filesLoading||!state.files.page.next_cursor} onClick={()=>void model.loadFiles(state.files!.page.next_cursor!)}>다음 처리 파일 페이지</Button></div></>}
    </Card>}
    <details hidden={preparation&&!state.uncertain&&!state.suggestedId}><summary>알고 있는 작업 ID로 조회</summary><div className="backend-job-toolbar"><label>작업 ID<input aria-label="조회할 실제 작업 ID" value={id} onChange={event=>setId(event.target.value)} disabled={busy||isActive(job)}/></label><Button variant="outline" disabled={busy||state.reading||isActive(job)||!id.trim()} onClick={()=>void model.resume(id)}>작업 ID 조회</Button></div><p className="caption">다른 작업 ID 조회는 새 접수·재개가 아니에요. 홈의 분석 이력에서도 이전 작업을 열 수 있어요.</p></details>
    {state.notice&&<p role="status">{state.notice}</p>}
    {preparation?<AnalysisFooter className="selection-footer profile-footer wizard-navigation-footer confirmation-footer"><span className="confirmation-footer-rule" aria-hidden="true"/><Button variant="secondary" size="lg" aria-label="이전 · 비교 기준" disabled={busy||state.uncertain||Boolean(state.suggestedId)||state.batchComplete} onClick={onBack}>이전</Button>{!accepted&&<p className="caption" role="status" id="backend-start-reason">확인 항목에 동의하면 시작할 수 있어요.</p>}<Button size="lg" aria-describedby={!accepted?'backend-start-reason':undefined} disabled={!accepted||busy||state.uncertain||Boolean(state.suggestedId)||state.batchComplete} onClick={()=>void model.submit(accepted)}>{state.submitting?'접수 중…':(choice?.logs.dates?.length??0)>1?`${choice!.logs.dates!.length}개 날짜 분석 시작`:'분석 시작'}</Button></AnalysisFooter>:
    <AnalysisFooter className="selection-footer progress-footer"><div className="progress-actions"><Button variant="outline" disabled={busy||state.uncertain||Boolean(state.suggestedId)||model.blocksNew()} onClick={onBack}>다른 분석 준비</Button><Button variant="outline" onClick={onHome}><HouseIcon aria-hidden="true" />홈으로</Button></div><div className="backend-result-action">{job&&!isActive(job)&&onResults&&<Button size="lg" onClick={()=>onResults(structuredClone(job))}>실제 저장 결과 보기</Button>}<p className="caption">종료된 작업은 서버에 저장된 결과만 조회해요.</p></div></AnalysisFooter>}
    <Dialog open={cancelOpen} onOpenChange={open=>{if(!state.cancelling)setCancelOpen(open)}}><DialogContent className="backend-job-dialog" showCloseButton={!state.cancelling} onCloseAutoFocus={event=>{event.preventDefault();if(cancelButton.current&&!cancelButton.current.disabled)cancelButton.current.focus();else heading.current?.focus()}}><DialogHeader><DialogTitle>작업을 취소할까요?</DialogTitle><DialogDescription>서버에 작업 취소를 요청합니다. 이미 완료된 작업은 취소되지 않으며, 저장된 근거와 파일은 삭제하지 않습니다.</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" disabled={state.cancelling} onClick={()=>setCancelOpen(false)}>계속 분석</Button><Button variant="destructive" disabled={state.cancelling} onClick={()=>{setCancelOpen(false);void model.cancel()}}>작업 취소</Button></DialogFooter></DialogContent></Dialog>
  </main>
}
