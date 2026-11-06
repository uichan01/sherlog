"""Bounded repairs for source-verified structural fields, never device values.

The resulting regex remains part of the saved profile and is fully revalidated.
Unknown roles/layouts stay with the model/manual review rather than being guessed.
"""
import re
from pathlib import Path
import json

from parsing.proposal_fields import IDENTIFIER, NUMBER, SCALAR, SUBFUNCTION_FRAME, function_boundary
from parsing.sampling import PRIVATE
from parsing.models import EventType, PROCESS_EVENTS
from parsing.validator import PROCESS_WORD
from parsing.proposal_source_patterns import source_error_pattern

TEXT_ASSIGNMENT=re.compile(r'(?P<field_name>[\wµμΩ][\w ./-]*?)\s*[:=]\s*(?P<field_value>\S[^\r\n]*)')
TAGGED_ERROR=re.compile(r'^\[(?P<submodule>'+IDENTIFIER.pattern+r')\][ \t]*ERROR[ \t]*:[ \t]*(?P<error>\S[^\r\n]*)$')


def _recover_reference_process_fields(pattern, rows, header):
    """Name a known PROCESS argument layout only when every observed line proves it.

    The bundled mentor profile is a source grammar, not a positional guess for
    arbitrary equipment logs. An unknown layout keeps its opaque ``args``.
    """
    compiled = re.compile(pattern)
    if 'args' not in compiled.groupindex or 'slot' in compiled.groupindex:
        return pattern
    from parsing.profile import ParsingProfile
    reference = ParsingProfile.model_validate(json.loads(
        (Path(__file__).parent / 'profiles' / 'dummy_etch.json').read_text(encoding='utf-8')))
    known = re.compile(next(rule.regex for kind in reference.log_types if kind.log_type == 'submodule'
                            for rule in kind.rules if rule.id == 'process_run'))
    matches = []
    for row in rows.values():
        head = header.match(row.text)
        body = row.text[head.end():] if head else ''
        found = compiled.match(body)
        if found and found.group('args'):
            trusted = known.fullmatch(body)
            if not trusted or found.group('args').split() != [trusted['wafer'], trusted['lot'], trusted['slot']]:
                return pattern
            matches.append((body, trusted))
    if not matches:
        return pattern
    span = next((span for span in capture_ranges(pattern)
                 if pattern[span[0]:span[1]].startswith('(?P<args>')), None)
    if span is None:
        return pattern
    replacement = r'(?P<wafer>\S+)[ \t]+(?P<lot>\S+)[ \t]+(?P<slot>\d+)'
    revised = pattern[:span[0]] + replacement + pattern[span[1]:]
    try:
        verified = re.compile(revised)
    except re.error:
        return pattern
    if any(not (candidate := verified.fullmatch(body)) or
           any(candidate[name] != trusted[name] for name in ('wafer', 'lot', 'slot'))
           for body, trusted in matches):
        return pattern
    return revised


def function_rule(verb):
    prefix=r'^(?:===>\s*)?\[(?P<submodule>'+IDENTIFIER.pattern+r')\]\s*(?:===>\s*)?'
    body=(re.escape(verb)+r'\s+(?P<function>(?!'+re.escape(PROCESS_WORD)+r'\b)'+IDENTIFIER.pattern
          +r')(?:\s+(?P<args>.*?))?\s+mode')
    return prefix+body+(r'\.$' if verb=='Run' else r'\s+\[(?P<status>'+IDENTIFIER.pattern+r')\]$')


def syntax_ranges(pattern):
    ranges=[m.span() for m in re.finditer(r'\(\?P[<=][^>)]*[>)]',pattern)]
    pos=0
    while pos<len(pattern):
        if pattern[pos]=='\\':
            pos+=2
        elif pattern[pos]=='[':
            start=pos
            pos+=1
            if pos<len(pattern) and pattern[pos]=='^': pos+=1
            if pos<len(pattern) and pattern[pos]==']': pos+=1
            while pos<len(pattern):
                if pattern[pos]=='\\': pos+=2
                elif pattern[pos]==']':
                    pos+=1
                    break
                else: pos+=1
            ranges.append((start,pos))
        else: pos+=1
    return ranges


