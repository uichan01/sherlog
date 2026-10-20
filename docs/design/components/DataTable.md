# DataTable

같은 모양의 기록을 비교하는 표. Run–End 쌍 목록, 파일 목록, 기준선 대비 소요 시간에 쓴다. `sl-table`.

- 헤더 `surface-subtle` 면 + 12px `fg-tertiary`. 행 높이 `row-table`(36), 구분은 `line` 1px. 세로선은 없다.
- 숫자 열은 `is-num`(오른쪽 정렬, tabular). 시각·파일 위치 열은 `is-mono`.
- 상태 열에는 `Badge`. 기준 대비 차이는 늘었으면 `sl-delta-up`(`danger`)과 `+` 부호, 차이가 없으면 `sl-delta-flat`.
- 행을 누르면 `is-selected`, 오른쪽 상세(38:62 분할의 62)에 근거 로그가 열린다.
- 정렬 가능한 열은 헤더에 화살표. 기본 정렬은 시각 오름차순.
