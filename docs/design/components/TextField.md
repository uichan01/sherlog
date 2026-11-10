# TextField

글자를 입력받는 필드와 로그 검색창. `sl-field` 안에 `label`, `sl-input`, 필요하면 `sl-help`.

- 기본 면은 `fill-weak`, 테두리 없음. 포커스하면 `surface` 면 + `accent` 테두리로 바뀐다(토스 입력 규칙).
- 오류는 `is-error`: `danger` 테두리와 그 아래 `sl-help is-error` 문장. 문장은 무엇이 틀렸고 어떻게 고치는지 말한다.
- 높이 `control-m`(32), 전역 검색처럼 화면 위쪽에 하나만 있는 검색창은 `is-l`(40).
- 로그 검색창은 앞에 검색 아이콘, 끝에 단축키(`sl-kbd`)를 둔다. 입력 전에는 최근 검색어를 보여 준다(One UI 검색 규칙).
- placeholder는 예시를 보여 준다: `Module, 함수, 메시지 검색 (예: ABORTED)`.

제공할 것: 라벨, 값, placeholder, 오류 문장.
