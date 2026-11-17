"""Bounded model examples; the worker's complete sample is never modified."""
from copy import deepcopy
import json

from api.proposal_provider import ProposalBudgetExceeded


MAX_MODEL_ROWS=4


def _key(row):
    return row.get('source_file'),row.get('line_no')


def _failures(feedback):
    if not isinstance(feedback,dict):
        return []
    return list(feedback.get('failures') or [])+_failures(feedback.get('previous'))


def representative_rows(rows,limit,preferred=()):
    if len(rows)<=limit:
        return list(rows)
    preferred=set(preferred)
    size=lambda row:len(row.get('message',row.get('text','')))
    choices=[row for row in rows if _key(row) in preferred]
    choices += [rows[0],rows[-1],min(rows,key=size),max(rows,key=size)]
    selected=[]
    seen=set()
    for row in choices:
        if _key(row) not in seen:
            selected.append(row)
            seen.add(_key(row))
        if len(selected)>=limit:
            break
    return selected


def _compact_feedback(value,limit,group_owner,depth=0):
    if not isinstance(value,dict):
        return value
    result=deepcopy(value)
    failures=result.get('failures')
    if isinstance(failures,list):
        selected=[]
        seen=set()
        # First give each affected group a failure, then vary rule/problem/file.
        for mode in ('group','problem'):
            for index,item in enumerate(failures):
                group=group_owner.get(_key(item),str(item.get('rule_id','')).split(':')[0])
                signature=(mode,group) if mode=='group' else (mode,item.get('rule_id'),tuple(item.get('problems',[])),item.get('source_file'))
                if signature not in seen and index not in selected:
                    selected.append(index)
                    seen.add(signature)
                if len(selected)>=limit:
                    break
            if len(selected)>=limit:
                break
        result['failures']=[failures[i] for i in selected]
        result['omitted_failure_examples']=result.get('omitted_failure_examples',0)+len(failures)-len(selected)
    for key,cap in (('validated_examples',2),('rule_errors',limit),('template_variants',2),
                    ('uncaptured_variations',4)):
        if isinstance(result.get(key),list) and len(result[key])>cap:
            result['omitted_'+key]=len(result[key])-cap
            result[key]=result[key][:cap]
    if 'previous' in result:
        result['previous']=(_compact_feedback(result['previous'],limit,group_owner,depth+1)
                            if depth<1 else None)
    return result


def fit_model_examples(messages,count_tokens,input_budget,*,optional_groups=False):
    """Keep every group/schema/rule and whole source rows; shrink examples only.

    Even one representative per group may be too large. In that case fail
    before sending, rather than cutting a row/schema or weakening validation.

    optional_groups (-566) is only for the staged settings call. It writes the
    common header and file settings, and the rules stage still sends every
    group of the full sample in its own batches. When one row per group is
    still too large (real logs with many message forms), keep failing and the
    most common groups first and leave the rest, with their shape counts, out
    of this one call. The omitted counts stay visible in model_selection.
    """
    original=json.loads(messages[1]['content'])
    groups=original.get('message_groups',[])
    owner={_key(row):group['group_id'] for group in groups for row in group['lines']}
    failed={_key(row) for row in _failures(original.get('validation_feedback'))}
    available=sum(len(group['lines']) for group in groups)

    def candidate(row_limit,feedback_limit,keep=None):
        data=deepcopy(original)
        trimmed={}
        if keep is not None:
            data['message_groups']=[group for group in data.get('message_groups',[]) if group['group_id'] in keep]
            shown={group.get('shape') for group in data['message_groups']}
            sample=data.get('sample')
            if isinstance(sample,dict) and isinstance(sample.get('shapes'),list):
                kept=[shape for shape in sample['shapes'] if shape.get('shape') in shown]
                trimmed['omitted_shapes']=len(sample['shapes'])-len(kept)
                sample['shapes']=kept
            trimmed.update(provided_groups=len(data['message_groups']),omitted_groups=len(groups)-len(data['message_groups']),
                           omitted_groups_are_handled_by_rule_batches=True)
        provided=0
        for group in data.get('message_groups',[]):
            rows=group['lines']
            group['lines']=representative_rows(rows,row_limit,failed)
            group['provided_lines']=len(group['lines'])
            group['omitted_lines']=len(rows)-len(group['lines'])
            provided+=len(group['lines'])
        data['validation_feedback']=_compact_feedback(data.get('validation_feedback'),feedback_limit,owner)
        data['model_selection']=dict(available_group_rows=available,provided_group_rows=provided,
            omitted_group_rows=available-provided,max_rows_per_group=row_limit,
            full_sample_validation_required=True,worker_validation_scope='full_selected_sample',**trimmed)
        return [dict(messages[0]),{**messages[1],'content':json.dumps(data,ensure_ascii=False,separators=(',',':'))}]

    for row_limit,feedback_limit in ((MAX_MODEL_ROWS,12),(3,8),(2,4),(1,3)):
        packed=candidate(row_limit,feedback_limit)
        if count_tokens(packed)<=input_budget:
            return packed
    if optional_groups and groups:
        counts={shape.get('shape'):shape.get('count',0) for shape in (original.get('sample') or {}).get('shapes',[])
                if isinstance(shape,dict)}
        order=sorted(groups,key=lambda group:(not any(_key(row) in failed for row in group['lines']),
                                              -counts.get(group.get('shape'),len(group['lines'])),group['group_id']))
        best,low,high=None,1,len(order)
        while low<=high:  # the most groups that still fit, one row each
            middle=(low+high)//2
            packed=candidate(1,3,{group['group_id'] for group in order[:middle]})
            if count_tokens(packed)<=input_budget:
                best,low=packed,middle+1
            else:
                high=middle-1
        if best is not None:
            return best
    raise ProposalBudgetExceeded('Required groups/schema and one complete source row per group exceed context budget')
