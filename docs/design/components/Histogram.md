# Histogram

시간 구간별 로그 양. 타임라인 위에 붙어 이상 시점을 눈으로 찾게 한다. `sl-hist` 안 `<i>`의 height가 개수.

- 토스 막대 규칙: 기본 막대 `chart-base`, ERROR가 있는 구간만 `is-err`(`danger`), 지금 보고 있는 구간은 `is-focus`(`accent`). 축선·격자선 없음.
- 아래 `sl-axis`에 시작·끝·가운데 시각만 `caption` tabular로.
- 막대를 누르거나 드래그하면 그 구간으로 `LogViewer`가 바로 이동한다.
- 막대 위 hover 툴팁: "14:02:00–14:02:10 · 1,284줄 · ERROR 2".
- 패치 전후·기준선 비교에서 두 계열을 겹칠 때는 이전 `chart-base`, 이후 `accent`. 범례는 글자로 붙인다.
