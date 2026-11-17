"""Generalize filename slots backed by observed owners and log timestamps.

No equipment names or example hours are predefined. A single numeric token is
not automatically a time or an owner family. Repairs run in the regex worker
and are saved into DATA profiles; runtime has no scenario-specific fallback.
"""
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import PurePosixPath
import re

from parsing.proposal_fields import IDENTIFIER, _renamed, source_observations
from parsing.proposal_file_ownership import file_owner_evidence


def source_file_context(samples, context):
    """Only selected source names and explicit source tags; no extra file reads."""
    names, owners = {}, set()
    for sample in samples:
        for row in sample.block + sample.lines:
            names[row.source_file] = sample.log_type
            fields = source_observations(row.text, {**context, 'log_type': sample.log_type})
            if value := fields.get('submodule', {}).get('value'):
                owners.add(value)
    return names, sorted(owners)


def _owner_pattern(owner, known):
    family = re.fullmatch(r'(.*?)(\d+)', owner)
    if family and family[1] and sum(
            bool(re.fullmatch(re.escape(family[1])+r'\d+', other)) for other in set(known)) >= 2:
        return re.escape(family[1])+r'\d+'
    return re.escape(owner)


def _time_slots(name, rows, header, fmt, owner_span, *, min_rows=2):
    timestamps = []
    if len(rows) < min_rows:
        return []
    for row in rows:
        match = header.match(row.text)
        try:
            timestamps.append(datetime.strptime(match['ts'], fmt))
        except (TypeError, KeyError, ValueError, IndexError):
            return []
    slots = []
    for field, directive, width, pattern in (
            ('date', '%Y%m%d', 8, r'\d{8}'), ('hour', '%H', 2, r'(?:[01]\d|2[0-3])')):
        values = {stamp.strftime(directive) for stamp in timestamps}
        if len(values) != 1:
            continue
        value = next(iter(values))
        matches = [m for m in re.finditer(r'(?<![A-Za-z0-9])\d{'+str(width)+r'}(?![A-Za-z0-9])', name)
                   if m[0] == value and not (owner_span and m.start() < owner_span[1] and m.end() > owner_span[0])]
        if len(matches) == 1:
            slots.append(dict(field=field, span=matches[0].span(), value=value, pattern=pattern))
    return slots


def _pattern(name, slots, named=True):
    result, end = '^', 0
    for slot in sorted(slots, key=lambda slot: tuple(slot['span'])):
        start, stop = slot['span']
        if start < end:
            return None
        result += re.escape(name[end:start])+('(?P<'+slot['field']+'>' if named else '(?:')+slot['pattern']+')'
        end = stop
    return result+re.escape(name[end:])+'$'


def _already_general(patterns, name, slots, known):
    expected={slot['field']:slot['value'] for slot in slots}
    probes=[(name,expected)]
    for slot in slots:
        value=slot['value']
        if slot['field']=='hour':
            values=['00','23']
        elif slot['field']=='date':
            values=[(datetime.strptime(value,'%Y%m%d')+timedelta(days=1)).strftime('%Y%m%d')]
        else:
            values=[other for other in known if re.fullmatch(slot['pattern'],other)]
        a,b=slot['span']
        probes.extend((name[:a]+replacement+name[b:],{**expected,slot['field']:replacement}) for replacement in values)
    for filename, fields in probes:
        matched=next((m for rx in patterns if (m:=re.match(rx,filename))),None)
        if not matched or any(matched.groupdict().get(k)!=v for k,v in fields.items()):
            return False
    return True


def other_kind_matches(settings, context):
    """Do not turn a shared filename shape into a catch-all log kind."""
    return [dict(source_file=source, expected_log_type=kind)
            for source, kind in context.get('selected_file_kinds', {}).items()
            if kind != context.get('log_type') and any(
                re.match(pattern, PurePosixPath(source).name) for pattern in settings.file_patterns)]


