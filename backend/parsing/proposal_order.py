"""Resolve first-match conflicts using DATA's actual source-backed validation.

Runs only in the bounded regex worker. No device names, event-type ranking,
regex length scores, model calls, or changes to generated rule contents.
"""
import heapq
import re

from parsing.proposal_templates import compile_templates
from parsing.proposal_validation import check_sample

MAX_ORDER_CHECKS=256
MAX_ORDER_PASSES=3


def check_candidate(profile,sample,protected,context):
    compiled,issues=compile_templates(profile,sample)
    checked=check_sample(sample,compiled,protected,context=context)
    return compiled,checked,issues


def resolve_order(profile,sample,protected,context):
    rules=profile.log_types[0].rules
    rows={(row.source_file,row.line_no):row for row in sample.block+sample.lines}
    edges=set()
    count=0
    evidence=[]
    for _ in range(MAX_ORDER_PASSES):
        compiled,checked,templates=check_candidate(profile,sample,protected,context)
        kind=profile.log_types[0]
        header=re.compile(kind.header.regex)
        patterns={rule.id:re.compile(rule.regex) for rule in rules}
        seen=set()
        added=False
        for issue in checked['issues']:
            losing=issue.get('rule_id')
            row=rows.get((issue['source_file'],issue['line_no']))
            if losing is None or row is None or all(p.startswith('template_') for p in issue['problems']):
                continue
            head=header.match(row.text)
            if head is None:
                continue
            message=row.text[head.end():]
            for rule in rules:
                pair=(rule.id,losing,row.source_file,row.line_no)
                if rule.id==losing or pair in seen or not patterns[rule.id].match(message):
                    continue
                seen.add(pair)
                if count>=MAX_ORDER_CHECKS:
                    return compiled,checked,templates,dict(checks=count,precedence=evidence,limit_reached=True)
                count+=1
                one=sample.model_copy(update={'block':[row],'lines':[],'total_lines':1})
                single=profile.model_copy(update={'log_types':[kind.model_copy(update={'rules':[rule]})]})
                key=f'{row.source_file}:{row.line_no}'
                old={key:protected[key]} if key in protected else {}
                _,alternative,template_issues=check_candidate(single,one,old,context)
                if not alternative['complete'] or template_issues:
                    continue
                edge=(rule.id,losing)
                if edge not in edges:
                    edges.add(edge)
                    evidence.append(dict(before=rule.id,after=losing,source_file=row.source_file,line_no=row.line_no))
                    added=True
        if not added:
            return compiled,checked,templates,dict(checks=count,precedence=evidence)
        rank={rule.id:i for i,rule in enumerate(rules)}
        incoming={rule.id:0 for rule in rules}
        children={rule.id:set() for rule in rules}
        for before,after in edges:
            children[before].add(after)
            incoming[after]+=1
        ready=[(rank[key],key) for key,n in incoming.items() if n==0]
        heapq.heapify(ready)
        ordered=[]
        while ready:
            _,key=heapq.heappop(ready)
            ordered.append(key)
            for child in children[key]:
                incoming[child]-=1
                if incoming[child]==0:
                    heapq.heappush(ready,(rank[child],child))
        if len(ordered)!=len(rules):
            # Contradictory precedence needs narrower rules, not a guessed order.
            return compiled,checked,templates,dict(checks=count,precedence=evidence,cycle=True)
        by_id={rule.id:rule for rule in rules}
        rules=[by_id[key] for key in ordered]
        profile=profile.model_copy(update={'log_types':[kind.model_copy(update={'rules':rules})]})
    compiled,checked,templates=check_candidate(profile,sample,protected,context)
    return compiled,checked,templates,dict(checks=count,precedence=evidence,passes_exhausted=True)
