# 새 분석 ② 읽는 방법 화면

## 상태와 작업 분리

2026-10-26 확인. 원격 dev에 MR !41이 `5495792`로 병합됐고 원격 feat/log-selection-screen이 삭제돼 있었다. 로컬 dev를 fast-forward하고 기존 브랜치를 -d로 삭제한 뒤 `feat/parsing-profile-screen`을 5495792에서 생성했다. 시작 시 로컬 변경은 없었다. 연결된 실제 Jira 이슈는 확인되지 않아 새 이슈 없이 기능 이름으로 분기했다.

사용자의 Git 업로드 요청에 따라 이번 화면 변경을 커밋·푸시하는 작업 단위로 정리했다. 푸시 전 최신 origin/dev의 dcddf20까지 fast-forward로 반영했다. MR 생성과 dev/main 병합은 별도로 진행한다. 기존 ① 화면, Electron IPC 보안 설정, 테마 버튼 수정과 shadcn 기반을 보존했다.

## 구현 범위

- ①의 다음 버튼을 ②에 연결하고 공통 4단계 표시를 추출했다. ②에서 ① 완료/② 현재를 표시한다. ① 복귀 시 날짜·모듈·등록 경로를 유지한다.
- 프로파일 목록 조회, 승인된 한 세트 선택, 종류별 앞 200줄의 목업 읽기 결과 표를 제공한다. 전체 줄 수도 예시로 구분한다.
- 프로파일 선택 Dialog는 임시 선택→선택 완료로 반영한다. 취소/Escape는 기존 선택을 유지하고 포커스를 선택 버튼으로 돌린다. 미승인 후보는 선택할 수 없다.
- Sequence나 Submodule이 0줄이면 다음을 막는다. 1줄 이상 읽은 일부 성공은 진행할 수 있다. Alarm만 0줄이면 경고와 제외 확인 후 진행하며 전달값의 alarm.include=false가 된다.
- 알람 폴더 선택은 기존 Electron IPC를 재사용한다. 취소는 기존 폴더를 유지하고, 변경 시 이전 미리보기·Alarm 제외 확인을 초기화한다. 선택만으로 파일 존재/권한을 확인했다고 표현하지 않는다.
- 새 프로파일 Dialog에서 이름과 세 종류의 샘플을 각각 1개 이상 준비할 수 있다. 파일 이름만 메모리에서 표시한다. 내용 읽기·업로드·AI 생성·승인·저장은 실행하지 않는다. 준비 확인 메시지도 이 제한을 명시한다. SC-02a 전체 검토 화면은 범위 밖이다.
- 다음 · 비교 기준은 ③에 보낼 선택 확인을 표시한다. 실제 ③ 화면과 분석 실행은 구현하지 않았다.

## 실제 기능과 목업

| 항목 | 출처 |
| --- | --- |
| 단계 이동·상태 유지·비활성 조건·실패/재시도·Dialog 키보드 | 실제 프론트엔드 동작 |
| Electron 폴더 선택 | 기존 main/preload IPC와 Windows 대화상자. 파일 탐색/검증은 하지 않음 |
| 브라우저 폴더 선택 | 고정 MOCK 경로 |
| 프로파일·승인 상태·권장 표시·종류별 성공률·전체 줄 수 | 목업 fixture |
| 알람 폴더 기본값과 PM6→Module1 등 대응표 | 목업 표시 메타데이터 |
| 새 프로파일 샘플 | 사용자가 고른 파일 이름만 표시. 파일 내용은 읽거나 보내지 않음 |

backend의 ParsingProfile(name/version/status/source/log_types), version_id 형식, DATA 파싱 모듈을 확인했다. HTTP route나 profile 목록/미리보기 API는 없다. Python 함수를 renderer에서 직접 호출하지 않고 모의 어댑터를 주입한다. UI의 ProfileOption은 목록·미리보기용 FE 계약이며 DATA의 프로파일 JSON을 재정의한 것이 아니다. moduleAliases와 sampleReadCounts도 FE 표시용 목업 메타데이터이지 기존 DATA 스키마 필드가 아니다.

