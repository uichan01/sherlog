"""Disposable generated-regex worker; stdin/stdout only, no raw log files written."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from parsing.profile import ParsingProfile
from parsing.proposal_validation import check_sample
from parsing.sampling import LogSample
from parsing.proposal_templates import compile_templates
from parsing.proposal_stages import ProfileSettings, inspect_settings, complete_source_header,complete_observed_header
from parsing.proposal_stages import preserve_alarm_payload,generalize_verified_header_identifiers
from parsing.proposal_file_ownership import complete_file_ownership
from parsing.proposal_filename_generalization import generalize_file_patterns, repair_filename_domain
from parsing.proposal_order import resolve_order
from parsing.proposal_rule_repairs import repair_supported_rules,prepare_source_rules
from parsing.proposal_alarm_recovery import recover_observed_alarm_rules
from parsing.proposal_fields import source_observations
from parsing.proposal_process_patterns import repair_process_frames,verified_process_rules
from parsing import debug_log
import re


def main():
    try:
        raw = sys.stdin.buffer.read(8 * 1024 * 1024 + 1)
        if len(raw) > 8 * 1024 * 1024:
            raise ValueError('budget')
        data = json.loads(raw)
        sample = LogSample.model_validate(data['sample'])
        if data.get('operation') == 'settings':
            settings=ProfileSettings.model_validate_json(json.dumps(data['settings']),strict=True)
            settings=preserve_alarm_payload(settings,sample,data.get('context') or {})
            settings=generalize_verified_header_identifiers(settings,sample,data.get('context') or {})
            settings=complete_observed_header(settings,sample,data.get('context') or {})
            settings=complete_source_header(settings,sample)
            settings,file_repairs=complete_file_ownership(settings,sample,data.get('context') or {})
            settings,domain_repairs=repair_filename_domain(settings,sample,data.get('context') or {})
            file_repairs+=domain_repairs
            settings,variable_repairs=generalize_file_patterns(settings,sample,data.get('context') or {})
            file_repairs+=variable_repairs
            result=inspect_settings(settings,sample,data.get('context') or {})
            result['server_file_repairs']=file_repairs
            result['settings']=settings.model_dump(mode='json')
            wire=json.dumps(result,ensure_ascii=True,allow_nan=False).encode('ascii')
            if len(wire)>8*1024*1024:
                raise ValueError('budget')
            sys.stdout.buffer.write(wire)
            return
        profile = ParsingProfile.model_validate(data['profile'])
        if data.get('resolve_order'):
            profile,source_repairs=prepare_source_rules(profile,sample)
            header=re.compile(profile.log_types[0].header.regex)
            rows={(row.source_file,row.line_no):row for row in sample.block+sample.lines}
            examples={}
            observations={}
            source_locations={}
            for key,locations in data.get('rule_examples',{}).items():
                for location in locations:
                    row=rows.get((location['source_file'],location['line_no']))
                    found=header.match(row.text) if row else None
                    if found:
                        examples.setdefault(key,[]).append(row.text[found.end():])
                        observations.setdefault(key,[]).append(source_observations(row.text,data.get('context') or {}))
                        source_locations.setdefault(key,[]).append(dict(source_file=row.source_file,line_no=row.line_no))
            profile,process_repairs=repair_process_frames(profile,examples,source_locations)
            source_repairs+=process_repairs
            profile,metadata_repairs=prepare_source_rules(profile,sample)
            source_repairs+=metadata_repairs
            profile,result,template_issues,order=resolve_order(profile,sample,data.get('protected') or {},
                                                            data.get('context') or {})
            profile,repairs=repair_supported_rules(profile,{**result,'issues':result['issues']+template_issues},
                                                   examples,observations,source_locations)
            if repairs:
                profile,result,template_issues,order=resolve_order(profile,sample,data.get('protected') or {},
                                                                data.get('context') or {})
            repairs=source_repairs+repairs
            if data.get('recover_alarm'):
                profile,alarm_repairs=recover_observed_alarm_rules(profile,sample,result)
                if alarm_repairs:
                    profile,result,template_issues,order=resolve_order(profile,sample,data.get('protected') or {},
                                                                     data.get('context') or {})
                    repairs+=alarm_repairs
            result['server_rule_repairs']=repairs
            if repairs:
                result['review_required']['server_source_rule_repairs']=len(repairs)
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
        result['verified_process_rules']=verified_process_rules(profile,sample,result)
        wire = json.dumps(result, ensure_ascii=True, allow_nan=False).encode('ascii')
        if len(wire) > 8 * 1024 * 1024:
            raise ValueError('budget')
        sys.stdout.buffer.write(wire)
    except Exception:
        debug_log.exception('proposal_check_worker')
        sys.stdout.buffer.write(b'{"error":"validation_failed"}')


if __name__ == '__main__':
    main()
