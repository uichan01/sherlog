-- SHERLOG ERDCloud 가져오기용 DDL / MySQL 8.x 문법
-- 12개 테이블, 99개 컬럼, 19개 FK. 테이블과 모든 컬럼에 한글 COMMENT 포함.
-- 프로그램의 운영 DB는 SQLite이며 이 파일은 SQLite 마이그레이션이 아니다.
-- 작업마다 파일을 처음부터 한 번 읽고 완료 결과를 동결한다. 원문 확인은 append-only 가정이며 해시는 만들지 않는다.
-- 출처 source_type과 masking_scope는 analysis_job.config_json.roots에 루트별 경로와 함께 저장한다.
-- VARCHAR 길이는 ERDCloud 시각화 및 MySQL 키 표현을 위한 값이다.
-- 실제 SQLite TEXT와 DATA 이벤트 ID에 새 길이 제한을 적용하는 합의가 아니다.
-- JSON은 가져오기 호환성을 위해 LONGTEXT로 표기한다. 기본 {}와 [] 및 JSON 검증은 BE가 적용한다.
-- 로그 시각은 DATA 문자열을 그대로 저장하고, 앱 처리 시각은 UTC ISO 8601 문자열을 유지한다.
-- 순환 FK 때문에 모든 CREATE TABLE 뒤에 ALTER TABLE로 관계를 추가한다.
-- 데이터 삭제문, 샘플 로그, API 키는 포함하지 않는다.