## 비동기 처리와 상태 유지

ProfileModel에서 목록과 읽기 검사의 AbortController·요청 번호를 분리한다. 프로파일/알람 폴더 변경 시 즉시 결과를 지우고 다음을 막는다. 취소를 무시하는 어댑터라도 늦은 성공/실패가 최신 결과를 덮지 못한다. 미리보기 응답의 로그 키·프로파일 ID·알람 폴더·세 종류 중복·정수 줄 수와 200줄 제한·성공/실패 합계도 검사한다. 잘못된 응답은 오류로 처리한다.

App은 ① 컴포넌트를 유지한 채 숨겨 이전 선택을 보존한다. ②도 동일한 로그 선택으로 복귀하면 프로파일·알람 제외 선택을 유지한다. 날짜·모듈·경로·출처·요약이 달라지면 logKey를 React key로 사용해 ② 모델을 새로 만들고 이전 모델의 요청을 폐기한다. 현재 화면 제목으로 포커스를 이동한다.

## FE 전달 계약 v1

```typescript
{
  version: 1,
  logs: LogSelection,
  profile: { id, name, version },
  alarm: { folder, pathSource: 'fixture' | 'electron' | 'browser-mock', include },
  preview: { logKey, profileId, alarmFolder, source: 'mock', rows },
  dataSource: 'mock'
}
```

ReadingSelection은 FE 내부 계약으로, 분석 endpoint나 확정된 BE DTO가 아니다. 전달값은 복사해 외부 수정이 화면 상태를 바꾸지 않게 한다. 원본 선택의 dataSource와 실제 경로 출처를 그대로 유지한다. 실제 연동 시 서버에서 profile 승인·모듈/파일 접근·로그 선택·미리보기 유효성을 다시 확인해야 한다.

## Figma 적용

읽기만 수행했다. 디자인 컨텍스트와 스크린샷으로 다음 노드를 확인했다.