def capture_ranges(pattern):
    ranges=[]
    for found in re.finditer(r'\(\?P<[^>]+>',pattern):
        pos=found.end()
        depth=1
        while pos<len(pattern):
            if pattern[pos]=='\\':pos+=2;continue
            if pattern[pos]=='[':
                pos+=1
                if pos<len(pattern) and pattern[pos]=='^':pos+=1
                if pos<len(pattern) and pattern[pos]==']':pos+=1
                while pos<len(pattern) and pattern[pos]!=']':
                    pos+=2 if pattern[pos]=='\\' else 1
            elif pattern[pos]=='(':depth+=1
            elif pattern[pos]==')':
                depth-=1
                if depth==0:
                    ranges.append((found.start(),pos+1))
                    break
            pos+=1
    return ranges


def preserve_opaque_arguments(pattern):
    """Name existing anonymous token atoms without changing their language.

    Process metadata has no universal LOT/wafer/slot grammar. Keep opaque
    tokens instead of guessing their meaning or leaving variable suffixes in
    the generated template. Backreferences/assertions need manual/model repair.
    """
    if re.search(r'\\[1-9]|\(\?\(|\(\?[=!]|\(\?<[=!]|\(\?P=',pattern):
        return pattern
    captures=capture_ranges(pattern)
    syntax=syntax_ranges(pattern)
    names=set(re.compile(pattern).groupindex)
    atom=r'(?:\\S|\[\^\\s\])(?:[+*?]|\{\d+(?:,\d*)?\})(?:\?)?'
    for index,found in enumerate(reversed(list(re.finditer(atom,pattern))),1):
        if any(start<=found.start()<end for start,end in captures):continue
        if any(start<=found.start()<end and not (start==found.start() and found[0].startswith('['))
               for start,end in syntax):continue
        if found.start() and pattern[found.start()-1]=='\\':continue
        name='opaque_arg_'+str(index)
        while name in names:name+='_extra'
        names.add(name)
        pattern=pattern[:found.start()]+'(?P<'+name+'>'+found[0]+')'+pattern[found.end():]
    return pattern


def preserve_unbound_parameters(raw):
    """An unnamed Process argument is metadata, never an invented parameter.

    This is a schema preparation only; generated regex is still compiled and
    checked in the worker. Non-Process rules retain the DATA parameter contract.
    """
    if not isinstance(raw,dict) or raw.get('event_type') not in {item.value for item in PROCESS_EVENTS}:
        return raw
    pattern=raw.get('regex')
    if not isinstance(pattern,str) or '(?P<param_value>' not in pattern:
        return raw
    if '(?P<param_name>' in pattern or raw.get('param_name'):
        return raw
    names=set(re.findall(r'\(\?P<([^>]+)>',pattern))
    for field in ('param_value','param_unit'):
        name='unbound_'+field
        while name in names:name+='_extra'
        pattern=pattern.replace('(?P<'+field+'>','(?P<'+name+'>')
        names.add(name)
    return {**raw,'regex':pattern,'param_name':None}


