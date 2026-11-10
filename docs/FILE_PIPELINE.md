# BE 1 파일 실행 단계 (-255)

> 2026-11-02 · -255 MR !168 dev 847fd93 병합·Jira 완료. -84 전체 완료와 구분한다.

## 주입 실행기에서 호출

`JobContext.file_pipeline()`은 접수 시 고정한 루트·PM·별칭·승인 프로파일을 사용한다. 별도 metadata 자식 작업자로 파일을 선택하고, DATA 결과를 [EventIngest](EVENT_INGEST.md)에 하나씩 넘겨 SQLite 커밋 후 다음 결과를 받는다. 코디네이터에는 파일 메타데이터만 남으며 하루치 이벤트 목록은 만들지 않는다. DATA는 현재 파일 하나의 전체 결과를 메모리에 보유하므로 단일 대형 파일의 메모리 상한을 보장하지 않는다.

2026-11-10 -529: 기본 실행기는 `file_pipeline(report_progress=True)`로 파일 커밋에 따른 진행률을 사용한다. 공정 파일은 0~30%, 나머지 신규 파일은 30~50%에 배정하고 완료된 파일의 크기(빈 파일은 1)를 가중치로 쓴다. 실제 파일 결과·이벤트 저장 뒤 정수 퍼센트가 달라질 때만 보고하며 기존 진행률을 되돌리지 않는다. 재사용 파일은 이번 처리량에 다시 세지 않는다. 기본값 False는 기존 사용자 주입 실행기의 진행률 소유권을 유지한다. 다음 DATA 결과를 받기 전과 취소/종료 시 중첩 결과 스트림도 닫는다. 100%나 BE 분석 완료를 이 단계에서 만들지 않는다.

```python
async with ctx.file_pipeline(limits=BatchLimits(5000, 4 * 1024 * 1024)) as files:
    process_report = await files.process_files()
    # -180 adapter: 저장된 공정 이벤트를 제한 조회해 실제 실행 범위를 계산
    # full 모드에서 계산한 범위마다:
    window_report = await files.read_window(local_start, local_end)
    # 모든 범위를 처리한 후, 실제 관측값만 전달(미상이면 null)
    await files.seal_catalog(start=observed_start, end=observed_end)
```

이 예시는 BE 2 입출력 규약이나 완성된 기본 실행기가 아니다. `process_index`는 `process_files()`에서 파일 멤버십을 확정하므로 `read_window`·추가 seal을 호출하지 않는다. 이 단계는 parsing 상태를 유지한다. -180의 FIELDS/read_segments/analyze 진입 함수는 dev d796c76에 병합됐다. 실제 BE 2 호출·관계 저장·analyzing 전환·명시적 complete는 -84 [기본 분석 실행기](JOB_EXECUTOR.md)가 이 단계를 호출해 수행한다. 실행기를 주입하지 않은 `executor=None`는 queued/awaiting_executor로 대기한다. 파일 단계만 실행한 executor가 반환하면 기존 생명주기 규칙대로 EXECUTOR_INCOMPLETE이며 성공 처리하지 않는다.

## 선택·저장 규칙

| 호출 | 처리 |
| --- | --- |
| process_files() | 대상 날짜와 다음 날의 공정 파일을 선택. 대상 날짜에 공정 파일이 없으면 NO_PROCESS_FILES. full은 공정 파일의 INFO 등 전체 이벤트를 보존하고 process_index는 공정 이벤트만 저장. 읽기 통계는 두 모드 모두 파일 전체 DATA 값 |
| read_window(start, end) | full 모드·공정 단계 이후만 허용. DATA files_in_range의 현지 시각·양끝 포함 파일 선택. 시간별 파일·날짜별 Alarm·종류 미상 파일을 원래 규칙대로 선택. 파일 내용 자체를 시각으로 잘라 버리지 않음 |
| seal_catalog(start, end) | full의 모든 파일 선택 후 멤버십만 고정. 실제 관측한 양끝 또는 각각 null을 저장하며 선택 범위를 관측 시각으로 대신 쓰지 않음. pending 파일이 있으면 거부 |

현재 범위는 **대상 날짜부터 다음 날까지**다. 역전·잘못된 시각·시간대가 붙은 시각·범위 밖 입력은 INVALID_OBSERVATION_RANGE로 거부한다. 더 긴 공정을 지원하려면 -180 연동에서 이 정책과 검증을 명시적으로 확장해야 한다. 다음 날 첫 Run 이후의 실행 제외·실행별 이벤트 귀속은 BE 2 책임이며 이 단계가 실행 목록을 만들지 않는다.

