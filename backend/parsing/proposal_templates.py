"""Build templates from actual post-header text/capture spans in the regex worker.

Never guesses a template for an unmatched rule, nor changes regex/event semantics.
Different constant frames require distinct regex rules and produce repair feedback.
"""
from collections import defaultdict
from difflib import SequenceMatcher
import re

from parsing.template_spans import named_spans
from parsing.sampling import PRIVATE


def message_groups(sample):
    grouped = defaultdict(list)
    rows = {(row.source_file,row.line_no):row for row in sample.block+sample.lines}
    for _, row in sorted(rows.items()):
        grouped[row.shape].append(row)
    return [dict(group_id=f'G{i:03d}', shape=shape, selected_lines=len(lines),
                 lines=[line.model_dump(include={'source_file','line_no','text'}) for line in lines])
            for i,(shape,lines) in enumerate(sorted(grouped.items()),1)]


def compile_templates(profile, sample):
    kind = profile.log_types[0]
    header = re.compile(kind.header.regex)
    rows = {(row.source_file,row.line_no):row for row in sample.block+sample.lines}
    frames = {rule.id:{} for rule in kind.rules}
    compiled = [(rule,re.compile(rule.regex)) for rule in kind.rules]
    effective=set()
    locations=defaultdict(list)
    blockers=defaultdict(set)
    partial={}
    for _,row in sorted(rows.items()):
        head = header.match(row.text)
        if not head:
            continue
        message = row.text[head.end():]
        # Privacy identifiers are source-observed variables even when a model
        # used an unnamed wildcard. Never freeze their masked sample spelling
        # into the runtime template used on the original files.
        private_values={match['value'] for pattern in PRIVATE for match in pattern.finditer(message)}
        private_spans={match.span() for value in private_values for match in re.finditer(
            r'(?<![A-Za-z0-9_])'+re.escape(value)+r'(?=$|[^A-Za-z0-9_]|_PJ)',message)}
        first_rule=None
        for rule,rx in compiled:
            found = rx.match(message)
            if not found:
                continue
            locations[rule.id].append(dict(source_file=row.source_file,line_no=row.line_no))
            if first_rule is None:
                effective.add(rule.id)
                first_rule=rule.id
            else:
                blockers[rule.id].add(first_rule)
                continue  # DATA parses only the first match; don't mix losing rows into its template.
            if found.end()!=len(message):
                partial.setdefault(rule.id,dict(source_file=row.source_file,line_no=row.line_no,
                    raw=row.text,message=message))
            chunks, position = [], 0
            for start,end in named_spans(found,private_spans):
                chunks.extend((message[position:start], '<*>'))
                position = end
            chunks.append(message[position:])
            template = ''.join(chunks)
            frames[rule.id].setdefault(template, dict(source_file=row.source_file,line_no=row.line_no,
                                                     raw=row.text,message=message,computed_template=template))
    output, issues = [], []
    for rule in kind.rules:
        choices = frames[rule.id]
        template = next(iter(choices),'')
        output.append(rule.model_copy(update={'template':template}))
        if rule.id in partial:
            issues.append(dict(**partial[rule.id],rule_id=rule.id,problems=['message_partial_match'],captured={}))
        if len(choices) != 1 or rule.id not in effective:
            example = next(iter(choices.values()),None)
            if example is None:
                first = next(iter(rows.values()))
                example = dict(source_file=first.source_file,line_no=first.line_no,raw=first.text,message='')
            variations=[]
            for other in list(choices)[1:4]:
                for tag,start,end,other_start,other_end in SequenceMatcher(None,template,other,autojunk=False).get_opcodes():
                    if tag!='equal':
                        left,right=start,end
                        while left>0 and not template[left-1].isspace(): left-=1
                        while right<len(template) and not template[right].isspace(): right+=1
                        other_left,other_right=other_start,other_end
                        while other_left>0 and not other[other_left-1].isspace(): other_left-=1
                        while other_right<len(other) and not other[other_right].isspace(): other_right+=1
                        variation=dict(first=template[left:right][:200],other=other[other_left:other_right][:200])
                        if variation not in variations: variations.append(variation)
            issues.append(dict(**example,rule_id=rule.id,
                problems=['template_shadowed' if rule.id not in effective and locations[rule.id] else
                          'template_unobserved' if not choices else
                          'template_ambiguous' if len(choices)>1 else 'template_shadowed'], captured={},
                template_variants=list(choices.values())[:4],uncaptured_variations=variations[:16],
                matched_locations=locations[rule.id],blocking_rule_ids=sorted(blockers[rule.id]),
                required_fixes=['원문 매칭만으로는 충분하지 않다. 캡처 밖에 남은 가변 구간을 named group으로 보존한다. '
                                '같은 regex를 복제해도 해결되지 않는다.'] if variations else []))
    updated = kind.model_copy(update={'rules':output})
    return profile.model_copy(update={'log_types':[updated]}), issues
