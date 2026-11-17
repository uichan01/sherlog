import { useEffect, useState, type RefObject } from 'react'
import type { ApiProfileRecord, ApiProfileSummary } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../../components/ui/dialog'
import { profileDetails } from './profileDetails.ts'
import { ErrorNotice } from '../../components/ErrorNotice'

/** -575 (멘토 11-12 Q3-6): read-only details of one profile, opened from the profile picker. Selecting here is the same as the row's 선택. */
export function ProfileDetailsDialog({row,load,selected,busy,returnFocus,onSelect,onClose}:{row:ApiProfileSummary|null;load:(id:string)=>Promise<ApiProfileRecord>;selected:boolean;busy:boolean;returnFocus:RefObject<HTMLElement|null>;onSelect:()=>void;onClose:()=>void}) {
  const [loaded,setLoaded]=useState<{id:string;record:ApiProfileRecord|null;error:string}>({id:'',record:null,error:''})
  useEffect(()=>{
    if(!row)return
    let live=true;const id=row.profile_version
    setLoaded({id,record:null,error:''})
    load(id).then(record=>{if(live)setLoaded({id,record,error:''})},error=>{if(live)setLoaded({id,record:null,error:error instanceof Error?error.message:'세부 내용 조회 실패'})})
    return()=>{live=false}
  },[row,load])
  const current=row&&loaded.id===row.profile_version?loaded:null
  const view=current?.record?profileDetails(current.record.profile,row!.builtin):null
  return <Dialog open={Boolean(row)} onOpenChange={open=>{if(!open)onClose()}}><DialogContent className="backend-profile-dialog profile-details-dialog" onCloseAutoFocus={event=>{if(returnFocus.current?.isConnected){event.preventDefault();returnFocus.current.focus()}}}>
    <DialogHeader><DialogTitle>프로파일 세부{row?` · ${row.name} v${row.version}`:''}</DialogTitle><DialogDescription>규칙은 읽기만 할 수 있습니다. 줄 모양의 &lt;*&gt;는 값이 바뀌는 자리입니다.</DialogDescription></DialogHeader>
    {!current?.record&&!current?.error&&<p role="status">세부 내용을 불러오는 중…</p>}
    {current?.error&&<ErrorNotice text={current.error}/>}
    {view&&<>
      <dl className="profile-details-meta"><div><dt>상태</dt><dd>{view.status}</dd></div><div><dt>출처</dt><dd>{view.source}</dd></div>{view.description&&<div className="profile-details-wide"><dt>설명</dt><dd>{view.description}</dd></div>}</dl>
      {view.kinds.map(kind=><section key={kind.label} className="profile-details-kind" aria-label={`${kind.label} 규칙`}>
        <h3 className="title-3">{kind.label} <span className="caption">규칙 {kind.rules.length}개</span></h3>
        <dl className="profile-details-meta">
          <div className="profile-details-wide"><dt>파일 이름</dt><dd>{kind.files.map(pattern=><code key={pattern}>{pattern}</code>)}</dd></div>
          {kind.processFiles.length>0&&<div className="profile-details-wide"><dt>공정 파일</dt><dd>{kind.processFiles.map(pattern=><code key={pattern}>{pattern}</code>)}</dd></div>}
          <div className="profile-details-wide"><dt>줄 머리</dt><dd><code>{kind.header}</code></dd></div>
          <div><dt>시각 형식</dt><dd><code>{kind.tsFormat}</code></dd></div>
          <div><dt>인코딩</dt><dd>{kind.encodings}</dd></div>
          <div><dt>머리 없는 줄</dt><dd>{kind.continuation}</dd></div>
          {kind.processTypes&&<div><dt>공정 표기</dt><dd>{kind.processTypes}</dd></div>}
        </dl>
        <div className="backend-profile-scroll profile-details-rules"><table className="sl-table" aria-label={`${kind.label} 메시지 규칙`}><thead><tr><th>규칙</th><th>종류</th><th>줄 모양</th><th>레벨</th></tr></thead>
          <tbody>{kind.rules.map(rule=><tr key={rule.id}><th scope="row"><code>{rule.id}</code></th><td title={rule.eventType}>{rule.kind}</td><td><code>{rule.template}</code></td><td>{rule.level}</td></tr>)}</tbody></table></div>
      </section>)}
    </>}
    <DialogFooter><Button variant="outline" onClick={onClose}>닫기</Button><Button disabled={busy||selected||!view} onClick={onSelect}>{selected?'선택됨':'이 프로파일 선택'}</Button></DialogFooter>
  </DialogContent></Dialog>
}
