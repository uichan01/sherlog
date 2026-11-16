// 비교 칸을 계산하지 못한 사유의 화면 문구(기준 비교·모듈 비교 공통). 표에 없는 코드는 코드 문자열을 화면에 내지 않는다(-602)
const labels: Record<string, string> = {
  zero_stddev: '표준편차 0', missing_item: '관측 항목 없음', missing_value: '값 없음', unit_mismatch: '단위 불일치',
  zero_reference: '비교 기준값 0', reference_unavailable: '첫 공정에 기준 항목 없음',
  end_not_recorded: '끝 기록 없음', unknown_time: '시각 미상', negative_duration: '끝 시각이 시작보다 앞섬',
}
export const reasonLabel = (code: string | null) => code ? labels[code] ?? '기타 사유' : ''
