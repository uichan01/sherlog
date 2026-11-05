import { useEffect, useRef, useState, type DragEvent } from 'react'
import { ArrowRightIcon, GripVerticalIcon, XIcon } from 'lucide-react'
import type { ApiSampleFile } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { ProposalModel, proposalKinds, sampleKey, MAX_PROPOSAL_FILES, type SampleRef, type SampleSource } from './proposalModel.ts'

type Kind=ApiSampleFile['log_type']
const labels={sequence:'Sequence',submodule:'Submodule',alarm:'Alarm'}
const sourceLabel=(source:SampleSource)=>source==='alarm'?'알람 경로':'모듈 경로'
const dragType='application/x-sherlog-profile-samples'

export function ProposalSamplePicker({model,state,disabled}:{model:ProposalModel;state:ReturnType<ProposalModel['snapshot']>;disabled:boolean}){
  const [source,setSource]=useState<SampleSource>('module'),[search,setSearch]=useState(''),[checked,setChecked]=useState<string[]>([])
  const [dropTarget,setDropTarget]=useState<string|null>(null),[notice,setNotice]=useState('')
  const dragged=useRef<SampleRef[]|null>(null)
  const catalog=state.catalogs[source],selectedKeys=new Set(state.selected.map(sampleKey))
  const available=(catalog.page?.items??[]).filter(file=>!selectedKeys.has(sampleKey(file))&&file.source_file.toLowerCase().includes(search.toLowerCase()))
  const refs=available.filter(file=>checked.includes(sampleKey(file))).map(file=>({...file,source}))
  const locked=disabled||state.configuring
  const loading=Object.values(state.catalogs).some(item=>item.loading)
  const allowed=(refs:SampleRef[],kind:Kind)=>refs.every(file=>file.source==='alarm'?kind==='alarm':!state.alarmConfigured||kind!=='alarm')
  useEffect(()=>{setChecked([]);setSearch('');dragged.current=null;setDropTarget(null)},[source,catalog.page,state.configuring])
  useEffect(()=>{if(source==='alarm'&&!state.alarmConfigured)setSource('module')},[source,state.alarmConfigured])
  function begin(event:DragEvent,files:SampleRef[]){
    if(locked||files.some(file=>state.catalogs[file.source].loading)){event.preventDefault();return}
    dragged.current=files;event.dataTransfer.setData(dragType,'internal');event.dataTransfer.effectAllowed='move'
  }
  function end(){dragged.current=null;setDropTarget(null)}
  function add(files:SampleRef[],kind:Kind){
    if(model.assign(files,kind)){setChecked([]);setNotice(`${files.length}개 파일을 ${labels[kind]} 표본으로 옮겼어요.`)}
  }
  function over(event:DragEvent,target:string,kind?:Kind){
    const files=dragged.current
    if(locked||!files?.length||kind&&!allowed(files,kind)||!kind&&files.some(file=>!selectedKeys.has(sampleKey(file))))return
    event.preventDefault();event.dataTransfer.dropEffect='move';setDropTarget(target)
  }
  function drop(event:DragEvent,kind?:Kind){
    if(!dragged.current||locked)return
    event.preventDefault()
    if(kind)add(dragged.current,kind)
    else if(dragged.current.every(file=>selectedKeys.has(sampleKey(file)))){model.remove(dragged.current);setNotice('파일을 사용 가능한 목록으로 돌려보냈어요.')}
    end()
  }
  const allChecked=available.length>0&&available.every(file=>checked.includes(sampleKey(file)))
  return <>
    <div className="proposal-transfer">
      <section className={`proposal-available ${dropTarget==='available'?'is-drop-target':''}`} aria-label="사용 가능한 표본 파일" onDragOver={event=>over(event,'available')} onDrop={event=>drop(event)} onDragLeave={event=>{if(!(event.relatedTarget instanceof Node&&event.currentTarget.contains(event.relatedTarget)))setDropTarget(null)}}>
        <div className="proposal-transfer-heading"><h4 className="title-3">사용 가능한 파일</h4><span className="caption">현재 출처 전체 {catalog.page?.total_files??0}개</span></div>
        <div className="proposal-source-row">
          <div className="proposal-source-buttons" role="group" aria-label="표본 파일 출처">
            <Button variant={source==='module'?'secondary':'outline'} size="sm" aria-pressed={source==='module'} disabled={locked} onClick={()=>setSource('module')}>모듈 로그</Button>
            {state.alarmConfigured&&<Button variant={source==='alarm'?'secondary':'outline'} size="sm" aria-pressed={source==='alarm'} disabled={locked} onClick={()=>setSource('alarm')}>알람 파일</Button>}
          </div>
          <Button variant="outline" size="sm" className="proposal-auto-select" disabled={locked||loading||state.alarmConfigured===null} onClick={()=>void model.autoSelect()}>{state.selecting?'표본 선택 중…':'표본 자동 선택'}</Button>
        </div>
        <label className="proposal-file-search">현재 페이지에서 파일 검색<input aria-label="현재 페이지에서 파일 검색" type="search" value={search} disabled={locked} onChange={event=>setSearch(event.target.value)}/></label>
        {catalog.error&&<p className="proposal-catalog-error" role="alert">{catalog.error}</p>}
        <label className="proposal-check-all"><input type="checkbox" aria-label="현재 페이지의 미선택 파일 모두 체크" checked={allChecked} disabled={locked||catalog.loading||!available.length} onChange={event=>setChecked(event.target.checked?available.map(sampleKey):[])}/>현재 페이지 모두 체크 <span className="caption">{refs.length}개 체크</span></label>
        <div className="proposal-add-buttons">{proposalKinds.filter(kind=>allowed([{source,source_root:'',source_file:''}],kind)).map(kind=><Button variant="outline" size="sm" key={kind} disabled={locked||catalog.loading||!refs.length} onClick={()=>add(refs,kind)}><ArrowRightIcon aria-hidden="true" size={14}/>{labels[kind]}에 추가</Button>)}</div>
        <ul className="proposal-file-list" aria-label={source==='alarm'?'사용 가능한 알람 파일':'사용 가능한 모듈 파일'}>
          {catalog.loading?<li role="status">파일을 조회하고 있어요…</li>:available.map(file=>{
            const key=sampleKey(file),ref={source,source_root:file.source_root,source_file:file.source_file}
            return <li key={key} draggable={!locked} onDragStart={event=>begin(event,checked.includes(key)?refs:[ref])} onDragEnd={end}>
              <label><input type="checkbox" aria-label={`${sourceLabel(source)} ${file.source_file} 파일 선택`} checked={checked.includes(key)} disabled={locked} onChange={event=>setChecked(event.target.checked?[...checked,key]:checked.filter(value=>value!==key))}/><span title={file.source_file}>{file.source_file}</span></label><GripVerticalIcon aria-hidden="true" size={16}/>
            </li>
          })}
          {!catalog.loading&&catalog.page&&!available.length&&<li role="status">{search?'현재 페이지에 일치하는 미선택 파일이 없어요.':!catalog.page.items.length?'선택 날짜에 파일이 없어요.':'현재 페이지의 파일을 모두 표본으로 옮겼어요.'}</li>}
        </ul>
        <div className="proposal-page-buttons"><Button variant="outline" size="sm" disabled={locked||catalog.loading||!catalog.page?.page.previous_cursor} onClick={()=>void model.load(source,catalog.page!.page.previous_cursor!)}>이전 {source==='alarm'?'알람':'표본'} 페이지</Button><Button variant="outline" size="sm" disabled={locked||catalog.loading||!catalog.page?.page.next_cursor} onClick={()=>void model.load(source,catalog.page!.page.next_cursor!)}>다음 {source==='alarm'?'알람':'표본'} 페이지</Button></div>
      </section>
      <section className="proposal-chosen" aria-label="선택한 표본">
        <div className="proposal-transfer-heading"><h4 className="title-3">선택한 표본 <span className="caption">{state.selected.length}/{MAX_PROPOSAL_FILES}개</span></h4><Button variant="outline" size="sm" disabled={locked||!state.selected.length} onClick={()=>{model.remove(state.selected);setNotice('모든 표본을 선택 해제했어요.')}}>모두 선택 해제</Button></div>
        {proposalKinds.map(kind=>{const files=state.selected.filter(file=>file.log_type===kind);return <section key={kind} className={`proposal-kind-target ${dropTarget===kind?'is-drop-target':''}`} aria-label={`${labels[kind]} 선택 표본`} onDragOver={event=>over(event,kind,kind)} onDrop={event=>drop(event,kind)} onDragLeave={event=>{if(!(event.relatedTarget instanceof Node&&event.currentTarget.contains(event.relatedTarget)))setDropTarget(null)}}>
          <div className="proposal-transfer-heading"><h5>{labels[kind]} <span>{files.length}개</span></h5><span className={files.length?'proposal-kind-ready':'caption'}>{files.length?'선택됨':'최소 1개 필요'}</span></div>
          {kind==='alarm'&&state.alarmConfigured&&<p className="caption">알람 경로의 파일만 추가할 수 있어요.</p>}
          <ul aria-label={`${labels[kind]}에 추가한 파일`}>{files.map(file=>{const owner=model.sourceOf(file)!;return <li key={sampleKey(file)} draggable={!locked} onDragStart={event=>begin(event,[{...file,source:owner}])} onDragEnd={end}><GripVerticalIcon aria-hidden="true" size={14}/><span title={file.source_file}>{file.source_file}<small>{sourceLabel(owner)}</small></span><Button variant="ghost" size="sm" disabled={locked} aria-label={`${sourceLabel(owner)} ${file.source_file} 선택 해제`} onClick={()=>{model.remove([file]);setNotice('파일을 선택 해제했어요.')}}><XIcon aria-hidden="true" size={14}/></Button></li>})}</ul>
          {!files.length&&<p className="proposal-drop-hint">여기로 끌어 놓거나 왼쪽의 추가 버튼을 사용하세요.</p>}
        </section>})}
      </section>
    </div>
    <p role="status" className="proposal-transfer-summary">{proposalKinds.map(kind=>`${labels[kind]} ${state.selected.filter(file=>file.log_type===kind).length}개`).join(' / ')} — 총 {state.selected.length}/{MAX_PROPOSAL_FILES}개</p>
    {notice&&<p className="caption" role="status">{notice}</p>}
  </>
}
