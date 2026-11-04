"""Disposable generated-regex worker; stdin/stdout only, no raw log files written."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from parsing.profile import ParsingProfile
from parsing.proposal_validation import check_sample
from parsing.sampling import LogSample
from parsing.proposal_templates import compile_templates
from parsing.proposal_stages import ProfileSettings, inspect_settings
from parsing.proposal_order import resolve_order


def main():
    try:
        raw = sys.stdin.buffer.read(8 * 1024 * 1024 + 1)
        if len(raw) > 8 * 1024 * 1024:
            raise ValueError('budget')
        data = json.loads(raw)
        sample = LogSample.model_validate(data['sample'])
        if data.get('operation') == 'settings':
            result=inspect_settings(ProfileSettings.model_validate_json(json.dumps(data['settings']),strict=True),
                                    sample,data.get('context') or {})
            wire=json.dumps(result,ensure_ascii=True,allow_nan=False).encode('ascii')
            if len(wire)>8*1024*1024:
                raise ValueError('budget')
            sys.stdout.buffer.write(wire)
            return
        profile = ParsingProfile.model_validate(data['profile'])
        if data.get('resolve_order'):
            profile,result,template_issues,order=resolve_order(profile,sample,data.get('protected') or {},
                                                            data.get('context') or {})
            result['rule_order_validation']=order
        else:
            profile, template_issues = compile_templates(profile, sample)
            result = check_sample(sample, profile, data.get('protected'),
                                  context=data.get('context'))
        result['compiled_profile'] = profile.model_dump(mode='json')
        result['templates_from_source'] = len(profile.log_types[0].rules)-len({issue['rule_id'] for issue in template_issues})
        for issue in template_issues:
            result['issues'].append(issue)
            for problem in issue['problems']:
                result['problem_counts'][problem] = result['problem_counts'].get(problem,0)+1
        result['complete'] = result['complete'] and not template_issues
        wire = json.dumps(result, ensure_ascii=True, allow_nan=False).encode('ascii')
        if len(wire) > 8 * 1024 * 1024:
            raise ValueError('budget')
        sys.stdout.buffer.write(wire)
    except Exception:
        sys.stdout.buffer.write(b'{"error":"validation_failed"}')


if __name__ == '__main__':
    main()
