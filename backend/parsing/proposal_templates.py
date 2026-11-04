"""Build templates from actual post-header text/capture spans in the regex worker.

Never guesses a template for an unmatched rule, nor changes regex/event semantics.
Different constant frames require distinct regex rules and produce repair feedback.
"""
from collections import defaultdict
import re

from parsing.template_spans import named_spans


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
    for _,row in sorted(rows.items()):
        head = header.match(row.text)
        if not head:
            continue
        message = row.text[head.end():]
        for rule,rx in compiled:
            found = rx.match(message)
            if not found:
                continue
            chunks, position = [], 0
            for start,end in named_spans(found):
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
        if len(choices) != 1:
            example = next(iter(choices.values()),None)
            if example is None:
                first = next(iter(rows.values()))
                example = dict(source_file=first.source_file,line_no=first.line_no,raw=first.text,message='')
            issues.append(dict(**example,rule_id=rule.id,
                problems=['template_unobserved' if not choices else 'template_ambiguous'], captured={},
                template_variants=list(choices.values())[:4]))
    updated = kind.model_copy(update={'rules':output})
    return profile.model_copy(update={'log_types':[updated]}), issues
