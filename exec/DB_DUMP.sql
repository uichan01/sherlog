-- SHERLOG result DB dump (SQLite).
-- Made from the DB that the current backend creates on first start: schema v3 and its built-in rows.
-- Rows per table: ai_analysis 0, analysis_job 0, baseline_execution 0, error_dictionary 0, event_link 0, execution 0, incident 0, incident_evidence 0, log_file 0, normal_baseline 0, parsed_event 0, parsing_profile 1
-- Restore into a new empty file; see exec/3_DB_DUMP.md.
PRAGMA user_version=3;
BEGIN TRANSACTION;
CREATE TABLE ai_analysis (
    -- 분석 작업 ID
    job_id TEXT NOT NULL,
    -- 작업 내 AI 요청 ID
    analysis_id TEXT NOT NULL,
    -- 작업 내 사건 ID
    incident_id TEXT NOT NULL,
    -- `selection`, `explanation`, `selection_and_explanation` 제안
    purpose TEXT NOT NULL,
    -- `queued`, `running`, `completed`, `failed`, `cancelled` 제안
    status TEXT NOT NULL,
    -- 실제로 전달한 제한된 근거와 요청 옵션을 저장한다
    input_json TEXT NOT NULL,
    -- 구조화 응답의 원본과 실제 반환 사용량을 보존한다
    response_json TEXT,
    -- 스키마·파일·행·시각·수치 검증 결과와 실패 이유
    validation_json TEXT NOT NULL DEFAULT '{}',
    -- 실패·취소 이유
    error_message TEXT,
    -- 요청 시각
    requested_at TEXT NOT NULL,
    -- 완료·실패·취소 시각
    finished_at TEXT,
    CONSTRAINT pk_ai_analysis PRIMARY KEY (job_id, analysis_id),
    CONSTRAINT fk_ai_analysis_19 FOREIGN KEY (job_id, incident_id)
        REFERENCES incident (job_id, incident_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT ck_ai_analysis_purpose CHECK (
        purpose IN ('selection', 'explanation', 'selection_and_explanation')
    ),
    CONSTRAINT ck_ai_analysis_status CHECK (
        status IN ('queued', 'running', 'completed', 'failed', 'cancelled')
    ),
    CONSTRAINT ck_ai_analysis_finished CHECK (
        (finished_at IS NOT NULL) = (status IN ('completed', 'failed', 'cancelled'))
    ),
    CONSTRAINT ck_ai_analysis_response CHECK (
        status <> 'completed' OR response_json IS NOT NULL
    ),
    CONSTRAINT ck_ai_analysis_job_id_nonempty CHECK (
        length(trim(job_id)) > 0
    ),
    CONSTRAINT ck_ai_analysis_analysis_id_nonempty CHECK (
        length(trim(analysis_id)) > 0
    ),
    CONSTRAINT ck_ai_analysis_input_json CHECK (
        CASE WHEN json_valid(input_json) THEN json_type(input_json) = 'object' ELSE 0 END
    ),
    CONSTRAINT ck_ai_analysis_response_json CHECK (
        response_json IS NULL OR (CASE WHEN json_valid(response_json) THEN json_type(response_json) = 'object' ELSE 0 END)
    ),
    CONSTRAINT ck_ai_analysis_validation_json CHECK (
        CASE WHEN json_valid(validation_json) THEN json_type(validation_json) = 'object' ELSE 0 END
    ),
    CONSTRAINT ck_ai_analysis_requested_at_format CHECK (
        (substr(requested_at, -1) = 'Z' AND (substr(substr(requested_at, 1, length(requested_at) - 1), 1, 19) GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]'
        AND (length(substr(requested_at, 1, length(requested_at) - 1)) = 19 OR (length(substr(requested_at, 1, length(requested_at) - 1)) BETWEEN 21 AND 26
             AND substr(substr(requested_at, 1, length(requested_at) - 1), 20, 1) = '.'
             AND substr(substr(requested_at, 1, length(requested_at) - 1), 21) NOT GLOB '*[^0-9]*'))))
    ),
    CONSTRAINT ck_ai_analysis_finished_at_format CHECK (
        (substr(finished_at, -1) = 'Z' AND (substr(substr(finished_at, 1, length(finished_at) - 1), 1, 19) GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]'
        AND (length(substr(finished_at, 1, length(finished_at) - 1)) = 19 OR (length(substr(finished_at, 1, length(finished_at) - 1)) BETWEEN 21 AND 26
             AND substr(substr(finished_at, 1, length(finished_at) - 1), 20, 1) = '.'
             AND substr(substr(finished_at, 1, length(finished_at) - 1), 21) NOT GLOB '*[^0-9]*'))))
    )
) STRICT;
CREATE TABLE analysis_job (
    -- 분석 작업 ID
    job_id TEXT NOT NULL,
    -- 파싱 프로파일 버전 ID
    profile_version TEXT NOT NULL,
    -- 분석 대상 모듈 내부 ID. 이름·경로를 바꿔도 이력이 이어진다
    module_id TEXT NOT NULL,
    -- 공정 시작일 `YYYYMMDD`
    target_date TEXT NOT NULL,
    -- queued·parsing·analyzing·completed·failed·cancelled를 저장한다
    status TEXT NOT NULL,
    -- 파일 읽기·페어링·정상 비교 등 세부 진행 단계
    stage TEXT,
    -- 0~100 진행률
    progress REAL NOT NULL DEFAULT 0,
    -- 루트별 경로·source_type·masking_scope·별칭, 선택 기준, 탐지 설정·규칙 버전·관측 범위를 보존한다
    config_json TEXT NOT NULL,
    -- 작업·루트·단계 수준의 실패·취소·부분 실패 진단이다
    error_json TEXT,
    -- 요청 시각
    created_at TEXT NOT NULL,
    -- 시작 시각
    started_at TEXT,
    -- 완료·실패·취소 시각
    finished_at TEXT,
    CONSTRAINT pk_analysis_job PRIMARY KEY (job_id),
    CONSTRAINT fk_analysis_job_1 FOREIGN KEY (profile_version)
        REFERENCES parsing_profile (profile_version)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT ck_analysis_job_status CHECK (
        status IN ('queued', 'parsing', 'analyzing', 'completed', 'failed', 'cancelled')
    ),
    CONSTRAINT ck_analysis_job_target_date CHECK (
        length(target_date) = 8 AND target_date NOT GLOB '*[^0-9]*'
    ),
    CONSTRAINT ck_analysis_job_progress CHECK (
        progress BETWEEN 0 AND 100
    ),
    CONSTRAINT ck_analysis_job_finished CHECK (
        (finished_at IS NOT NULL) = (status IN ('completed', 'failed', 'cancelled'))
    ),
    CONSTRAINT ck_analysis_job_started CHECK (
        status NOT IN ('parsing', 'analyzing', 'completed') OR started_at IS NOT NULL
    ),
    CONSTRAINT ck_analysis_job_queued CHECK (
        status <> 'queued' OR started_at IS NULL
    ),
    CONSTRAINT ck_analysis_job_job_id_nonempty CHECK (
        length(trim(job_id)) > 0
    ),
    CONSTRAINT ck_analysis_job_module_id_nonempty CHECK (
        length(trim(module_id)) > 0
    ),
    CONSTRAINT ck_analysis_job_config_json CHECK (
        CASE WHEN json_valid(config_json) THEN json_type(config_json) = 'object' ELSE 0 END
    ),
    CONSTRAINT ck_analysis_job_error_json CHECK (
        error_json IS NULL OR (CASE WHEN json_valid(error_json) THEN json_type(error_json) = 'object' ELSE 0 END)
    ),
    CONSTRAINT ck_analysis_job_created_at_format CHECK (
        (substr(created_at, -1) = 'Z' AND (substr(substr(created_at, 1, length(created_at) - 1), 1, 19) GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]'
        AND (length(substr(created_at, 1, length(created_at) - 1)) = 19 OR (length(substr(created_at, 1, length(created_at) - 1)) BETWEEN 21 AND 26
             AND substr(substr(created_at, 1, length(created_at) - 1), 20, 1) = '.'
             AND substr(substr(created_at, 1, length(created_at) - 1), 21) NOT GLOB '*[^0-9]*'))))
    ),
    CONSTRAINT ck_analysis_job_started_at_format CHECK (
        (substr(started_at, -1) = 'Z' AND (substr(substr(started_at, 1, length(started_at) - 1), 1, 19) GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]'
        AND (length(substr(started_at, 1, length(started_at) - 1)) = 19 OR (length(substr(started_at, 1, length(started_at) - 1)) BETWEEN 21 AND 26
             AND substr(substr(started_at, 1, length(started_at) - 1), 20, 1) = '.'
             AND substr(substr(started_at, 1, length(started_at) - 1), 21) NOT GLOB '*[^0-9]*'))))
    ),
    CONSTRAINT ck_analysis_job_finished_at_format CHECK (
        (substr(finished_at, -1) = 'Z' AND (substr(substr(finished_at, 1, length(finished_at) - 1), 1, 19) GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]'
        AND (length(substr(finished_at, 1, length(finished_at) - 1)) = 19 OR (length(substr(finished_at, 1, length(finished_at) - 1)) BETWEEN 21 AND 26
             AND substr(substr(finished_at, 1, length(finished_at) - 1), 20, 1) = '.'
             AND substr(substr(finished_at, 1, length(finished_at) - 1), 21) NOT GLOB '*[^0-9]*'))))
    )
) STRICT;
CREATE TABLE baseline_execution (
    -- 정상 기준 버전 ID
    baseline_id TEXT NOT NULL,
    -- 분석 작업 ID
    job_id TEXT NOT NULL,
    -- 작업 내 실행 ID
    execution_id TEXT NOT NULL,
    -- 1 포함 / 0 제외
    included INTEGER NOT NULL,
    -- 제외 사유 또는 수동 포함·제외 이유
    reason TEXT,
    CONSTRAINT pk_baseline_execution PRIMARY KEY (baseline_id, job_id, execution_id),
    CONSTRAINT fk_baseline_execution_14 FOREIGN KEY (baseline_id)
        REFERENCES normal_baseline (baseline_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_baseline_execution_15 FOREIGN KEY (job_id, execution_id)
        REFERENCES execution (job_id, execution_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT ck_baseline_execution_included CHECK (
        included IN (0, 1)
    ),
    CONSTRAINT ck_baseline_execution_baseline_id_nonempty CHECK (
        length(trim(baseline_id)) > 0
    ),
    CONSTRAINT ck_baseline_execution_job_id_nonempty CHECK (
        length(trim(job_id)) > 0
    ),
    CONSTRAINT ck_baseline_execution_execution_id_nonempty CHECK (
        length(trim(execution_id)) > 0
    )
) STRICT;
CREATE TABLE error_dictionary (
    dictionary_version TEXT NOT NULL,
    dictionary_json TEXT NOT NULL,
    CONSTRAINT pk_error_dictionary PRIMARY KEY (dictionary_version),
    CONSTRAINT ck_error_dictionary_contract CHECK (
        CASE WHEN json_valid(dictionary_json) THEN coalesce(
        json_type(dictionary_json) = 'object'
        AND json_type(dictionary_json, '$.name') = 'text'
        AND length(json_extract(dictionary_json, '$.name')) > 0
        AND json_type(dictionary_json, '$.version') = 'integer'
        AND json_extract(dictionary_json, '$.version') >= 1
        AND json_extract(dictionary_json, '$.status') IN ('draft', 'validated', 'approved')
        AND json_type(dictionary_json, '$.categories') = 'array'
        AND json_array_length(dictionary_json, '$.categories') > 0
        AND json_type(dictionary_json, '$.patterns') = 'array'
        AND dictionary_version = json_extract(dictionary_json, '$.name') || '-v' || json_extract(dictionary_json, '$.version'), 0)
        ELSE 0 END
    )
) STRICT;
CREATE TABLE event_link (
    -- 분석 작업 ID
    job_id TEXT NOT NULL,
    -- 연결 시작 이벤트
    from_event_id TEXT NOT NULL,
    -- 연결 대상 이벤트
    to_event_id TEXT NOT NULL,
    -- `duplicate`, `call`, `alarm_lifecycle`, `context` 제안
    link_type TEXT NOT NULL,
    -- `confirmed`, `inferred` 제안
    certainty TEXT NOT NULL,
    -- 연결 키·로그 근거와 판정 이유
    reason TEXT NOT NULL,
    CONSTRAINT pk_event_link PRIMARY KEY (job_id, from_event_id, to_event_id, link_type),
    CONSTRAINT fk_event_link_12 FOREIGN KEY (job_id, from_event_id)
        REFERENCES parsed_event (job_id, event_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_event_link_13 FOREIGN KEY (job_id, to_event_id)
        REFERENCES parsed_event (job_id, event_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT ck_event_link_type CHECK (
        link_type IN ('duplicate', 'call', 'alarm_lifecycle', 'context')
    ),
    CONSTRAINT ck_event_link_certainty CHECK (
        certainty IN ('confirmed', 'inferred')
    ),
    CONSTRAINT ck_event_link_self CHECK (
        from_event_id <> to_event_id
    ),
    CONSTRAINT ck_event_link_duplicate_direction CHECK (
        link_type <> 'duplicate' OR from_event_id COLLATE BINARY < to_event_id COLLATE BINARY
    ),
    CONSTRAINT ck_event_link_job_id_nonempty CHECK (
        length(trim(job_id)) > 0
    ),
    CONSTRAINT ck_event_link_from_event_id_nonempty CHECK (
        length(trim(from_event_id)) > 0
    ),
    CONSTRAINT ck_event_link_to_event_id_nonempty CHECK (
        length(trim(to_event_id)) > 0
    ),
    CONSTRAINT ck_event_link_link_type_nonempty CHECK (
        length(trim(link_type)) > 0
    )
) STRICT;
CREATE TABLE execution (
    -- 분석 작업 ID
    job_id TEXT NOT NULL,
    -- 작업 내 실행 ID
    execution_id TEXT NOT NULL,
    -- 같은 작업의 부모 실행
    parent_execution_id TEXT,
    -- process·step·function·subfunction을 구분하는 BE 복원 결과다
    execution_type TEXT NOT NULL,
    -- 같은 부모 내 관측 순서(1부터)
    ordinal INTEGER NOT NULL,
    -- 원문 Step 번호
    step_no INTEGER,
    -- BE가 확인한 PROC·POST 세트의 내부 ID다
    wafer_run_id TEXT,
    -- 같은 작업의 실제 시작 근거 이벤트를 참조한다
    start_event_id TEXT,
    -- 같은 작업의 실제 종료 근거 이벤트를 참조한다
    end_event_id TEXT,
    -- `paired`, `missing_end`, `orphan_end`, `duplicate_run`, `range_cut`, `boundary_only` 제안
    pairing_status TEXT NOT NULL,
    -- 정상 기준 버전 ID
    baseline_id TEXT,
    -- BE가 결정한 경계 이벤트 ID·계산 방식·규칙 버전과 분석 판단 근거를 저장한다
    metrics_json TEXT NOT NULL DEFAULT '{}',
    CONSTRAINT pk_execution PRIMARY KEY (job_id, execution_id),
    CONSTRAINT fk_execution_4 FOREIGN KEY (job_id)
        REFERENCES analysis_job (job_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_execution_8 FOREIGN KEY (job_id, parent_execution_id)
        REFERENCES execution (job_id, execution_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_execution_9 FOREIGN KEY (job_id, start_event_id)
        REFERENCES parsed_event (job_id, event_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_execution_10 FOREIGN KEY (job_id, end_event_id)
        REFERENCES parsed_event (job_id, event_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_execution_11 FOREIGN KEY (baseline_id)
        REFERENCES normal_baseline (baseline_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT ck_execution_type CHECK (
        execution_type IN ('process', 'step', 'function', 'subfunction')
    ),
    CONSTRAINT ck_execution_ordinal CHECK (
        ordinal >= 1
    ),
    CONSTRAINT ck_execution_step_no CHECK (
        step_no IS NULL OR execution_type = 'step'
    ),
    CONSTRAINT ck_execution_wafer_scope CHECK (
        wafer_run_id IS NULL OR execution_type = 'process'
    ),
    CONSTRAINT ck_execution_baseline_scope CHECK (
        baseline_id IS NULL OR execution_type = 'process'
    ),
    CONSTRAINT ck_execution_self_parent CHECK (
        parent_execution_id IS NULL OR parent_execution_id <> execution_id
    ),
    CONSTRAINT ck_execution_distinct_bounds CHECK (
        start_event_id IS NULL OR end_event_id IS NULL OR start_event_id <> end_event_id
    ),
    CONSTRAINT ck_execution_pairing CHECK (
        pairing_status IN ('paired', 'missing_end', 'orphan_end', 'duplicate_run', 'range_cut', 'boundary_only')
    ),
    CONSTRAINT ck_execution_job_id_nonempty CHECK (
        length(trim(job_id)) > 0
    ),
    CONSTRAINT ck_execution_execution_id_nonempty CHECK (
        length(trim(execution_id)) > 0
    ),
    CONSTRAINT ck_execution_metrics_json CHECK (
        CASE WHEN json_valid(metrics_json) THEN json_type(metrics_json) = 'object' ELSE 0 END
    )
) STRICT;
CREATE TABLE incident (
    -- 분석 작업 ID
    job_id TEXT NOT NULL,
    -- 작업 내 사건 ID
    incident_id TEXT NOT NULL,
    -- 작업 내 실행 ID
    execution_id TEXT,
    -- alarm·error·structure·duration·parameter 등 코드 탐지 유형이다
    candidate_type TEXT NOT NULL,
    -- 실행 영향·정상 대비 변화·탐지 규칙 버전과 후보 판단에 사용한 코드 근거를 보존한다
    metrics_json TEXT NOT NULL,
    -- 사용자 확인·관련 없음·메모·분류 변경 이력
    feedback_json TEXT NOT NULL DEFAULT '[]',
    CONSTRAINT pk_incident PRIMARY KEY (job_id, incident_id),
    CONSTRAINT fk_incident_5 FOREIGN KEY (job_id)
        REFERENCES analysis_job (job_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_incident_16 FOREIGN KEY (job_id, execution_id)
        REFERENCES execution (job_id, execution_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT ck_incident_candidate_type CHECK (
        length(trim(candidate_type)) > 0
    ),
    CONSTRAINT ck_incident_job_id_nonempty CHECK (
        length(trim(job_id)) > 0
    ),
    CONSTRAINT ck_incident_incident_id_nonempty CHECK (
        length(trim(incident_id)) > 0
    ),
    CONSTRAINT ck_incident_metrics_json CHECK (
        CASE WHEN json_valid(metrics_json) THEN json_type(metrics_json) = 'object' ELSE 0 END
    ),
    CONSTRAINT ck_incident_feedback_json CHECK (
        CASE WHEN json_valid(feedback_json) THEN json_type(feedback_json) = 'array' ELSE 0 END
    )
) STRICT;
CREATE TABLE incident_evidence (
    -- 분석 작업 ID
    job_id TEXT NOT NULL,
    -- 작업 내 사건 ID
    incident_id TEXT NOT NULL,
    -- DATA 원문 이벤트 ID
    event_id TEXT NOT NULL,
    -- `trigger`, `related`, `preceding`, `boundary`, `comparison` 제안
    role TEXT NOT NULL,
    CONSTRAINT pk_incident_evidence PRIMARY KEY (job_id, incident_id, event_id, role),
    CONSTRAINT fk_incident_evidence_17 FOREIGN KEY (job_id, incident_id)
        REFERENCES incident (job_id, incident_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_incident_evidence_18 FOREIGN KEY (job_id, event_id)
        REFERENCES parsed_event (job_id, event_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT ck_incident_evidence_role CHECK (
        role IN ('trigger', 'related', 'preceding', 'boundary', 'comparison')
    ),
    CONSTRAINT ck_incident_evidence_job_id_nonempty CHECK (
        length(trim(job_id)) > 0
    ),
    CONSTRAINT ck_incident_evidence_incident_id_nonempty CHECK (
        length(trim(incident_id)) > 0
    ),
    CONSTRAINT ck_incident_evidence_event_id_nonempty CHECK (
        length(trim(event_id)) > 0
    ),
    CONSTRAINT ck_incident_evidence_role_nonempty CHECK (
        length(trim(role)) > 0
    )
) STRICT;
CREATE TABLE log_file (
    -- 분석 작업 ID
    job_id TEXT NOT NULL,
    -- 작업 내 파일 ID
    file_id TEXT NOT NULL,
    -- DATA 루트 ID, 예: `Module1`, `alarm`
    source_root TEXT NOT NULL,
    -- source_root 기준 상대 경로이며 구분자는 /다
    source_file TEXT NOT NULL,
    -- `sequence`, `submodule`, `alarm` 등
    log_type TEXT,
    -- 실제 관측·읽은 파일 크기
    size_bytes INTEGER NOT NULL,
    -- DATA `FileState.mtime` 그대로
    mtime REAL NOT NULL,
    -- 완성된 마지막 줄 다음 바이트
    read_offset INTEGER NOT NULL DEFAULT 0,
    -- 줄바꿈으로 완성된 줄 수
    line_count INTEGER NOT NULL DEFAULT 0,
    -- 처리 상태 state·파일 실패 사유와 DATA ParseStats의 카운터·규칙 적중·처리 시간을 보존한다
    parse_stats_json TEXT NOT NULL DEFAULT '{}',
    CONSTRAINT pk_log_file PRIMARY KEY (job_id, file_id),
    CONSTRAINT uq_log_file_source UNIQUE (job_id, source_root, source_file),
    CONSTRAINT fk_log_file_3 FOREIGN KEY (job_id)
        REFERENCES analysis_job (job_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT ck_log_file_source_file CHECK (
        length(source_file) > 0 AND instr(source_file, char(92)) = 0
    ),
    CONSTRAINT ck_log_file_size CHECK (
        size_bytes >= 0
    ),
    CONSTRAINT ck_log_file_offset CHECK (
        read_offset BETWEEN 0 AND size_bytes
    ),
    CONSTRAINT ck_log_file_lines CHECK (
        line_count >= 0
    ),
    CONSTRAINT ck_log_file_job_id_nonempty CHECK (
        length(trim(job_id)) > 0
    ),
    CONSTRAINT ck_log_file_file_id_nonempty CHECK (
        length(trim(file_id)) > 0
    ),
    CONSTRAINT ck_log_file_source_root_nonempty CHECK (
        length(trim(source_root)) > 0
    ),
    CONSTRAINT ck_log_file_parse_stats_json CHECK (
        CASE WHEN json_valid(parse_stats_json) THEN json_type(parse_stats_json) = 'object' ELSE 0 END
    )
) STRICT;
CREATE TABLE normal_baseline (
    -- 정상 기준 버전 ID
    baseline_id TEXT NOT NULL,
    -- 파싱 프로파일 버전 ID
    profile_version TEXT NOT NULL,
    -- 기준 대상 모듈 내부 ID
    module_id TEXT NOT NULL,
    -- 기준 레시피
    recipe TEXT NOT NULL,
    -- `PROC`, `POST`
    process_type TEXT NOT NULL,
    -- 같은 모듈·레시피·공정 유형에서 기준을 수정한 순서다
    version INTEGER NOT NULL,
    -- 항목별 정상 통계·허용 범위·단위·계산 규칙 버전
    metrics_json TEXT NOT NULL,
    CONSTRAINT pk_normal_baseline PRIMARY KEY (baseline_id),
    CONSTRAINT uq_normal_baseline_scope_version UNIQUE (module_id, recipe, process_type, version),
    CONSTRAINT fk_normal_baseline_2 FOREIGN KEY (profile_version)
        REFERENCES parsing_profile (profile_version)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT ck_normal_baseline_process_type CHECK (
        process_type IN ('PROC', 'POST')
    ),
    CONSTRAINT ck_normal_baseline_version CHECK (
        version >= 1
    ),
    CONSTRAINT ck_normal_baseline_baseline_id_nonempty CHECK (
        length(trim(baseline_id)) > 0
    ),
    CONSTRAINT ck_normal_baseline_module_id_nonempty CHECK (
        length(trim(module_id)) > 0
    ),
    CONSTRAINT ck_normal_baseline_recipe_nonempty CHECK (
        length(trim(recipe)) > 0
    ),
    CONSTRAINT ck_normal_baseline_metrics_json CHECK (
        CASE WHEN json_valid(metrics_json) THEN json_type(metrics_json) = 'object' ELSE 0 END
    )
) STRICT;
CREATE TABLE parsed_event (
    -- 분석 작업 ID
    job_id TEXT NOT NULL,
    -- DATA 원문 이벤트 ID
    event_id TEXT NOT NULL,
    -- 작업 내 파일 ID
    file_id TEXT NOT NULL,
    -- 작업 내 실행 ID
    execution_id TEXT,
    -- 0 이상 행 시작 바이트
    byte_offset INTEGER NOT NULL,
    -- DATA가 추출한 대표 PM
    pm TEXT,
    -- DATA 현지 시각 문자열; 소수 초 원형 유지
    ts TEXT,
    -- 원문 서브모듈
    submodule TEXT,
    -- 그 줄에 실제 함수 이름이 있을 때만 값 존재
    function TEXT,
    -- DATA `args`
    args_json TEXT NOT NULL DEFAULT '[]',
    -- `SUCCESS`, `ABORTED` 등 원문 상태
    status TEXT,
    -- 기존 `EventType` 16종
    event_type TEXT,
    -- 공정 이벤트의 `PROC`, `POST`
    process_type TEXT,
    -- `ERROR`, `WARN`, `INFO`, `DEBUG`
    level TEXT,
    -- `log`, `rule`
    level_source TEXT,
    -- DATA 메시지
    message TEXT NOT NULL,
    -- DATA `params`: 이름·값·단위·`kind: unknown`
    params_json TEXT NOT NULL DEFAULT '[]',
    -- DATA `attrs` 그대로
    attrs_json TEXT NOT NULL DEFAULT '{}',
    -- `ok`, `partial`, `unparsed`
    parse_status TEXT NOT NULL,
    -- 부분 성공·미해석 사유, DATA의 쉼표 연결 문자열
    unparsed_reason TEXT,
    CONSTRAINT pk_parsed_event PRIMARY KEY (job_id, event_id),
    CONSTRAINT fk_parsed_event_6 FOREIGN KEY (job_id, file_id)
        REFERENCES log_file (job_id, file_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_parsed_event_7 FOREIGN KEY (job_id, execution_id)
        REFERENCES execution (job_id, execution_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT ck_parsed_event_event_id_line CHECK (
        length(event_id) > length(rtrim(event_id, '0123456789'))
        AND substr(rtrim(event_id, '0123456789'), -1) = ':'
        AND substr(event_id, length(rtrim(event_id, '0123456789')) + 1, 1) <> '0'
    ),
    CONSTRAINT ck_parsed_event_offset CHECK (
        byte_offset >= 0
    ),
    CONSTRAINT ck_parsed_event_event_type CHECK (
        event_type IN ('process_run', 'process_end', 'process_result', 'process_note', 'step_run', 'function_run', 'function_end', 'subfunction_start', 'subfunction_end', 'runtime', 'param', 'error', 'alarm_act', 'alarm_clr', 'alarm_rcv', 'info')
    ),
    CONSTRAINT ck_parsed_event_process_type CHECK (
        process_type IN ('PROC', 'POST')
    ),
    CONSTRAINT ck_parsed_event_level CHECK (
        level IN ('ERROR', 'WARN', 'INFO', 'DEBUG')
    ),
    CONSTRAINT ck_parsed_event_level_source CHECK (
        level_source IN ('log', 'rule')
    ),
    CONSTRAINT ck_parsed_event_level_pair CHECK (
        (level IS NULL) = (level_source IS NULL)
    ),
    CONSTRAINT ck_parsed_event_parse_status CHECK (
        parse_status IN ('ok', 'partial', 'unparsed')
    ),
    CONSTRAINT ck_parsed_event_parse_reason CHECK (
        (parse_status = 'ok' AND unparsed_reason IS NULL)
        OR (parse_status IN ('partial', 'unparsed') AND unparsed_reason IS NOT NULL)
    ),
    CONSTRAINT ck_parsed_event_parse_type CHECK (
        (parse_status = 'unparsed' AND event_type IS NULL AND level IS NULL)
        OR (parse_status IN ('ok', 'partial') AND event_type IS NOT NULL)
    ),
    CONSTRAINT ck_parsed_event_process_events CHECK (
        process_type IS NULL OR (event_type IS NOT NULL
        AND event_type IN ('process_run', 'process_end', 'process_result', 'process_note', 'step_run'))
    ),
    CONSTRAINT ck_parsed_event_process_required CHECK (
        event_type IS NULL OR event_type NOT IN ('process_run', 'process_end', 'process_result', 'process_note', 'step_run')
        OR process_type IS NOT NULL OR parse_status = 'partial'
    ),
    CONSTRAINT ck_parsed_event_ts_format CHECK (
        (substr(ts, 1, 19) GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]'
        AND (length(ts) = 19 OR (length(ts) BETWEEN 21 AND 26
             AND substr(ts, 20, 1) = '.'
             AND substr(ts, 21) NOT GLOB '*[^0-9]*')))
    ),
    CONSTRAINT ck_parsed_event_job_id_nonempty CHECK (
        length(trim(job_id)) > 0
    ),
    CONSTRAINT ck_parsed_event_event_id_nonempty CHECK (
        length(trim(event_id)) > 0
    ),
    CONSTRAINT ck_parsed_event_args_json CHECK (
        CASE WHEN json_valid(args_json) THEN json_type(args_json) = 'array' ELSE 0 END
    ),
    CONSTRAINT ck_parsed_event_params_json CHECK (
        CASE WHEN json_valid(params_json) THEN json_type(params_json) = 'array' ELSE 0 END
    ),
    CONSTRAINT ck_parsed_event_attrs_json CHECK (
        CASE WHEN json_valid(attrs_json) THEN json_type(attrs_json) = 'object' ELSE 0 END
    )
) STRICT;
CREATE TABLE parsing_profile (
    -- 파싱 프로파일 버전 ID
    profile_version TEXT NOT NULL,
    -- DATA 파싱 규칙 원본
    profile_json TEXT NOT NULL,
    -- 샘플별 파일·행 참조, 규칙별 결과·성공률·검증 시각
    validation_json TEXT NOT NULL DEFAULT '{}',
    -- LLM 후보이면 모델·프롬프트 버전·샘플 범위·제안 이유·응답 정보
    generation_json TEXT NOT NULL DEFAULT '{}',
    CONSTRAINT pk_parsing_profile PRIMARY KEY (profile_version),
    CONSTRAINT ck_parsing_profile_profile_contract CHECK (
        CASE WHEN json_valid(profile_json) THEN coalesce(
        json_type(profile_json, '$.name') = 'text'
        AND length(json_extract(profile_json, '$.name')) > 0
        AND json_type(profile_json, '$.version') = 'integer'
        AND json_extract(profile_json, '$.version') >= 1
        AND json_extract(profile_json, '$.status') IN ('draft', 'validated', 'approved')
        AND json_extract(profile_json, '$.source') IN ('manual', 'llm')
        AND json_type(profile_json, '$.log_types') = 'array'
        AND json_array_length(profile_json, '$.log_types') > 0
        AND profile_version = json_extract(profile_json, '$.name') || '-v' || json_extract(profile_json, '$.version'), 0)
        ELSE 0 END
    ),
    CONSTRAINT ck_parsing_profile_profile_version_nonempty CHECK (
        length(trim(profile_version)) > 0
    ),
    CONSTRAINT ck_parsing_profile_profile_json CHECK (
        CASE WHEN json_valid(profile_json) THEN json_type(profile_json) = 'object' ELSE 0 END
    ),
    CONSTRAINT ck_parsing_profile_validation_json CHECK (
        CASE WHEN json_valid(validation_json) THEN json_type(validation_json) = 'object' ELSE 0 END
    ),
    CONSTRAINT ck_parsing_profile_generation_json CHECK (
        CASE WHEN json_valid(generation_json) THEN json_type(generation_json) = 'object' ELSE 0 END
    )
) STRICT;
INSERT INTO "parsing_profile" VALUES('기본-v11','{"name":"기본","version":11,"status":"approved","source":"manual","description":"앱 기본 프로파일. 규칙은 backend/parsing/profiles/dummy_etch.json(v11)이고 AI 없이 쓸 수 있다","log_types":[{"log_type":"sequence","file_patterns":["^(?i:sequence)_(?P<hour>\\d{2})\\.log$"],"process_file_patterns":[],"encodings":["utf-8"],"header":{"regex":"^\\[(?P<ts>[^\\]]+)\\]\\[(?P<module>[^\\]]+)\\]\\s+","ts_format":"%Y/%m/%d %H:%M:%S.%f"},"rules":[{"id":"process_run","regex":"^\\[(?P<submodule>FUNC_FNC_\\w+)\\] ===> Run PROCESS\\s+\\[\\(@RMS@\\)\\](?P<lot>\\S+?)_(?P<pj>PJ\\d+)@(?P<job_time>\\d{12}(?:\\d{2})?)/\\S*?(?P<recipe>[^/\\s]+)\\.rcp\\s+(?P<wafer>\\S+)\\s+\\S+\\s+(?P<slot>\\d+)\\s+mode\\.$","template":"[<*>] ===> Run PROCESS  [(@RMS@)]<*>_<*>@<*>/<*>.rcp <*> <*> <*> mode.","event_type":"process_run","level":null,"param_name":null},{"id":"process_run_post","regex":"^\\[(?P<submodule>FUNC_FNC_POST)\\] ===> Run PROCESS\\s+\\[\\(@RMS@\\)\\](?P<pj>PJ\\d+)@(?P<job_time>\\d{12}(?:\\d{2})?)/\\S*?(?P<recipe>[^/\\s]+)\\.rcp\\s+mode\\.$","template":"[<*>] ===> Run PROCESS  [(@RMS@)]<*>@<*>/<*>.rcp mode.","event_type":"process_run","level":null,"param_name":null},{"id":"process_run_lot_only","regex":"^\\[(?P<submodule>FUNC_FNC_\\w+)\\] ===> Run PROCESS\\s+\\[\\(@RMS@\\)\\](?P<lot>\\S+?)_(?P<pj>PJ\\d+)@(?P<job_time>\\d{12}(?:\\d{2})?)/\\S*?(?P<recipe>[^/\\s]+)\\.rcp\\s+mode\\.$","template":"[<*>] ===> Run PROCESS  [(@RMS@)]<*>_<*>@<*>/<*>.rcp mode.","event_type":"process_run","level":null,"param_name":null},{"id":"process_run_other","regex":"^\\[(?P<submodule>FUNC_FNC_\\w+)\\] ===> Run PROCESS\\s+.+$","template":"[<*>] ===> Run PROCESS <*>","event_type":"process_run","level":null,"param_name":null},{"id":"process_note_tempchk","regex":"^\\[(?P<submodule>FUNC_FNC_\\w+)\\] TempChk => .+$","template":"[<*>] TempChk => <*>","event_type":"process_note","level":null,"param_name":null},{"id":"process_note_waitendalc","regex":"^===> \\[(?P<submodule>FUNC_FNC_\\w+)\\] WaitEndALC is \\S+$","template":"===> [<*>] WaitEndALC is <*>","event_type":"process_note","level":null,"param_name":null},{"id":"process_note_prepare","regex":"^===> \\[(?P<submodule>FUNC_FNC_\\w+)\\] Run Prepare Process\\.$","template":"===> [<*>] Run Prepare Process.","event_type":"process_note","level":null,"param_name":null},{"id":"process_note_post","regex":"^===> \\[(?P<submodule>FUNC_FNC_\\w+)\\] Run Post Process$","template":"===> [<*>] Run Post Process","event_type":"process_note","level":null,"param_name":null},{"id":"step_run","regex":"^===> \\[(?P<submodule>FUNC_FNC_\\w+)\\] Run (?P<step_no>\\d+) Step \\[(?P<step_name>[^\\]]+)\\] Process\\.$","template":"===> [<*>] Run <*> Step [<*>] Process.","event_type":"step_run","level":null,"param_name":null},{"id":"process_end_aborted","regex":"^\\[(?P<submodule>FUNC_FNC_\\w+)\\] ===> End\\s+mode \\[(?P<status>ABORTED)\\]$","template":"[<*>] ===> End  mode [<*>]","event_type":"process_end","level":"ERROR","param_name":null},{"id":"process_end","regex":"^\\[(?P<submodule>FUNC_FNC_\\w+)\\] ===> End\\s+mode \\[(?P<status>\\w+)\\]$","template":"[<*>] ===> End  mode [<*>]","event_type":"process_end","level":null,"param_name":null},{"id":"process_result_aborted","regex":"^===> \\[(?P<submodule>FUNC_FNC_\\w+)\\] Run (?P<status>ABORTED)\\.$","template":"===> [<*>] Run <*>.","event_type":"process_result","level":"ERROR","param_name":null},{"id":"process_result","regex":"^===> \\[(?P<submodule>FUNC_FNC_\\w+)\\] Run (?P<status>SUCCESS)\\.$","template":"===> [<*>] Run <*>.","event_type":"process_result","level":null,"param_name":null},{"id":"process_error","regex":"^\\[(?P<submodule>FUNC_FNC_\\w+)\\] ERROR : (?P<error>.+?) \\(Step (?P<step_no>\\d+) \\[(?P<step_name>[^\\]]+)\\], (?P<target_submodule>\\S+) (?P<target_function>\\S+)\\)$","template":"[<*>] ERROR : <*> (Step <*> [<*>], <*> <*>)","event_type":"error","level":"ERROR","param_name":null},{"id":"function_run","regex":"^\\[(?P<submodule>\\w+)\\] ===> Run (?P<function>\\w+) (?P<args>.+?) mode\\.$","template":"[<*>] ===> Run <*> <*> mode.","event_type":"function_run","level":null,"param_name":null},{"id":"function_run_noargs","regex":"^\\[(?P<submodule>\\w+)\\] ===> Run (?P<function>\\w+) mode\\.$","template":"[<*>] ===> Run <*> mode.","event_type":"function_run","level":null,"param_name":null},{"id":"function_end_aborted","regex":"^\\[(?P<submodule>\\w+)\\] ===> End (?P<function>\\w+) mode \\[(?P<status>ABORTED)\\]$","template":"[<*>] ===> End <*> mode [<*>]","event_type":"function_end","level":"ERROR","param_name":null},{"id":"function_end","regex":"^\\[(?P<submodule>\\w+)\\] ===> End (?P<function>\\w+) mode \\[(?P<status>\\w+)\\]$","template":"[<*>] ===> End <*> mode [<*>]","event_type":"function_end","level":null,"param_name":null}],"level_group":null,"level_map":{},"level_default":"INFO","continuation":false,"process_type_map":{"FUNC_FNC_PROC":"PROC","FUNC_FNC_POST":"POST"}},{"log_type":"submodule","file_patterns":["^(?!(?i:sequence)_\\d{2}\\.log$)(?P<submodule>[A-Z]\\w*?)_(?P<hour>\\d{2})\\.log$"],"process_file_patterns":["^(?P<submodule>FUNC_FNC_(?:PROC|POST))_(?P<hour>\\d{2})\\.log$"],"encodings":["utf-8"],"header":{"regex":"^\\[(?P<ts>[^\\]]+)\\]\\[(?P<module>[^\\]]+)\\]\\s+(?:\\(\\s*[^)]+?\\s*\\)\\s+)?","ts_format":"%Y/%m/%d %H:%M:%S.%f"},"rules":[{"id":"process_run","regex":"^\\[(?P<submodule>FUNC_FNC_\\w+)\\] ===> Run PROCESS\\s+\\[\\(@RMS@\\)\\](?P<lot>\\S+?)_(?P<pj>PJ\\d+)@(?P<job_time>\\d{12}(?:\\d{2})?)/\\S*?(?P<recipe>[^/\\s]+)\\.rcp\\s+(?P<wafer>\\S+)\\s+\\S+\\s+(?P<slot>\\d+)\\s+mode\\.$","template":"[<*>] ===> Run PROCESS  [(@RMS@)]<*>_<*>@<*>/<*>.rcp <*> <*> <*> mode.","event_type":"process_run","level":null,"param_name":null},{"id":"process_run_post","regex":"^\\[(?P<submodule>FUNC_FNC_POST)\\] ===> Run PROCESS\\s+\\[\\(@RMS@\\)\\](?P<pj>PJ\\d+)@(?P<job_time>\\d{12}(?:\\d{2})?)/\\S*?(?P<recipe>[^/\\s]+)\\.rcp\\s+mode\\.$","template":"[<*>] ===> Run PROCESS  [(@RMS@)]<*>@<*>/<*>.rcp mode.","event_type":"process_run","level":null,"param_name":null},{"id":"process_run_lot_only","regex":"^\\[(?P<submodule>FUNC_FNC_\\w+)\\] ===> Run PROCESS\\s+\\[\\(@RMS@\\)\\](?P<lot>\\S+?)_(?P<pj>PJ\\d+)@(?P<job_time>\\d{12}(?:\\d{2})?)/\\S*?(?P<recipe>[^/\\s]+)\\.rcp\\s+mode\\.$","template":"[<*>] ===> Run PROCESS  [(@RMS@)]<*>_<*>@<*>/<*>.rcp mode.","event_type":"process_run","level":null,"param_name":null},{"id":"process_run_other","regex":"^\\[(?P<submodule>FUNC_FNC_\\w+)\\] ===> Run PROCESS\\s+.+$","template":"[<*>] ===> Run PROCESS <*>","event_type":"process_run","level":null,"param_name":null},{"id":"process_note_tempchk","regex":"^\\[(?P<submodule>FUNC_FNC_\\w+)\\] TempChk => .+$","template":"[<*>] TempChk => <*>","event_type":"process_note","level":null,"param_name":null},{"id":"process_note_waitendalc","regex":"^===> \\[(?P<submodule>FUNC_FNC_\\w+)\\] WaitEndALC is \\S+$","template":"===> [<*>] WaitEndALC is <*>","event_type":"process_note","level":null,"param_name":null},{"id":"process_note_prepare","regex":"^===> \\[(?P<submodule>FUNC_FNC_\\w+)\\] Run Prepare Process\\.$","template":"===> [<*>] Run Prepare Process.","event_type":"process_note","level":null,"param_name":null},{"id":"process_note_post","regex":"^===> \\[(?P<submodule>FUNC_FNC_\\w+)\\] Run Post Process$","template":"===> [<*>] Run Post Process","event_type":"process_note","level":null,"param_name":null},{"id":"step_run","regex":"^===> \\[(?P<submodule>FUNC_FNC_\\w+)\\] Run (?P<step_no>\\d+) Step \\[(?P<step_name>[^\\]]+)\\] Process\\.$","template":"===> [<*>] Run <*> Step [<*>] Process.","event_type":"step_run","level":null,"param_name":null},{"id":"process_end_aborted","regex":"^\\[(?P<submodule>FUNC_FNC_\\w+)\\] ===> End\\s+mode \\[(?P<status>ABORTED)\\]$","template":"[<*>] ===> End  mode [<*>]","event_type":"process_end","level":"ERROR","param_name":null},{"id":"process_end","regex":"^\\[(?P<submodule>FUNC_FNC_\\w+)\\] ===> End\\s+mode \\[(?P<status>\\w+)\\]$","template":"[<*>] ===> End  mode [<*>]","event_type":"process_end","level":null,"param_name":null},{"id":"process_result_aborted","regex":"^===> \\[(?P<submodule>FUNC_FNC_\\w+)\\] Run (?P<status>ABORTED)\\.$","template":"===> [<*>] Run <*>.","event_type":"process_result","level":"ERROR","param_name":null},{"id":"process_result","regex":"^===> \\[(?P<submodule>FUNC_FNC_\\w+)\\] Run (?P<status>SUCCESS)\\.$","template":"===> [<*>] Run <*>.","event_type":"process_result","level":null,"param_name":null},{"id":"process_error","regex":"^\\[(?P<submodule>FUNC_FNC_\\w+)\\] ERROR : (?P<error>.+?) \\(Step (?P<step_no>\\d+) \\[(?P<step_name>[^\\]]+)\\], (?P<target_submodule>\\S+) (?P<target_function>\\S+)\\)$","template":"[<*>] ERROR : <*> (Step <*> [<*>], <*> <*>)","event_type":"error","level":"ERROR","param_name":null},{"id":"function_run","regex":"^\\[(?P<submodule>\\w+)\\] ===> Run (?P<function>\\w+) (?P<args>.+?) mode\\.$","template":"[<*>] ===> Run <*> <*> mode.","event_type":"function_run","level":null,"param_name":null},{"id":"function_run_noargs","regex":"^\\[(?P<submodule>\\w+)\\] ===> Run (?P<function>\\w+) mode\\.$","template":"[<*>] ===> Run <*> mode.","event_type":"function_run","level":null,"param_name":null},{"id":"function_end_aborted","regex":"^\\[(?P<submodule>\\w+)\\] ===> End (?P<function>\\w+) mode \\[(?P<status>ABORTED)\\]$","template":"[<*>] ===> End <*> mode [<*>]","event_type":"function_end","level":"ERROR","param_name":null},{"id":"function_end","regex":"^\\[(?P<submodule>\\w+)\\] ===> End (?P<function>\\w+) mode \\[(?P<status>\\w+)\\]$","template":"[<*>] ===> End <*> mode [<*>]","event_type":"function_end","level":null,"param_name":null},{"id":"subfunction_start","regex":"^(?P<subfunction>subfunction\\d+) Start\\.$","template":"<*> Start.","event_type":"subfunction_start","level":"DEBUG","param_name":null},{"id":"subfunction_end","regex":"^(?P<subfunction>subfunction\\d+) End\\.$","template":"<*> End.","event_type":"subfunction_end","level":"DEBUG","param_name":null},{"id":"runtime","regex":"^Runtime is (?P<param_value>[\\d.]+)\\((?P<param_unit>\\w+)\\)$","template":"Runtime is <*>(<*>)","event_type":"runtime","level":"DEBUG","param_name":"runtime"},{"id":"param","regex":"^(?P<owner>submodule\\d+) (?P<param_name>\\w+) : (?P<param_value>-?[\\d.]+) (?P<param_unit>\\S+)$","template":"<*> <*> : <*> <*>","event_type":"param","level":"DEBUG","param_name":null},{"id":"param_nounit","regex":"^(?P<owner>submodule\\d+) (?P<param_name>\\w+) : (?P<param_value>-?[\\d.]+)$","template":"<*> <*> : <*>","event_type":"param","level":"DEBUG","param_name":null},{"id":"param_setpoint","regex":"^(?P<param_name>[A-Za-z][\\w ]*?) : (?P<param_value>-?[\\d.]+) (?P<param_unit>\\S+) \\(setpoint : (?P<setpoint>-?[\\d.]+) (?P<setpoint_unit>\\S+)\\)$","template":"<*> : <*> <*> (setpoint : <*> <*>)","event_type":"param","level":"DEBUG","param_name":null},{"id":"recipe","regex":"^recipe : (?P<recipe>\\S+)$","template":"recipe : <*>","event_type":"info","level":null,"param_name":null},{"id":"wafer_id","regex":"^wafer id : (?P<wafer_id>\\S+)$","template":"wafer id : <*>","event_type":"info","level":null,"param_name":null},{"id":"retry_success","regex":"^Retry SUCCESS\\.$","template":"Retry SUCCESS.","event_type":"info","level":null,"param_name":null},{"id":"gas_valve","regex":"^Gas valve (?P<valve_state>\\w+) set signal sent to HW\\.$","template":"Gas valve <*> set signal sent to HW.","event_type":"info","level":null,"param_name":null},{"id":"ellipsis","regex":"^\\.\\.\\.$","template":"...","event_type":"info","level":"DEBUG","param_name":null},{"id":"error","regex":"^ERROR : (?P<error>.+)$","template":"ERROR : <*>","event_type":"error","level":"ERROR","param_name":null},{"id":"warning","regex":"^WARNING : (?P<warning>.+)$","template":"WARNING : <*>","event_type":"info","level":"WARN","param_name":null},{"id":"alarm_occurred","regex":"^ALARM OCCURRED : \\[(?P<alarm_id>\\d+)\\] (?P<alarm_message>.+)$","template":"ALARM OCCURRED : [<*>] <*>","event_type":"alarm_act","level":"WARN","param_name":null},{"id":"alarm_cleared","regex":"^ALARM CLEARED : \\[(?P<alarm_id>\\d+)\\] (?P<alarm_message>.+)$","template":"ALARM CLEARED : [<*>] <*>","event_type":"alarm_clr","level":null,"param_name":null}],"level_group":null,"level_map":{},"level_default":"INFO","continuation":false,"process_type_map":{"FUNC_FNC_PROC":"PROC","FUNC_FNC_POST":"POST"}},{"log_type":"alarm","file_patterns":["^(?P<date>\\d{8})\\.log$"],"process_file_patterns":[],"encodings":["utf-8"],"header":{"regex":"^\\[(?P<ts>\\d{4}/\\d{2}/\\d{2} \\d{2}:\\d{2}:\\d{2}\\.\\d+)\\]\\[(?P<system>\\w+)\\] ","ts_format":"%Y/%m/%d %H:%M:%S.%f"},"rules":[{"id":"act","regex":"^\\[ACT\\]\\[(?P<alarm_id>\\d+)\\]\\[(?P<module>\\w+)\\]\\[(?P<alarm_message>[^\\]]*)\\]\\[Severity:(?P<severity>\\d+)\\]$","template":"[ACT][<*>][<*>][<*>][Severity:<*>]","event_type":"alarm_act","level":"WARN","param_name":null},{"id":"clr","regex":"^\\[CLR\\]\\[(?P<alarm_id>\\d+)\\]\\[(?P<module>\\w+)\\]\\[Severity:(?P<severity>\\d+)\\]$","template":"[CLR][<*>][<*>][Severity:<*>]","event_type":"alarm_clr","level":null,"param_name":null},{"id":"clr_no_severity","regex":"^\\[CLR\\]\\[(?P<alarm_id>\\d+)\\]\\[(?P<module>\\w+)\\]$","template":"[CLR][<*>][<*>]","event_type":"alarm_clr","level":null,"param_name":null},{"id":"rcv","regex":"^\\[RCV\\]\\[(?P<alarm_id>\\d+)\\]\\[(?P<module>\\w+)\\]\\[Severity:(?P<severity>\\d+)\\]\\[By:(?P<rcv_by>[^,]*), RID:(?P<rid>\\d+)->(?P<response>[^\\]]+)\\]$","template":"[RCV][<*>][<*>][Severity:<*>][By:<*>, RID:<*>-><*>]","event_type":"alarm_rcv","level":null,"param_name":null}],"level_group":null,"level_map":{},"level_default":"INFO","continuation":false,"process_type_map":{}}]}','{}','{}');
CREATE INDEX ix_analysis_job_1 ON analysis_job (module_id, target_date, created_at);
CREATE INDEX ix_parsed_event_2 ON parsed_event (job_id, ts, file_id, byte_offset);
CREATE INDEX ix_parsed_event_3 ON parsed_event (job_id, execution_id, ts) WHERE execution_id IS NOT NULL;
CREATE INDEX ix_execution_4 ON execution (job_id, parent_execution_id, ordinal);
CREATE INDEX ix_execution_5 ON execution (job_id, wafer_run_id);
CREATE INDEX ix_execution_6 ON execution (baseline_id);
CREATE INDEX ix_event_link_7 ON event_link (job_id, to_event_id);
CREATE INDEX ix_baseline_execution_8 ON baseline_execution (job_id, execution_id);
CREATE INDEX ix_incident_9 ON incident (job_id, execution_id);
CREATE INDEX ix_incident_evidence_10 ON incident_evidence (job_id, event_id);
CREATE INDEX ix_ai_analysis_11 ON ai_analysis (job_id, incident_id, purpose, requested_at);
CREATE TRIGGER tr_analysis_job_approved_profile_insert
BEFORE INSERT ON analysis_job
FOR EACH ROW
WHEN NOT EXISTS (
    SELECT 1 FROM parsing_profile
    WHERE profile_version = NEW.profile_version
      AND json_extract(profile_json, '$.status') = 'approved'
)
BEGIN
    SELECT RAISE(ABORT, 'approved parsing_profile required');
END;
CREATE TRIGGER tr_analysis_job_approved_profile_update
BEFORE UPDATE OF profile_version ON analysis_job
FOR EACH ROW
WHEN NOT EXISTS (
    SELECT 1 FROM parsing_profile
    WHERE profile_version = NEW.profile_version
      AND json_extract(profile_json, '$.status') = 'approved'
)
BEGIN
    SELECT RAISE(ABORT, 'approved parsing_profile required');
END;
CREATE TRIGGER tr_normal_baseline_approved_profile_insert
BEFORE INSERT ON normal_baseline
FOR EACH ROW
WHEN NOT EXISTS (
    SELECT 1 FROM parsing_profile
    WHERE profile_version = NEW.profile_version
      AND json_extract(profile_json, '$.status') = 'approved'
)
BEGIN
    SELECT RAISE(ABORT, 'approved parsing_profile required');
END;
CREATE TRIGGER tr_parsing_profile_approved_no_replace
BEFORE INSERT ON parsing_profile
FOR EACH ROW
WHEN EXISTS (
    SELECT 1 FROM parsing_profile
    WHERE profile_version = NEW.profile_version
      AND json_extract(profile_json, '$.status') = 'approved'
)
BEGIN
    SELECT RAISE(ABORT, 'approved profile is immutable; create a new version');
END;
CREATE TRIGGER tr_parsing_profile_approved_immutable
BEFORE UPDATE OF profile_version, profile_json ON parsing_profile
FOR EACH ROW
WHEN json_extract(OLD.profile_json, '$.status') = 'approved'
 AND (NEW.profile_version IS NOT OLD.profile_version OR NEW.profile_json IS NOT OLD.profile_json)
BEGIN
    SELECT RAISE(ABORT, 'approved profile is immutable; create a new version');
END;
CREATE TRIGGER tr_normal_baseline_immutable
BEFORE UPDATE ON normal_baseline
FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'normal_baseline is immutable; create a new version');
END;
CREATE TRIGGER tr_normal_baseline_no_replace
BEFORE INSERT ON normal_baseline
FOR EACH ROW
WHEN EXISTS (
    SELECT 1 FROM normal_baseline
    WHERE baseline_id = NEW.baseline_id
       OR (module_id = NEW.module_id AND recipe = NEW.recipe
           AND process_type = NEW.process_type AND version = NEW.version)
)
BEGIN
    SELECT RAISE(ABORT, 'normal_baseline is immutable; create a new version');
END;
CREATE TRIGGER tr_execution_no_parent_cycle_insert
BEFORE INSERT ON execution
FOR EACH ROW
WHEN NEW.parent_execution_id IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'execution parent cycle')
    WHERE EXISTS (
        WITH RECURSIVE ancestors(execution_id, parent_execution_id) AS (
            SELECT execution_id, parent_execution_id FROM execution
            WHERE job_id = NEW.job_id AND execution_id = NEW.parent_execution_id
            UNION
            SELECT e.execution_id, e.parent_execution_id
            FROM execution AS e JOIN ancestors AS a ON e.execution_id = a.parent_execution_id
            WHERE e.job_id = NEW.job_id
        )
        SELECT 1 FROM ancestors WHERE execution_id = NEW.execution_id
    );
END;
CREATE TRIGGER tr_execution_no_parent_cycle_update
BEFORE UPDATE OF job_id, execution_id, parent_execution_id ON execution
FOR EACH ROW
WHEN NEW.parent_execution_id IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'execution parent cycle')
    WHERE EXISTS (
        WITH RECURSIVE ancestors(execution_id, parent_execution_id) AS (
            SELECT execution_id, parent_execution_id FROM execution
            WHERE job_id = NEW.job_id AND execution_id = NEW.parent_execution_id
            UNION
            SELECT e.execution_id, e.parent_execution_id
            FROM execution AS e JOIN ancestors AS a ON e.execution_id = a.parent_execution_id
            WHERE e.job_id = NEW.job_id
        )
        SELECT 1 FROM ancestors WHERE execution_id = NEW.execution_id
    );
END;
CREATE TRIGGER error_dictionary_no_update BEFORE UPDATE ON error_dictionary
BEGIN SELECT RAISE(ABORT, 'dictionary_immutable'); END;
CREATE TRIGGER error_dictionary_no_delete BEFORE DELETE ON error_dictionary
BEGIN SELECT RAISE(ABORT, 'dictionary_immutable'); END;
CREATE TRIGGER error_dictionary_no_replace BEFORE INSERT ON error_dictionary
WHEN EXISTS (SELECT 1 FROM error_dictionary WHERE dictionary_version = NEW.dictionary_version)
BEGIN SELECT RAISE(ABORT, 'dictionary_immutable'); END;
COMMIT;
