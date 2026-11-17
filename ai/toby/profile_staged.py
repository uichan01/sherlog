"""Bounded header-first generation with independently validated message rules."""
import asyncio
from collections import Counter
import json
import logging

from pydantic import ValidationError

from api.catalog_runner import CatalogRunner
from api.proposal_provider import (INPUT_TOKENS, OUTPUT_TOKENS, MAX_REPAIRS, MAX_GENERATION_CALLS,
    FieldValidation, InvalidProposalResponse, ProposalAttempt, ProposalBudgetExceeded, ProposalOutput)
from ai.toby.profile_patch import GeneratedRule
from ai.toby.profile_patch import ProfilePatch, apply_scoped_patch, patch_scope
from ai.toby.profile_provider import CHECK_WORKER, ProfileProposalProvider, _json
from ai.toby.profile_prompt import build_patch_messages
from ai.toby.profile_staged_prompt import (BATCH_GROUPS, EARLY_BATCHES, REPEATED, TRUNCATED, PROMPT_VERSION, RulesReply, SettingsReply,
                                          rules_messages, settings_messages)
from parsing.profile import ParsingProfile
from parsing.profile import HeaderRule
from parsing.proposal_stages import ProfileSettings
from parsing.proposal_rule_repairs import preserve_unbound_parameters
from ai.toby.profile_prompt_selection import fit_model_examples,MAX_MODEL_ROWS
from ai.toby.profile_rule_exchange import generation_session,matching,publish
from parsing.profile_quality import CoverageChoice, sample_acceptable, MIN_PARSE_PERCENT

logger=logging.getLogger('sherlog.profile_proposal')


def _schema_feedback(error):
    # Private model feedback only; never log exception messages/values.
    return dict(stage='schema',errors=([dict(field='.'.join(map(str,item['loc'])),type=item['type'],
        message=item['msg'][:500]) for item in error.errors(include_input=False,include_context=False)[:12]]
        if isinstance(error,ValidationError) else [dict(type='invalid_json_or_group_scope')]))


def failure_summary(result, attempts):
    """Counts of the last sample check for the one-line failure diagnostic (-604); no rows, names or text."""
    if not result or 'total' not in result or 'passed' not in result:
        return None
    problems = result.get('problem_counts') or Counter(
        problem for issue in result.get('issues', []) for problem in issue.get('problems', []))
    return dict(total=result['total'], passed=result['passed'] + result.get('continued', 0),
                probe_total=result.get('probe_total', 0), probe_passed=result.get('probe_passed', 0),
                problems=dict(problems), calls=len(attempts))


class _CallCap(Exception):
    """The call cap was reached after an acceptable (>=90%) snapshot already exists."""


