# BE 구현 현황과 남은 작업

2026-11-09 로컬 후속(-486 반영): BE parse_status 전달·실행/구조 사건의 미해석 범위 보존, 제한된 Toby 탐색과 부분 응답 및 FE 경고를 구현했다. 승인 통계를 유지하며 공개 API result_quality를 갱신했다. 기존30개 Jira 집계·dev 병합 상태를 바꾸지 않는다. [검증·한계](TOBY_PARTIAL_RESULTS_2026-11-09.md)를 따른다.

> 2026-11-09 KST · 선택 편차 설명 로컬 보완(-486 반영): `toby.selected_observation`으로 BE 계산값·집계 단위·근거와 AI의 항목별 설명을 분리해 API/FE에 전달한다. 다른 ERROR가 선택 편차를 대체하지 않도록 수치 사실을 고정하고, 원인이 불명확해도 편차는 표시한다. 계산 기준/사건 생성/DB DDL은 변경하지 않았다. Git/Jira 완료 상태·다른 담당자·BE30개 집계는 바꾸지 않으며 실제 사내 모델 성능 검증은 남는다. [결과와 보수적 판단 한계](TOBY_DEVIATION_EXPLANATION_2026-11-09.md)를 따른다.

> 2026-11-09 KST 후속 로컬 변경(-486 반영): Toby 기본10라운드·전체600초·요청별30,000토큰, worker의 인증/접속/토큰/저장 오류 코드 보존, 승인 정상 통계와 삭제 가능한 원문 표본 분리, 대형 작업의 사건 범위 조회, 최종 저장/FE 상태 조회 재시도를 구현했다. 상위 Process만 미종료일 때 마지막 원문을 보호하며 통계 사건의 실행 관측 범위를 보완했다. 격리된 공개 API→GPT-4o→검증/저장/원문 조회를22회 분석 요청으로 반복(총82회 모델 요청)했고 중간1회 실패를 수정 후 재검증했다. [연동 결과와 남은 한계](TOBY_INTEGRATION_RESULTS_2026-11-09.md)를 따른다. 실제 사내 모델·제품 화면 검증 및 Git/Jira 변경은 수행하지 않았고 다른 담당자 상태/기존 BE30개 집계를 바꾸지 않았다.

