import type { ApiParsingProfile, ApiProfileSummary } from '../../../../shared/api-types.ts'

// -575: what the profile picker shows for one profile, in the words of the screen. Read-only.
const eventLabels: Record<string,string> = {process_run:'공정 시작',process_end:'공정 끝',process_result:'공정 결과',process_note:'공정 표시',step_run:'Step 시작',function_run:'함수 시작',function_end:'함수 끝',subfunction_start:'하위 함수 시작',subfunction_end:'하위 함수 끝',runtime:'실행 시간',param:'파라미터 값',error:'오류',alarm_act:'알람 발생',alarm_clr:'알람 해제',alarm_rcv:'알람 응답',info:'일반 정보'}
const kindLabels: Record<string,string> = {sequence:'Sequence',submodule:'Submodule',alarm:'Alarm'}
const statusLabels: Record<string,string> = {draft:'초안',validated:'검증됨',approved:'승인됨'}
const DEFAULT_ENCODINGS = ['utf-8','cp949']  // LogTypeProfile.encodings default (backend/parsing/profile.py)

export function profileDetails(profile: ApiParsingProfile, builtin: ApiProfileSummary['builtin'] = null) {
  return {
    title: `${profile.name} v${profile.version}`,
    status: statusLabels[profile.status] ?? profile.status,
    source: builtin ? `앱 기본(${builtin==='latest'?'최신':'이전'})` : profile.source==='llm' ? 'AI 생성' : '수동 작성',
    description: profile.description ?? '',
    kinds: profile.log_types.map(kind => ({
      label: kindLabels[kind.log_type] ?? kind.log_type,
      files: kind.file_patterns,
      processFiles: kind.process_file_patterns ?? [],
      header: kind.header.regex,
      tsFormat: kind.header.ts_format || '시각 없음',
      encodings: (kind.encodings ?? DEFAULT_ENCODINGS).join(' · '),
      continuation: kind.continuation ? '앞 줄에 붙임' : '붙이지 않음',
      processTypes: Object.entries(kind.process_type_map ?? {}).map(([mark, type]) => `${mark} → ${type}`).join(' · '),
      rules: kind.rules.map(rule => ({id: rule.id, kind: eventLabels[rule.event_type] ?? rule.event_type, eventType: rule.event_type,
        template: rule.template, level: rule.level ?? '기본'})),
    })),
  }
}
export type ProfileDetailsView = ReturnType<typeof profileDetails>