def repair_filename_domain(settings, sample, context):
    """Rebuild unusable model patterns from verified basename fields only.

    Never strip a regex at '/' (slashes may occur in character classes). A
    path-pattern must actually match an observed relative path. Wrong owner
    captures require repeated explicit execution ownership in the source.
    Every peer matched by a replacement must have compatible evidence.
    """
    grouped = defaultdict(list)
    for row in {(r.source_file, r.line_no): r for r in sample.block + sample.lines}.values():
        grouped[row.source_file].append(row)
    facts = file_owner_evidence(sample, context)
    header = re.compile(settings.header.regex)
    patterns, process_patterns, repairs = list(settings.file_patterns), list(settings.process_file_patterns), []
    for original in settings.file_patterns:
        replacements, affected = [], []
        for source, rows in grouped.items():
            name = PurePosixPath(source).name
            effective = next((p for p in settings.file_patterns if re.match(p, name)), None)
            if effective is not None and effective != original:
                continue  # A valid higher-priority rule already owns this file.
            direct = re.match(original, name)
            path_match = re.match(original, source) if direct is None and '/' in source else None
            fact = facts.get(source, {})
            wrong_owner = (direct is not None and fact.get('status') == 'verified'
                           and (direct.groupdict().get('submodule') != fact['owner']
                                or list(direct.span('submodule')) != fact['span']))
            if not path_match and not wrong_owner:
                continue
            found = direct or path_match
            if any(k not in ('date', 'hour', 'submodule', 'module') for k in found.groupdict()):
                continue
            span = fact.get('span') if fact.get('status') == 'verified' else None
            slots = _time_slots(name, rows, header, settings.header.ts_format, span)
            # Existing basename time fields must agree with raw timestamps.
            if direct and any(v is not None and k in ('date', 'hour') and not any(
                    s['field'] == k and s['value'] == v and s['span'] == direct.span(k) for s in slots)
                    for k, v in direct.groupdict().items()):
                continue
            if span:
                slots.append(dict(field='submodule', span=span, value=fact['owner'],
                                  pattern=re.escape(fact['owner'])))
            if fact.get('status') == 'mixed' and found.groupdict().get('submodule') is not None:
                continue
            candidate = _pattern(name, slots)
            if not candidate or other_kind_matches(settings.model_copy(update={'file_patterns': [candidate]}), context):
                continue
            # A sparse rotation may have no ownership evidence. In that case
            # repair only the verified filename, without widening its time slot.
            candidates = [candidate, _pattern(name, [{**s, 'pattern':re.escape(s['value'])} for s in slots])]
            for candidate in dict.fromkeys(candidates):
                compatible = True
                for peer, peer_rows in grouped.items():
                    match = re.match(candidate, PurePosixPath(peer).name)
                    if match is None:
                        continue
                    peer_fact = facts.get(peer, {})
                    expected = {s['field']: s['value'] for s in _time_slots(PurePosixPath(peer).name,
                        peer_rows, header, settings.header.ts_format, peer_fact.get('span'))}
                    if span:
                        expected['submodule'] = peer_fact.get('owner') if peer_fact.get('status') == 'verified' else None
                    if any(v != expected.get(k) for k, v in match.groupdict().items()):
                        compatible = False
                        break
                if compatible:
                    replacements.append(candidate)
                    affected.append(source)
                    break
        if not replacements:
            continue
        # Do not silently lose a selected peer covered by the old expression.
        covered = [s for s in grouped if re.match(original, PurePosixPath(s).name) or re.match(original, s)]
        partial = any(not any(re.match(rx, PurePosixPath(s).name) for rx in replacements) for s in covered)
        # A missing owner capture can stay as a fallback for unverified peers;
        # never retain a known wrong owner capture as a fallback.
        if partial and 'submodule' in re.compile(original).groupindex:
            continue
        patterns = list(dict.fromkeys(replacements + [p for p in patterns if p != original or partial]))
        # Process status still requires observed PROCESS boundaries; no owner-family widening.
        from parsing.proposal_stages import process_settings_evidence
        process_sources = {item['source_file'] for item in process_settings_evidence(sample)}
        if not partial and original in process_patterns and set(affected) <= process_sources:
            process_patterns = list(dict.fromkeys(replacements + [p for p in process_patterns if p != original]))
        repairs.append(dict(repair_kind='file_basename_or_owner', source_files=affected,
                            original_pattern=original, replacement_patterns=replacements,
                            limitation='Only source-verified filename fields; no path-based PM inference.'))
    return settings.model_copy(update={'file_patterns': patterns, 'process_file_patterns': process_patterns}), repairs


