import type { ApiProfileValidation } from '../../../../shared/api-types.ts'

// -579: "일부 줄 읽지 못함" alone did not say where. Each notice names the log types and line counts it is about.
const kindLabels: Record<string,string> = {sequence:'Sequence',submodule:'Submodule',alarm:'Alarm'}
const order = ['sequence','submodule','alarm']
const label = (kind:string) => kindLabels[kind] ?? kind
const n = (value:number) => value.toLocaleString('ko-KR')
const byKind = <T,>(entries:[string,T][]) => entries.sort(([a],[b]) => (order.indexOf(a)+1||9)-(order.indexOf(b)+1||9))

export function warningDetails(code:string, value:ApiProfileValidation|null):string[] {
  if (!value) return []
  if (code === 'PARTIAL_PARSE_COVERAGE') {
    return value.report.log_types.filter(item => item.total > item.passed).map(item => {
      const failed = Object.keys(item.failed_files ?? {}).length
      return `${label(item.log_type)}: 표본 ${n(item.total)}줄 중 ${n(item.total-item.passed)}줄 못 읽음${failed ? ` · 읽기 실패 파일 ${n(failed)}개` : ''}`
    })
  }
  const trial = value.full_trial
  if (code === 'FULL_PARSE_FAILURE' && trial) {
    const kindOf = new Map(value.files.map(file => [file.source_file, file.log_type ?? '']))
    const failedBy = new Map<string,number>()
    for (const name of Object.keys(trial.failed_files)) {
      const kind = kindOf.get(name) ?? ''
      failedBy.set(kind, (failedBy.get(kind) ?? 0) + 1)
    }
    const failedNote = (kind:string) => failedBy.get(kind) ? ` · 읽기 실패 파일 ${n(failedBy.get(kind)!)}개` : ''
    const kinds = trial.kind_lines ?? {}
    if (!Object.keys(kinds).length) {  // checks saved before -579 only have the totals
      const failed = Object.keys(trial.failed_files).length
      return [`전체 ${n(trial.lines)}줄 중 미파싱 ${n(trial.unparsed_lines)} · 부분 파싱 ${n(trial.partial_lines)}${failed ? ` · 읽기 실패 파일 ${n(failed)}개` : ''}`]
    }
    const lines = byKind(Object.entries(kinds)).filter(([kind,item]) => item.unparsed || item.partial || failedBy.get(kind))
      .map(([kind,item]) => `${label(kind)}: 전체 ${n(item.lines)}줄 중 미파싱 ${n(item.unparsed)} · 부분 파싱 ${n(item.partial)}${failedNote(kind)}`)
    // a kind whose every file failed has no line counts, only failed files
    const onlyFailed = byKind([...failedBy].filter(([kind]) => !(kind in kinds)))
      .map(([kind,count]) => `${kind ? `${label(kind)}: ` : ''}읽기 실패 파일 ${n(count)}개`)
    return [...lines, ...onlyFailed]
  }
  return []
}
