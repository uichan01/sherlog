# Toby 분석화면 최소 수정 예시

S15P31B107-203 · 2026-11-04

`toby_analysis_minimal.html`을 브라우저로 열면 된다. 외부 자원이나 API 연결 없이 동작하는 검토용 화면이며, 제품 프론트 코드를 수정한 것은 아니다.

## 포함한 자료

- 기존 좌측 규칙 사건 목록과 우측 상세·AI 영역·원문표 구조를 유지한 HTML/템플릿.
- 합성 RB0/RB1/RB2 세 사건의 실제 저장된 분석 응답·인용 원문·조회 내역을 추린 `cases.synthetic.json`.
- 저장한 fixture만으로 HTML을 재생성하는 `build_example.py`와 브라우저 검증용 `check_toby_analysis_mock.cjs`.

실제 설비 로그, 키, 로컬 DB, 비공개 프롬프트/감사 기록은 포함하지 않는다. fixture의 사건 제목과 관측 사실 문장은 예시 표시용으로 고정했다. 후보 설명과 근거 ID는 실제 모델 응답이며, 조회 내역은 실제 도구 호출 기록에서 계산했다. 이 세 사건은 서로 다른 공정의 예시다.

## 실제 호출과 표시 의미

기본 RB0 사례는 2026-11-04 기존 저장 사건에 새 분석 요청을 보낸 결과다. 정상 실행 5개를 적용했고 GPT-4o 요청 3회, 도구 실행 2회, 소요 시간 32.68초였다. 나머지 두 사례는 이전 저장 결과다.

- 실행 관계 조회: `get_execution_context(execution_id=10, relation="parents_children")`.
- 시간 조회: `get_events_around(event_id=132, before_seconds=5, after_seconds=5)`, 08:16:55.871~08:17:05.871.
- 초기 입력 포함 전체 모델 요청의 원문은 중복 제거 23개, 최종 판단 입력 원문은 22개다.
- 코드 조회 합계 388행·도구 반환 합계 21줄은 호출 간 중복을 포함한다. 초기 입력도 있는 모델 원문 수와 의미가 다르다.
- 추가 cursor 1은 조회하지 않고 종료했다. 시간 범위 전체를 빠짐없이 읽었다는 의미가 아니다.

조회 내역을 펼치면 실제 함수명·요청 인자·범위·반환량·추가 페이지 여부를 확인할 수 있다. 근거 강도는 원인일 확률이 아니며, 관측된 유량 부족을 설명해도 실제 HW 고장을 확정하지 않는다.

## 프론트 연결 지점

1. 완료 응답의 `response.engine === 'toby'` 분기에서 기존 `TobyResult`를 사용한다. 현재 제품 코드에는 helper가 정의되어 있지만 완료 영역에 연결되지 않았다.
2. `response.toby.cause_candidates`를 반복 표시한다. 근거 강도·관계·원문 출처를 제공하고 기존 4종 분류나 확률을 임의 생성하지 않는다. 요청 purpose는 `explanation`이다.
3. `primary_event_id`는 먼저 확인할 로그, `first_observed_signal_id`는 최초 관측 신호로 구분한다. 미종료 사건의 `last_observed_event_id`는 값이 있을 때 별도 표시한다.

이 예시는 로컬 감사 기록에서 만든 `call_history`를 사용한다. 이후 같은 날 백엔드가 공개 응답에 `response.toby.retrieval_history`를 추가했으며 계약은 [Toby 분석 API](../../TOBY_ANALYSIS_API.md)를 따른다. 예시의 필드명과 공개 DTO는 다르므로 프론트 연결 시 공개 DTO를 사용해야 한다. 프롬프트 전문을 프론트로 보내는 구현은 아니다. 이 폴더의 클릭/재분석/피드백은 상태 예시이며 실제 API 호출이나 저장을 수행하지 않는다. 제품 프론트 연결은 이번 BE 변경에 포함하지 않았다.

## 재생성과 검증

저장소 루트에서 실행한다.

```powershell
python docs/design/toby-analysis/build_example.py
node docs/design/toby-analysis/check_toby_analysis_mock.cjs
```

검사기는 `frontend/node_modules/@playwright/test`와 설치된 Chrome을 사용한다. 프론트 의존성 설치가 필요하다. 함수명/인자·실제 조회 수량·원문 링크·서로 다른 primary/first·미종료 last·요청 상태·4개 화면 폭·JS 오류 및 외부 HTTP 요청 유무를 확인한다. 스크린샷은 로컬에 생성하며 Git에서는 제외한다. Electron/설치본 또는 제품 API 변경 검증을 대신하지 않는다.
