"""Evaluation must keep the chosen incident, rather than score another run."""
from pathlib import Path
import sys
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import check_toby_job_pipeline as pipeline


def test_abort_has_priority_over_an_earlier_unfinished_run(monkeypatch):
    executions = [dict(execution_id='early', execution_type='process', start_event_id='run-a', start_ts='08:00'),
                  dict(execution_id='later', execution_type='process', start_event_id='run-b', start_ts='09:00')]
    incidents = [dict(incident_id='open', execution_id='early'), dict(incident_id='abort', execution_id='later')]
    monkeypatch.setattr(pipeline, 'pages', lambda client, path: executions if path.endswith('executions') else incidents)
    class Client:
        def get(self, path):
            key = unquote(path.rsplit('/', 1)[1])
            import httpx
            return httpx.Response(200, json={'incident': {'metrics': {
                'rule_id': 'process_aborted' if key == 'abort' else 'missing_end'}}})
    client = Client()
    incident, execution, _ = pipeline.choose_incident(client, 'job')
    assert incident['incident_id'] == 'abort' and execution['start_event_id'] == 'run-b'
    # A previously selected run stays selected on the baseline-enabled job.
    incident, execution, _ = pipeline.choose_incident(client, 'job', anchor='run-a')
    assert incident['incident_id'] == 'open' and execution['start_event_id'] == 'run-a'
