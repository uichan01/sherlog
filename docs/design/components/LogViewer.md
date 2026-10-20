# LogViewer

여러 파일을 한 시계열로 합친 로그를 줄 단위로 보여 준다. 도구의 중심 컴포넌트. `sl-log` 안에 `sl-log-row`.

- 열: 심각도 줄(3px) · 줄 번호 · 시각(`HH:MM:SS.SSS`) · 출처(모듈 또는 파일) · 레벨 · 메시지. 날짜가 바뀌는 지점에만 날짜 구분 줄을 넣는다.
- 글자 `mono-1`(13/22), 한 줄 `row-log`(22px). 시각·줄 번호·출처는 12px `fg-tertiary`/`fg-secondary`.
- ERROR 행은 `is-error`(`danger-weak` 면 + `danger` 심각도 줄), WARN은 `is-warn`. INFO·DEBUG는 배경 없이 레벨 글자색만 다르다.
- 고른 줄은 `is-selected`(`accent-weak` + `accent` 1px 안쪽 테두리). 이벤트 근거로 끌어온 앞뒤 문맥 줄은 `is-context`(`surface-subtle`).
- 생략한 구간은 `sl-log-gap` 한 줄로 접는다: "··· 같은 Submodule5 로그 128줄 접힘". 누르면 펼친다.
- 검색 일치는 `<mark>`(`highlight`). 메시지 원문은 절대 고치지 않는다 — 공백·오탈자도 그대로.
- 키보드: ↑↓ 줄 이동, Enter 상세, [ ] 이전/다음 ERROR, Ctrl+F 검색.
- 줄이 수만 개라 가상 스크롤을 쓴다. 다른 시점으로 점프할 때 스크롤 애니메이션은 쓰지 않는다.

제공할 것: 줄 배열(시각, 출처 파일, 줄 번호, 레벨, 메시지), 고른 줄, 문맥 범위, 검색어.
