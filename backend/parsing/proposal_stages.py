"""Header-first proposal values and actual message previews (worker only)."""
from copy import deepcopy
from datetime import datetime
from pathlib import PurePosixPath
import re

from pydantic import create_model

from api.models import ApiModel
from parsing.profile import LogTypeProfile
from parsing.proposal_fields import source_observations, IDENTIFIER, _renamed
from parsing.proposal_templates import message_groups
from parsing.validator import PROCESS_WORD

# Same explicit PROCESS marker recognized by DATA; no equipment/function names.
PROCESS_BOUNDARY=re.compile(r'\[(?P<submodule>[A-Za-z_][\w.:-]*)\]\s*(?:===>\s*)?'
                            r'(?:Run|End)\s+'+re.escape(PROCESS_WORD)+r'\b')

# Reuse DATA field types/defaults. A settings reply deliberately has no rules.
ProfileSettings = create_model('ProfileSettings', __base__=ApiModel, **{
    name:(field.annotation,deepcopy(field)) for name,field in LogTypeProfile.model_fields.items()
    if name not in ('rules','log_type')})


def inspect_settings(settings, sample, context):
    """Never execute generated regex in the API/model event loop."""
    header = re.compile(settings.header.regex)
    patterns = [re.compile(rx) for rx in settings.file_patterns]
    process_patterns=[re.compile(rx) for rx in settings.process_file_patterns]
    for encoding in settings.encodings:
        ''.encode(encoding)
    issues, groups = [], message_groups(sample)
    total = 0
    probed=set()
    for group in groups:
        for row in group['lines']:
            total += 1
            raw = row['text']
            found = header.match(raw)
            problems=[]
            if not any(rx.match(PurePosixPath(row['source_file']).name) for rx in patterns):
                problems.append('file_pattern_mismatch')
            fields=source_observations(raw,context)
            process=PROCESS_BOUNDARY.search(raw)
            if process:
                if not any(rx.match(PurePosixPath(row['source_file']).name) for rx in process_patterns):
                    problems.append('missing_process_file_pattern')
                if process['submodule'] not in settings.process_type_map:
                    problems.append('missing_process_type_map')
            if not found:
                problems.append('header_mismatch')
            else:
                captures={key:value for key,value in found.groupdict().items() if value is not None}
                try:
                    timestamp=datetime.strptime(captures['ts'],settings.header.ts_format)
                    if context.get('target_date') and timestamp.strftime('%Y%m%d')!=context['target_date']:
                        problems.append('bad_format:ts')
                    ts_end=found.end('ts')
                    if re.match(r'[.:,]?\d',raw[ts_end:]):
                        problems.append('ts_truncated')
                except (ValueError,TypeError,KeyError,IndexError):
                    problems.append('ts_format_mismatch')
                for name,expected in fields.items():
                    start,end=expected['span']
                    if end<=found.end() and (name not in found.re.groupindex or
                                             list(found.span(name))!=[start,end]):
                        problems.append('consumed_without_capture:'+name)
                probes=[]
                for name in ('module','submodule','function'):
                    value=captures.get(name)
                    if name in probed or not value or not IDENTIFIER.fullmatch(value):
                        continue
                    probed.add(name)
                    start,end=found.span(name)
                    replacement=_renamed(value)
                    changed=raw[:start]+replacement+raw[end:]
                    varied=header.match(changed)
                    if not varied or varied.groupdict().get(name)!=replacement:
                        problems.append('identifier_probe:'+name)
                        probes.append(dict(field=name,modified_raw=changed,expected_value=replacement))
                row.update(message=raw[found.end():],header_captures=captures,
                    source_fields=fields)
                if not row['message']:
                    problems.append('empty_message')
            if problems:
                issues.append(dict(source_file=row['source_file'],line_no=row['line_no'],raw=raw,
                                   file_name=PurePosixPath(row['source_file']).name,
                                   problems=problems,source_fields=fields,
                                   identifier_probes=probes if found else []))
    return dict(complete=bool(total) and not issues,total=total,passed=total-len(issues),
                issues=issues,groups=groups)