- 03_NewAnalysis_Parsing: [40:5434](https://www.figma.com/design/K5MHVoa7MgUl9si8l1bmpl/SHERLOG?node-id=40-5434)
- 프로파일 선택 창: [40:7122](https://www.figma.com/design/K5MHVoa7MgUl9si8l1bmpl/SHERLOG?node-id=40-7122)

1060px 본문, 단계 표시, 프로파일 한 세트→종류별 표→알람 폴더→이전/다음의 순서를 반영했다. 기존 shadcn Button/Card/Badge/Alert/Radio Group을 재사용하고 공식 shadcn Dialog 소스를 추가했다. 설치된 Radix를 사용하므로 새 런타임 의존성은 없다. Dialog는 dim·focus trap·Escape·닫기·트리거 포커스 복귀를 제공하고 그림자는 제거했다. 원문 MIT와 보고서에 Dialog 출처를 포함한다.

Figma 제공 SVG 6개는 curl 지시로 로컬 assets/parsing-profile에 보관했다. 선(1440×1), 테마 원(36×36), 단계 원 2종(26×26), 표 선(1024×1), 하단 선(1050×1)을 원래 크기의 mask로 지정하고 역할 토큰으로 색을 입힌다. 원본 자산을 수정하거나 임시 URL을 실행에 사용하지 않는다.

| 차이 | 적용 방향 |
| --- | --- |
| 시안의 세 종류 모두 필수 문구 | 최신 FR-04/SC-02 우선. Alarm만 실패하면 경고 후 제외 가능 |
| 시안의 99.8% / 98.9% | 앞 200줄 표본과 맞지 않아 정수 카운트 199/200=99.5%, 198/200=99%로 표시. 실제 파싱 결과 아님 |
| 색·폰트·헤더 높이·다크 | 기존 SHERLOG 토큰·시스템 서체·48px 헤더 유지. Figma 64px/다른 서체와 차이는 남음 |
| 제목/단계 겹침·그림자 | 흐름 레이아웃으로 겹침 해소, 패널·Dialog 그림자 없음 |
| 선택 창·새 프로파일 | 시안의 간략 배치를 승인 상태/종류별 성공률을 읽을 수 있는 목록과 샘플 준비 폼으로 보완. AI/저장을 가장하지 않음 |

## 검증

| 검증 | 결과 |
| --- | --- |
| 타입 검사·Electron/웹 빌드 | 통과. 테스트 harness도 타입 검사 |
| 모델 | 기존 ① 9개 + ② 8개 = 17개 통과. 필수 종류 0%, Alarm 제외/재확인, 지연 응답, 조회 실패/재시도, 응답 불일치, 미승인·빈 목록·dispose·전달 복사 확인 |
| Chrome + 빌드 Electron | 13개 그룹 통과. ① 회귀, ①↔② 이동, 취소/포커스 복귀, 프로파일 변경, Alarm 경고, 폴더 변경 초기화, 동일 선택 유지와 모듈 변경 초기화, 양 테마, IPC/종료·재시작 |
| 샘플 폼 | Chrome에서 합성 이름·버퍼로 3개 file input을 채워 준비 조건과 비생성 안내 확인. 실제 사용자 로그를 사용하거나 전송하지 않음 |
| 실패 화면 | 테스트 전용 harness에서 목록/미리보기 실패를 주입해 오류·다음 차단·재시도 회복 확인. 배포 앱에 시나리오 쿼리/테스트 IPC 없음 |
| Windows 패키지 | 실행 폴더 생성 및 6개 그룹 검증. 폴더 dialog 응답은 테스트 프로세스에서 모의로 대체 |
| 시각 | 실제 라이트·다크 화면과 프로파일 선택/샘플 Dialog를 확인. 기존 토큰과 그림자 없음 유지 |

실제 OS 대화상자로 ② 알람 폴더를 선택/취소하는 수동 검증은 별도로 남아 있다. 이번 IPC 통합 테스트의 dialog 결과는 모의다. 실제 API·파일 읽기·파싱·AI를 검증한 것으로 해석하지 않는다. 서명·정식 아이콘·설치 프로그램, 프론트 CI 설정 변경은 이번 범위에 없다. 최신 dev에서 받은 CI는 모델 테스트와 웹 빌드를 실행한다. 기능 브랜치 push만으로는 파이프라인이 생성되지 않으며 MR 이벤트 또는 수동 실행이 필요하다.

기존 실행 명령을 사용한다. frontend에서 `npm run dev:web` 또는 `npm run dev`, 검증은 `npm run test:model`, `npm run build`, `npm run build:web`, `npm run test:smoke`, `npm run package:win`, `npm run test:packaged`다. 출력·스크린샷은 test-results 아래에 두며 Git에서 제외한다. Vite native config 전환/Node 모듈 추론 경고는 기존과 같고 현재 실행에는 영향이 없었다.

## 후속 연결

### 개발 서버 캐시 보완

웹·Electron·테스트 harness가 Vite 의존성 캐시를 공유하면 실행 중인 서버에서 `504 Outdated Optimize Dep`가 발생할 수 있어 cacheDir를 각각 `.vite-web`, `.vite-electron`, `.vite-test`로 분리했다. 실제 개발 서버(5182)에서 폴더 등록→10월 14일 선택→② 읽는 방법 이동을 다시 확인했다. 이미 열린 페이지는 새로고침이 필요하다.

BE 1과 프로파일 목록·권장/승인 상태, 파일별 200줄 검사, 알람 경로 저장·권한/존재 확인·모듈 별칭 계약을 합의해야 한다. 실제 어댑터가 준비되면 데이터 출처 타입과 검증 상태를 확장한다. 새 프로파일 AI 후보 생성·검토·승인·영속 저장은 SC-02a의 별도 작업이고 ③ 비교 기준 화면은 다음 화면 작업이다.