def generalize_file_patterns(settings, sample, context):
    grouped = defaultdict(list)
    for row in {(r.source_file,r.line_no):r for r in sample.block+sample.lines}.values():
        grouped[row.source_file].append(row)
    owners = file_owner_evidence(sample, context)
    known = set(context.get('observed_submodules', [])) | {
        fact['owner'] for fact in owners.values() if fact['status'] == 'verified'}
    header = re.compile(settings.header.regex)
    patterns, process_patterns, repairs = list(settings.file_patterns), list(settings.process_file_patterns), []
    for source, rows in grouped.items():
        name = PurePosixPath(source).name
        old = next((m for rx in patterns if (m := re.match(rx, name))), None)
        if old is None or any(k not in ('submodule','date','hour') for k in old.groupdict()):
            continue
        fact = owners.get(source, {})
        owner_span = fact.get('span') if fact.get('status') == 'verified' else None
        slots = _time_slots(name, rows, header, settings.header.ts_format, owner_span)
        if owner_span:
            slots.append(dict(field='submodule', span=owner_span, value=fact['owner'],
                              pattern=_owner_pattern(fact['owner'], known)))
        # Do not discard metadata supplied by the model without verifying it.
        if not slots or any(v is not None and not any(
                s['field']==k and s['value']==v and tuple(s['span'])==old.span(k) for s in slots)
                for k,v in old.groupdict().items()):
            continue
        file_general = _already_general(patterns,name,slots,known)
        candidate = _pattern(name, slots)
        if not candidate:
            continue
        # Verify the captured owner/time against every selected peer it matches.
        for peer, peer_rows in grouped.items():
            matched = re.match(candidate, PurePosixPath(peer).name)
            if not matched:
                continue
            peer_fact = owners.get(peer, {})
            if owner_span:
                captured_owner=matched['submodule']
                observed_owners=peer_fact.get('owners', [])
                if (peer_fact.get('status')=='verified' and captured_owner!=peer_fact['owner']) or (
                        peer_fact.get('status')!='verified' and (
                            captured_owner not in known or any(value!=captured_owner for value in observed_owners))):
                    break
            expected = _time_slots(PurePosixPath(peer).name, peer_rows, header,
                                   settings.header.ts_format, peer_fact.get('span'), min_rows=1)
            expected_values={s['field']:s['value'] for s in expected}
            if any(matched.groupdict().get(s['field']) != expected_values.get(s['field'])
                   for s in slots if s['field']!='submodule'):
                break
        else:
            tentative = settings.model_copy(update={'file_patterns':[candidate]+patterns})
            # Existing bad broad patterns still need model repair; don't retain
            # a newly widened expression that collides with another known kind.
            if any(re.match(candidate, PurePosixPath(item['source_file']).name)
                   for item in other_kind_matches(tentative, context)):
                continue
            changed = False
            if not file_general and candidate not in patterns:
                patterns.insert(0,candidate)
                changed = True
            # A Process filename's owner stays literal: a different numbered
            # module must not acquire Process status merely by sharing a family.
            if any(re.match(rx,name) for rx in process_patterns):
                proc_slots=[{**s,'pattern':re.escape(s['value'])} if s['field']=='submodule' else s for s in slots]
                proc_candidate=_pattern(name,proc_slots)
                if proc_candidate not in process_patterns and not _already_general(process_patterns,name,proc_slots,known):
                    process_patterns.insert(0,proc_candidate)
                    changed = True
            if not changed:
                continue
            repairs.append(dict(repair_kind='file_variable_slots',source_files=[source],
                pattern=candidate,slots=[{k:v for k,v in s.items() if k!='pattern'} for s in slots],
                evidence_lines=[r.line_no for r in rows[:8]],
                limitation='Observed naming families only; unseen file bodies still require validation.'))
    repairs += _unseen_owner_fallbacks(patterns, grouped, owners, header, settings.header.ts_format, context)
    return settings.model_copy(update={'file_patterns':patterns,'process_file_patterns':process_patterns}), repairs