같은 job의 `(source_root, source_file)`은 한 번만 파싱한다. 겹친 범위나 full 단계 재진입은 확정된 DB 파일 메타데이터를 재사용한다. 재사용 전 log_type·size·mtime이 다르면 SOURCE_CHANGED, pending이면 FILE_ALREADY_INGESTING으로 거부한다. 새 job은 파일을 처음부터 다시 읽으며 이전 job의 FileState를 재사용하지 않는다. 동시에 같은 job의 코디네이터 두 개를 소유할 수 없다(FILE_STAGE_IN_USE). 내용 해시는 추가하지 않으므로 크기·mtime이 같은 교체까지 탐지한다고 주장하지 않는다.

## 실패·Alarm·취소

필수 파일의 파싱 실패는 REQUIRED_FILE_FAILED로 상위 실행기에 전파한다. 이미 커밋한 다른 파일/배치는 보존하며 기존 JobService가 실패·취소 상태를 확정한다. 종류 미상 파일도 실패 메타데이터와 진단을 남긴다. 절대 경로나 원시 작업자 예외를 공개 진단에 넣지 않는다.

Alarm 접근/파일 부족/파싱 실패는 접수한 `allow_alarm_unavailable`가 있을 때만 계속할 수 있다. `FileStageResult.alarm_files_ready`는 **요청한 날짜들의 파일이 있고 파싱됐는지**만 나타낸다. false는 미관측이며, true도 BE 2의 `alarm_observed`나 알람 0건의 증거가 아니다. Alarm의 PM은 DATA가 고정된 별칭으로 판별하고 source_root/source_file은 원형대로 저장한다.

취소 신호는 metadata 프로세스와 DATA `parse_files(cancel_event=...)`에 전달한다. DATA는 취소를 확인해 소유 작업자를 정리하고, 진행 중 thread의 next()를 회수한 후 generator를 닫는다. 사용자 취소 직후 앱 종료가 겹쳐도 실행 중 generator를 먼저 닫지 않는다. 다른 실행기나 UI의 카탈로그 작업자를 함께 취소하지 않는다. 이미 진행 중인 대형 pipe 수신/역직렬화·네트워크 파일 I/O의 취소 지연 상한은 별도 목표 PC 검증이 필요하다.

## 결과·계측·검증

`FileStageResult`에는 선택 file_ids·재사용/실패 파일 수·종류 미상 `(root,file)` 목록·Alarm 파일 준비 여부·catalog_seconds·기존 저장 metrics가 있다. catalog_seconds는 해당 코디네이터의 누적 벽시계 시간(체크포인트·IPC·검증·진단 포함)이며 순수 디스크 시간은 아니다. metrics는 이번 호출의 새 파일 저장분이며 재사용만 하면 events=0이다. 직렬화·writer 대기·SQL과 DB/WAL/SHM 크기의 뜻은 [EventIngest](EVENT_INGEST.md#계측-해석)를 따른다.

`test_file_pipeline.py`는 실제 metadata/DATA 자식 프로세스·합성 로그·HTTP·SQLite로 다음을 검증한다: 소수 초/행/파일 근거, full 원문 필드, index 필터와 전체 통계, 범위 중복 방지, snapshot 유지, 미상 파일, Alarm 명시 수락과 다음 날 누락, 필수 실패의 부분 보존, 실제 파싱 중 취소·앱 종료·소유 자식 정리. 실행 복원·사건/정상 비교·BE 2 DTO/segment 연결과 실제 하루치 RSS·저장/완료 시간은 완료 범위에 넣지 않는다.

-255 당시 로컬 전체 백엔드: 1,170개 통과·slow 1개 제외, 기존 실행 조회 1개가 테스트 설정 파일 준비(SETTINGS_WRITE_FAILED)에서 오류. 해당 실행 조회/설정/프로파일 156개와 최종 파일 실행/저장 45개를 별도로 재검증했다. API 계약 검사·Windows 번들 회귀 8개도 통과했다. 실제 설비 PC 하루치와 BE 2 계산 연결은 대기다.

-255 최종 MR CI #259288(커밋 57dcfc7c)은 backend 1,172개 통과·1개 OS 검사 건너뜀·실패/오류 0개 및 계약/FE/보안/Windows 번들 성공을 확인했다. 이 수치는 -199 문서 대조에서 새 전체 테스트를 실행한 결과가 아니다.