CREATE TABLE `parsing_profile` (
  `profile_version` VARCHAR(191) NOT NULL COMMENT '파싱 프로파일 버전 ID',
  `profile_json` LONGTEXT NOT NULL COMMENT '파싱 규칙 전체(JSON)',
  `validation_json` LONGTEXT NOT NULL COMMENT '샘플별 파싱 프로파일 검증 결과(JSON)',
  `generation_json` LONGTEXT NOT NULL COMMENT 'AI 후보 생성 정보(JSON)',
  PRIMARY KEY (`profile_version`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin COMMENT='파싱 규칙 버전';

CREATE TABLE `analysis_job` (
  `job_id` CHAR(36) NOT NULL COMMENT '분석 작업 ID',
  `profile_version` VARCHAR(191) NOT NULL COMMENT '파싱 프로파일 버전 ID',
  `module_id` VARCHAR(64) NOT NULL COMMENT '분석 대상 모듈 내부 ID',
  `target_date` CHAR(8) NOT NULL COMMENT '분석 대상 공정 시작일(YYYYMMDD)',
  `status` VARCHAR(32) NOT NULL COMMENT '분석 작업 상태',
  `stage` VARCHAR(64) NULL COMMENT '현재 처리 단계',
  `progress` DOUBLE NOT NULL DEFAULT 0 COMMENT '작업 진행률(0~100)',
  `config_json` LONGTEXT NOT NULL COMMENT '분석 설정과 루트별 경로 및 출처(JSON)',
  `error_json` LONGTEXT NULL COMMENT '작업·루트·단계 실패와 부분 실패 진단(JSON)',
  `created_at` VARCHAR(32) NOT NULL COMMENT '생성 시각(UTC)',
  `started_at` VARCHAR(32) NULL COMMENT '작업 시작 시각(UTC)',
  `finished_at` VARCHAR(32) NULL COMMENT '처리 종료 시각(UTC)',
  PRIMARY KEY (`job_id`),
  KEY `ix_job_module_date` (`module_id`, `target_date`, `created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin COMMENT='분석 요청과 이력';

CREATE TABLE `log_file` (
  `job_id` CHAR(36) NOT NULL COMMENT '분석 작업 ID',
  `file_id` CHAR(36) NOT NULL COMMENT '작업 내 원본 파일 ID',
  `source_root` VARCHAR(128) NOT NULL COMMENT '로그 루트 식별자',
  `source_file` VARCHAR(512) NOT NULL COMMENT '루트 기준 원본 상대 경로',
  `log_type` VARCHAR(64) NULL COMMENT '로그 종류',
  `size_bytes` BIGINT UNSIGNED NOT NULL COMMENT '관측한 파일 크기(바이트)',
  `mtime` DOUBLE NOT NULL COMMENT '원본 수정 시각(FileState 값)',
  `read_offset` BIGINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '완성된 마지막 줄 다음 바이트 위치(향후 캐시용)',
  `line_count` BIGINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '줄바꿈으로 완성된 줄 수(향후 캐시용)',
  `parse_stats_json` LONGTEXT NOT NULL COMMENT '파일 처리 상태·실제 통계·실패 사유(JSON)',
  PRIMARY KEY (`job_id`, `file_id`),
  UNIQUE KEY `uq_log_file_source` (`job_id`, `source_root`, `source_file`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin COMMENT='원본 파일 위치와 읽은 상태';

CREATE TABLE `parsed_event` (
  `job_id` CHAR(36) NOT NULL COMMENT '분석 작업 ID',
  `event_id` VARCHAR(255) NOT NULL COMMENT '원문 이벤트 ID(루트/파일:행)',
  `file_id` CHAR(36) NOT NULL COMMENT '작업 내 원본 파일 ID',
  `execution_id` CHAR(36) NULL COMMENT '작업 내 실행 ID',
  `byte_offset` BIGINT UNSIGNED NOT NULL COMMENT '원본 행 시작 바이트 위치',
  `pm` VARCHAR(64) NULL COMMENT '대표 PM 이름',
  `ts` VARCHAR(32) NULL COMMENT 'DATA 현지 시각 문자열 원형(소수 초 자릿수 보존)',
  `submodule` VARCHAR(128) NULL COMMENT '원문 서브모듈',
  `function` VARCHAR(255) NULL COMMENT '원문에 기록된 함수 이름',
  `args_json` LONGTEXT NOT NULL COMMENT '호출 인자(JSON 배열)',
  `status` VARCHAR(32) NULL COMMENT '원문에 기록된 상태',
  `event_type` VARCHAR(32) NULL COMMENT '공통 이벤트 유형',
  `process_type` VARCHAR(8) NULL COMMENT '공정 유형(PROC 또는 POST)',
  `level` VARCHAR(16) NULL COMMENT '로그 레벨',
  `level_source` VARCHAR(8) NULL COMMENT '레벨 출처(log 또는 rule)',
  `message` LONGTEXT NOT NULL COMMENT '파싱한 원문 메시지',
  `params_json` LONGTEXT NOT NULL COMMENT '원문 파라미터 값과 단위(JSON)',
  `attrs_json` LONGTEXT NOT NULL COMMENT '고정 이름의 원문 속성과 추가 값(JSON)',
  `parse_status` VARCHAR(16) NOT NULL COMMENT '파싱 상태(ok/partial/unparsed)',
  `unparsed_reason` TEXT NULL COMMENT '부분 성공 또는 미해석 사유',
  PRIMARY KEY (`job_id`, `event_id`),
  KEY `ix_event_timeline` (`job_id`, `ts`, `file_id`, `byte_offset`),
  KEY `ix_event_execution` (`job_id`, `execution_id`, `ts`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin COMMENT='원문 한 줄의 공통 이벤트';

CREATE TABLE `execution` (
  `job_id` CHAR(36) NOT NULL COMMENT '분석 작업 ID',
  `execution_id` CHAR(36) NOT NULL COMMENT '작업 내 실행 ID',
  `parent_execution_id` CHAR(36) NULL COMMENT '부모 실행 ID',
  `execution_type` VARCHAR(32) NOT NULL COMMENT '실행 계층 유형',
  `ordinal` INT UNSIGNED NOT NULL COMMENT '같은 부모 내 관측 순번',
  `step_no` INT UNSIGNED NULL COMMENT '원문 Step 번호(관측 순번과 구분)',
  `wafer_run_id` CHAR(36) NULL COMMENT 'PROC와 POST를 묶는 내부 세트 ID',
  `start_event_id` VARCHAR(255) NULL COMMENT '실제 실행 시작 근거 이벤트 ID',
  `end_event_id` VARCHAR(255) NULL COMMENT '실제 실행 종료 근거 이벤트 ID',
  `pairing_status` VARCHAR(32) NOT NULL COMMENT 'Run-End 페어링 상태',
  `baseline_id` CHAR(36) NULL COMMENT '정상 기준 버전 ID',
  `metrics_json` LONGTEXT NOT NULL COMMENT '경계·속성 근거 참조와 계산 방식 및 판단(JSON)',
  PRIMARY KEY (`job_id`, `execution_id`),
  KEY `ix_execution_parent` (`job_id`, `parent_execution_id`, `ordinal`),
  KEY `ix_execution_wafer` (`job_id`, `wafer_run_id`),
  KEY `ix_execution_baseline` (`baseline_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin COMMENT='Process·Step·Function 실행';

CREATE TABLE `event_link` (
  `job_id` CHAR(36) NOT NULL COMMENT '분석 작업 ID',
  `from_event_id` VARCHAR(255) NOT NULL COMMENT '연결 시작 원문 이벤트 ID',
  `to_event_id` VARCHAR(255) NOT NULL COMMENT '연결 대상 원문 이벤트 ID',
  `link_type` VARCHAR(32) NOT NULL COMMENT '이벤트 연결 유형',
  `certainty` VARCHAR(16) NOT NULL COMMENT '연결 확실성(confirmed/inferred)',
  `reason` TEXT NOT NULL COMMENT '이벤트 연결 근거와 판정 이유',
  PRIMARY KEY (`job_id`, `from_event_id`, `to_event_id`, `link_type`),
  KEY `ix_link_target` (`job_id`, `to_event_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin COMMENT='이벤트 사이의 연결';

CREATE TABLE `normal_baseline` (
  `baseline_id` CHAR(36) NOT NULL COMMENT '정상 기준 버전 ID',
  `profile_version` VARCHAR(191) NOT NULL COMMENT '파싱 프로파일 버전 ID',
  `module_id` VARCHAR(64) NOT NULL COMMENT '기준 대상 모듈 내부 ID',
  `recipe` VARCHAR(255) NOT NULL COMMENT '원문 레시피 이름',
  `process_type` VARCHAR(8) NOT NULL COMMENT '공정 유형(PROC 또는 POST)',
  `version` INT UNSIGNED NOT NULL COMMENT '정상 기준 버전 번호',
  `metrics_json` LONGTEXT NOT NULL COMMENT '항목별 정상 통계와 범위 및 표본 참조(JSON)',
  PRIMARY KEY (`baseline_id`),
  UNIQUE KEY `uq_baseline_scope_version` (`module_id`, `recipe`, `process_type`, `version`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin COMMENT='정상 기준 버전';

CREATE TABLE `baseline_execution` (
  `baseline_id` CHAR(36) NOT NULL COMMENT '정상 기준 버전 ID',
  `job_id` CHAR(36) NOT NULL COMMENT '분석 작업 ID',
  `execution_id` CHAR(36) NOT NULL COMMENT '작업 내 실행 ID',
  `included` TINYINT UNSIGNED NOT NULL COMMENT '학습 표본 포함 여부(1 포함/0 제외)',
  `reason` TEXT NULL COMMENT '학습 표본 포함 또는 제외 사유',
  PRIMARY KEY (`baseline_id`, `job_id`, `execution_id`),
  KEY `ix_training_execution` (`job_id`, `execution_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin COMMENT='정상 기준의 학습 표본';

CREATE TABLE `incident` (
  `job_id` CHAR(36) NOT NULL COMMENT '분석 작업 ID',
  `incident_id` CHAR(36) NOT NULL COMMENT '작업 내 사건 ID',
  `execution_id` CHAR(36) NULL COMMENT '작업 내 실행 ID',
  `candidate_type` VARCHAR(32) NOT NULL COMMENT '오류와 이상 후보 유형',
  `metrics_json` LONGTEXT NOT NULL COMMENT '오류 후보 중요도와 탐지 수치 근거(JSON)',
  `feedback_json` LONGTEXT NOT NULL COMMENT '사용자 확인과 분류 수정 이력(JSON)',
  PRIMARY KEY (`job_id`, `incident_id`),
  KEY `ix_incident_execution` (`job_id`, `execution_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin COMMENT='특이사항 후보와 알람 묶음';

CREATE TABLE `incident_evidence` (
  `job_id` CHAR(36) NOT NULL COMMENT '분석 작업 ID',
  `incident_id` CHAR(36) NOT NULL COMMENT '작업 내 사건 ID',
  `event_id` VARCHAR(255) NOT NULL COMMENT '원문 이벤트 ID(루트/파일:행)',
  `role` VARCHAR(32) NOT NULL COMMENT '사건 근거에서의 이벤트 역할',
  PRIMARY KEY (`job_id`, `incident_id`, `event_id`, `role`),
  KEY `ix_evidence_event` (`job_id`, `event_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin COMMENT='사건에서 원문으로 가는 근거';

CREATE TABLE `ai_analysis` (
  `job_id` CHAR(36) NOT NULL COMMENT '분석 작업 ID',
  `analysis_id` CHAR(36) NOT NULL COMMENT '작업 내 AI 요청 ID',
  `incident_id` CHAR(36) NOT NULL COMMENT '작업 내 사건 ID',
  `purpose` VARCHAR(32) NOT NULL COMMENT 'AI 요청 목적(선별/설명)',
  `status` VARCHAR(32) NOT NULL COMMENT 'AI 요청 처리 상태',
  `input_json` LONGTEXT NOT NULL COMMENT 'AI에 실제 전달한 근거와 요청 설정(JSON)',
  `response_json` LONGTEXT NULL COMMENT 'AI 구조화 응답과 선별 이유(JSON)',
  `validation_json` LONGTEXT NOT NULL COMMENT 'AI 응답 스키마와 원문 인용 검증 결과(JSON)',
  `error_message` TEXT NULL COMMENT 'AI 요청 실패 또는 취소 이유',
  `requested_at` VARCHAR(32) NOT NULL COMMENT 'AI 요청 시각(UTC)',
  `finished_at` VARCHAR(32) NULL COMMENT '처리 종료 시각(UTC)',
  PRIMARY KEY (`job_id`, `analysis_id`),
  KEY `ix_ai_latest` (`job_id`, `incident_id`, `purpose`, `requested_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin COMMENT='요청별 AI 선별과 설명';

-- 모든 관계는 같은 작업의 복합 FK를 유지하며 삭제와 갱신은 RESTRICT로 제한한다.
-- ERDCloud에서 job_id 연결이 다른 복합 FK로 덮어써지지 않도록 직접 작업 참조를 마지막에 선언한다.
ALTER TABLE `analysis_job`
  ADD CONSTRAINT `fk_job_profile` FOREIGN KEY (`profile_version`)
  REFERENCES `parsing_profile` (`profile_version`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `normal_baseline`
  ADD CONSTRAINT `fk_baseline_profile` FOREIGN KEY (`profile_version`)
  REFERENCES `parsing_profile` (`profile_version`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `log_file`
  ADD CONSTRAINT `fk_log_file_job` FOREIGN KEY (`job_id`)
  REFERENCES `analysis_job` (`job_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `parsed_event`
  ADD CONSTRAINT `fk_event_file` FOREIGN KEY (`job_id`, `file_id`)
  REFERENCES `log_file` (`job_id`, `file_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `parsed_event`
  ADD CONSTRAINT `fk_event_execution` FOREIGN KEY (`job_id`, `execution_id`)
  REFERENCES `execution` (`job_id`, `execution_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `execution`
  ADD CONSTRAINT `fk_execution_parent` FOREIGN KEY (`job_id`, `parent_execution_id`)
  REFERENCES `execution` (`job_id`, `execution_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `execution`
  ADD CONSTRAINT `fk_execution_start` FOREIGN KEY (`job_id`, `start_event_id`)
  REFERENCES `parsed_event` (`job_id`, `event_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `execution`
  ADD CONSTRAINT `fk_execution_end` FOREIGN KEY (`job_id`, `end_event_id`)
  REFERENCES `parsed_event` (`job_id`, `event_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `execution`
  ADD CONSTRAINT `fk_execution_baseline` FOREIGN KEY (`baseline_id`)
  REFERENCES `normal_baseline` (`baseline_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `event_link`
  ADD CONSTRAINT `fk_link_source` FOREIGN KEY (`job_id`, `from_event_id`)
  REFERENCES `parsed_event` (`job_id`, `event_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `event_link`
  ADD CONSTRAINT `fk_link_target` FOREIGN KEY (`job_id`, `to_event_id`)
  REFERENCES `parsed_event` (`job_id`, `event_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `baseline_execution`
  ADD CONSTRAINT `fk_training_baseline` FOREIGN KEY (`baseline_id`)
  REFERENCES `normal_baseline` (`baseline_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `baseline_execution`
  ADD CONSTRAINT `fk_training_execution` FOREIGN KEY (`job_id`, `execution_id`)
  REFERENCES `execution` (`job_id`, `execution_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `incident`
  ADD CONSTRAINT `fk_incident_execution` FOREIGN KEY (`job_id`, `execution_id`)
  REFERENCES `execution` (`job_id`, `execution_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `incident_evidence`
  ADD CONSTRAINT `fk_evidence_incident` FOREIGN KEY (`job_id`, `incident_id`)
  REFERENCES `incident` (`job_id`, `incident_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `incident_evidence`
  ADD CONSTRAINT `fk_evidence_event` FOREIGN KEY (`job_id`, `event_id`)
  REFERENCES `parsed_event` (`job_id`, `event_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `ai_analysis`
  ADD CONSTRAINT `fk_ai_incident` FOREIGN KEY (`job_id`, `incident_id`)
  REFERENCES `incident` (`job_id`, `incident_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `execution`
  ADD CONSTRAINT `fk_execution_job` FOREIGN KEY (`job_id`)
  REFERENCES `analysis_job` (`job_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

ALTER TABLE `incident`
  ADD CONSTRAINT `fk_incident_job` FOREIGN KEY (`job_id`)
  REFERENCES `analysis_job` (`job_id`)
  ON DELETE RESTRICT ON UPDATE RESTRICT;

CREATE TABLE `error_dictionary` (
  `dictionary_version` VARCHAR(191) NOT NULL COMMENT 'DATA 사전 버전 ID name-vN',
  `dictionary_json` LONGTEXT NOT NULL COMMENT '순서와 필드를 유지한 DATA 사전 JSON',
  PRIMARY KEY (`dictionary_version`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin COMMENT='불변 에러 분류 사전 버전';
