"""Header-first proposal values and actual message previews (worker only)."""
from copy import deepcopy
from datetime import datetime
from pathlib import PurePosixPath
import re

from pydantic import create_model

from api.models import ApiModel
from parsing.profile import LogTypeProfile
from parsing.proposal_fields import source_observations, IDENTIFIER, _renamed, TAG
from parsing.proposal_templates import message_groups
from parsing.validator import PROCESS_WORD
from parsing.profile import HeaderRule
from parsing.proposal_file_ownership import file_owner_evidence, file_owner_problems
from parsing.proposal_filename_generalization import other_kind_matches, _time_slots

# Same explicit PROCESS marker recognized by DATA; no equipment/function names.
PROCESS_BOUNDARY=re.compile(r'\[(?P<submodule>[A-Za-z_][\w.:-]*)\]\s*(?:===>\s*)?'
                            r'(?:Run|End)\s+'+re.escape(PROCESS_WORD)+r'\b')

# Reuse DATA field types/defaults. A settings reply deliberately has no rules.
ProfileSettings = create_model('ProfileSettings', __base__=ApiModel, **{
    name:(field.annotation,deepcopy(field)) for name,field in LogTypeProfile.model_fields.items()
    if name not in ('rules','log_type')})

# The same structural source-location grammar already recognized by field
# validation, with every variable preserved. No source filename is fixed.
SOURCE_HEADER=(r'\(\s*(?P<code_line>\d+)\s*-\s*(?P<code_level>[A-Za-z])\s*-'
               r'\s*(?P<code_file>[^()\r\n]*?\S)\s*\)[ \t]*')


def process_settings_evidence(sample):
    """Explicit PROCESS boundaries, not names guessed from a filename alone."""
    observed={}
    for row in sample.block+sample.lines:
        found=PROCESS_BOUNDARY.search(row.text)
        if not found:
            continue
        owner=found['submodule']
        tokens=set(re.findall(r'(?<![A-Za-z])(PROC|POST)(?![A-Za-z])',owner))
        observed.setdefault((row.source_file,owner),dict(source_file=row.source_file,line_no=row.line_no,
            file_name=PurePosixPath(row.source_file).name,submodule=owner,
            explicit_type_token=next(iter(tokens)) if len(tokens)==1 else None))
    return list(observed.values())


def uncaptured_alarm_tags(raw, found):
    """Find bracket fields consumed by a header without their own capture.

    This checks preservation, not the meaning of an unknown tag. In particular,
    it does not identify a PM by its spelling or by the currently selected PM.
    """
    if 'ts' not in found.re.groupindex or found.start('ts') < 0:
        return []
    spans={found.span(name) for name in found.re.groupindex if name!='ts'}
    return [tag for tag in TAG.finditer(raw)
            if tag.start() > found.end('ts') and tag.start() < found.end()
            and tag.span('value') not in spans]


def preserve_alarm_payload(settings,sample,context):
    """Keep intermediate Alarm tags in the body instead of swallowing them.

    Only shorten a proven bracket-timestamp prefix that consumes uncaptured
    bracket fields. Values/roles of those tags remain for message rules, even
    when the alarm PM differs from the selected Process PM.
    No action names, alarm IDs, equipment names, or timestamp format are fixed.
    """
    if context.get('log_type')!='alarm':return settings
    header=re.compile(settings.header.regex)
    rows={(row.source_file,row.line_no):row for row in sample.block+sample.lines}
    if not rows:return settings
    prefixes=set()
    consumes_payload=False
    for row in rows.values():
        found=header.match(row.text)
        if not found or 'ts' not in header.groupindex:return settings
        start,end=found.span('ts')
        if start<1 or row.text[start-1]!='[' or row.text[end:end+1]!=']':return settings
        try:datetime.strptime(found['ts'],settings.header.ts_format)
        except (ValueError,TypeError):return settings
        prefixes.add(row.text[:start])
        consumes_payload|=bool(uncaptured_alarm_tags(row.text,found))
    if len(prefixes)!=1 or not consumes_payload:return settings
    from parsing.proposal_rule_repairs import capture_ranges
    spans=[(start,end) for start,end in capture_ranges(settings.header.regex)
           if settings.header.regex.startswith('(?P<ts>',start)]
    if len(spans)!=1:return settings
    start,end=spans[0]
    timestamp_group=settings.header.regex[start:end]
    if '(?' in timestamp_group[len('(?P<ts>'):]:return settings
    replacement=HeaderRule(regex='^'+re.escape(next(iter(prefixes)))+timestamp_group+r'\][ \t]*',
                           ts_format=settings.header.ts_format)
    return settings.model_copy(update={'header':replacement,'level_group':None,'level_map':{}})


