import type {ApiCoverage,ApiIssue,ApiParseTotals} from '../../../../shared/api-types.ts'

type Issue=Pick<ApiIssue,'code'|'stage'|'source_root'>
type Coverage={state:ApiCoverage['state'];source_root?:string;stats?:Partial<ApiParseTotals>|null;issues?:Issue[]}
export type ParsingWarning={kind:'file_processing'|'line_parsing'|'unknown';title:string;description:string;action:string;sources:string[]}

// These codes explicitly describe files/paths that were not fully processed.
// FILE_PARSE_INCOMPLETE describes interpreted rows and must stay separate.
const fileCodes=new Set(['FILE_OBSERVATION_INCOMPLETE','FILE_PARSE_FAILED','FILE_TOO_LARGE','REQUIRED_FILE_FAILED',
  'PARSE_TIMEOUT','UNKNOWN_LOG_TYPE','ROOT_ACCESS_DENIED','ROOT_NOT_FOUND','ROOT_UNAVAILABLE'])
const rowCode='FILE_PARSE_INCOMPLETE'
const count=(n:unknown)=>typeof n==='number'&&Number.isSafeInteger(n)&&n>0?n:0

export function parsingWarnings(coverage:readonly Coverage[]|undefined,jobIssues:readonly Issue[]=[]):ParsingWarning[]{
  const groups=new Map<string,{state:Coverage['state'];stats:Coverage['stats'];codes:Set<string>}>()
  for(const item of coverage??[]){
    const source=item.source_root??''
    groups.set(source,{state:item.state,stats:item.stats,codes:new Set((item.issues??[]).map(issue=>issue.code))})
  }
  for(const issue of jobIssues){
    const source=issue.source_root??''
    // Global non-file issues (e.g. analysis engine failure) do not prove missing logs.
    if(!source&&!fileCodes.has(issue.code)&&issue.code!==rowCode)continue
    const group=groups.get(source)??{state:'unavailable' as const,stats:null,codes:new Set<string>()}
    group.codes.add(issue.code);groups.set(source,group)
  }
  const sources={file_processing:new Set<string>(),line_parsing:new Set<string>(),unknown:new Set<string>()}
  let file=false,rows=false,unknown=false,partial=0,unparsed=0
  for(const [source,group] of groups){
    if(group.state==='out_of_scope')continue
    const hasFile=[...group.codes].some(code=>fileCodes.has(code))
    const hasRows=count(group.stats?.partial)>0||count(group.stats?.unparsed)>0||group.codes.has(rowCode)
    const otherCodes=[...group.codes].some(code=>!fileCodes.has(code)&&code!==rowCode)
    const unspecified=otherCodes||((group.state==='partial'||group.state==='unavailable')&&!hasFile&&!hasRows)
    if(hasFile){file=true;if(source)sources.file_processing.add(source)}
    if(hasRows){rows=true;partial+=count(group.stats?.partial);unparsed+=count(group.stats?.unparsed);if(source)sources.line_parsing.add(source)}
    if(unspecified){unknown=true;if(source)sources.unknown.add(source)}
  }
  const result:ParsingWarning[]=[]
  if(file)result.push({kind:'file_processing',title:'로그 파일 처리 미완료',
    description:'일부 파일을 끝까지 읽거나 처리하지 못한 기록이 있습니다.',
    action:'파일 처리 내역에서 실패·취소된 파일과 경로·권한·파일 종류를 확인하세요.',sources:[...sources.file_processing]})
  if(rows)result.push({kind:'line_parsing',title:'로그 줄 해석 미완료',
    description:'읽은 로그 줄에서 일부 필드를 추출하지 못했거나 형식을 해석하지 못했습니다.'+
      (partial||unparsed?` 부분 파싱 ${partial.toLocaleString('ko-KR')}줄 · 미파싱 ${unparsed.toLocaleString('ko-KR')}줄.`:''),
    action:'파일 처리 내역의 파싱 통계와 해당 파일의 원문·파싱 기준을 확인하세요.',sources:[...sources.line_parsing]})
  if(unknown)result.push({kind:'unknown',title:'로그 처리 상태 확인 필요',
    description:'저장된 기록만으로 파일 처리 문제와 로그 줄 해석 문제를 모두 구분할 수 없습니다.',
    action:'파일 처리 내역과 분석 상세에서 남아 있는 상태·경고를 확인하세요.',sources:[...sources.unknown]})
  return result
}
