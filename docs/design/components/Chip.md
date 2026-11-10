# Chip

여러 개를 동시에 켜고 끄는 필터. 로그 레벨, 모듈, 파일 필터에 쓴다. `sl-chip`, 켜짐은 `is-on`.

- 꺼짐: `surface` 면 + `line` 테두리 + `fg-secondary` 글자. 켜짐: `accent-weak` 면 + `accent` 테두리 + `accent-ink` 글자.
- 개수는 `sl-count`로 라벨 뒤에 붙인다(`ERROR 12`). 숫자는 tabular.
- 하나만 고르는 선택이면 칩이 아니라 `SegmentedControl`.
- 칩이 8개를 넘으면 `모듈 더 보기` 메뉴로 접는다.

제공할 것: 라벨, 개수(선택), 켜짐 상태.