def generalize_verified_header_identifiers(settings,sample,context):
    """Widen only source-confirmed groups that fail identifier rename probes."""
    from parsing.proposal_rule_repairs import identifier_capture
    pattern=settings.header.regex
    rows={(row.source_file,row.line_no):row for row in sample.block+sample.lines}
    for name in ('module','submodule','function'):
        header=re.compile(pattern)
        if name not in header.groupindex or not rows:continue
        verified=[]
        for row in rows.values():
            found=header.match(row.text)
            expected=source_observations(row.text,context).get(name)
            if (not found or not expected or list(found.span(name))!=expected['span']
                    or not IDENTIFIER.fullmatch(expected['value'])):
                break
            verified.append((row.text,found,expected))
        if len(verified)!=len(rows):continue
        fails=False
        for raw,found,expected in verified:
            start,end=expected['span']
            replacement=_renamed(expected['value'])
            probe=header.match(raw[:start]+replacement+raw[end:])
            fails|=not probe or probe.groupdict().get(name)!=replacement
        if not fails:continue
        changed=identifier_capture(pattern,name)
        updated=re.compile(changed)
        if all((new:=updated.match(raw)) is not None and new.end()==old.end()
               and new.groupdict()==old.groupdict() for raw,old,_ in verified):
            pattern=changed
    return settings.model_copy(update={'header':HeaderRule(regex=pattern,ts_format=settings.header.ts_format)})


def complete_observed_header(settings,sample,context):
    """Repair known timestamp/registered-PM spans without literal equipment IDs.

    All rows must prove the same prefix layout, including Alarm samples. Only
    punctuation may separate the timestamp and registered PM: an Alarm action
    or other uncaptured field must not become a literal part of the header.
    Unknown layouts and additional generated header fields are left unchanged.
    """
    if not context.get('selected_pm'):
        return settings
    if set(re.compile(settings.header.regex).groupindex)-{'ts','module'}:
        return settings
    fmt=settings.header.ts_format or ''
    directives={'Y':r'\d{4}','m':r'\d{2}','d':r'\d{2}','H':r'\d{2}',
                'M':r'\d{2}','S':r'\d{2}','f':r'\d{1,6}','%':'%'}
    chunks=[]
    i=0
    while i<len(fmt):
        if fmt[i]=='%':
            if i+1>=len(fmt) or fmt[i+1] not in directives:
                return settings
            chunks.append(directives[fmt[i+1]])
            i+=2
        else:
            chunks.append(re.escape(fmt[i]))
            i+=1
    if not chunks:
        return settings
    rows={(row.source_file,row.line_no):row for row in sample.block+sample.lines}
    if not rows:
        return settings
    regex=None
    for row in rows.values():
        fields=source_observations(row.text,context)
        module=fields.get('module')
        if not module:
            return settings
        timestamp=None
        for tag in TAG.finditer(row.text):
            if tag.end()>module['span'][0]: break
            try: datetime.strptime(tag['value'],fmt)
            except ValueError: continue
            timestamp=tag
            break
        if timestamp is None:
            return settings
        start,end=timestamp.span('value')
        mstart,mend=module['span']
        # Do not bake an action/severity/other variable into a reconstructed
        # prefix. Such layouts require their own validated model captures.
        if re.search(r'\w',row.text[:start]+row.text[end:mstart]):
            return settings
        if regex is None:
            regex=('^'+re.escape(row.text[:start])+'(?P<ts>'+''.join(chunks)+')'
                   +re.escape(row.text[end:mstart])+'(?P<module>'+IDENTIFIER.pattern+')'
                   +re.escape(row.text[mend:mend+1])+r'[ \t]*')
        found=re.match(regex,row.text)
        if (not found or found.span('ts')!=(start,end) or list(found.span('module'))!=module['span']):
            return settings
    return settings.model_copy(update={'header':HeaderRule(regex=regex,ts_format=fmt)})