def _unseen_owner_fallbacks(patterns, grouped, owners, header, fmt, context):
    """-612: a name first seen on another day (a file made only at an event) still reads as this kind.

    Built from a verified filename whose hour/date its own rows prove: any identifier in its owner slot, time
    slots kept general, the selected other-kind names of that shape excluded. Appended last, so selected files
    keep their earlier pattern. Process status stays with the observed names (process_file_patterns untouched).
    """
    others = [PurePosixPath(s).name for s, kind in context.get('selected_file_kinds', {}).items()
              if kind != context.get('log_type')]
    built = []
    for source, rows in grouped.items():
        fact = owners.get(source, {})
        name = PurePosixPath(source).name
        # shortcut: a layout with no time in its names gets no fallback; add one when such a layout appears.
        if fact.get('status') == 'verified' and (slots := _time_slots(name, rows, header, fmt, fact['span'])):
            built.append((source, name, slots+[dict(
                field='submodule', span=fact['span'], value=fact['owner'], pattern=IDENTIFIER.pattern)]))
    repairs, tried = [], set()
    for source, name, slots in sorted(built, key=lambda item: -len(item[2])):  # general time slots first
        candidate = _pattern(name, slots)
        owner = next(s['value'] for s in slots if s['field'] == 'submodule')
        # Same-shaped files give the same candidate; check it once (up to 500 selected files, 10 s worker).
        if not candidate or candidate in tried or _already_general(patterns, name, slots, [_renamed(owner)]):
            continue
        tried.add(candidate)
        excluded = []
        for other in others:
            if found := re.match(candidate, other):
                excluded.append(_pattern(other, [{**s, 'span': found.span(s['field']), 'pattern': re.escape(
                    found[s['field']]) if s['field'] == 'submodule' else s['pattern']} for s in slots], named=False)[1:])
        if excluded:
            candidate = '^(?!'+'|'.join(dict.fromkeys(excluded))+')'+candidate[1:]
        if any(_contradicts(candidate, peer, rows, owners.get(peer, {}), header, fmt) for peer, rows in grouped.items()):
            continue
        patterns.append(candidate)
        repairs.append(dict(repair_kind='file_variable_slots', source_files=[source], pattern=candidate,
            slots=[{k: v for k, v in s.items() if k != 'pattern'} for s in slots],
            evidence_lines=[r.line_no for r in grouped[source][:8]],
            limitation='Any owner name in this shape; files first seen on another day still require body validation.'))
    return repairs


def _contradicts(candidate, peer, rows, fact, header, fmt):
    """A selected file it matches must not show another owner or another hour/date in its own rows."""
    found = re.match(candidate, PurePosixPath(peer).name)
    if not found:
        return False
    if fact.get('status') == 'verified' and list(found.span('submodule')) != fact['span']:
        return True
    if any(value != found['submodule'] for value in fact.get('owners', [])):  # a verified file has one owner
        return True
    expected = {s['field']: s['value'] for s in _time_slots(
        PurePosixPath(peer).name, rows, header, fmt, fact.get('span'), min_rows=1)}
    return any(found[field] != expected.get(field) for field in ('date', 'hour') if field in found.re.groupindex)
