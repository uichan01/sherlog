"""Scoped rule patches. No model-generated mutation of unrelated rules/identity."""
from __future__ import annotations
import json

from pydantic import Field

from api.models import ApiModel
from parsing.profile import MessageRule, ParsingProfile
from parsing.proposal_templates import message_groups


class GeneratedRule(MessageRule):
    template: str = ''  # Server-owned; replaced by source/capture construction.


class RuleReplacement(ApiModel):
    rule_id: str
    rules: list[GeneratedRule] = Field(max_length=32)


class GroupAddition(ApiModel):
    group_id: str
    rules: list[GeneratedRule] = Field(min_length=1,max_length=32)


class ProfilePatch(ApiModel):
    replacements: list[RuleReplacement] = Field(default_factory=list,max_length=128)
    additions: list[GroupAddition] = Field(default_factory=list,max_length=128)
    settings_patch: dict = Field(default_factory=dict)
    reasons: list[str] = Field(min_length=1,max_length=20)


def patch_scope(sample, checked):
    groups = message_groups(sample)
    owners = {f'{line["source_file"]}:{line["line_no"]}':group['group_id'] for group in groups for line in group['lines']}
    target_rules, target_groups, additions = set(),set(),set()
    for issue in checked['issues']:
        group = owners.get(f'{issue["source_file"]}:{issue["line_no"]}')
        if group:
            target_groups.add(group)
        if issue.get('rule_id'):
            target_rules.add(issue['rule_id'])
        elif group:
            additions.add(group)
    problems = set(checked['problem_counts'])
    settings = set()
    if problems & {'header_mismatch','ts_format_mismatch','ts_truncated','bad_format:ts',
                   'missing_capture:module','role_conflict:submodule_is_pm','missing_or_wrong_capture:submodule',
                   'identifier_probe:module'}:
        settings.add('header')
    if 'file_pattern_mismatch' in problems: settings.add('file_patterns')
    if 'missing_process_file_pattern' in problems: settings.add('process_file_patterns')
    if 'process_type_unknown' in problems: settings.add('process_type_map')
    if 'level_unmapped' in problems: settings.update(('level_group','level_map','level_default'))
    return dict(rule_ids=sorted(target_rules),add_group_ids=sorted(additions),settings_keys=sorted(settings),
                groups=[group for group in groups if group['group_id'] in target_groups])


def apply_scoped_patch(profile, patch, scope):
    replacements = {item.rule_id:item.rules for item in patch.replacements}
    if len(replacements) != len(patch.replacements):
        raise ValueError('Duplicate replacement target')
    kind = profile.log_types[0]
    existing = {rule.id for rule in kind.rules}
    if not set(replacements) <= set(scope['rule_ids']) & existing:
        raise ValueError('Replacement is outside the failed rule scope')
    if not set(patch.settings_patch) <= set(scope['settings_keys']):
        raise ValueError('Shared settings patch is outside the failed scope')
    if any(item.group_id not in scope['add_group_ids'] for item in patch.additions):
        raise ValueError('Addition is outside the unmatched group scope')
    rules = []
    for rule in kind.rules:
        rules.extend(replacements[rule.id] if rule.id in replacements else [rule])
    for item in patch.additions:
        rules.extend(item.rules)
    updated = kind.model_dump(mode='json')
    updated.update(patch.settings_patch)
    updated['rules'] = [rule.model_dump(mode='json') for rule in rules]
    value = profile.model_dump(mode='json')
    value['log_types'] = [updated]
    return ParsingProfile.model_validate_json(json.dumps(value),strict=True)
