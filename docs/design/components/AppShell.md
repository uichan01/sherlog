# AppShell

모든 화면의 틀: 위 `sl-appbar`, 왼쪽 `sl-rail`, 나머지는 `canvas` 본문.

- 앱 바(`appbar` 48px, `surface`): SHERLOG 글자(`sl-logo`) → 열린 로그 세트 경로(`sl-crumb`, mono) → 오른쪽 전역 검색·테마 전환. 화면 제목은 앱 바가 아니라 본문 맨 위 `title-1`.
- 레일(`rail` 72px): 웨이퍼 · 타임라인 · 이상 분석 · 기준선 · 패치 비교. 20px 아이콘 + 11px 라벨을 항상 함께. 현재 화면은 `aria-current="page"`(`accent-weak` + `accent-ink`).
- 본문 바깥 여백 `space-6`. 1280px 미만 창은 지원하지 않는다.
- 레일 항목은 5개를 넘기지 않는다. 설정은 앱 바 오른쪽 아이콘 버튼.