def complete_source_header(settings,sample):
    """Promote an observed uniform code-location prefix, in the regex worker.

    A mixed/unknown layout is left unchanged; original text is never rewritten.
    Captures live in the saved DATA header so runtime and validation agree.
    """
    header=re.compile(settings.header.regex)
    location=re.compile(SOURCE_HEADER)
    if set(location.groupindex)&set(header.groupindex):
        return settings
    rows={(row.source_file,row.line_no):row for row in sample.block+sample.lines}
    if not rows:
        return settings
    for row in rows.values():
        found=header.match(row.text)
        if not found or not location.match(row.text[found.end():]):
            return settings
    return settings.model_copy(update={'header':HeaderRule(
        regex='(?:'+settings.header.regex+')[ \t]*'+SOURCE_HEADER,
        ts_format=settings.header.ts_format)})


def inspect_settings(settings, sample, context):
    """Never execute generated regex in the API/model event loop."""
    header = re.compile(settings.header.regex)
    patterns = [re.compile(rx) for rx in settings.file_patterns]
    process_patterns=[re.compile(rx) for rx in settings.process_file_patterns]
    for encoding in settings.encodings:
        ''.encode(encoding)
    issues, groups = [], message_groups(sample)
    ownership = file_owner_evidence(sample, context)
    owner_problems = file_owner_problems(settings, ownership)
    collisions = other_kind_matches(settings, context)
    source_rows={}
    for row in {(r.source_file,r.line_no):r for r in sample.block+sample.lines}.values():
        source_rows.setdefault(row.source_file,[]).append(row)
    time_problems={}
    for source, rows in source_rows.items():
        name=PurePosixPath(source).name
        owner=ownership.get(source,{})
        owner_span=owner.get('span') if owner.get('status')=='verified' else None
        expected=_time_slots(name,rows,header,settings.header.ts_format,owner_span)
        actual=next((match for rx in patterns if (match:=rx.match(name))),None)
        if actual:
            for slot in expected:
                field=slot['field']
                if actual.groupdict().get(field)!=slot['value']:
                    time_problems.setdefault(source,[]).append('missing_file_'+field+'_capture')
    total = 0
    probed=set()
    for group in groups:
        for row in group['lines']:
            total += 1
            raw = row['text']
            found = header.match(raw)
            problems=list(owner_problems.get(row['source_file'], []))+time_problems.get(row['source_file'],[])
            if collisions:
                problems.append('file_pattern_matches_other_log_type')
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
                if context.get('log_type')=='alarm' and uncaptured_alarm_tags(raw,found):
                    problems.append('consumed_without_capture:alarm_payload')
                if context.get('log_type')=='alarm' and captures.get('pm') is not None:
                    # DATA maps the named group `module` to event.pm. An attrs
                    # group named `pm` cannot be repaired once the header is frozen.
                    problems.append('wrong_header_group:pm_use_module')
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
                                   file_ownership=ownership.get(row['source_file']),
                                   filename_collisions=collisions,
                                   identifier_probes=probes if found else []))
    return dict(complete=bool(total) and not issues,total=total,passed=total-len(issues),
                issues=issues,groups=groups,file_ownership=ownership)
