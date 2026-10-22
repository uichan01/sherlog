# SHERLOG 디자인 시스템

> 작성일: 2026-10-20 · 관련 이슈: S15P31B107-28
> 미리보기: [디자인 시스템 페이지](https://claude.ai/artifact/SyJGGTpGztCEGLAAMgXGu5) — 컴포넌트를 라이트·다크로 직접 볼 수 있다. 열리지 않으면 담당자에게 공유를 요청한다.

## 이 폴더

| 파일 | 내용 |
| --- | --- |
| `README.md` | 원칙과 규칙(이 문서) |
| `tokens.json` | 모든 토큰의 값과 쓰임새. 색은 `light`·`dark` 두 테마 |
| `tokens.css` | `tokens.json`을 CSS 변수와 글자 스타일 클래스(`.title-1`, `.mono-1` 등)로 옮긴 것. 감싸는 요소에 `data-theme="dark"`를 주면 다크 테마 |
| `components.css` | 컴포넌트 클래스(`sl-btn`, `sl-badge`, `sl-log-row` 등). `tokens.css` 다음에 불러온다 |
| `components/*.md` | 컴포넌트 16개의 사용 규칙 |
| `SHERLOG_WIREFRAME.html` | 화면 10개 와이어프레임 초안(S15P31B107-30). 폰트를 내장한 단일 파일이라 브라우저로 바로 열린다 |

- 값을 바꿀 때는 `tokens.json`과 `tokens.css`를 같이 고친다. 컴포넌트 CSS에는 색·크기 값을 직접 쓰지 않고 토큰 변수만 쓴다.
- 컴포넌트: [Button](components/Button.md) · [TextField](components/TextField.md) · [Chip](components/Chip.md) · [SegmentedControl](components/SegmentedControl.md) · [Checkbox](components/Checkbox.md) · [Tabs](components/Tabs.md) · [Badge](components/Badge.md) · [ProgressBar](components/ProgressBar.md) · [Toast](components/Toast.md) · [Dialog](components/Dialog.md) · [LogViewer](components/LogViewer.md) · [DataTable](components/DataTable.md) · [Histogram](components/Histogram.md) · [EventCard](components/EventCard.md) · [AiSummary](components/AiSummary.md) · [AppShell](components/AppShell.md)

## 폰트와 라이선스

| 용도 | 서체 | 라이선스 | 출처 |
| --- | --- | --- | --- |
| UI | Pretendard Variable | SIL OFL 1.1 | npm `pretendard@1.3.9` (`dist/web/variable/woff2/PretendardVariable.woff2`) |
| 로그 원문 | JetBrains Mono | SIL OFL 1.1 | [JetBrains/JetBrainsMono](https://github.com/JetBrains/JetBrainsMono) |
| 아이콘 | Lucide | ISC | [lucide-icons/lucide](https://github.com/lucide-icons/lucide) |

폰트 파일은 아직 저장소에 넣지 않았다. 설비 PC는 외부망이 없으므로 FE 앱에 폰트를 포함할 때 woff2 파일과 라이선스 전문(`OFL.txt`)을 함께 둔다. `tokens.css`의 `@font-face`는 `fonts/PretendardVariable.woff2`를 찾으며, 파일이 없으면 맑은 고딕으로 대체된다.

## 개요

SHERLOG는 설비 엔지니어가 Etch 설비의 Sequence·Submodule 로그를 한 시계열로 모아 보고, Run–End 쌍이 깨진 지점과 그 근거를 찾는 Windows 데스크톱 도구다. 이 시스템은 **토스(TDS)의 구조**(타입 램프, 4px 간격, 단일 강조색 규율, 덧칠 방식 상태, 해요체)에 **One UI의 색과 행동 규칙**(Primary 블루 계열, 다크 Black, dim·그림자 분리, 100–500ms 모션, 한 화면 한 버튼 체계)을 얹고, 서비스 앱 장식은 걷어 냈다.

## 원칙

1. **근거가 먼저 보인다.** 모든 결론 옆에 그 결론을 만든 로그 줄이 있다. 요약 → 이벤트 → 원문 줄 순서로 한 번에 내려갈 수 있어야 한다.
2. **사실·규칙·추정을 섞지 않는다.** 로그 원문(사실), 코드 규칙이 판정한 이상(규칙), LLM이 쓴 해석(추정)은 색·테두리·라벨이 모두 다르다. → `Badge`, `AiSummary`
3. **조용한 화면, 한 곳의 파랑.** 화면 대부분은 무채색이고, `accent-strong` 면은 화면당 주 버튼 하나에만 쓴다. 빨강·주황은 이상이 있을 때만 나타난다.
4. **밀도는 높게, 위계는 분명하게.** 데스크톱 도구라 토스보다 한 단계 작은 글자와 낮은 컨트롤을 쓰되, 제목–본문–메타의 세 단계 위계는 그대로 지킨다.

## 화면 골격

- 최소 창 `window-min`(1280px). 맨 위 `appbar`(48px) — 왼쪽에 SHERLOG 글자, 가운데에 지금 열린 로그 세트(경로 · 날짜 · 모듈), 오른쪽에 전역 검색(Ctrl+K)과 테마 전환.
- 왼쪽 `rail`(72px) — 웨이퍼 · 타임라인 · 이상 분석 · 기준선 · 패치 비교. 아이콘과 글자를 항상 함께 쓴다(아이콘만 있는 탭 금지, One UI 규칙).
- 본문은 `canvas` 위에 `surface` 패널을 놓는다. 바깥 여백 `space-6`, 패널 사이 `space-4`, 패널 안쪽 `space-4`.
- 목록과 상세를 나란히 볼 때는 **38 : 62**로 나눈다(One UI 960dp 이상 멀티페인 비율). 목록은 왼쪽, 근거 로그와 상세는 오른쪽.
- 위쪽은 보는 영역, 아래쪽은 조작하는 영역(One UI). 패널 머리에는 제목·요약 수치를, 필터·버튼은 그 아래 줄이나 패널 오른쪽 위에 모은다.

## 색

- 바탕 `canvas`, 읽는 면 `surface`, 한 단계 들어간 면 `surface-subtle`, 채워진 컨트롤 `fill-weak`. 면 구분은 `line` 1px로 하고 그림자를 쓰지 않는다.
- 글자는 `fg`(제목·메시지) → `fg-secondary`(보조·표) → `fg-tertiary`(시각·줄 번호·캡션) 세 단계만 쓴다. `fg-disabled`에는 읽어야 할 정보를 싣지 않는다.
- 파랑은 역할로 나눈다. `accent`(#0381FE, One UI Primary)는 포커스 링·진행 막대·차트 강조 같은 **표시**에, `accent-strong`(One UI Primary dark)은 **주 버튼 면**에, `accent-ink`는 **링크·선택 라벨 글자**에, `control-on`(Color control activated)은 **체크박스·스위치 켜짐**에.
- 상태색: `danger`(ERROR, [ABORTED], End 누락) · `warning`(WARN, 기준 이탈) · `success`(정상 종료) · `infer`(LLM 해석). 각 색의 `-weak`는 행·배지 배경이다. 상태색은 강조색이 아니다 — 이상이 없으면 화면에 나타나지 않는다.
- 색만으로 상태를 말하지 않는다. 배지에는 항상 글자(ERROR, 이상, 확인 필요, 정상, AI 추정)를, 행에는 레벨 열을 함께 둔다.
- 차트는 토스 막대 규칙을 따른다: 기본 막대 `chart-base`, 봐야 할 막대만 `accent` 또는 `danger`. 축선은 생략하고 눈금 글자만 `fg-tertiary`로.
- 다크 테마는 One UI 다크 Black(#080808)을 `canvas`로 쓰고 면을 한 단계씩 밝힌다. 다크의 `accent-strong` 위 글자는 `on-accent`(어두운 글자)다.

## 글자

- 서체는 `sans`(Pretendard Variable)와 `mono`(JetBrains Mono, 한글이 섞이면 D2Coding). 둘 다 OFL이라 설비 PC 오프라인 번들에 넣을 수 있다.
- 화면 제목 `title-1`(화면당 하나), 패널 제목 `title-2`, 카드·이벤트 이름 `title-3`. 기본 UI 글자는 `body-2`(14px), 표 셀 `body-3`, AI 요약처럼 읽는 문단만 `body-1`(15/24).
- 로그 원문은 반드시 `mono-1`(13/22), 파일명·줄 위치·ID는 `mono-2`. 원문의 대소문자·공백·괄호를 고치지 않는다.
- 숫자가 열로 정렬되는 곳(시각, 소요 시간, 개수)은 모두 `font-variant-numeric: tabular-nums`. 핵심 수치는 `num-l` 한두 개만.
- 소요 시간은 `3.92s`, 차이는 `+0.87s`처럼 부호와 단위를 붙인다. 시각은 로그와 같은 `2026/10/14 14:02:31.204` 형식을 쓴다.

## 간격 · 라운드 · 깊이

- 4px 단위: `space-1`(4) ~ `space-12`(48). 밀접한 묶음 `space-2`, 컨트롤 안쪽 `space-3`, 패널 `space-4`, 화면 바깥 `space-6`.
- 라운드는 토스보다 한 단계 낮춘다: 배지 `radius-xs`, 버튼·입력 `radius-m`, 패널·카드 `radius-l`, 다이얼로그 `radius-xl`, 칩·스위치 `radius-full`.
- 컨트롤 높이: `control-l`(40) · `control-m`(32, 기본) · `control-s`(28). 로그 한 줄 `row-log`(22), 표 한 행 `row-table`(36).
- 깊이: 패널·카드는 평면 + `line`. 메뉴·팝오버만 `shadow-pop`, 토스트만 `shadow-toast`. 다이얼로그는 `scrim`을 깔고 **그림자를 주지 않는다**(One UI: dim과 그림자를 함께 쓰지 않음).
- 누름·hover는 그림자가 아니라 `overlay-hover` / `overlay-press` 덧칠이다. 비활성은 컨트롤 전체에 `opacity-disabled`(0.3).

## 모션

- 시간은 120ms(누름) · 200ms(토글·hover) · 320ms(패널·다이얼로그). One UI 범위(100–500ms) 안이다.
- 곡선은 One UI 기본 `cubic-bezier(0.22, 0.25, 0, 1)` 하나. 바운스, 패럴랙스, 스켈레톤 반짝임은 쓰지 않는다. 불러오는 중은 `ProgressBar`나 3점 로더로.
- 로그 뷰어에서 다른 시점으로 점프할 때는 스크롤 애니메이션 없이 바로 이동하고, 도착한 줄만 `accent-weak`로 1초 깜빡인다.
- `prefers-reduced-motion`이면 전환을 모두 끈다.

## 상태 표현

| 대상 | 표시 | 토큰 |
|---|---|---|
| 로그 레벨 ERROR | 행 배경 + 왼쪽 3px 심각도 줄 + 레벨 글자 | `danger-weak`, `danger` |
| 로그 레벨 WARN | 위와 같은 구조 | `warning-weak`, `warning` |
| 로그 레벨 INFO / DEBUG | 배경 없음, 레벨 글자만 | `fg-secondary` / `fg-tertiary` |
| Run–End: [ABORTED], End 누락 | 꽉 찬 배지 `이상` | `danger-weak` + `danger` |
| 기준 대비 지연·값 이상 | 꽉 찬 배지 `확인 필요` | `warning-weak` + `warning` |
| 정상 종료 | 꽉 찬 배지 `정상` | `success-weak` + `success` |
| LLM 해석 | 점선 테두리 배지 `AI 추정` + 점선 블록 | `infer`, `infer-weak` |
| 검색 일치 | 글자 뒤 형광 | `highlight` |
| 선택한 행·현재 위치 | 행 배경 | `accent-weak` |

## 글쓰기

- 시스템 문장은 해요체로 짧게 쓴다: "로그 1,284줄을 불러왔어요", "End 로그가 없어요". 챗봇 말투("~해 보세요!"), 감탄, 과장은 쓰지 않는다.
- 버튼은 일어날 일을 동사로 말한다: `분석 시작`, `로그 불러오기`, `원문 보기`, `기준선으로 저장`. "확인"·"여기를 누르세요"는 쓰지 않는다.
- 사실은 단정하고, 추정은 추정이라고 쓴다. 규칙 판정: "FUNCTION1이 [ABORTED]로 끝났어요." LLM 해석: "WaitSeconds 타임아웃이 원인으로 보여요." — 후자는 반드시 `AI 추정` 배지 안에 둔다.
- 오류는 다음 행동을 알려 준다: "타임스탬프를 읽지 못한 줄이 12개 있어요. 형식 규칙 보기".
- 로그 원문, 모듈명(Module1, Submodule5), 함수명(FUNCTION1), 상태값([ABORTED])은 번역하거나 바꾸지 않고 원문 그대로 `mono`로 쓴다.
- 이모지는 쓰지 않는다.

## 아이콘

- Lucide(ISC 라이선스) 선 아이콘, 24 격자에 선 두께 1.5, 끝 둥글게. UI에서는 20px, 표·로그 안에서는 16px.
- 아이콘은 `currentColor`를 따른다. 상태 아이콘(경고 삼각형, 체크 원)은 해당 상태색 글자 옆에만 둔다.
- 레일·도구 막대의 아이콘에는 항상 글자 라벨을 붙인다.
- 로고 파일은 아직 없다. SHERLOG는 `title-3` 굵기 700, 자간 0.04em의 글자로 표기한다.

## 접근성

- 글자는 모든 테마에서 자기 면 위 4.5:1 이상(`tokens.json`의 usage에 면을 적어 두었다). 아이콘·컨트롤 테두리·포커스 링은 3:1 이상.
- 포커스 링은 `accent` 2px 실선 + 2px 간격. 키보드로 로그 줄을 위아래로 옮기고 Enter로 상세를 연다.
- 200% 확대에서 표와 로그는 가로 스크롤로 넘기고, 패널 구조는 무너지지 않는다.

## 하지 말 것

- 토스의 하단 고정 CTA, 바텀 시트, 노란 얼굴 일러스트, 큰 히어로 숫자 블록을 가져오지 않는다.
- 한 화면에 `accent-strong` 버튼을 둘 두지 않는다. 같은 화면에서 채움 버튼 체계와 텍스트 버튼 체계를 뒤섞지 않는다.
- 카드에 색 막대 왼쪽 테두리를 달지 않는다(심각도 줄은 로그 행에만).
- 그라디언트, 유리 효과, 장식용 그림자를 쓰지 않는다.
- LLM 문장을 규칙 판정과 같은 모양으로 보여 주지 않는다.
