"""Alarm state observations, independent of Function execution ownership.

CLR means the alarm was cleared; RCV/acknowledgement alone does not. Neither
proves that the physical condition was repaired.
"""
import re

HEADER = re.compile(r'\[(ACT|CLR|RCV)\]\s*\[([^\[\]]+)\]', re.I)
ACTIONS = {'alarm_act': 'ACT', 'alarm_clr': 'CLR', 'alarm_rcv': 'RCV'}


def record_alarm(db, event_id, message, *, event_type=None, attrs=None):
    match = HEADER.search(message)
    action = ACTIONS.get(event_type) or (match[1].upper() if match else None)
    alarm_id = (attrs or {}).get('alarm_id')
    alarm_id = str(alarm_id).strip() if alarm_id is not None else (match[2].strip() if match else None)
    if match and (action != match[1].upper() or alarm_id != match[2].strip()):
        db.execute('DELETE FROM alarm_observations WHERE event_id=?', (event_id,))
        return  # Conflicting raw/parsed identities do not establish a pair.
    if action and alarm_id:
        db.execute('INSERT OR REPLACE INTO alarm_observations VALUES(?,?,?)', (event_id, action, alarm_id))
        if action == 'ACT':
            db.execute("UPDATE events SET kind='alarm' WHERE id=?", (event_id,))


def alarm_state(tools, row):
    if not tools.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='alarm_observations'").fetchone():
        return None  # Earlier standalone snapshots lack structured alarm data.
    alarm = tools.db.execute('SELECT * FROM alarm_observations WHERE event_id=?', (row['id'],)).fetchone()
    if not alarm or alarm['action'] != 'ACT':
        return None
    selected = row['id'] == tools.anchor['id']
    end_ts = tools.anchor['ts']
    if selected:
        end_ts = tools.db.execute('SELECT max(ts) FROM events WHERE pm=?', (row['pm'],)).fetchone()[0]
    state = dict(status='not_observed', recovery_event_id=None, recurrence_event_id=None,
                 recurrence_basis=None, recovery_basis=None, terminal_event_id=None,
                 terminal_status=None, observed_from=row['ts'], observed_until=end_ts,
                 scope='selected_alarm_same_pm_code' if selected else 'before_incident',
                 basis='alarm_clear_observation_not_hardware_repair', alarm_id=alarm['alarm_id'])
    later = tools.db.execute('''SELECT e.*,a.action FROM alarm_observations a JOIN events e ON e.id=a.event_id
        WHERE a.alarm_id=? AND e.pm=? AND (e.ts>? OR (e.ts=? AND e.id>?)) AND e.ts<=?
        ORDER BY e.ts,e.id''', (alarm['alarm_id'], row['pm'], row['ts'], row['ts'], row['id'], end_ts))
    for item in later:
        # Ties are ordered only within the same physical file. Cross-file ties
        # cannot establish which occurrence the clear belongs to.
        if item['ts'] == row['ts'] and item['source_file'] != row['source_file']:
            state['observed_until'] = item['ts']
            state['basis'] = 'ambiguous_alarm_timestamp_order'
            break
        if item['action'] == 'ACT':
            state['observed_until'] = item['ts']
            if state['recovery_event_id'] is not None:
                state.update(status='recurred_after_recovery', recurrence_event_id=item['id'],
                             recurrence_basis='same_pm_alarm_id')
            else:
                state['basis'] = 'repeated_activation_before_clear_ambiguous'
            break  # Do not borrow a clear from a subsequent occurrence.
        if item['action'] == 'CLR' and state['recovery_event_id'] is None:
            state.update(status='recovered_after_incident' if selected else 'recovered_before_incident',
                         recovery_event_id=item['id'], recovery_basis='same_pm_alarm_id_clear')
    return state
