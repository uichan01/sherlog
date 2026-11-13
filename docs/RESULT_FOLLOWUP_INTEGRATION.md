# 실제 결과 후속 연결

## 후보 시간 분포 (-583, 2026-11-13)

이상 분석 상단의 원시 알람 분포를 `listIncidents.histogram` 기반 후보 분포로 바꿨다. 전체·알람·오류·구조·시간·값 필터에 따라 제목, 막대, 접근성 이름과 목록이 함께 바뀐다. 검색은 화면 메시지와 한글 후보 분류명(중단 관련 후보 포함)에 적용하고 내부 영문 종류 접두어는 제외한다. 검색·미분류·시간 구간 선택도 서버 필터로 처리하므로 첫 100개에 없는 후보를 놓치지 않는다. 목록은 현재 표시 수/조건에 맞는 전체 수를 보여 주고, 시각 미상 후보는 그래프 아래에 별도로 표시한다. 공정 하나의 이상 분석은 기존처럼 상단 그래프를 표시하지 않는다.

검증은 저장된 합성 후보 127건(오류 122, 구조·시간·값 각 1, 알람 2; 시각 미상 1 포함)을 별도 사용자 폴더에 넣고 실제 Electron→IPC→FastAPI→SQLite 경로로 수행했다. 첫 100개/다음 27개에서 같은 합계, 다음 페이지에 있던 21시 후보의 막대 선택, 5종 필터, 전체 검색·검색 중 입력 초점 유지·빈 결과·연속 필터 변경·구간 해제를 통과했다. AI 생성 요청은 0회다. 사용자 실행 앱과 결과 DB는 이 시험에서 변경하지 않았다.

재현: `npm run build` 후 `SHERLOG_PYTHON_EXECUTABLE`에 검증용 Python 경로를 지정하고 `npm run test:incidents:distribution`을 실행한다. `frontend/test-results/incident-distribution-*/`에 `result.json`, `all.png`, `error.png`, `alarm.png`를 남긴다. 이번 로컬 검증은 Windows·Python 3.11.9·Node 24.18이다. 관련 BE 58건(느린 통합 12건 포함), FE 모델 27건 및 계약 검사도 통과했다. dev 병합과 설치본 검증은 별도다.

아래 내용은 이전 연결 작업의 기록이다.

