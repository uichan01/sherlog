# Button

동작 하나를 실행하는 버튼. `sl-btn`에 종류(`--primary`, `--ghost`, `--danger`, 기본은 보조)와 크기(`--l`, 기본 M, `--s`)를 더한다.

- **주 버튼(`--primary`)은 화면당 하나.** 그 화면에서 가장 중요한 다음 동작(`분석 시작`, `기준선으로 저장`)에만 쓴다. 면은 `accent-strong`, 글자는 `on-accent`.
- 보조 버튼(기본)은 `fill-weak` 면 + `fg` 글자. 대부분의 버튼은 이것이다.
- `--ghost`는 패널 머리의 가벼운 동작(`원문 보기`, `전체 보기`)에. 글자는 `accent-ink`.
- `--danger`는 되돌릴 수 없는 동작(`분석 결과 삭제`)의 확인 다이얼로그 안에서만.
- 높이: L `control-l`(40) · M `control-m`(32) · S `control-s`(28). 라운드 `radius-m`, S는 `radius-s`.
- 누름·hover는 `overlay-hover`/`overlay-press` 덧칠, 비활성은 버튼 전체에 `opacity-disabled`.
- 라벨은 일어날 일을 동사로: `로그 불러오기`, `분석 시작`. "확인"은 다이얼로그 닫기에만.
- 아이콘만 있는 버튼(`--icon`)은 도구 막대 안 익숙한 동작(닫기, 접기)에만, `aria-label` 필수.

제공할 것: 라벨 텍스트, 필요하면 앞쪽 20px 아이콘, `disabled` 상태.