> 2026-11-09 KST · AI 사건 연결 로컬 수정(-486 반영): Toby 입력 생성에서 BE가 저장한 수행 시간·파라미터·구조 규칙의 사건 종류/원문/정상 기준을 검증해 직접 전달한다. BE 사건 생성·DB/API 응답 계약과 기존 30개 이슈 집계는 변경하지 않았다. 재분석용 `TobyPlan`의 입력·프롬프트 버전만 갱신했고, 실제 사내 LLM 재호출·제품 화면 확인은 남아 있다. [Toby 계약](TOBY_ANALYSIS_API.md#2026-11-09-로컬-수정-백엔드-계산구조-사건-연결)을 따른다.

> 2026-11-09 KST · FE -476(하수연, 기준 origin/dev `57d4abfd`, 로컬 구현·검증, MR·dev 병합 전): 수동 프로파일 생성·초안 교체의 422 오류에 모델 필드 위치와 고정 안내를 제공한다. Pydantic 입력·메시지·컨텍스트와 임의 키는 공개하지 않는다. 기존 details DTO만 사용하며 판정·저장·DB·계약은 변경하지 않는다. 프로파일·공통 API 61개 통과(slow 21개 제외), 실제 Electron 합성 저장 검사 통과. 기존 담당자의 완료 집계·병합 상태는 바꾸지 않는다. [프로파일 API](PROFILES_API.md#수동-입력-오류-위치--476)

> -473 최초 진입 보완(2026-11-09): 동시 목록·요약 스캔이 요약의 2초 예산을 소모하는 것을 계측했다. 목록을 먼저 표시한 뒤 요약을 조회하고, 목록 오류와 무관하게 요약은 읽으며 종료된 초기화는 후속 요청을 보내지 않도록 했다. 관련 FE 모델 60개·빌드·대용량 Electron 최초 진입의 요약/목록/필터/비교가 재시도 없이 통과했다. API·DB·조회 예산 변경 없음. 기능 브랜치 검증 완료·dev 미병합이며 최초 보고자 DB/설치본/목표 PC 직접 검증은 별도다.

> 2026-11-09 KST · -473(이어진, 3포인트, 기준 origin/dev `eb676108`, Jira 진행 중·로컬 구현/검증): 실제 규모 공정 목록 503의 병목을 `ExecutionService._candidate_counts`의 전체 자손 펼치기로 확인했다. 같은 작업의 사건 소유 실행에서 부모를 추적해 공정별 사건 수를 계산하며 API·DB·2초/1MiB 예산은 유지한다. 이전 합성 하루 558,752실행·2,048,906이벤트 DB에서 기본/20건/레시피 목록이 503→200(0.16~0.21초), 독립 집계·커서·근거 대조가 통과했다. 공정/사건78개·결과/비교48개(slow 포함)·계약15개 통과. 현재 생성기·기본 v8 실행기의 새 177.1MB/2,230파일 분석도 427초에 완료했으며 목록 0.17~0.19초·모듈 비교 2그룹/24셀·독립 집계·격리 Electron의 결과/선택기/필터/비교 화면을 확인했다. 새 결과는 공정42개/레시피8개이므로 최초 보고자 DB44개/11개 및 설치본·목표 PC 직접 검증과 구분한다. 기존 30개 분모 밖의 신규 Bug 1건이며 다른 담당자·집계는 변경하지 않는다. 기능 브랜치 검증 완료·dev 미병합. [공정 조회](EXECUTIONS_API.md#대용량-공정-목록의-사건-수-집계--s15p31b107-473)

> 2026-11-09 KST · -471 정상 기준 삭제(강현지, 기준 origin/dev `c7680fd9`, 로컬 검증·MR 검토 대기): `deleteBaseline`(DELETE /api/normal-baselines/{baseline_id}, 204)을 추가했다(계약 변경, 공개 작업 49개). 아무 분석도 고르지 않은 기준과 그 학습 표본 행만 지우고 학습 분석은 남긴다. 이 기준을 고른 분석이나 모듈 기본 정상 기준 지정이 있으면 409 `BASELINE_IN_USE`(이유별 건수). 새 분석 ③ 기준 목록에 삭제 버튼·확인 대화상자를 붙였다. [정상 기준 API](BASELINES_API.md)

> 2026-11-09 KST · -233(금준영, 기준 origin/dev `20de5b0f`, 로컬 검증·MR 검토 대기): 공정 ID 조립(`execution_repository.PROCESS_KEY_PREFIX`)이 `@` 뒤 12자리와 14자리를 모두 받는다(DATA 기본 프로파일 v8과 같게). 앱 시작 때 -348 규칙으로 `기본-v8`이 더해진다. 계약 변경 없음.

> 2026-11-06 KST · -367(이어진, 시작 기준 9104a65c, MR 전 origin/dev e7291fba 통합): Policy의 `ai_enabled`와 프로파일 생성·사건 해석의 AI_DISABLED 차단을 제거했다. 기존 boolean 필드는 설정/snapshot 읽기에서 버리며 새 API/저장에서는 제외한다. 접속 제공자가 있으면 명시적 요청에 사용하고 없으면 AI_UNAVAILABLE이다. SQLite DDL·원문·기존 이력은 변경하지 않는다. 통합 검증: FE 모델391개·브리지23개·관련 BE273개·프로파일/사건 Electron 팝업·빌드/API 계약 통과. 별도 Toby 진행률 검사1건은 수정 전 HEAD의 격리 사본에서도 동일하게 실패한 기존 문제이며 MR에 제한으로 명시한다. 기능 브랜치 검증 완료·dev 미병합이며 실제 외부 모델 검증은 별도다. 기존 BE30개 분모/집계와 다른 담당자 상태는 변경하지 않는다. [설정 계약](SETTINGS_API.md#-367-접속-설정으로-ai-사용-판단)·[화면 검증](AI_CONNECTION_SETTINGS.md#새-분석에서-바로-설정하기--367)

> 2026-11-06 KST · -372 정상 기준 학습 표본 분석 삭제(금준영, 기준 origin/dev `22ddf652`, 로컬 검증·MR 검토 대기): 이어진 -86 이력 삭제 보호와 -81 정상 기준 읽기를 11-06 금준영 결정으로 바꿨다. `deleteJob`에 `detach_baselines`(기본 false)를 더했다(계약 변경). 값이 없으면 다른 사유를 먼저 보고 정상 기준 참조만 남을 때 409 `baseline_sample`과 기준 목록(details `field=baseline`, JSON)을 준다. 값이 있으면 같은 트랜잭션에서 그 작업의 baseline_execution 행만 지우고 삭제한다. 기준은 불변 그대로이며 비교·편차 사건은 저장 통계로 계속 동작한다. 기준 상세·목록·AI 근거는 metrics가 인용하지만 저장 작업에 없는 job_id를 삭제된 표본으로 보고 `deleted_sample_jobs`를 주며 그 원문 인용만 뺀다. 다른 작업 AI 입력이 기준 표본으로만 인용한 것은 막지 않는다. 자동 보관 정리는 그대로 표본 분석을 건너뛴다. DB 구조 변경 없음. [이력 API](HISTORY_API.md#정상-기준-학습-표본-분석-삭제-372)

> 2026-11-06 KST · -337 Function → Step 연결(금준영, 기준 origin/dev `f36425f1`, 로컬 검증·MR 검토 대기): 강현지 담당이던 -337을 11-06 금준영 결정으로 가져왔다. 같은 PM sequence 로그 한 파일의 기록 순서로 Function을 Step의 자식으로 잇는다(`hierarchy._step_functions`, Step 줄 뒤·다음 경계 전 Run, 다음 Step·공정 Run 전 End). 시각은 쓰지 않고 원본과 1:1인 sequence 사본만 근거로 쓴다. Function 행 metrics에 `parent_method=sequence_order`·`parent_evidence_event_ids`. 실행 행은 부모 먼저 내보낸다(교차 파일 부모의 FK). 사건(-77 규칙 변경): 중단 공정은 Step 자식 ABORTED Function을 합치고, 정상 종료한 Step 자식 Function의 줄은 중단 근거에 넣지 않으며, Step 아래 Function 사건은 tier 1(반복 묶음 제외). 공정 타임라인(-74)·후보 수(-336)·웨이퍼 타일(D04)은 기존 재귀 조회로 따라온다. 팀 로그 10-06 RS0 핵심 오류가 공정 사건 근거에 들어가고(0/1→1/1), 10-07~10-10 사건 수는 같다. 멘토 더미 error 세트 function_aborted 80→79. D01·D02 문서 변경이라 BE 2 강현지·이어진 확인 필요. 다른 담당 영역 상태는 바꾸지 않았다.
> 2026-11-06 KST · -305 후속(실제 GPT-4o 합성 검증): 0번 팀 형식 로그의 AI 생성 첫 요청에서 공정 파일 밖 `Retry SUCCESS.`가 공정 결과로 잘못 남아 표본 검증에 실패했다. 원문·파일 소속을 확인하는 서버 교정 조건을 보완한 뒤 같은 PM1 선택 372파일·10,518줄의 전체 기간 시험 파싱이 HTTP 201/미파싱 0으로 통과했다. 예전 RM_001 208파일·66,365줄도 HTTP 201로 통과했다. 두 성공 모두 전체 기간 자동 수정 0회였으므로 새 범위 지정 재시도의 실제 LLM 효과는 별도 검증 대상이다. 기존 담당·완료 집계는 변경하지 않는다.

> 2026-11-06 KST · -305 후속(로컬 기능 브랜치 검증): AI 프로파일의 전체 기간 실패를 회차별 건수·원문 ID로 내부 성공 기록과 요청 ID별 실패 진단에 보존한다. 재시도는 실패 로그 종류의 실패 규칙만 범위 지정 패치로 수정하며 통과한 종류·규칙을 유지한다. 합성 회귀 검증을 마쳤고 실제 사내 모델 재시험과 `dev` 병합은 별개다. 기존 작업표의 담당·완료 집계는 변경하지 않는다.

> 2026-11-06 KST · -305 후속(기능 브랜치 검증 완료, `dev` 병합 확인 전): AI 생성 프로파일은 전체 기간 시험 파싱에서 새로 발견한 실패 원문을 다음 제안에 전달해 최대 5회 수정한다. 제안 조회에는 실패 종류·재시도 차수·진행 단계를, 활성 Toby 분석 조회에는 입력 구성·탐색 라운드·판단·근거 검증 단계를 표시한다. `alarm_act` 원문의 `Warning` 때문에 사건 종류가 낮아지지 않게 보존한다. 공정 조회는 개별 `pj`/`job_time` 속성이 없을 때 검증된 `recipe_reference_prefix` 토큰에서 구분 ID를 복원한다. 최신 로컬 작업의 공정 시작 43/43건에서 ID를 확인했고 실행 API 회귀 44건을 통과했다. 실제 사내 LLM·설비 검증과 기존 BE 계획 집계·다른 담당자 상태는 변경하지 않는다.

> 2026-11-06 KST · -305 후속(기능 브랜치 검증 완료): AI 생성 프로파일의 전체 기간 시험 파싱과 승인 차단을 추가했다. 전체 파일 파싱·실행 짝·PROC 메타데이터 누락을 공개 `full_trial`로 표시하고, 파일/설정 서명을 승인 직전 재확인한다. 멘토 더미 형식의 슬롯은 기본 프로파일과 같은 원문에서 확인될 때만 캡처한다. Toby의 `missing_end` 입력은 같은 실행으로 유일하게 연결되면 `END_NOT_RECORDED`를 보존한다. 합성 PM1 389파일 시험 파싱과 관련 회귀 테스트를 수행했으며 실제 설비 로그 성능은 미확인이다.

> 2026-11-06 KST · -349(금준영, 기준 origin/dev `51eb1007`, 로컬 검증·MR 검토 대기(!311)): 프로파일 삭제 `deleteProfile`(DELETE /api/profiles/detail, If-Match, 204)을 추가했다(계약 변경, 공개 작업 47개). 분석·정상 기준·모듈 기본값이 쓰거나 최신 앱 기본 프로파일이면 409 `PROFILE_IN_USE`와 이유별 건수로 거부하고 프로파일 행만 지운다. DB 구조 변경 없음. 다른 담당자 기록과 상태는 변경하지 않는다.

> 2026-11-06 KST · -351 설정 API 마지막 PM 삭제 허용(금준영, 기준 origin/dev `4938d321`, dev 병합(!316)): 이어진의 -67이 막던 '등록 뒤 마지막 PM 삭제 → 409 RESOURCE_IN_USE' 규칙을 11-06 금준영 요청으로 풀었다. 모듈이 있던 설정도 빈 목록으로 저장한다(`default_module_id`는 null, 지운 모듈을 가리키면 기존 422). 다른 검증은 그대로이며 FE 모듈·경로 관리 정리와 같은 MR이다. [설정 API](SETTINGS_API.md)

> 2026-11-06 KST · -348(금준영, 기준 origin/dev `86bc5f6`, dev 병합(!308)): 앱 기본 프로파일을 빈 저장소일 때만 넣던 -310을 바꿔, 실행 때 `dummy_etch.json`의 지금 버전이 없으면 '기본-vN'을 넣는다(다른 프로파일이 있어도, 기존 행은 고치지 않음). 목록 요약에 `builtin`(latest·previous·null) 필드 추가(계약 변경). 다른 담당자 기록과 상태는 변경하지 않는다.

> 2026-11-06 KST · FE -338(하수연, 기준 origin/dev `edac1667`, 로컬 구현·검증, 리뷰·dev 병합 전): 타임라인 원문 팝업의 양방향 스크롤을 위해 기존 getSource에 선택 커서 입력과 before_cursor/after_cursor 응답을 더했다. 최초 앞뒤 15행, 추가 페이지 15행, 서버 서명·작업/이벤트/파일 snapshot 결합·10분 만료이며 기존 경로/수정 확인·저장 EOF·1MiB 예산을 유지한다. 새 라우트·DB 변경 없음. 격리 원문 API 45개와 API 계약, FE 20개·Electron 양방향 스크롤 검증 통과. 실제 설비/패키징 검증은 별도다. [원문 API](SOURCE_API.md)·[팝업](TIMELINE_EVIDENCE_POPUP.md). 기존 BE 30개 집계와 다른 담당자 상태는 바꾸지 않는다.

> 2026-11-06 KST · -345 공정별 사건 후보 수·알람 수 집계 제거(강현지, 기준 origin/dev `e322523`, 로컬 검증·dev 미병합): -336이 실행 목록·상세의 process 행 `metrics`에 더하던 `candidate_count`·`alarm_count` 조회 계산을 뺐다. FE 목록의 후보·알람 열을 -343에서 빼 쓰는 곳이 없고, 목록 조회마다 사건 조상·알람 범위 조회가 돌았기 때문. 저장 구조·요약 API·웨이퍼 타일은 변경 없음.

> 2026-11-06 KST · -330(금준영, 기준 origin/dev `2e41830`, 로컬 검증·dev 미병합): 작업 요약(`GET /jobs/{job_id}/summary`)의 alarm_histogram·first_ts·last_ts를 분석 범위 끝(`config.observation_end`)까지만 센다. 자정을 넘는 공정 때문에 읽은 다음 날 알람이 그날 알람 구간에 보이던 문제(팀 로그 10-06 PM1에 10-07 알람 5건). 실행기의 범위 밖 제외(late)와 같은 기준이며 저장 형식·API 계약 변경 없음. 다른 담당자 기록과 상태는 변경하지 않는다.

> 2026-11-06 KST · -323(금준영, 기준 origin/dev `110ae09`, 로컬 검증·dev 미병합): 그 구간에서 같은 키의 첫 공정 Run보다 앞에 나온 공정 End를 짝 맞춤이 `leading`으로 표시하고(실행 metrics `before_first_run`), 사건 후보는 이 orphan_end를 구조 이상으로 만들지 않는다. 하루 끝의 range_cut과 같은 관측 한계 규칙이다. pairing_status·저장 형식·API 계약 변경 없음. 다른 담당자 기록과 상태는 변경하지 않는다.

> 2026-11-06 KST · -318 공정 분석 결과(금준영, 기준 origin/dev `110ae09`, 로컬 검증·dev 미병합): 실행 속성 `process_key`(Run PROCESS 줄의 `LOT_PJ@시각`·`PJ@시각`)와 요약 `process_counts`(proc·post·orphan_end)를 더했다(계약 필드 추가). 저장 형식·DB는 바꾸지 않는다. 다른 담당자 기록과 상태는 변경하지 않는다.

> 2026-11-05 KST · -310(금준영, 기준 origin/dev `078a440`, 로컬 검증·dev 미병합): `LocalConfig.default_profile`(앱 `python -m api`·미리보기 서버만 켬)이면 실행 시 프로파일 저장소가 비어 있을 때만 기본 프로파일 `기본-v8`(dummy_etch.json, 승인)을 넣는다. 기존 프로파일·데이터는 건드리지 않는다. 미리보기 시드의 프로파일 등록은 지웠다. API 계약 변경 없음. 다른 담당자 기록과 상태는 변경하지 않는다.

> 2026-11-05 KST · -234 알람 경로 PM별(금준영, 기준 origin/dev `c250cf0`): 설정 `ModuleConfig.alarm_root`(선택, 없으면 설비별 `alarm_roots`)를 더하고 카탈로그·분석 실행 범위·프로파일 검증이 같은 규칙을 쓴다. 기존 설정·DB는 그대로 열린다. dev 병합(!272). 다른 담당자 상태는 변경하지 않는다.

> 2026-11-05 KST · -307 패치 비교(금준영, 기준 origin/dev `7b526a2`): 사건·알람·WARN/ERROR를 고른 공정의 Run~End 안만 세고, 행마다 나타난 공정 수(`before_seen`·`after_seen`)를 더했다(계약 필드 추가). 생성기 패치 차이를 공정 안으로 옮기고 팀 로그를 다시 만들었다. dev 병합(!267). 아래 다른 담당자 기록과 상태는 변경하지 않는다.

## 2026-11-05 -305 프로파일 생성 안정화 (기능 브랜치 검증 기록)

- 기준 origin/dev `94188a3`, `feat/S15P31B107-305-profile-generation-reliability`. 파일명 경로/부분·누락 소속 캡처를 원문 근거로 보정하고, 세부 검증 코드를 기존 ErrorResponse에 추가한다. 요청 ID별 공개 진단만 로컬 최대100건 저장한다.
- 표본 계약20→500파일, 파일4MiB/전체16MiB 사전 검사 및 기존 토큰·시간 예산 유지. FE 자동 선택은 기존 카탈로그 API를 사용하고 AI 생성·승인을 자동 실행하지 않는다. 새 라우트·DB 스키마·Toby 사건 판단 변경은 없다.
- 실제 GPT-4o: 원래 선택3파일111줄과 공정 포함4파일594줄 제안201, 전체108파일 제안201/54.66초. 108파일4,618줄 전체 DATA 파싱과 원문에 명시된 하위 모듈1,704개·함수1,424개 비교에서 불일치0. 생성 성공이 모든 파라미터 의미·실제 설비 호환성을 보장하지는 않는다. [결과와 제한](PROFILE_STAGED_RESULTS.md#프로파일-생성-거부와-표본-선택-개선).
- 아래 기존 BE 작업 집계·타 담당자 상태는 변경하지 않았다. Jira 및 MR 완료는 실제 병합 확인 전까지 완료로 표시하지 않는다.

> 2026-11-05 KST · -304 작업 기준 origin/dev `94188a38`. 설정 API의 일반 설비 로그 기본값·선택 마스킹과 FE 전체 입력 정리는 로컬 구현·검증 완료이며 dev 미병합·설치본 미배포이며 dev 대상 MR로 검토한다. 기존 BE 30개 분모/집계와 다른 담당자의 완료 상태는 변경하지 않는다.

## -304 설비 로그 기본값과 선택 마스킹

- 새 모듈/알람의 RootConfig 기본값은 `source_type=REAL`, `masking_scope=""`다. 생략과 빈 설명을 허용한다. FE 전체의 출처 선택·필수 검증을 제거한다. 모듈 추가의 날짜 찾기·탐색 정보·경로 직접 입력·마스킹 입력을 제거하고 폴더에서 확인한 후보만 등록한다. 이 UI 정리에 추가 BE/DATA 계약 변경은 없다.
- 기존 출처 값은 설정 로드/저장·작업 snapshot 호환을 위해 보존하며 과거 이력을 다시 분류하지 않는다. SQLite DDL·DB v3·기존 DB 보존 정책은 변경하지 않는다. -304는 FE 주 작업에 필요한 BE 설정 계약 정리이며 기존 BE 30개 계획 분모 밖이다.
- API 계약/생성 타입과 [설정 API](SETTINGS_API.md)·[설정 FE](SETTINGS_FRONTEND_INTEGRATION.md)를 함께 갱신한다. 검증은 격리 합성 로그/새 userData로 수행하고 실제 사용자 DB·키는 사용하지 않는다. 실제 설치본/설비 로그·외부 모델 검증은 별도다.
- 담당 FE 하수연, Jira [S15P31B107-304](https://ssafy.atlassian.net/browse/S15P31B107-304) 진행 중. 설정·카탈로그 167개, API 계약, FE 모델333개/브리지 단위, 실제 Electron 설정/탐색/카탈로그 smoke와 네이티브 화면 확인을 통과했다. 상세 조건·결과는 [설정 FE의 -304 검증](SETTINGS_FRONTEND_INTEGRATION.md#-304-최종-모듈-추가-화면-2026-11-05)을 따른다.


> 2026-11-05 KST 후속 기준 dev `5edb881`: -165 MR !255는 병합 완료다. -301 알람 프로파일 원문 보존은 별도 브랜치에서 로컬 구현·검증했고 미병합 상태다. 기존 BE 30개 집계와 다른 담당자 Jira 상태는 변경하지 않는다. 아래 -165 진행 기록은 당시 이력이다.

## -301 알람 원문 보존 및 파일명 일반화 (로컬 검증 완료·병합 준비)

- 선택 PM과 다른 알람도 원문 태그를 보존하도록 헤더 보호·설정 검증과 v18 프롬프트를 보완했다. 원문 PM 치환·공정 연결·승인 API 계약 변경은 없다.
- 회귀117개 및 실제 GPT-4o 공개 API 생성580/580·대표 검증434/434·Alarm 필드17/17을 확인했다. 실험 DB 승인만 수행했다.
- v18에서329파일 중300파일을 인식하지 못한 문제는 v19의 원문 근거 기반 파일명 날짜·시간·소속 번호 일반화로 보완했다. 다른 로그 종류와의 충돌을 거부하고 공정 파일의 시간 변경도 보존한다. 본문 규칙 고정 재생과 새 GPT-4o 공개 API 생성 모두329/329파일14,647/14,647줄을 파싱했다. 새 생성27요청·52.89초, 관련 회귀184개 통과. [조건·검증·한계](PROFILE_STAGED_RESULTS.md#파일명-가변부와-공정-파일-일반화).
- Jira -301은 AI 정의찬 담당·3포인트 초안·백로그·기한 없음이다. 사용자의 커밋·푸시·dev 병합 요청으로 MR 검증을 진행한다. 실제 병합과 Jira 자동 상태는 MR/개발 일지에 기록하며 미리 완료 처리하지 않는다.

> 2026-11-05 KST · 이번 통합 기준 origin/dev `3c43143` · -165 파싱–Toby 보완은 MR !255에서 검증 중이다. 기존 Jira 집계는 아래 조회 스냅샷이며 다른 담당자의 상태를 새로 확정하지 않았다.

## -165 파싱–Toby 연결 보완 (작업 브랜치)

- 후속 v17: 파일명과 본문 출처가 확인된 파일의 `submodule` 캡처 누락을 생성·검증 단계에서 보완한다. 같은 569줄의 실제 GPT-4o 전체 파이프라인 재실행에서 하위 부모 연결 35/35, 중복 Run 오탐 0건, 기존 공정/함수 ABORT 3건 유지, 원문 출처 2/2 일치를 확인했다. 관련 프로파일 검사 351개 통과. 새 승인 프로파일에 적용되며 기존 승인본을 자동 수정하지 않는다. [조건·결과·한계](PROFILE_STAGED_RESULTS.md#파일명-소속-추출-보완).
- 명시적 오류 표식을 본문 파싱 유형과 분리해 SUCCESS 실행의 미등록 오류도 검토 후보로 저장한다. ABORT 사건에 연결되는 표식은 관련 원문으로 보존한다.
- 시간/PM 미상 주변 행은 원문·물리적 파일 이웃을 별도 제공하고, 선택 기준점/시작 누락은 모델 호출 전 `AI_INPUT_INVALID`로 거부한다. 새 공개 품질 필드·계약·생성 FE 타입을 갱신했다. 화면 컴포넌트는 변경하지 않았다.
- 합성 8조건의 실제 API 작업을 완료했다. GPT-4o 분석 6건 완료(23회 요청), 필수 입력 실패 1건 명시적 거부(0회), 헤더 의미 미승인 1건 후보 미생성(0회). [범위·결과](PARSER_TOBY_FALLBACK.md).
- 기존 BE 30개 집계에는 추가하지 않는다. Jira -165는 진행 중이며 실제 설비·사내 모델 검증(-206)은 여전히 남는다. 로컬 검증과 dev 병합 완료를 구분한다.

병합 준비 시 팀원의 -230 기본 프로파일 v7(`attrs.src` 중복 저장 제거)과 -291 DATA 문서 정리가 dev에 반영된 것을 확인하고 충돌 없이 통합했다. 통합 후 소속/기본 프로파일/파싱–Toby 32개, Windows 번들 12개, API 계약 46동작·77긍정/56부정/5인라인 검사가 통과했다. 첫 MR CI270261도 성공했다(일반 BE1559통과·12skip, slow16통과, FE/API/키 검사/번들 통과). 이후 dev에 -295 작업 큐와 -298 패치 비교 보정(MR !254)이 추가돼 문서 상단 충돌을 양쪽 이력을 보존해 해결하고 재통합했다. Jira는 다른 연결 경로의 재조회로 -165 정의찬 담당·진행 중을 확인했다. 최종 통합 CI·병합·자동 상태 전환 결과는 MR과 개발 일지에서 확인한다.

이전 스냅샷: origin/dev `5b66c36f`에서 -292 MR !249 dev 병합·Jira 해야 할 일, -294 MR !250 검토 대기로 기록돼 있었다. 이번 변경에서 다른 담당자의 Jira 상태를 갱신하지 않았다.

## 이 작업표의 사용·갱신 규칙

2026-11-04 MR !231 병합 전 CI 보완: 첫 파이프라인의 BE/BE-slow는 `backend`에서 pytest 실행 시 형제 `ai` 패키지를 찾지 못해 수집 단계에서 실패했다. pytest의 검색 경로에 저장소 루트를 추가하고 Toby 변경도 BE·번들 CI를 실행하도록 연결했다. 제품 기동/LLM 판단 로직은 변경하지 않았으며, 재검증 완료 여부는 MR 파이프라인과 개발 일지에 기록한다.

BE 코드·테스트·설정·API·저장 구조·관련 문서를 바꾸기 전에 이 표의 담당·범위·선행 조건을 최신 Jira/dev와 대조한다. 작업 결과가 구현 범위·상태·의존성·다음 순서를 바꾸면 같은 커밋/MR에서 기준일·관련 표·집계를 갱신한다. [AGENTS.md](../AGENTS.md), [백엔드 실행 안내](BACKEND_SETUP.md), [Jira 컨벤션](JIRA_CONVENTION.md)을 따른다.

Jira 완료, dev 병합, MR 검토 대기, 실제 외부 연동/목표 PC 검증은 서로 다른 상태다. 아래 완료 표시는 해당 이슈의 범위에 한하며 제품 전체 분석·AI 품질·배포 검증 완료를 뜻하지 않는다. 다른 담당자의 확인되지 않은 작업을 완료 처리하지 않는다.

## 집계 기준과 현재 수치

- 2026-11-09 추가: -473은 기존 계획 30개 분모 밖의 신규 Bug 1건(이어진·3포인트·진행 중)이다. 아래 기존 계획 집계와 구분하며 로컬 수정·검증을 dev 병합 완료로 세지 않는다.

기존 **labels=be-implementation인 Task/Bug 30개**를 분모로 고정한다. 이 목록에는 도메인 판정 기준 -22가 포함된다. 별도 설계 -53/-54, 인프라·자동화, 이후 추가 업무는 이 분모에 더하지 않는다. [계획 Jira 조회](https://ssafy.atlassian.net/issues/?jql=project%20%3D%20S15P31B107%20AND%20labels%20%3D%20be-implementation%20AND%20issuetype%20in%20%28Task%2C%20Bug%29%20ORDER%20BY%20key)는 현재값이며 이 문서는 위 기준일의 snapshot이다.

| 현재 담당 | 계획 | Jira 완료·dev 반영 | 진행 중 | 해야 할 일 / 검토·병합 대기 |
| --- | ---: | ---: | ---: | ---: |
| 이어진 | 21 | 21 | 0 | 0 |
| 강현지 | 9 | 8 | 1 (-89) | 0 |
| 합계 | 30 | 29 | 1 | 0 |

- 현재 Jira 담당자를 기준으로 -84와 -89 모두 강현지에게 이관됐다. 이전 표의 이어진 22개·강현지 8개는 -89 이관 전 집계였다.
- 29/30은 **Jira 작업 범위의 완료 수**다. 이 중 -70/-79/-85/-88은 기반 구현 후 아래의 품질·사내 모델·설치본 검증 경계가 남아 있다. 기존 분류의 25개와 이 4개를 합친 29개이며 새로 외부 검증을 완료했다는 뜻이 아니다.
- 완료 비율은 이어진 21/21, 강현지 8/9, 합계 29/30이다. 코드량·제품 완성도·AI 정확도·목표 PC 통과율로 해석하지 않는다.
- -63 Epic과 새 문서 Task -292는 이 30개 분모에 포함하지 않는다. 검토 직전 -63 하위 39개는 모두 Jira 완료였고, -292 추가 후 하위는 40개(완료 39·해야 할 일 1)다.

## 기존 계획의 완료 범위

아래 25개와 다음 절의 기반 4개를 합쳐 29개가 Jira 완료·dev 반영 상태다. 이전 문서의 미병합/선행 대기 표시는 이 표로 대체한다. 상세 구현과 당시 검증 수치는 각 기능 문서 및 git 이력을 따른다.

| Jira | 담당 | dev에 반영된 결과·후속 경계 |
| --- | --- | --- |
| -22 | 이어진 | 실행 상태·탐지 수치·코드/AI 책임 기준. dev 5e0ad42, 실제 엔진 완료와 구분 |
| -25 | 이어진 | 로컬 FastAPI·세션/Host/Origin·health·공통 오류·프로세스 실행 기반 |
| -65 | 이어진 | DATA DTO·unknown_files·계약/예시·회귀 검사 |
| -66 | 이어진 | SQLite 생성/버전·FK/WAL·FULL·단일 writer·짧은 reader·원자적 트랜잭션 |
| -67 | 이어진 | [설정 API](SETTINGS_API.md), ETag·원자적 교체·기본 참조/경로·접수 snapshot |
| -68 | 이어진 | [카탈로그 API](CATALOG_API.md), metadata worker·snapshot 커서·취소 |
| -69 | 이어진 | [프로파일 API](PROFILES_API.md), 표본 검증·승인·불변 저장 |
| -71 | 이어진 | [작업 API](JOBS_API.md), 접수·진행률·취소·파일 상태·중단 복구. 앱 진입점 실행기 주입은 -84 |
| -73 | 이어진 | [실행 조회](EXECUTIONS_API.md), terminal 요약·관측 품질. 실제 -84 결과 조회 검증은 -227 |
| -74 | 이어진 | [타임라인 JSON](TIMELINE_API.md), 양방향 키셋·anchor·ERROR 이동·시각 미상 |
| -75 | 이어진 | [미니맵·CSV](TIMELINE_EXPORT_API.md), 필터 일치·조회 예산·writer lease·중단 정리 |
| -76 | 이어진 | [원문 API](SOURCE_API.md), 이벤트/관계·저장 크기 내 원문·변경/유실 구분 |
| -78 | 이어진 | [사건 조회](INCIDENTS_API.md), 저장 후보·검증된 AI 분류·사용자 판단·근거. 실제 후보 연결은 -192 |
| -81 | 이어진 | [정상 기준 API](BASELINES_API.md), 미리보기·버전/표본 관계·불변 상세·호환 목록. MR !153, dev 5e0a070 |
| -86 | 이어진 | [이력·보존](HISTORY_API.md), 참조 보호·원자적 삭제·terminal 보관. MR !127, dev f1c5723 |
| -87 | 이어진 | [Electron bridge](ELECTRON_BACKEND_BRIDGE.md), 기동/종료·연결 상태·고정 operationId. 현재 생성 bridge는 47개 동작(-82 · -83 · -187 비교 API, -349 deleteProfile 포함) |
| -90 | 이어진 | [사용자 판단](FEEDBACK_API.md), 확인/메모/분류 수정의 append 이력. dev 80d64b9·Jira 완료. FE 확인/관련 없음/메모는 -218 병합, 분류 수정 UI·실제 분석 검증은 후속 |
| -18 | 강현지 | analysis/ordering.py, 시각 비교·로그 흐름 구간·역전 진단. dev 1e9fe1a |
| -19 | 강현지 | analysis/pairing.py, Run–End·누락/중복/고아 End·경계·duration. MR !96, dev 24f0f68 |
| -72 | 강현지 | analysis/hierarchy.py, 계층·이벤트 귀속·sequence duplicate/call·메타데이터. MR !126, dev d3ad7a0. 후속 확정 기준에 따라 PROC마다 wafer_run_id, POST는 NULL·별도 공정 |
| -77 | 강현지 | analysis/incidents.py, 중단/ERROR/ACT~CLR 알람·구조적 이상·역할별 근거/metrics. MR !145, dev c61f34b |
| -84 | 강현지 | [기본 분석 실행기](JOB_EXECUTOR.md), MR !177·dev 1b0c084 병합·Jira 완료. 파일 단계→-180→실행/귀속/링크/사건/근거 저장·complete, 앱/미리보기 주입. 정상 기준 편차→사건 연결도 -182에서 병합 완료 |
| -80 | 강현지 | analysis/baseline.py, 항목 대응·Decimal 통계·표본 품질·수행 시간 비교. MR !146, dev f00b546. 편차→사건 연결도 -182에서 병합 완료 |
| -82 | 강현지 | [기준 대비 비교](BASELINES_API.md#기준-대비-비교-82) `POST /api/normal-baselines/{baseline_id}/compare`. -80 `compare()`·-81 표본 범위 검사 재사용, σ=0·미대응·범위 불일치는 null+reason. MR !212, dev 3a149f4 병합·Jira 완료. |
| -83 | 강현지 | [모듈 비교](BASELINES_API.md#모듈-비교-83-공정-선택--279) `POST /api/comparisons/modules`. 2~6 공정군·중앙값/첫 그룹 기준·5/10% 색·top 4, 결측은 0이 아니라 null+reason. MR !213, dev 4281ed7 병합·Jira 완료. |

## 기반 병합 후 외부 연결·제품 검증 대기

| Jira | dev에 반영된 기반 | 남은 검증 |
| --- | --- | --- |
| -70 | [AI 프로파일 제안](PROFILE_PROPOSALS_API.md), 표본→제공자→DATA 검증→미승인 프로파일 저장.-202 [MR !246](https://lab.ssafy.com/s15-final/S15P31B107/-/merge_requests/246)·dev `9bc183e1` 병합·Jira 완료 | 실제 GPT-4o 생성 후 합성 4세트 원본 569/569·116/116·258/258·493/493 검사 통과 기록. 의미 정확도·다른 형식·실설비·최신 설치본은 별도. [실패와 최종 범위](PROFILE_STAGED_RESULTS.md). 설정/provider 없음은 503 |
| -79 | [요청형 AI 관리](ANALYSES_API.md), 접수/이력·중복 방지·취소·timeout/복구. -193 설정·-203 Toby provider 연결도 dev 병합·Jira 완료 | [동일 입력 5건 대조](TOBY_PAIRED_PIPELINE_RESULTS.md)에서 실제 API 완료·인용/역할/출처 검증 5/5. 실제 사내 모델·설치본·최종 품질 검증은 별도. 접속 설정 없음/비활성은 503 |
| -85 | [근거·검증](EVIDENCE_PIPELINE.md), evidence-v1 토큰 예산·인용·수치/상태·의미 검토 포트. -203의 toby-v1 검증도 병합 | Toby는 schema/citations/roles/sources 검증이며 numbers/claims는 not_checked다. evidence-v1 의미 검토를 실행한 것으로 합치지 않는다. 실제 사내 모델 tokenizer·오류 선별/설명 품질 평가는 후속 |
| -88 | [Windows 번들](WINDOWS_PACKAGING.md), Python 3.14.10·고정 wheel·기동/보존. -261 비AI 실제 분석 및 -228 AI import·provider 생성·오프라인 토큰 계산 검증은 병합·Jira 완료 | -202까지 포함한 최신 설치본의 실제 AI 호출·새 PC 설치/제거(-184)·목표 PC 성능/디스크 부족(-89) 등 제품 검증은 별도 |

## 기존 계획의 미완료 범위

| Jira | 담당·상태 | 남은 결과·선행 조건 |
| --- | --- | --- |
| -89 | 강현지 · 진행 중 | 2026-11-04 개발 PC에서 동봉 백엔드로 완료·취소를 측정했다([기록](ANALYSIS_BENCHMARK.md#-89-개발-pc-측정-2026-11-04)): 하루치 177MB 완료 486~966초·작업 집합 최대 1.98GiB·DB 1.88GB, 취소 관측 최대 489ms. 하루치 단일 파일(153MB)은 DATA 8MiB 상한으로 명시적 실패한다. 목표 PC 사양·성능 예산 합의와 그 PC의 설치파일(-184) 재측정, 깊은 cursor·동시 쓰기 등은 남았다. |

## 분모 밖의 병합 완료·협업 범위

| Jira | 병합 근거 | 완료한 범위와 남은 연결 |
| --- | --- | --- |
| -163 | dev dbd8523·Jira 완료 | 설비 식별번호+로그 PM 이름·별칭·설비별 Alarm 루트, 서버 발급 module_id, 스키마 v2. 출시 전 v1 데이터는 이전하지 않는 팀 결정 유지 |
| -197 | MR !157, dev 1e0997c·Jira 완료 | [DB·결과 보존](DB_PRESERVATION.md), v2 보존 기반·미지원 원본 보존/거부·명시적 백업/복구·재기동 대조. 이후 -198에서 현재 v3 및 v2→v3 명시적 이전을 추가했다. 새 설치파일/목표 PC 검증은 후속 |
| -248 | MR !156, dev 76aba02·Jira 완료 | 정상 기준 metrics_json 전체 UTF-8 예산 검사, 생성 후 조회 불가 방지 |
| -252 | MR !162, dev e8b230c·Jira 완료 | [배치 저장·경량 DB 조회·계측](EVENT_INGEST.md), 등록 전 discoverModules API. BE 2 DTO/segment 연결은 -180/-84, 하루치 개발 PC 자원 기록은 -188/-89. 목표 PC 검증은 후속 |
| -255 | MR !168, dev 847fd93·Jira 완료 | [파일 실행 단계](FILE_PIPELINE.md), 접수 snapshot·공정/범위 선택·job 내 중복 방지·DATA 순차 저장·취소/부분 실패. -84 전체 완료와 구분 |
| -254 (FE) | MR !169, dev 3de8eb1·Jira 완료 | [모듈 탐색 FE](MODULE_DISCOVERY_FRONTEND.md), discoverModules 후보 확인·다중 등록. 기존 path-template/pm-candidates API는 호환/수동 입력 경로가 남아 유지하며 별도 호출자 점검 후 정리 |

-110 브랜드 패키징은 MR !95/dev 58d6b2a, -99 EC2 설치파일 PoC는 MR !92/dev 34f2dd1의 별도 이력이다. INFRA 설치파일 빌드와 BE Python 번들 책임을 구분하며 실제 전체 분석/공개 배포 완료 근거로 대신하지 않는다.

FE -218([사용자 판단 입력](INCIDENT_FEEDBACK_FRONTEND.md))도 dev ff33fe1 병합·Jira 완료다. 확인/관련 없음/메모와 서버 이력 재조회·재실행 복원을 연결했으며 분류 수정 UI·실제 분석/AI 품질 검증은 후속이다. 기존 BE 30개 분모에는 더하지 않는다.

## BE 2 진입 함수 -180 병합 완료

강현지의 [MR !171](https://lab.ssafy.com/s15-final/S15P31B107/-/merge_requests/171)은 dev d796c76에 병합됐고 Jira 완료를 재조회했다. 기존 30개 분모 밖의 후속 Task이며 BE 2 코드는 변경하지 않고 다음 입출력·담당자 기록을 반영했다.

- 입력: analysis/pipeline.py의 FIELDS로 -252 event_batches를 읽고 read_segments(files, batches, complete=)가 경량 Event를 만든다. 이벤트 필드 12개·현재 attrs 키 14개와 반복 문자열 intern을 사용하며 log_type은 파일 흐름에서 채운다. -165에서 승인된 헤더 레벨 보존을 위해 observed_header_level을 추가했다.
- 출력: analyze() → Analysis(hierarchy, incidents). 실행·귀속·event_link·사건 후보를 반환하며 execution_id UPDATE와 사건/근거 저장은 -84 몫이다([기본 분석 실행기](JOB_EXECUTOR.md)의 저장 형식 변환 참고).
- 호출자 책임: 선택 끝/실패 파일에서 구간이 잘렸는지 complete(group)로 판정하고 실제 Alarm 관측 여부를 전달한다. 실행기 연결·최종 상태 확정은 -84 MR !177/dev 1b0c084에 병합됐다.
- 현재 read_segments는 구간별 경량 이벤트 목록을 만들고 analyze는 전체 segment를 list로 보관한다. 경량화와 임의 크기 입력의 메모리 상한 보장을 구분한다.
- -180 담당자 기록: PM 1대 site-day 177MB·205만 줄, Windows 작업자 4에서 ParsedEvent 113초·최대 RSS 9.0GB → 경량 57초·1.8GB, 실행/링크/사건 수 동일. -199에서 재측정한 값이 아니며 측정 스크립트·추가 절감은 -188이다. 전체 -84 저장/완료·목표 PC 통과로 대신 표시하지 않는다.
- -188(강현지, MR !179/dev fe611fc 병합): `cd backend && python -m analysis.bench "<경로 틀>" <날짜>`가 -84 경로(DATA → -252 저장 → event_batches → read_segments → 계층·사건)를 단계별 초·RSS로 잰다. PM 1대 site-day 177MB·205만 줄, Windows 작업자 4: 저장 209~233초·DB 1.0GB, BE 2 읽기 29초·계층 9~11초·사건 2초, 최대 RSS 1.8GB. analyze()가 읽기·계산 동안 순환 GC를 멈춰(gc_paused) BE 2 49초 → 40~42초, 실행/링크/사건 수 동일(`--keep-gc`로 비교). 남은 시간은 -252 저장(쓰기 대기)과 event_batches 조회(약 20초)이며 BE 2 계산이 아니다. 목표 PC 측정은 아니다.

## 후속 업무의 병합·진행 현황

| Jira | 담당·현재 상태 | 다음 조건 |
| -473 | 이어진 · 진행 중 · 기능 브랜치 검증 완료, dev 미병합 | 대용량 공정 목록의 사건 수 집계를 부모 방향으로 바꾸고 최초 목록·요약을 순차 조회한다. 이전/새 합성 하루 목록·필터·커서·독립 집계, Electron 최초 요약·목록·모듈 비교 통과. 최초 보고자 DB·설치본 직접 검증 및 MR·dev 병합은 별도 확인. 기존 계획 30개 분모 밖 |
| --- | --- | --- |
| -182 | 강현지 · 완료 | dev 76afa820 병합·Jira 완료. 정상 기준 수행 시간 편차→사건 후보(`duration_deviation`)·근거·`execution.baseline_id`. [기본 분석 실행기](JOB_EXECUTOR.md) 정상 기준 항목 |
| -181 | 강현지 · MR !208, dev 9c4435d 병합·Jira 완료 | 공정 밖 반복 후보 묶음(`group_repeats`)·`selection`(tier·repeat_count·rank). 멘토 더미 하루치 43,140 → 686. [사건 API](INCIDENTS_API.md#반복-묶음과-선별-값-181) |
| -186 | 강현지 · MR !211, dev 45b11ef 병합·Jira 완료 | 파라미터 정상 기준 항목(`param:{주인}:{이름}`, 공정 시간 안 Function 실행 평균)·`parameter_out_of_range` 사건·AI 근거 허용. 생성기 S4 이동 1건만 검출. FE 파라미터 선택·개별 범위 설정도 -274(dev `30c6e448`) 병합·Jira 완료 |
| -199 | 이어진 · 완료 | MR !172·dev 5978f6b 병합. 최신 기능·상태 변화는 각 후속 MR에서 갱신 |
| -192 | 이어진 · 완료 | MR !184·dev 52854afb 병합·Jira 완료. [사건·AI 근거 실제 연동](INCIDENT_INTEGRATION.md)과 불완전 알람 관측의 0건 오판 방지 |
| -194 | 이어진 · 완료 | MR !187·dev 50ae909b 병합·Jira 완료. [실패 응답](JOBS_API.md#실제-실패-응답) Windows 검증 및 불완전한 입력의 부분 관측·파일 진단 |
| -195 | 이어진 · 완료 | MR !189·dev 3a81d331 병합·Jira 완료. [실제 실행기 복구](JOBS_API.md#실제-실행기-중단-검증), Windows 취소·종료·배치 보존·재읽기 |
| -227 | 이어진 · 완료 | MR !191·dev 9ee7008c 병합·Jira 완료. [실제 결과 조회 검증](EXECUTIONS_API.md#실제-분석-결과-조회-검증), 실행·타임라인·CSV·원문·이력 대조 |
| -261 | 이어진 · 완료 | MR !192·dev d8c97a66 병합·Jira 완료. [동봉 Python 실제 분석](WINDOWS_PACKAGING.md#동봉-python의-실제-분석-검증), 원문·취소·재기동 확인 |
| -262 | 이어진 · 완료 | MR !195·dev 57d38743 병합·Jira 완료. [실제 브리지 회귀](ELECTRON_BACKEND_BRIDGE.md#기본-실행기를-사용하는-브리지-회귀-검증), 실제 분석·조회·취소·복구 |
| -263 | 이어진 · 완료 | MR !196·dev 866e5a9a 병합·Jira 완료. [반복 HTTP 계측](ANALYSIS_BENCHMARK.md)으로 개발·동봉 Python의 분석·조회 시간, 작업 건수와 DB/WAL/SHM 샘플을 기록한다. |
| -266 | 이어진 · 완료 | MR !201·dev 689742c1 병합·Jira 완료. [대용량 작업 요약 조회](EXECUTIONS_API.md#대용량-작업-요약-조회)에서 기존 결과 DB의 공정 시각과 알람 히스토그램을 한 번에 집계한다. |
| -267 | 이어진 · 완료 | MR !203·dev b8a6d322 병합·Jira 완료. [대용량 공정 타임라인](TIMELINE_API.md#대용량-작업의-공정-탐색) JSON·미니맵 탐색 범위를 좁히고 기존 v3 합성 DB에서 검증했다. |
| -268 | 이어진 · 완료 | MR !204·dev 85e5adee 병합·Jira 완료. [단계별 취소 측정](ANALYSIS_BENCHMARK.md#단계별-취소-측정)에서 파싱·분석·저장 중 취소 응답과 종료 지연을 기록한다. |
| -269 | 이어진 · 완료 | dev 22c3be2 병합·Jira 완료. [Windows 자원 측정](ANALYSIS_BENCHMARK.md#windows-프로세스-자원-측정)에서 백엔드와 작업자의 누적 CPU 시간과 표본별 작업 집합 크기를 기록한다. |
| -193 | 강현지(이어진 부재 대행) · 완료 | dev `19f844b2` 병합·Jira 완료. [AI 접속 설정과 시작 주입](ANALYSES_API.md#ai-접속-설정과-시작-주입--193): stdin 부트스트랩 `ai` → `ai.toby.provider.create_providers` 주입, 없거나 고장이면 503 유지. 실제 provider/실호출은 병합된 -202/-203 기록, 저장 화면/IPC는 병합된 FE -278 기록을 따른다 |
| -228 | 강현지(이어진 부재 대행) · 완료 | [MR !240](https://lab.ssafy.com/s15-final/S15P31B107/-/merge_requests/240)·dev `1b9cb3a9` 병합·Jira 완료. [AI 모듈 번들 검증](WINDOWS_PACKAGING.md#ai-모듈-번들-검증--228-2026-11-04--강현지): ai/toby·tiktoken import·provider 생성·오프라인 토큰 계산, gpt-4o 토크나이저 동봉. 최신 -202 포함 설치본의 실제 모델 호출·새 PC 설치(-184)·목표 PC(-89)는 별도 |
| -196 | 강현지(이어진 부재 대행) · 완료 | MR !221·dev a95537d 병합·Jira 완료. 정상 기준 4개·compareBaseline·compareModules·comparePatches가 생성 operationIds(46개)로 고정 IPC에 연결됨. api:check·bridge 단위 16개 통과, 실제 Electron smoke는 FE -219·-220·-221·-273 기록. [브리지 문서](ELECTRON_BACKEND_BRIDGE.md#정상-기준비교-api-연결-확인--196-2026-11-04) |
| -187 | 강현지 · MR !215, dev 1ac6d99 병합·Jira 완료 | [패치 전후 비교](BASELINES_API.md#패치-전후-비교-187-공정-선택--280) `POST /api/comparisons/patches`. 사건(묶음 키별)·알람(ID별)·WARN·ERROR 줄(템플릿별)·Step 시간(-83 계산), 계약 새로 추가. -211 A/B 정답과 대조 통과 |
| -203 | 정의찬 · 완료 | [MR !231](https://lab.ssafy.com/s15-final/S15P31B107/-/merge_requests/231)·dev `0b7c38eb` 병합·Jira 완료. [동일 입력 5건 독립/연동 실호출](TOBY_PAIRED_PIPELINE_RESULTS.md), 표준 기동 factory·키 전달·GPT-4o 토큰 계산, Electron 실제 분석·저장/화면·원문 이동 1건 기록. -278 설정 화면도 dev 병합·Jira 완료이며 실제 사내 모델/설치본 검증은 별도 |
| -198 | 이어진 · 완료 | [사전 저장/조회 API](ERROR_DICTIONARIES_API.md), MR !181·dev 64dc15c1 병합·Jira 완료. API 3개·v3 저장·v2 백업 후 명시적 이전. AI 제안/실제 분류 실행·결과 저장은 별도 |
| -279 | 강현지 · dev acb1b79 병합·Jira 완료 | [모듈 비교](BASELINES_API.md#모듈-비교-83-공정-선택--279)가 그룹마다 고른 공정(1~500개, 여러 날 가능)을 받는다. 하루 단위 요청 형태는 없애고 FE는 그날 레시피 공정 전체를 기본으로 보낸다. 공정을 직접 고르는 FE 선택기는 후속 |
| -280 | 강현지 · dev c578fb8 병합·Jira 완료 | [패치 전후 비교](BASELINES_API.md#패치-전후-비교-187-공정-선택--280)가 전·후로 고른 공정(각 1~500개, 여러 날 가능)을 받는다. Step은 고른 공정, 사건·알람·WARN/ERROR는 그 공정이 속한 날 전체를 공정 1회당 값으로 비교(Run~End 안만 세는 안은 Function 오류·알람 대부분을 놓쳐 버림). 같은 날 양쪽 422. 공정 밖 알람 빈도·비교 범위는 멘토 확인 대기 |
| -298 | 강현지 · MR !254 dev `3c43143` 병합(11-05 git 확인, Jira 상태는 재조회 필요) | [MR !254](https://lab.ssafy.com/s15-final/S15P31B107/-/merge_requests/254). DATA의 -280 확인 3건 보정. [패치 전후 비교](BASELINES_API.md#패치-전후-비교-187-공정-선택--280)의 WARN/ERROR 줄을 observation_end까지만 센다(작업에 저장된 다음 날 공정 파일 줄 제외, 실행기 자르기와 같은 기준). 알람 미관측 날(ALARM_UNAVAILABLE·알람 파일 미완료)이 있으면 `alarm_unobserved:before|after` 경고. 응답에 날 전체 PROC·POST 수, 행마다 PROC당·POST당 값과 변화 판정(그 타입이 없는 쪽은 null)을 더했다. 기존 `change`·`*_per_process`는 FE가 옮길 때까지 유지 — FE 패치 비교 화면(-273) 표시 변경은 별도 |
| -307 | 금준영 · dev 병합(!267) | 패치 비교를 금준영이 FE·BE 함께 맡음(11-05). [패치 전후 비교](BASELINES_API.md#패치-전후-비교-187-공정-선택--280)에서 사건·알람·WARN/ERROR를 시각이 고른 공정의 Run~End 안인 것만 세고(공정 밖·시각 없음은 비교 안 함) 공정당 값은 고른 공정 수로 나눈다. 행마다 나타난 고른 공정 수 `before_seen`·`after_seen`(문장 패턴 단위 개별 변화, 계약·생성 타입 갱신). -298의 observation_end 자르기는 필요 없어 뺐다. FE는 공정 직접 선택(중단 공정 포함)·경계 조절([FE 연결](PATCH_FRONTEND_INTEGRATION.md)). 생성기 패치 차이를 패치한 레시피 공정 안으로 옮기고 `synthetic_logs/team` 재생성 |
| -202 | 정의찬 · 완료 | MR !246·dev `9bc183e1` 병합·Jira 완료. 단계별 실제 프로파일 제안 provider와 DATA 검증·실패/부분 결과·승인 분리를 연결했다. [최종 v16 및 중간 실패](PROFILE_STAGED_RESULTS.md), [프로파일 제안 API](PROFILE_PROPOSALS_API.md) |
| -278 | 하수연 · 완료 | dev `a2af395a` 병합·Jira 완료. [AI 접속 설정](AI_CONNECTION_SETTINGS.md)의 저장/삭제·고정 IPC·OS 암호화·기동별 재시작. -200 사내 환경 결정과 -216 실제 응답/실패 안내 검증은 별도 |
| -292 | 이어진 · dev 병합 / Jira 해야 할 일 | MR !249·dev `5b66c36f` 병합·MR CI #269738 성공. Jira는 사용자 승인 백로그·1포인트 초안·기한 없음 및 해야 할 일을 유지한다. 완료 조건 검토·작업표 산출물은 병합됐으며 Jira 상태와 구분한다. 기존 30개 분모 밖 |
| -294 | 이어진 · MR 검토 대기 / Jira 해야 할 일 | [MR !250](https://lab.ssafy.com/s15-final/S15P31B107/-/merge_requests/250), dev 미병합. 기존 listCatalogFiles에 선택 source=module/alarm을 추가해 선택 설비의 별도 알람 루트를 조회한다. Windows/Python 3.14.10 관련 회귀 206개·계약 회귀 15개·FE 타입/생성 bridge·Node bridge 23개 통과. 반환 참조→proposeProfile 수락·DATA 검증·미승인 저장까지 합성 제공자로 확인했다. FE 목록 연결·실모델 검증은 별도. 기존 30개 분모 밖이며 FE -290 레이아웃 및 DATA -234의 PM별 설정 확장과 구분 |
| -295 | 강현지 · 진행 중 | [작업 대기열](JOBS_API.md#대기열--295): 다른 모듈·날짜 작업이 진행 중이어도 queued로 접수, 한 번에 1개씩 created_at 순 실행, 같은 모듈·날짜·모드 409, 활성 10개 초과 503 BUSY. FE 후속 -296(여러 날짜 접수)·-297(홈 진행·대기 목록) |

## HTTP 계약과 기본 실행 상태

현재 계약 **47개 동작 모두 implemented**다(-349 deleteProfile이 마지막). implemented 표시는 app factory의 method/path/operationId와 대조한다. /api/openapi.json 자체는 이 47개 동작 집계에서 제외한 메타데이터 경로다. 생성 bridge도 implemented 47개이며 내부 JobContext 파일/저장 포트는 HTTP 수에 더하지 않는다.

[ENDPOINTS](api/ENDPOINTS.md)는 [API_CONTRACT.json](api/API_CONTRACT.json)에서 생성하며 [API 안내](api/README.md)와 [백엔드 실행 안내](BACKEND_SETUP.md)를 함께 따른다. 앱 진입점·미리보기는 -84 run_job을 주입한다(MR !177/dev 1b0c084 병합 완료). 주입하지 않은 create_app 기본 executor=None이면 작업은 queued/awaiting_executor, 실제 AI provider가 없으면 AI 요청은 기존 503이다. health 성공은 DB/설정/중단 복구 준비이며 BE 2 분석·AI 접속 성공을 보증하지 않는다.

## -63 완료 조건 검토 (2026-11-05)

아래 검토는 -292 당시의 기준·회귀 결과다. 이후 별도 알람 표본 조회 결함은 새 Bug -294(-179 산하)에서 수정한다. 이 검토를 모든 후속 결함의 부재나 전체 제품 완료로 해석하지 않는다.

대상은 [S15P31B107-63](https://ssafy.atlassian.net/browse/S15P31B107-63)의 로컬 API·저장·실행·조회·BE 어댑터 범위다. 정상 비교 자체는 -64, Windows 설치·목표 PC 검증은 -15/-184/-89, 실제 사내 LLM 접근은 -200에서 구분한다. -89가 같은 초기 계획에 있더라도 -63의 직접 하위 작업은 아니다.

| 원래 완료 조건 | 검토 판단과 근거 |
| --- | --- |
| P0 하위 작업이 실제 HTTP/SQLite에서 동작하고 API_CONTRACT.json과 일치 | 기반 구현·통합 검증 근거 있음. 계약 47개 모두 implemented, app factory 실제 라우트와 계약/생성 bridge 검사를 대조한다. 실제 DATA→BE 2→SQLite HTTP 연결은 -192/-194/-195/-227 기록을 따른다. 설치·성능까지 완료했다는 뜻은 아니다. |
| 파일명·행·Timestamp 근거와 terminal 동결·후속 AI/feedback 구분 | [사건 통합](INCIDENT_INTEGRATION.md), [실제 조회](EXECUTIONS_API.md#실제-분석-결과-조회-검증), [판단 이력](FEEDBACK_API.md) 및 jobs/feedback 회귀가 근거다. [Toby 대조](TOBY_PAIRED_PIPELINE_RESULTS.md)는 실제 API 5/5, 원문 출처 46개 일치 기록이며 원인 정확도는 별도다. |
| 취소·부분 실패·권한 오류·중복 접수·원문 유실·재기동 복구 | [작업 API](JOBS_API.md#실제-실패-응답), [중단 검증](JOBS_API.md#실제-실행기-중단-검증), [원문 API](SOURCE_API.md), [이력](HISTORY_API.md)와 관련 회귀에 근거가 있다. 실제 Windows ACL·프로세스 검사는 기존 -194/-195 기록과 이번 재실행 여부를 구분한다. |
| 관련 MR의 dev 병합·코드/통합 검사·사용 안내 연결 | 기존 하위 39개는 Jira 완료이며 주요 통합/AI/번들 병합 커밋이 origin/dev에 포함됐다. 이번 정리 Task -292는 새로 추가된 미병합 작업이므로 문서 반영까지 완료한 상태로 세지 않는다. |

**판단:** 기존 기능 범위는 완료 검토를 뒷받침하는 근거가 있다. 이번 -292 문서 반영과 검토 결과 확인을 마친 뒤 -63 완료 여부를 결정할 수 있다. 이 요청에서는 Epic의 상태·기존 체크리스트를 자동으로 변경하지 않는다. 초기 계획 30개 전체의 완료(29/30), 제품 전체 출시·사내 AI 품질·목표 PC 통과와 분리한다.

## 이번 대조의 검증

- Jira: 고정 계획 30개와 -63 하위 39개 및 -193/-196/-200/-202/-203/-216/-228/-278을 재조회했다. 문서 작업 -292 추가 전/후의 하위 수를 구분한다.
- Git: 최초 검토·아래 합성 회귀는 dev `e7bb7d8e` 기준이다. MR 준비 중 최신 origin/dev `f869bee3`(-240 합성 정상 기준 세트)을 fast-forward로 반영했다. 추가 변경은 생성기·해당 테스트·DATA 안내이며 API/저장/실행 코드 변경은 없다. -202 MR !246·-203 MR !231·-228 MR !240의 J-06 댓글과 Jira 완료도 재조회했다. 이 문서의 원격 MR/CI 결과는 실제 GitLab 기록을 따른다.
- 계약: `scripts/check_api_contract.py`의 47개 operation·77개 성공/56개 거부/5개 본문 예시·문서 링크·생성 ENDPOINTS 검사, 계약 회귀 unittest 14개 및 `npm --prefix frontend run api:check`의 생성 bridge 47개 검사를 통과했다. 계약 도구는 Python 3.12.14에서 실행했다.
- 합성 HTTP/SQLite 회귀: Windows·Python 3.14.10에서 `test_api.py`, `test_jobs_api.py`, `test_incident_integration.py`, `test_result_query_integration.py`, `test_job_failure_integration.py`, `test_executor_recovery.py`, `test_feedback_api.py`, `test_history_api.py`, `test_analyses_api.py` **218개 통과(133.30초)**. Windows ACL·실제 worker 취소/종료·재기동을 포함하며 외부 LLM은 호출하지 않았다.
- 원문 회귀: 같은 Python 3.14.10에서 `test_events_api.py` **40개 통과(12.18초)**. 원문 유실/변경·권한·작업 격리·파일명/행/시각·읽기 범위를 확인했다. 위 회귀와 합계 258개이며 slow·전체 백엔드·최신 설치본·실모델 검증으로 확대 해석하지 않는다.
- 실행 환경: 캐시의 Python 3.14.10과 기존 테스트 의존성을 작업용 임시 폴더에서 재사용하되 import 경로는 이 체크아웃을 가리키는지 확인했다. 초기 기본 임시 경로/3.12 실행은 환경 준비 오류로 중단하고, 최종 회귀는 명시적 작업 폴더 `--basetemp`와 Python 3.14.10으로 수행했다. 폐기한 실행을 통과 수에 더하지 않았다. 두 최종 회귀 실행의 경고는 Starlette TestClient의 httpx 사용 중단 예정 안내 각 1개다.
- 문서: 기록된 dev 커밋 48개의 origin/dev 포함 여부·로컬 문서 대상·집계 산식과 `git diff --check`를 확인했다. 과거 CI·실모델 검증 수치를 이번 재실행 수치로 쓰지 않는다.

## 다음 진행 순서

2026-11-09 추가: 시연 규모 결과의 공정 목록·모듈 비교를 막는 -473(이어진)의 이전/새 합성 하루 목록·필터·비교, 최초 진입 요약 및 Electron 화면을 검증했다. 다음은 MR 리뷰·CI·dev 병합 확인과 최초 보고자 DB·설치본 재시험이다. 아래 목록은 기존 11-05 후속 순서로 보존하며 다른 담당자의 상태를 이번 작업에서 다시 확정하지 않는다.

1. -294의 알람 조회·제안 수락 회귀와 API 계약/생성 타입을 검토·병합하고 FE가 출처별 목록·오류를 연결한다. -292 문서는 dev에 반영됐으며 -63 완료 여부와 Jira 상태는 별도로 확인한다.
2. -184(강현지, 해야 할 일): 최신 -202/-203/-228/-278을 포함한 설치파일로 새 PC 설치→합성 분석→조회→제거를 확인한다.
3. -89(강현지, 진행 중): 목표 PC 사양과 시간/메모리/용량/취소 예산을 합의하고 설치본으로 재측정한다. 개발 PC 계측과 목표 PC 통과를 구분하며 깊은 cursor·동시 쓰기/CSV·큰 파일 읽는 중 취소·디스크 부족 등 [남은 조건](ANALYSIS_BENCHMARK.md#남은-조건)을 확인한다.
4. -200(정의찬, 해야 할 일)의 실제 사내 접속·모델/tokenizer 결정과 -216(하수연, 진행 중)의 실제 응답·503/timeout 안내 검증을 각 담당 범위에서 수행한다. 새 프로파일/사건 provider 구현은 이미 병합됐으므로 재구현 선행 조건으로 두지 않는다.

## DATA가 고친 BE 코드 -257

2026-11-02 금준영 승인으로 DATA가 프로파일 표본 검증(-69)의 파일 고르기를 고쳤다(dev 병합 48aa3fb). `profile_service._scan`은 종류마다 이름순 첫 파일 하나 대신 DATA `parsing.catalog.quick_check_files`를 쓴다. 종류·파일 이름 묶음(이름에서 숫자를 뗀 것)마다 가장 큰 파일 하나(종류당 최대 20개)와 종류를 모르는 파일 전부다. 이전에는 submodule이 늘 공정 파일(`FUNC_FNC_PROC_*`)이라 함수·값·오류 줄 규칙을 확인하지 못했다.

- HTTP·스키마·`max_lines=200`·승인 조건은 그대로다. 기존 30개 분모와 집계는 바뀌지 않는다.
- 고르는 파일이 바뀌어 표본 서명이 달라진다. 배포 전에 검증만 하고 승인하지 않은 프로파일은 승인할 때 다시 검증을 요구받는다. 승인된 프로파일은 영향이 없다.

## 과거 실험·검증 이력

이 작업표의 현재 상태와 병합 전 중간 실패를 분리했다. -202의 버전별 실호출·timeout·부분 성공·최종 v16 결과는 [PROFILE_STAGED_RESULTS](PROFILE_STAGED_RESULTS.md), [PROFILE_PROPOSAL_RESULTS](PROFILE_PROPOSAL_RESULTS.md)에 보존돼 있다. -203의 초기 변환·역할 오류·입력 동등성·전체 실행기·동일 입력 대조는 [TOBY_ANALYSIS_API](TOBY_ANALYSIS_API.md), [입력 동등성](TOBY_INPUT_PARITY_RESULTS.md), [전체 경로](TOBY_JOB_PIPELINE_RESULTS.md), [5건 쌍대 대조](TOBY_PAIRED_PIPELINE_RESULTS.md)를 따른다. 기준 저장/알람/근거·사용자 판단은 해당 기능 문서를 따른다.

정리 전 작업표 원문은 [dev e7bb7d8e의 작업표](https://lab.ssafy.com/s15-final/S15P31B107/-/blob/e7bb7d8e/docs/BE_IMPLEMENTATION_STATUS.md)에 남아 있다. 당시의 미병합·실행기 미연결·사용자 중단 문장은 해당 시점의 이력이며 현재 착수 조건으로 적용하지 않는다. 원인 위치 적중·필드 의미 정확도·물리 원인 확정·실설비/설치본 검증은 서로 다른 판정이다.