2026-10-29 · [S15P31B107-118](https://ssafy.atlassian.net/browse/S15P31B107-118) · `feat/S15P31B107-118-result-followup-integration` · dev `39f7721`에서 시작. BE 계산·DB 스키마·HTTP 계약·전역 토큰·담당 구분은 변경하지 않았다. 검증 결과와 미확인 항목을 구분해 dev 대상 MR로 검토한다.

## Jira와 작업 경계

사용자가 새 FE Task 생성을 승인했다. 중복 검색 후 생성 도구 오류로 웹에서 등록했다. 담당/보고자 하수연, Epic -63, FE, 활성 4주차, 5포인트(초안), 2026-11-02, 진행 중이다. 공통 설명 템플릿과 우선순위 Medium을 반영하고 선행 -75/-78/-79를 Blocks로 연결해 재조회했다. 선행 세 건은 완료다. 실제 -84 실행기와 AI 제공자의 부재를 FE 구현 완료와 구분한다. 자동화 전체 재검증이나 다른 담당자의 업무 변경은 하지 않았다.

## 연결 동작

2026-11-09 -495: 이상 분석의 ‘관련 실행 상세’ 버튼과 전용 화면 연결을 제거했다. 하단의 ‘확인 지점 보기’와 ‘타임라인에서 보기’는 유지하며 공정 분석의 실행 상세 화면 및 백엔드 API는 변경하지 않는다. 타입/API 계약 검사·Electron 빌드와 이상 분석 모델 21건을 통과했다.

홈 → 실제 작업 상태 열기 → 종료 작업의 실제 저장 결과 보기 → **실제 이상 분석 열기** 또는 좌측 **이상 분석**.

> 11-06 -326: 화면에 내부 실행 ID를 보이지 않는다. '관련 실행'은 `getExecution`의 공정 구분 ID(`process_key`)·공정 종류·레시피(Function은 종류·이름), 실행이 없으면 '공정 밖 기록'. 제목의 `alarm:`·`error:` 접두어는 후보 배지와 겹쳐 뺀다. '묶인 기록'은 시각순(같은 시각은 파일·행 순)이고 파일 이름 열 고정 폭, 메시지는 3줄까지(전체는 툴팁). -367부터 'AI 해석 요청'에서 접속값이 없으면 설정 팝업을 열고 저장 후 선택 사건의 요청을 계속한다. 별도 AI 사용 스위치는 없다. 수치 근거는 `metrics.items`만 이름·값 표로 보이고(규칙 ID·selection 원문 JSON 없음), 알람 막대는 시각 위치에 놓고 양끝에 날짜·시각을 붙인다. AI 분류 탭은 AI가 분류한 후보가 생기기 전에는 숨긴다.

> 11-06 -361: `다른 분석 결과 선택` 창은 제목에 최초 포커스를 두어 날짜 입력의 연도가 자동 선택되지 않게 한다. 목록은 10건 커서 페이지를 유지하면서 내부 세로 스크롤을 제거하고, 화면 높이가 부족할 때만 창 전체를 스크롤한다. 즉시 적용되는 조회 조건의 `조건 초기화`와 `목록 새로고침`은 필터 상단 우측에 아이콘과 함께 배치한다.

1. `listIncidents/getIncident`: 실행 ID·코드 후보·검증된 AI 분류 필터, 100개 커서 페이지, coverage, 역할별 저장 근거·수치·읽기 전용 사용자 판단. 분류 출처와 최근 AI 요청을 구분하고 빈 결과를 정상으로 확정하지 않는다. 근거는 기존 이벤트/원문으로 연결하고, 관련 실행의 타임라인으로 이동할 수 있다.
2. `getTimelineOverview`: 공정 타임라인과 같은 적용 필터, 서버 bin, 시각 미상·관측 품질·잠정 상태. 11-06 -319부터 화면은 이 가로 분포 막대를 쓰지 않는다(시간 단위가 없어 위치를 알 수 없고 세로 공간만 차지). 대신 통합 로그 표 오른쪽 세로 미니맵이 받은 행(한 페이지 최대 500개)을 그리고 시각 눈금을 둔다. 11-09 -405부터 한 칸이 이벤트 하나로 모두 같은 높이다(메시지 길이·창 너비와 무관). 보이는 범위 상자와 끌기도 행 단위로 맞춘다. 칸 색 뜻은 CSV 옆 `?`(미니맵 색 안내)에, 이 공정의 `이상 분석 n` 버튼은 패널 머리에 있다. 공정 목록·상세·타임라인에서 한 공정의 이상 분석을 열면 머리의 `← 이전 화면`으로 돌아가고(공정 범위 유지), 메뉴의 `이상 분석`(전체)은 이력 없이 새로 연다. 표는 한 이벤트를 한 줄로 보이고(긴 메시지는 말줄임, 전체는 툴팁·원문 팝업), 위 행과 같은 시각은 흐리게, 행은 줄무늬로 둔다. 레벨·로그 종류는 같은 회색 뱃지다. sequence 로그가 submodule 줄을 그대로 다시 적은 경우(같은 시각·레벨·서브모듈·이벤트·메시지)는 화면에서 submodule 행 하나로 묶고 `sub+seq`로 표시한다(`pairTimelineRows`, 같은 페이지 안에서만). API·CSV·페이지 크기는 그대로라 CSV에는 두 줄 모두 남는다. 누르면 그 위치의 행(가까운 ERROR·WARN 우선)으로 이동해 강조하고, 끌면 스크롤한다. API는 그대로 둔다.
3. `createAnalysis/listAnalyses/getAnalysis/cancelAnalysis`: 사건·목적별 명시적 동의, 접수/완료 구분, 수동 상태 조회·커서 이력·취소. 자동 호출/설정 변경 없음. AI_UNAVAILABLE/중복/예산/실패 안내. 완료·검증 응답만 AI 추정으로 표시하고 문장·선별 근거·인용을 이벤트/원문으로 연결한다. 최근 실패로 기존 분류를 지우지 않는다. 취소/완료 경합은 서버 최종 상태를 따른다.
4. 기존 타임라인 `Accept: text/csv`: 같은 적용 필터 전체를 저장한다. cursor/limit/anchor를 보내지 않는다. Windows 저장창으로 main에서만 목적지를 정하며 브라우저 목업을 실제 저장으로 표시하지 않는다.

사건 목록은 영역 내 스크롤, 상세는 옆에 놓고 좁은 화면에서 세로 배치한다. 공통 셸·컴포넌트·토큰·라이트/다크를 재사용한다. 새 Figma 재설계나 패널 그림자 추가는 없다.

## CSV IPC와 파일 처리

`window.sherlog.exportTimeline(input)`과 `cancelTimelineExport()`를 추가했다. main은 `trustedFrame`으로 같은 창의 main frame·정확한 renderer URL을 확인하며 기존 `getTimelineOverview` 입력 계약으로 검증한다.

```typescript
const result = await window.sherlog.exportTimeline({
  path: { job_id: 'stored-job' },
  query: { execution_id: 'process-id', level: 'ERROR' }
})
// {status:'saved', path:<선택한 경로>, bytes:<실제 바이트>}
// 또는 {status:'cancelled'} / {status:'error', code:<안전한 코드>}
```

renderer에 URL·세션·헤더·파일 목적지를 받지 않는다. main 소유 loopback 포트/세션·고정 타임라인 경로만 사용한다. 동시 한 개이며 선택창 취소는 HTTP·파일 쓰기를 시작하지 않는다. 전송 취소·화면 이탈·앱 종료는 소유 요청만 중단한다. 필터 변경 후에도 시작 시 복사한 조건으로 저장한다.

CSV content type·UTF-8 BOM·고정 헤더를 확인하고 전체를 메모리에 모으지 않는다. 목적지 옆 무작위 `wx` 임시 파일에 쓰고 정상 전송 후 rename한다. 실패/중단은 임시 파일을 정리하고 성공 전에는 기존 목적지를 덮어쓰지 않는다. 서버 10만 행 제한과 별도로 데스크톱 256MiB·125초 제한을 안내한다. 수식 방지는 기존 BE 계약을 재사용한다. renderer Node 차단·sandbox·contextIsolation은 유지한다. AI 생성은 제공자 준비 예산에 맞춰 main HTTP 제한을 130초로 조정했다.

## 검증

```powershell
cd frontend
npm run build
npm run build:web
npm run test:model
npm run test:export
npm run test:results:followup
npm run test:results:api
npm run test:results
npm run test:bridge:unit
```

타입/31개 API 계약·Electron/웹 빌드, 모델 170개와 선택 필터 해제 추가 회귀 1개, CSV·IPC 8개, 브리지 14개가 통과했다. 기존 Vite 설정 전환·청크 크기 경고는 남는다. CSV 검사는 실제 HTTP·파일로 정상 전송, JSON 오류, 단절, 잘못된 헤더/종류, 바이트 제한, 취소, 기존 파일 보존·임시 파일 정리, 호출자·추가 인자·중복을 검증한다. AI 진행 중 취소와 늦은 응답은 합성 모델 응답으로 검사했다.

`test:results:followup`은 격리 Python·userData·SQLite에 합성 사건 102개와 과거 완료/최근 실패 AI를 저장한 뒤 실제 renderer→preload→main→현재 backend로 검사했다. 사건 100/2 페이지·필터, 분류 출처/최근 실패 구분, 근거·인용→이벤트/원문, 실제 AI_UNAVAILABLE, 미니맵의 ERROR/기간/초기화 조건, CSV 취소·실제 파일 전송을 통과했다. 네이티브 저장창의 **응답은 모의**이고 HTTP/파일 저장은 실제다. 라이트/다크와 1440/1280/1000px 가로 넘침도 확인했다.

결과는 Git 제외 `frontend/test-results/result-followup-api-smoke.json`, `followup-incidents-light.png`, `followup-incidents-dark.png`, `followup-timeline.png`다. 합성 저장 AI는 실제 제공자 품질·HW 원인의 증명이 아니다. 실제 분석 실행·AI 실호출/진행 중 취소 UI·Windows 저장창 직접 조작·설치 EXE/목표 PC·SMB 장애는 미검증이다.

기존 `test:results:api`의 실제 결과/원문 회귀와 `test:results`의 브라우저·명시적 Electron 목업 결과/비교/히트맵 회귀도 통과했다.

## 업로드 전 최신 dev 반영

2026-10-29 `origin/dev`의 `2e56e5b`를 기능 브랜치에 병합했다. 새 CitedText 스키마는 객체 속성과 anyOf 제약을 함께 사용하므로 타입 생성기가 속성을 누락하던 부분을 수정하고 타입을 재생성했다. AI 완료 응답은 schema·citations 외에 numbers·claims 통과와 evidence-v1도 요구하며 이전 검증 응답은 숨긴다. 합성 저장 응답 역시 새 검증 형식으로 갱신했고 실제 AI 제공자의 검증 결과로 표시하지 않는다.

반영 후 타입/31개 API 계약·Electron/웹 빌드, CSV/IPC 8개, 브리지 15개, 후속 모델 10개와 실제 후속·기존 결과 API UI 검사를 통과했다. 기존 전체 모델 171개 통과 후 추가한 현재 근거 검증 회귀 1개도 통과했다. 제한된 환경의 CSV HTTP 연결 실패는 연결이 허용된 환경에서 재검증해 통과했으며 제품 오류와 구분한다. 앞 절의 미검증 항목은 유지한다.

-367 후속은 [AI 접속 설정](AI_CONNECTION_SETTINGS.md#새-분석에서-바로-설정하기--367)을 따른다. `test:ai:incident-setup`은 접속 미설정·취소·암호화 저장·재시작·요청 연결을 검증하며 createAnalysis 응답만 모의 처리한다.