class StagedProfileProposalProvider(ProfileProposalProvider):
    generation_session=staticmethod(generation_session)
    parallel_kinds=True
    generation_policy=dict(max_calls_per_kind=MAX_GENERATION_CALLS,max_repairs_per_stage=MAX_REPAIRS,
                           rule_batch_groups=BATCH_GROUPS,early_rule_batches=EARLY_BATCHES,final_review_passes=1,parallel_kinds=3,
                           max_model_rows_per_group=MAX_MODEL_ROWS,token_budgeted_examples=True,
                           full_sample_validation=True,minimum_parse_percent=MIN_PARSE_PERCENT)

    def _model_messages(self,messages,optional_groups=False):
        return fit_model_examples(messages,self._count,INPUT_TOKENS,optional_groups=optional_groups)

    async def count_input_tokens(self, request):
        # -566: the settings call may leave rare groups out; the rule batches still get every group.
        return self._count(self._model_messages(settings_messages(request),optional_groups=True))

    async def repair(self, request, previous, *, max_output_tokens):
        """Patch only rules implicated by newly sampled full-period failures."""
        if type(max_output_tokens) is not int or not 1 <= max_output_tokens <= OUTPUT_TOKENS:
            raise ValueError('Invalid output token budget')
        if [kind.log_type for kind in previous.log_types] != [request.sample.log_type]:
            raise InvalidProposalResponse('Repair kind mismatch',stage='schema')
        runner=CatalogRunner(timeout=10,max_workers=1)
        context=dict(selected_pm=request.selected_pm,pm_aliases=request.pm_aliases,
                     target_date=request.target_date)
        attempts=[]
        candidate=previous.model_copy(deep=True)
        feedback=None
        choice=CoverageChoice()
        last_reasons=[]

        def selected_output():
            selected, result = choice.finish()
            review={**result['review_required']}
            if not result['complete']:
                review['unparsed_sample_rows']=result['total']-result['passed']-result.get('continued',0)
            return ProposalOutput(profile_json=selected.model_dump_json(),model=self.connection.model,
                prompt_version='profile-proposal-v23-partial-coverage',reasons=last_reasons,
                usage=attempts[-1].usage,attempts=attempts,
                selection=dict(attempt=choice.attempt,reason=choice.reason,total=result['total'],
                               passed=result['passed']+result.get('continued',0)),
                field_validation=FieldValidation(sample_rows=result['total'],identifier_probes=result['probe_total'],
                    passed_identifier_probes=result['probe_passed'],review_required=review))
        try:
            for number in range(1,MAX_REPAIRS+2):
                checked=await runner.run(dict(sample=request.sample.model_dump(mode='json'),
                    profile=candidate.model_dump(mode='json'),context=context),worker=CHECK_WORKER)
                if 'error' in checked:
                    raise InvalidProposalResponse('Previous candidate could not be checked',stage='sample',reason='check_failed')
                if checked['complete']:
                    raise InvalidProposalResponse('Full-trial failures are absent from repair sample',stage='sample')
                scope=patch_scope(request.sample,checked)
                if not (scope['rule_ids'] or scope['add_group_ids'] or scope['settings_keys']):
                    raise InvalidProposalResponse('No supported scoped repair target',stage='sample')
                messages=self._model_messages(build_patch_messages(request,candidate,scope,
                    feedback or self._sample_feedback(checked)))
                count=self._count(messages)
                if count>INPUT_TOKENS:
                    raise ProposalBudgetExceeded('Scoped repair exceeds context budget')
                content,usage=self._envelope(await self._call(messages,max_output_tokens),max_output_tokens)
                try:
                    patch=ProfilePatch.model_validate_json(json.dumps(_json(content)),strict=True)
                    updated=apply_scoped_patch(candidate,patch,scope)
                    revised=await runner.run(dict(sample=request.sample.model_dump(mode='json'),
                        profile=updated.model_dump(mode='json'),context=context),worker=CHECK_WORKER)
                    if 'error' in revised:
                        raise ValueError('Patched candidate could not be checked')
                    candidate=ParsingProfile.model_validate(revised['compiled_profile'])
                    valid=bool(revised['complete'])
                except (ValueError,TypeError,KeyError,AttributeError,RecursionError):
                    valid=False
                    revised=checked
                    patch=None
                attempts.append(ProposalAttempt(attempt=number,phase='rules',
                    counted_input_tokens=count,usage=usage,
                    outcome='valid' if valid else 'sample_invalid',
                    sample_total=revised['total'],sample_passed=revised['passed']))
                if patch is not None:
                    last_reasons=patch.reasons
                if choice.consider(total=revised['total'],passed=revised['passed']+revised.get('continued',0),
                    eligible=patch is not None and sample_acceptable(revised),complete=valid,attempt=len(attempts),
                    payload=(candidate,revised)):
                    return selected_output()
                feedback=self._sample_feedback(revised)
            if choice.finish() is not None:
                return selected_output()
            raise InvalidProposalResponse('Scoped full-trial repair failed',stage='sample',
                issues=revised.get('issues',[]),summary=failure_summary(revised,attempts))
        finally:
            await runner.close()

    async def generate(self, request, *, max_output_tokens):
        if type(max_output_tokens) is not int or not 1<=max_output_tokens<=OUTPUT_TOKENS:
            raise ValueError('Invalid output token budget')
        runner=CatalogRunner(timeout=10,max_workers=1)
        attempts, reasons, protected=[],[],{}
        source_repairs={}
        file_repairs=[]
        last={}  # -604: the newest check result, for the failure summary
        choice=CoverageChoice()
        context=dict(selected_pm=request.selected_pm,pm_aliases=request.pm_aliases,target_date=request.target_date,
                     log_type=request.sample.log_type,selected_file_kinds=request.selected_file_kinds,
                     observed_submodules=request.observed_submodules)
        sample=request.sample.model_dump(mode='json')
        unconsumed=set()  # -610: first rule calls already sent, reply not yet recorded; they count toward the call cap

        async def call(messages,optional_groups=False,early=False):
            if not early and len(attempts)+len(unconsumed)>=MAX_GENERATION_CALLS:  # early calls were counted when sent
                if choice.payload is not None:  # -566: keep the best >=90% snapshot instead of discarding it
                    raise _CallCap()
                raise InvalidProposalResponse('Profile generation call limit exceeded', stage='call_limit',
                                              summary=failure_summary(last.get('result'),attempts))
            messages=self._model_messages(messages,optional_groups)
            counted=self._count(messages)
            if counted>INPUT_TOKENS:
                raise ProposalBudgetExceeded('Profile stage exceeds context budget')
            try:
                content,usage=self._envelope(await self._call(messages,max_output_tokens),max_output_tokens)
            except InvalidProposalResponse as error:
                if error.reason!='response_truncated':
                    raise
                # -610: one long-winded reply is a failed try, not the end; the caller asks again shorter or smaller
                return None,None,counted
            return content,usage,counted

        def record(phase,usage,counted,outcome,groups=(),checked=None):
            attempt=ProposalAttempt(attempt=len(attempts)+1,phase=phase,group_ids=list(groups),
                counted_input_tokens=counted,usage=usage,outcome=outcome,
                sample_total=None if checked is None else checked['total'],
                sample_passed=None if checked is None else checked['passed'])
            attempts.append(attempt)
            if checked is not None:
                last['result']=checked
            logger.info('Profile attempt: kind=%s metrics=%s',request.sample.log_type,
                        json.dumps(attempt.model_dump(mode='json'),separators=(',',':')))

        def profile_for(settings,rules):
            return ParsingProfile.model_validate_json(json.dumps(dict(name=request.name,version=request.version,
                status='draft',source='llm',description='문장별 검증을 거친 검토용 파싱 초안',
                log_types=[dict(log_type=request.sample.log_type,**settings.model_dump(mode='json'),
                                rules=[rule.model_dump(mode='json') for rule in rules.values()])])),strict=True)

        def output(checked):
            review=dict(checked['review_required'])
            if source_repairs:
                review['server_source_rule_repairs']=len(source_repairs)
            if file_repairs:
                for kind,label in (('file_submodule_capture','server_file_owner_repairs'),
                                   ('file_basename_or_owner','server_file_domain_repairs'),
                                   ('file_variable_slots','server_file_variable_repairs')):
                    if count:=sum(r['repair_kind']==kind for r in file_repairs):
                        review[label]=count
            if not checked['complete']:
                review['unparsed_sample_rows']=checked['total']-checked['passed']-checked.get('continued',0)
            return ProposalOutput(profile_json=json.dumps(checked['compiled_profile'],ensure_ascii=False),
                model=self.connection.model,prompt_version=PROMPT_VERSION,reasons=list(dict.fromkeys(reasons))[:20],
                usage=attempts[-1].usage,attempts=attempts,
                selection=dict(attempt=choice.attempt,reason=choice.reason,total=checked['total'],
                               passed=checked['passed']+checked.get('continued',0)),
                field_validation=FieldValidation(sample_rows=checked['total'],identifier_probes=checked['probe_total'],
                    passed_identifier_probes=checked['probe_passed'],review_required=review))

        cut=False  # -610: the newest reply was cut at the output limit; a final failure then names that, not the sample
        try:
            feedback=None
            settings_choice=CoverageChoice()
            for retry in range(MAX_REPAIRS+1):
                content,usage,counted=await call(settings_messages(request,feedback),optional_groups=True)
                cut=content is None
                if cut:
                    record('settings',None,counted,'schema_invalid')
                    feedback=TRUNCATED
                    continue
                try:
                    reply=SettingsReply.model_validate_json(json.dumps(_json(content)),strict=True)
                    # Header separators are server-owned. Strip horizontal space
                    # through the saved regex itself, not by changing message data.
                    normalized=HeaderRule(regex='(?:'+reply.settings.header.regex+r')[ \t]*',
                                          ts_format=reply.settings.header.ts_format)
                    reply.settings.header=normalized
                except (ValueError,TypeError,KeyError,AttributeError,RecursionError) as error:
                    feedback=dict(stage='settings_schema',error=_schema_feedback(error),previous=feedback,
                                  previous_response=content)
                    record('settings',usage,counted,'schema_invalid')
                    continue
                preview=await runner.run(dict(operation='settings',settings=reply.settings.model_dump(mode='json'),
                                              sample=sample,context=context),worker=CHECK_WORKER)
                if 'error' in preview:
                    feedback=dict(stage='settings',problems=['invalid_settings'],
                                  current_settings=reply.settings.model_dump(mode='json'))
                    record('settings',usage,counted,'sample_invalid')
                    continue
                record('settings',usage,counted,'valid' if preview['complete'] else 'sample_invalid',checked=preview)
                logger.info('Profile settings check: kind=%s problems=%s',request.sample.log_type,
                    json.dumps(dict(Counter(problem for issue in preview['issues'] for problem in issue['problems'])),
                               separators=(',',':')))
                if settings_choice.consider(total=preview['total'],passed=preview['passed'],
                    eligible=sample_acceptable(preview),complete=preview['complete'],attempt=len(attempts),
                    payload=(preview,reply.reasons)):
                    break
                feedback=dict(stage='settings',total=preview['total'],passed=preview['passed'],
                              current_settings=preview['settings'],failures=preview['issues'][:24])
            else:
                if settings_choice.finish() is None:
                    raise InvalidProposalResponse('Header/settings validation failed after bounded repairs',
                        stage='settings', issues=(preview.get('issues', []) if 'preview' in locals() else []),
                        summary=failure_summary(last.get('result'),attempts),reason='response_truncated' if cut else None)

            preview,header_reasons=settings_choice.payload
            settings=ProfileSettings.model_validate_json(json.dumps(preview['settings']),strict=True)
            file_repairs=preview.get('server_file_repairs', [])
            if file_repairs:
                reasons.append('원문으로 확인한 파일명 소속과 시각 가변부를 보완했습니다. 표본 외 파일의 종류와 본문 호환성도 검토하세요.')
            reasons.extend(header_reasons)

            all_groups=preview['groups']
            groups_by_id={group['group_id']:group for group in all_groups}
            row_owner={(row['source_file'],row['line_no']):group['group_id']
                       for group in all_groups for row in group['lines']}
            rules,owners,locked={}, {}, set()
            checked=None

            def unresolved(result):
                pending=set()
                for issue in result['issues']:
                    pending.update(owner for owner in (owners.get(issue.get('rule_id')),
                        row_owner.get((issue['source_file'],issue['line_no']))) if owner)
                return pending

            size=BATCH_GROUPS  # -610: halves after a reply is cut at the output limit
            batch_plan=[(all_groups[start:start+size],False,None)
                        for start in range(0,len(all_groups),size)]+[(None,True,None)]
            # -610: each call waits ~1s plus its output, so asking the first batches one after another was most of the
            # minute. They go out together now with no current rules; replies are checked below in plan order.
            # shortcut: a reply left unread (sample already complete, or a failure) is not in aggregate_usage.
            room=MAX_GENERATION_CALLS-len(attempts)
            for index,(batch,final_review,_) in enumerate(batch_plan[:max(0,min(EARLY_BATCHES,len(batch_plan)-1,room))]):
                task=asyncio.ensure_future(call(rules_messages(request,settings,batch,[],locked,None),early=True))
                unconsumed.add(task)
                batch_plan[index]=(batch,final_review,task)
            for position,(batch,final_review,early) in enumerate(batch_plan):
                if batch is None:
                    if rules and checked is not None:
                        pending=unresolved(checked)
                        remaining=[group for group in all_groups if group['group_id'] in pending]
                        batch_plan.extend((remaining[start:start+size],True,None)
                                          for start in range(0,len(remaining),size))
                    continue
                phase='final' if final_review else 'rules'
                if early is None:  # an early reply already answers its whole batch
                    if checked is not None:
                        pending=unresolved(checked)
                        batch=[group for group in batch if group['group_id'] in pending]
                    if not batch:
                        continue
                    if len(batch)>size:  # planned before a cut reply shrank the size
                        batch_plan.insert(position+1,(batch[size:],final_review,None))
                        batch=batch[:size]
                feedback=None
                sent=[]  # requests of this batch so far
                for retry in range(MAX_REPAIRS+1):
                    # A formerly valid broad rule may fail on a later group.
                    # Include its owner in the bounded repair scope, rather than
                    # repeatedly editing only the rule it masks.
                    if checked is not None and early is None:
                        targets={group['group_id'] for group in batch}
                        conflicts={owners.get(issue.get('rule_id')) for issue in checked['issues']
                                   if row_owner.get((issue['source_file'],issue['line_no'])) in targets}
                        batch += [group for group in all_groups if group['group_id'] in conflicts-targets][
                            :max(0,size-len(batch))]
                    expected={group['group_id'] for group in batch}
                    current=[dict(group_id=owners[key],rule=rule.model_dump(mode='json'))
                             for key,rule in rules.items() if owners[key] in expected]
                    if early is not None:
                        content,usage,counted=await early
                        unconsumed.discard(early)
                        early=None
                    else:
                        messages=rules_messages(request,settings,batch,current,locked,feedback)
                        if messages in sent:  # -610: say so once; if that was asked too, leave it to the final review
                            feedback={**(feedback or {}),'repeated':REPEATED}
                            messages=rules_messages(request,settings,batch,current,locked,feedback)
                            if messages in sent and not final_review:  # the final review's last try recovers alarms
                                break
                        sent.append(messages)
                        content,usage,counted=await call(messages)
                    cut=content is None
                    if cut:
                        record(phase,None,counted,'schema_invalid',sorted(expected))
                        if len(batch)>1:  # -610: ask about half now, the other half next
                            size=max(1,len(batch)//2)
                            batch_plan.insert(position+1,(batch[size:],final_review,None))
                            batch=batch[:size]
                        feedback=TRUNCATED
                        continue
                    try:
                        reply=RulesReply.model_validate_json(json.dumps(_json(content)),strict=True)
                        received=[item.group_id for item in reply.groups]
                        if len(set(received))!=len(received) or set(received)!=expected:
                            raise ValueError('Invalid group scope')
                    except (ValueError,TypeError,KeyError,AttributeError,RecursionError) as error:
                        previous=feedback
                        feedback=dict(stage='batch_schema',error=_schema_feedback(error),previous=previous)
                        record(phase,usage,counted,'schema_invalid',sorted(expected))
                        continue

                    # Passing peers survive even when another rule has invalid syntax.
                    for key in list(rules):
                        if owners[key] in expected and key not in locked:
                            del rules[key]
                            del owners[key]
                    schema_errors=[]
                    incoming=[]
                    for item in reply.groups:
                        seen=set()
                        for raw_rule in item.rules:
                            try:
                                normalized_rule=preserve_unbound_parameters(raw_rule)
                                shape_repaired=normalized_rule!=raw_rule
                                raw_rule=normalized_rule
                                rule=GeneratedRule.model_validate_json(json.dumps(raw_rule),strict=True)
                                key=rule.id if rule.id.startswith(item.group_id+':') else item.group_id+':'+rule.id
                                if key in seen:
                                    raise ValueError('Duplicate rule ID')
                                seen.add(key)
                                rule=rule.model_copy(update={'id':key,'template':''})
                                if key in locked and rule!=rules[key]:
                                    raise ValueError('Locked rule mutation')
                            except (ValueError,TypeError,KeyError,AttributeError,RecursionError) as error:
                                schema_errors.append(dict(group_id=item.group_id,rule=raw_rule,error=_schema_feedback(error)))
                                continue
                            rules[key]=rule
                            owners[key]=item.group_id
                            if shape_repaired:
                                source_repairs[key]=dict(rule_id=key,problems=['unnamed_process_argument'])
                            incoming.append(key)
                    # Locking protects a rule's content, not its priority. A new
                    # specific repair must be evaluated before old broad rules.
                    # Source-backed anchors and the full sample guard regressions.
                    order=list(dict.fromkeys(incoming+list(rules)))
                    rules={key:rules[key] for key in order}
                    # Identical rules requested by different groups share one
                    # implementation; do not retain untested shadow copies.
                    unique={}
                    for key in list(rules):
                        signature=rules[key].model_dump_json(exclude={'id','template'})
                        if signature in unique and key not in locked:
                            del rules[key]
                            del owners[key]
                        else:
                            unique[signature]=key
                    reasons.extend(reply.reasons)
                    for group in batch:
                        shared=matching(group,request.sample.log_type)
                        if shared is None:continue
                        existing=[key for key in rules if owners[key]==group['group_id']]
                        if any(key in locked for key in existing):continue
                        for key in existing:
                            del rules[key];del owners[key]
                        rule=GeneratedRule.model_validate(shared['rule'])
                        rules={rule.id:rule,**rules}
                        owners[rule.id]=group['group_id']
                        source_repairs[rule.id]=dict(rule_id=rule.id,
                            repair_kind='same_request_verified_process_rule',source_kind=shared['source_kind'],
                            problems=['shared_exact_source_messages'])
                    if not rules:
                        feedback=dict(stage='rule_schema',rule_errors=schema_errors)
                        record(phase,usage,counted,'schema_invalid',sorted(expected))
                        continue
                    candidate=profile_for(settings,rules)
                    rule_examples={key:[dict(source_file=row['source_file'],line_no=row['line_no'])
                                        for row in groups_by_id[owners[key]]['lines']] for key in rules}
                    checked=await runner.run(dict(profile=candidate.model_dump(mode='json'),sample=sample,
                        protected=protected,context=context,resolve_order=True,rule_examples=rule_examples,
                        recover_alarm=final_review and retry==MAX_REPAIRS),worker=CHECK_WORKER)
                    if 'error' in checked:  # -609: our checker failed, not the model; no counts of an older check
                        raise InvalidProposalResponse('Generated rules could not be validated',stage='rules',reason='check_failed')
                    source_repairs.update({item['rule_id']:item for item in checked.get('server_rule_repairs',[])})
                    for item in checked.get('server_rule_repairs',[]):
                        if item.get('repair_kind')=='source_observed_alarm_frame':
                            owner=row_owner.get((item['source_file'],item['line_no']))
                            if owner:
                                owners[item['rule_id']]=owner
                    rules={item['id']:GeneratedRule.model_validate(item).model_copy(update={'template':''})
                           for item in checked['compiled_profile']['log_types'][0]['rules']}
                    shadowed={issue['rule_id'] for issue in checked['issues']
                              if 'template_shadowed' in issue['problems'] and
                              all(f"{item['source_file']}:{item['line_no']}" in checked['protected']
                                  for item in issue.get('matched_locations',[])) and
                              bool(issue.get('matched_locations'))}
                    # An invented variation is unnecessary when the actual
                    # owner group's rows are all already validated elsewhere.
                    shadowed.update(issue['rule_id'] for issue in checked['issues']
                        if 'template_unobserved' in issue['problems'] and issue['rule_id'] in owners
                        and all(f"{row['source_file']}:{row['line_no']}" in checked['protected']
                                for row in groups_by_id[owners[issue['rule_id']]]['lines']))
                    if shadowed:
                        for key in shadowed:
                            del rules[key]
                            del owners[key]
                            locked.discard(key)
                        candidate=profile_for(settings,rules)
                        checked=await runner.run(dict(profile=candidate.model_dump(mode='json'),sample=sample,
                            protected=protected,context=context,resolve_order=True,
                            rule_examples={key:rule_examples[key] for key in rules}),worker=CHECK_WORKER)
                        if 'error' in checked:
                            raise InvalidProposalResponse('Remaining rules could not be validated',stage='rules',reason='check_failed')
                        source_repairs.update({item['rule_id']:item for item in checked.get('server_rule_repairs',[])})
                        rules={item['id']:GeneratedRule.model_validate(item).model_copy(update={'template':''})
                               for item in checked['compiled_profile']['log_types'][0]['rules']}
                    protected.update(checked['protected'])
                    bad_ids={issue.get('rule_id') for issue in checked['issues']}
                    exercised={item['rule_id'] for item in checked['examples']}
                    # Passing on an earlier subset must not lock an invalid
                    # rule forever once more forms become available.
                    locked.difference_update(bad_ids)
                    locked.update(key for key in rules if key in exercised and key not in bad_ids)
                    publish(checked.get('verified_process_rules',[]))
                    record(phase,usage,counted,'schema_invalid' if schema_errors else
                           'valid' if checked['complete'] else 'sample_invalid',sorted(expected),checked)
                    logger.info('Profile sample check: kind=%s problems=%s',request.sample.log_type,
                                json.dumps(checked['problem_counts'],separators=(',',':')))
                    if choice.consider(total=checked['total'],passed=checked['passed']+checked.get('continued',0),
                        eligible=not schema_errors and sample_acceptable(checked),
                        complete=checked['complete'] and not schema_errors,attempt=len(attempts),payload=checked):
                        return output(choice.payload)
                    pending=unresolved(checked)|{issue['group_id'] for issue in schema_errors}
                    batch=[group for group in batch if group['group_id'] in pending]
                    if not batch:
                        break
                    targets={group['group_id'] for group in batch}
                    selected=[issue for issue in checked['issues'] if targets.intersection(
                        (owners.get(issue.get('rule_id')),row_owner.get((issue['source_file'],issue['line_no']))))]
                    feedback_checked={**checked,'issues':selected,
                        'problem_counts':dict(Counter(problem for issue in selected for problem in issue['problems']))}
                    feedback=self._sample_feedback(feedback_checked)
                    feedback['rule_errors']=schema_errors
                    feedback['rule_order_validation']=checked.get('rule_order_validation',{})
                else:
                    # A failed batch must not stop later forms. Unverified rules
                    # stay editable behind verified/new rules; final full-sample
                    # validation remains mandatory before any profile is stored.
                    pending_ids={group['group_id'] for group in batch}
                    logger.info('Profile batch incomplete: kind=%s groups=%s',request.sample.log_type,sorted(pending_ids))
            if choice.finish() is not None:
                return output(choice.payload)
            raise InvalidProposalResponse('Full selected sample did not pass validation', stage='sample',
                                          issues=checked.get('issues', []) if checked else [],
                                          summary=failure_summary(checked or last.get('result'),attempts),
                                          reason='response_truncated' if cut else None)
        except _CallCap:
            choice.finish()
            return output(choice.payload)
        finally:
            for task in unconsumed:
                task.cancel()
            await asyncio.gather(*unconsumed,return_exceptions=True)
            await runner.close()
