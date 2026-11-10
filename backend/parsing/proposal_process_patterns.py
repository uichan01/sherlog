"""Conservative Process grammar corroborated by the actual owner messages.

Only mapped Process files/modules qualify. No device IDs, directory names,
LOT/wafer formats or normal values are embedded in these grammars.
"""
import re
from pathlib import PurePosixPath

from parsing.proposal_fields import IDENTIFIER

PREFIX=r'^(?:===>[ \t]*)?\[(?P<submodule>'+IDENTIFIER.pattern+r')\][ \t]*(?:===>[ \t]*)?'
START=re.compile(PREFIX+r'Run[ \t]+PROCESS[ \t]+(?P<reference>\S+)(?:[ \t]+(?P<args>[^\r\n]*?))?[ \t]+mode\.$')
RESULT=re.compile(PREFIX+r'Run[ \t]+(?P<status>SUCCESS|ABORTED)\.$')
END=re.compile(PREFIX+r'End(?:[ \t]+PROCESS)?[ \t]+mode[ \t]+\[(?P<status>'+IDENTIFIER.pattern+r')\]$')


def process_frame(message):
    for role,pattern in (('process_run',START),('process_result',RESULT),('process_end',END)):
        found=pattern.fullmatch(message)
        if found:return role,found
    return None


def _start_regex(found):
    reference=found['reference']
    if any(c in reference for c in '\"\'{};,'):return None
    marker=re.match(r'^\[[^\[\]\r\n]+\]',reference)
    body=reference[marker.end():] if marker else reference
    if not body:return None
    filename=re.split(r'[/\\]',body)[-1]
    if not filename:return None
    ref=r'(?P<recipe_marker>\[[^\[\]\r\n]+\])' if marker else ''
    if '/' in body or '\\' in body:
        ref+=r'(?P<recipe_reference_prefix>[^\s]*[/\\])(?P<recipe>[^/\\\s]+)'
    else:ref+=r'(?P<recipe>[^\[\]\s]+)'
    return (PREFIX+r'Run[ \t]+PROCESS[ \t]+'+ref+
            r'(?:[ \t]+(?P<args>[^\r\n]*?))?[ \t]+mode\.$'),filename


def repair_process_frames(profile,examples,locations):
    kind=profile.log_types[0]
    output,repairs=[],[]
    for rule in kind.rules:
        messages=examples.get(rule.id,[])
        source=locations.get(rule.id,[])
        frames=[process_frame(message) for message in messages]
        if (not messages or len(messages)!=len(source) or not all(frames)
                or any(not any(re.match(rx,PurePosixPath(s['source_file']).name)
                               for rx in kind.process_file_patterns) for s in source)
                or any(f[1]['submodule'] not in kind.process_type_map for f in frames)):
            output.append(rule);continue
        roles={frame[0] for frame in frames}
        if len(roles)!=1:output.append(rule);continue
        role=frames[0][0]
        if role=='process_run':
            generated=[_start_regex(frame[1]) for frame in frames]
            if not all(generated) or len({item[0] for item in generated})!=1:
                output.append(rule);continue
            regex=generated[0][0]
        elif role=='process_result':regex=RESULT.pattern
        else:regex=END.pattern
        current=re.compile(rule.regex)
        valid=rule.event_type.value==role
        for index,(message,(_,frame)) in enumerate(zip(messages,frames)):
            match=current.fullmatch(message)
            if not match or match.groupdict().get('submodule')!=frame['submodule']:
                valid=False;break
            if role!='process_run':
                if match.groupdict().get('status')!=frame['status']:valid=False
            else:
                filename=generated[index][1]
                # A volatile LOT/time/path prefix cannot be a baseline recipe key.
                if match.groupdict().get('recipe') not in (filename,filename.rsplit('.',1)[0]):valid=False
        if valid:output.append(rule);continue
        replacement=type(rule).model_validate({**rule.model_dump(mode='json'),
            'regex':regex,'template':'','event_type':role,'param_name':None})
        if not all(re.fullmatch(regex,message) for message in messages):
            output.append(rule);continue
        output.append(replacement)
        repairs.append(dict(rule_id=rule.id,repair_kind='source_process_frame',
            problems=['process_boundary_or_recipe_capture'],source_file=source[0]['source_file'],
            line_no=source[0]['line_no'],source_locations=source))
    return profile.model_copy(update={'log_types':[kind.model_copy(update={'rules':output})]}),repairs


def verified_process_rules(profile,sample,checked):
    """Export only effective, source-proven rows; execution stays in the worker."""
    kind=profile.log_types[0]
    header=re.compile(kind.header.regex)
    rules=[(rule,re.compile(rule.regex)) for rule in kind.rules]
    rows={(row.source_file,row.line_no):row for row in sample.block+sample.lines}
    messages={}
    for (source,line),row in rows.items():
        if f'{source}:{line}' not in checked['protected']:continue
        head=header.match(row.text)
        if not head:continue
        body=row.text[head.end():]
        frame=process_frame(body)
        if not frame:continue
        if frame[1]['submodule'] not in kind.process_type_map:continue
        for rule,rx in rules:
            if rx.fullmatch(body):
                if rule.event_type.value==frame[0]:messages.setdefault(rule.id,set()).add(body)
                break
    bad={issue.get('rule_id') for issue in checked['issues']}
    return [dict(rule=rule.model_dump(mode='json'),messages=sorted(messages[rule.id]),source_kind=kind.log_type)
            for rule in kind.rules if rule.id in messages and rule.id not in bad]