def prepare_source_rules(profile,sample):
    """Masked example identifiers cannot become runtime regex constants.

    Values come from the same privacy span definitions used by DATA sampling.
    Replacement applies only to regex literal tokens outside group declarations.
    Full source/field checks still run after this preparation.
    """
    rows={(row.source_file,row.line_no):row for row in sample.block+sample.lines}
    values={found['value'] for row in rows.values() for pattern in PRIVATE for found in pattern.finditer(row.text)
            if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',found['value'])}
    header=re.compile(profile.log_types[0].header.regex)
    output,repairs=[],[]
    for rule in profile.log_types[0].rules:
        pattern=rule.regex
        original=re.compile(pattern)
        if rule.event_type == EventType.PROCESS_RUN:
            pattern = _recover_reference_process_fields(pattern, rows, header)
        if rule.event_type in PROCESS_EVENTS and 'param_value' not in original.groupindex:
            for field in ('param_name','param_unit'):
                if 'metadata_'+field not in original.groupindex:
                    pattern=pattern.replace('(?P<'+field+'>','(?P<metadata_'+field+'>')
        if rule.event_type in PROCESS_EVENTS and 'param_value' in original.groupindex:
            matches=[]
            for row in rows.values():
                head=header.match(row.text)
                body=row.text[head.end():] if head else ''
                found=original.match(body)
                if found and found.start('param_value')>=0:
                    matches.append((body,found.start('param_value')))
            if matches and all(not re.search(r'[\w ./-]+\s*[:=]\s*$',body[:start]) for body,start in matches):
                for field in ('param_name','param_value','param_unit'):
                    if 'metadata_'+field not in original.groupindex:
                        pattern=pattern.replace('(?P<'+field+'>','(?P<metadata_'+field+'>')
        if rule.event_type in PROCESS_EVENTS and not re.search(r'\\[1-9]|\(\?\(',pattern):
            protected=syntax_ranges(pattern)+capture_ranges(pattern)
            names=set(re.compile(pattern).groupindex)
            atoms=list(re.finditer(r'\\d(?:[+*?]|\{\d+(?:,\d*)?\})?',pattern))
            for number,atom in enumerate(reversed(atoms),1):
                if any(start<=atom.start()<end for start,end in protected):continue
                if atom.start() and pattern[atom.start()-1]=='\\':continue
                name='unbound_number_'+str(number)
                while name in names:name+='_extra'
                names.add(name)
                pattern=pattern[:atom.start()]+'(?P<'+name+'>'+atom[0]+')'+pattern[atom.end():]
            pattern=preserve_opaque_arguments(pattern)
        names=set(re.compile(pattern).groupindex)
        number=0
        for value in sorted(values,key=lambda item:(-len(item),item)):
            declarations=syntax_ranges(pattern)
            matches=list(re.finditer(r'(?<![A-Za-z0-9_])'+re.escape(value)+r'(?=$|[^A-Za-z0-9_]|_PJ)',pattern))
            for found in reversed(matches):
                if any(start<=found.start()<end for start,end in declarations):
                    continue
                # Avoid replacing an escaped regex token or a character-class
                # fragment. Privacy identifiers are ordinary literal tokens.
                if found.start() and pattern[found.start()-1]=='\\':
                    continue
                number+=1
                name='private_id_'+str(number)
                while name in names:
                    number+=1
                    name='private_id_'+str(number)
                names.add(name)
                pattern=pattern[:found.start()]+'(?P<'+name+'>'+IDENTIFIER.pattern+')'+pattern[found.end():]
        if pattern!=rule.regex:
            update=dict(regex=pattern,template='')
            if 'param_value' not in re.compile(pattern).groupindex:
                update['param_name']=None
            rule=type(rule).model_validate({**rule.model_dump(mode='json'),**update})
            repairs.append(dict(rule_id=rule.id,problems=['source_metadata_or_masked_identifier_literal']))
        output.append(rule)
    return profile.model_copy(update={'log_types':[profile.log_types[0].model_copy(update={'rules':output})]}),repairs

SCALAR_RULE=(r'^(?P<param_name>[\wµμΩ][\w ./-]*?)\s*[:=]\s*'
             r'(?P<param_value>'+NUMBER.pattern+r')\s*'
             r'(?:\[?(?P<param_unit>[A-Za-z%°µμΩ][\w%°µμΩ/*^+-]{0,23})\]?)?\s*[.;]?$')


def identifier_capture(pattern,name):
    """Replace only one complete named-group body; preserve surrounding grammar."""
    marker='(?P<'+name+'>'
    start=pattern.find(marker)
    if start<0:
        return pattern
    body=start+len(marker)
    depth,in_class=1,False
    pos=body
    while pos<len(pattern):
        char=pattern[pos]
        if char=='\\':
            pos+=2
            continue
        if char=='[' and not in_class:
            in_class=True
        elif char==']' and in_class:
            in_class=False
        elif not in_class:
            if char=='(': depth+=1
            elif char==')':
                depth-=1
                if depth==0:
                    if '(?' in pattern[body:pos]:
                        return pattern  # Never discard nested fields or semantic lookarounds.
                    return pattern[:body]+IDENTIFIER.pattern+pattern[pos:]
        pos+=1
    return pattern


def repair_supported_rules(profile,checked,rule_messages=None,rule_observations=None,rule_locations=None):
    replacements={}
    repairs=[]
    by_id={rule.id:rule for rule in profile.log_types[0].rules}
    for issue in checked['issues']:
        key=issue.get('rule_id')
        if key not in by_id:
            continue
        rule=replacements.get(key,by_id[key])
        changes={}
        source_locations=[]
        repair_kind=None
        message=issue.get('message','').strip()
        if ('wrong_capture:subfunction' in issue['problems']
                and rule.event_type.value in ('subfunction_start', 'subfunction_end')):
            messages=(rule_messages or {}).get(key, [])
            locations=(rule_locations or {}).get(key, [])
            verb='Start' if rule.event_type.value=='subfunction_start' else 'End'
            if (messages and len(messages)==len(locations)
                    and all((frame:=SUBFUNCTION_FRAME.fullmatch(text)) is not None
                            and frame['verb']==verb for text in messages)):
                changes.update(regex=r'^(?P<subfunction>'+IDENTIFIER.pattern+r')[ \t]+'
                               +verb+r'\.$',param_name=None)
                source_locations=locations
                repair_kind='source_subfunction_boundary'
        if ('wrong_role:function_end_without_terminal_marker' in issue['problems']
                and rule.event_type.value=='function_end'):
            messages=(rule_messages or {}).get(key, [])
            locations=(rule_locations or {}).get(key, [])
            if (messages and len(messages)==len(locations)
                    and all(not re.search(r'\b(?:End|Completed?|Finished?)\b', text, re.IGNORECASE)
                            for text in messages)):
                changes.update(event_type='info')
                source_locations=locations
                repair_kind='source_nonterminal_state'
        # A result word in a submodule message is not a Process result. Only
        # reclassify when every source example for this rule is outside the
        # verified Process-file domain and none has a Process frame. This
        # preserves valid Process results and leaves mixed rules for review.
        if (rule.event_type.value == 'process_result'
                and 'missing_process_file_pattern' in issue['problems']
                and any(problem in issue['problems'] for problem in ('missing:submodule','process_type_unknown'))):
            from parsing.proposal_process_patterns import process_frame
            from pathlib import PurePosixPath
            messages=(rule_messages or {}).get(key, [])
            locations=(rule_locations or {}).get(key, [])
            process_patterns=profile.log_types[0].process_file_patterns
            if (messages and len(messages)==len(locations)
                    and all(process_frame(text) is None for text in messages)
                    and all(not any(re.match(pattern, PurePosixPath(loc['source_file']).name)
                                    for pattern in process_patterns) for loc in locations)):
                changes.update(event_type='info',param_name=None)
                source_locations=locations
                repair_kind='source_nonprocess_result'
        if ('missing_or_wrong_capture:submodule' in issue['problems']
                and rule.event_type.value=='error' and 'param_value' not in re.compile(rule.regex).groupindex):
            messages=(rule_messages or {}).get(key,[])
            observations=(rule_observations or {}).get(key,[])
            if messages and len(messages)==len(observations) and all(
                    (tag:=TAGGED_ERROR.fullmatch(text)) is not None
                    and fields.get('submodule',{}).get('value')==tag['submodule']
                    for text,fields in zip(messages,observations)):
                changes.update(regex=TAGGED_ERROR.pattern,event_type='error',level='ERROR',param_name=None)
                source_locations=(rule_locations or {}).get(key,[])
                repair_kind='source_error_origin'
        boundary=function_boundary(issue.get('raw',''))
        basic_fields={'submodule','function','args','status'}
        if (boundary and set(re.compile(rule.regex).groupindex)<=basic_fields
                and any(p.startswith(('identifier_probe:','missing:','wrong_capture:','missing_or_wrong_capture:','template_'))
                        for p in issue['problems'])):
            changes.update(regex=function_rule(boundary['verb']),
                           event_type='function_run' if boundary['verb']=='Run' else 'function_end',param_name=None)
        # A key/string record without an execution boundary is metadata, not
        # a new Process. Preserve the entire label and string as attributes.
        if (any(p in issue['problems'] for p in ('missing:submodule','process_type_unknown','missing_process_file_pattern'))
                and message and TEXT_ASSIGNMENT.fullmatch(message) and not SCALAR.fullmatch(message)):
            changes.update(regex='^'+TEXT_ASSIGNMENT.pattern+'$',event_type='info',param_name=None)
        if 'template_unobserved' in issue['problems']:
            messages=(rule_messages or {}).get(key,[])
            error_pattern=source_error_pattern(messages,(rule_observations or {}).get(key,[]))
            if error_pattern:
                changes.update(regex=error_pattern,event_type='error',level='ERROR',param_name=None)
                source_locations=(rule_locations or {}).get(key,[])
            elif messages and len(set(messages))==1 and messages[0].strip() and not re.search(r'\w',messages[0]):
                changes.update(regex='^'+re.escape(messages[0])+'$',event_type='info',param_name=None)
            elif messages and all(SCALAR.fullmatch(text.strip()) for text in messages):
                changes.update(regex=SCALAR_RULE,event_type='param',param_name=None)
            elif messages and all(TEXT_ASSIGNMENT.fullmatch(text.strip()) for text in messages):
                changes.update(regex='^'+TEXT_ASSIGNMENT.pattern+'$',event_type='info',param_name=None)
        for problem in issue['problems']:
            if problem.startswith('identifier_probe:'):
                field=problem.split(':',1)[1]
                if field not in ('module','submodule','function'):
                    continue
                current=changes.get('regex',rule.regex)
                updated=identifier_capture(current,field)
                if current!=updated:
                    changes['regex']=updated
            elif problem in ('missing_capture:param_value','missing_or_wrong_capture:param_unit','wrong_capture:param_name'):
                if SCALAR.fullmatch(issue.get('message','').strip()):
                    changes.update(regex=SCALAR_RULE,event_type='param',param_name=None)
            elif problem=='wrong_role:explicit_error' and re.match(r'ERROR\s*:',issue.get('message','')):
                changes.update(regex=r'^ERROR\s*:\s*(?P<error>.+)$',event_type='error',level='ERROR',param_name=None)
            elif problem=='wrong_role:explicit_warning':
                changes.update(event_type='info',level='WARN')
        if changes:
            # Validate through the same DATA model; no bypass around generated
            # regex/schema checks or the subsequent full-sample validation.
            replacement=type(rule).model_validate({**rule.model_dump(mode='json'),**changes,'template':''})
            if replacement!=rule:
                replacements[key]=replacement
                location=source_locations[0] if source_locations else issue
                repair=dict(rule_id=key,problems=issue['problems'],
                            source_file=location['source_file'],line_no=location['line_no'])
                if source_locations:
                    repair.update(repair_kind=repair_kind or 'source_error_frame',source_locations=source_locations)
                repairs.append(repair)
    kind=profile.log_types[0].model_copy(update={'rules':[replacements.get(rule.id,rule)
                                                       for rule in profile.log_types[0].rules]})
    return profile.model_copy(update={'log_types':[kind]}),repairs
