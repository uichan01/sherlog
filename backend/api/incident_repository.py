"""Bounded projections; all evidence/AI lookups include their job key."""
from api.errors import ApiError


# Normalize fractional UTC timestamps before comparing; '.1Z' precedes 'Z'
# lexically even though it is later. Use ID only to break equal instants.
REQUEST_ORDER = "substr(a.requested_at,1,19)||'.'||substr(substr(a.requested_at,21,CASE WHEN length(a.requested_at)>20 THEN length(a.requested_at)-21 ELSE 0 END)||'000000',1,6) DESC,a.analysis_id DESC"
CLASSIFICATIONS = "('core_error','anomaly','related_alarm','reference_alarm')"


def invalid_incident():
    raise ApiError(500, 'INCIDENT_EVIDENCE_INVALID', '저장된 사건과 근거 형식을 확인하세요.')


def summaries(unit, job_id, maximum, incident_id=None):
    # Return neither large metrics/feedback nor AI input/response payloads.
    # The purpose/index-bounded scalar lookup selects one validated result.
    scope = ' AND i.incident_id=?' if incident_id is not None else ''
    args = (job_id, incident_id, maximum + 1) if incident_id is not None else (job_id, maximum + 1)
    return unit.fetchall(f'''WITH selected AS MATERIALIZED (SELECT i.job_id,i.incident_id,i.execution_id,i.candidate_type,
        (SELECT substr(e.message,1,500) FROM incident_evidence v
         JOIN parsed_event e ON e.job_id=v.job_id AND e.event_id=v.event_id
         WHERE v.job_id=i.job_id AND v.incident_id=i.incident_id
         ORDER BY (v.role='trigger') DESC,e.event_id,v.role LIMIT 1) AS message,
        (SELECT min(e.ts) FROM incident_evidence v
         JOIN parsed_event e ON e.job_id=v.job_id AND e.event_id=v.event_id
         WHERE v.job_id=i.job_id AND v.incident_id=i.incident_id) AS start_ts,
        (SELECT max(e.ts) FROM incident_evidence v
         JOIN parsed_event e ON e.job_id=v.job_id AND e.event_id=v.event_id
         WHERE v.job_id=i.job_id AND v.incident_id=i.incident_id) AS end_ts,
        (SELECT count(*) FROM incident_evidence v
         WHERE v.job_id=i.job_id AND v.incident_id=i.incident_id) AS evidence_count,
        (SELECT a.analysis_id FROM ai_analysis a
         WHERE a.job_id=i.job_id AND a.incident_id=i.incident_id AND a.status='completed'
           AND a.purpose IN ('selection','selection_and_explanation')
           AND json_extract(a.validation_json,'$.schema')='passed'
           AND json_extract(a.validation_json,'$.citations')='passed'
           AND json_extract(a.validation_json,'$.numbers')='passed'
           AND json_extract(a.validation_json,'$.claims')='passed'
           AND json_extract(a.validation_json,'$.evidence_version')='evidence-v1'
           AND json_extract(a.response_json,'$.classification') IN {CLASSIFICATIONS}
         ORDER BY {REQUEST_ORDER} LIMIT 1) AS classification_analysis_id
        FROM incident i WHERE i.job_id=?{scope} ORDER BY i.incident_id LIMIT ?)
        SELECT s.*,json_extract(a.response_json,'$.classification') AS classification FROM selected s
        LEFT JOIN ai_analysis a ON a.job_id=s.job_id AND a.analysis_id=s.classification_analysis_id''', args)
