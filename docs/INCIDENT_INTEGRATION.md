# 사건 후보와 AI 근거의 실제 연동 검증

> 2026-11-02 · S15P31B107-192 · 본 MR 검토 대기(dev 미병합)

실제 uvicorn loopback HTTP에서 분석을 접수하고 DATA 자식 프로세스 → BE 2 계산 → 기존 단일 writer 저장 → 사건/근거 조회까지 검증한다. 설정과 승인된 합성 프로파일만 준비하고 이벤트·실행·사건·AI 결과를 DB fixture로 직접 넣지 않는다. 후보 계산·저장 Repository·API를 새로 구현하지 않는다.

## 입력과 재현

저장소 backend 폴더에서 다음을 실행한다.

```powershell
python -m pytest tests/test_incident_integration.py -q
python -m pytest tests/test_file_pipeline.py tests/test_incidents_api.py tests/test_evidence_pipeline.py tests/test_job_executor.py -q
```

테스트가 임시 폴더에 작은 UTF-8 파일을 만든다. 2026-10-06 PM6를 Module1 별칭으로 읽으며, proc_10.log에 PROC RUN/SUCCESS 또는 ABORTED End·ERROR·WARN, sub_10.log에 상세 기록을 둔다. 별도 Alarm 루트의 20261006.log는 ACT/CLR·알람 없는 정상 기록·없음·미완성 마지막 줄·미해석 줄을 구분한다. 원본 설비 로그·외부 AI·사용자 DB를 쓰지 않는다.

## 검증하는 연결

| 경로 | 대조 내용 |
| --- | --- |
| POST /api/jobs → 실제 run_job | 자연스럽게 생성된 BE 2 후보와 저장된 사건 ID·수·유형·metrics.items를 비교한다. 계산 결과를 관찰만 하고 다시 계산하거나 대체하지 않는다. |
| 사건 목록·상세 | error/alarm 후보, 분류 null, 역할별 event_id 집합·metrics 보존과 첫/다음/이전 페이지를 확인한다. |
| 이벤트·원문 | 각 근거의 동일 job_id, source_root/source_file, Timestamp, 행 번호와 실제 입력 행을 비교한다. |
| 요청형 AI | 실제 사건 HTTP 경로로 요청하고 EvidenceAnalysisProvider가 보낸 전체 프롬프트의 incident/metrics/included_raw를 상세 응답과 대조한다. 저장 응답의 인용·수치 검증과 private prompt 비노출도 확인한다. |
| 작업 경계 | 같은 경로를 다른 내용으로 재분석한 작업에 이전 사건 ID를 붙여 조회/AI 요청하면 404다. 이전 사건의 근거는 원래 작업의 저장 이벤트만 사용한다. |

실행/사건 ID는 BE 2 event_id의 /를 포함할 수 있어 저장 ID에 %2F를 사용한다. 실제 HTTP 클라이언트가 받은 ID를 한 번 URL 인코딩하는 경로를 검사한다. Starlette TestClient의 이중 디코딩 우회나 서비스 직접 호출로 상세 HTTP 검증을 대체하지 않는다. AI 근거 패킷은 공개 HTTP DTO가 아니므로 테스트용 어댑터가 실제 전송 프롬프트에서 관찰한다.

## 알람 0건과 미관측

파일 존재·날짜 범위 준비는 FileStageResult.alarm_files_ready의 판단이다. BE 2에 넘기는 alarm_observed는 저장된 Alarm 파일의 읽기·해석 품질도 확인한다.

- 범위의 날짜 파일이 준비되고, Alarm 파일이 모두 종류 alarm·state=parsed·read_offset=size_bytes·error 없음·stats.partial/unparsed=0이면 관측됐다. 정상 기록만 있는 파일은 사건 0건과 관측된 알람 0건을 유지한다.
- DATA는 마지막 줄에 개행이 없으면 바이트를 남기고 state=parsed를 반환할 수 있다. 파일 존재만 보고 알람 수를 0으로 확정하던 실행기를 보완했다. 미완성/미해석/부분 해석 또는 실패한 파일은 alarm_observed=False이며 alarm.window_count는 null + alarm_not_observed다.
- 일부 ACT/CLR가 읽혔어도 나머지 바이트를 읽지 못하면 관측은 불완전하다. 이미 생성한 알람 후보와 근거는 보존하고 전체 알람 수의 확정만 보류한다.
- 후보 목록이 비어 있어도 coverage의 observed/no_files/unavailable/partial, 파싱 통계와 작업·루트 진단을 유지한다. 부분 실패를 정상 0건으로 숨기지 않는다. 기존 공정 경계·missing_end 판정은 변경하지 않는다.

등록된 FileStageResult 계약·DATA/BE 2 DTO·DB DDL·공개 API 스키마는 변경하지 않았다. 기존 사건과 근거를 다시 계산해 덮어쓰는 기능도 추가하지 않았다.

## 검증 범위와 한계

AI 어댑터는 테스트 전용 문자 vocabulary/tokenizer와 합성 응답·검토기다. 실제 모델의 접속·토큰 비용·최종 선별/의미 검토 품질을 증명하지 않는다. -193/-200/-203의 실제 제공자 연결은 별도다. 정상 기준 편차(-182), 나머지 결과 API 전체(-227), 실제 실패 응답(-194)·취소/복구(-195), 목표 PC 성능(-89)도 각 후속 범위다. 최종 실행 수치·CI·MR 근거는 Jira와 MR에 기록한다.
