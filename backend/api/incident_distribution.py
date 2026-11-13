"""Distribution of code candidates, using their earliest evidence, before pagination."""
from collections import Counter
from datetime import datetime, timedelta
import re

from api.incident_models import Classification, IncidentHistogram


def search_text(row):
    # Keep the visible message/label search used by the incident screen before pagination moved here.
    labels = {'alarm': '알람 관련 후보', 'error': '오류 관련 후보', 'structure': '구조 이상 후보',
              'duration': '시간 이상 후보', 'parameter': '값 이상 후보'}
    label = labels[row.candidate_type]
    if row.candidate_type == 'error' and re.search(r'abort|중단|end function|end step', row.title, re.I):
        label = '중단 관련 후보'
    message = re.sub(r'^(alarm|error|structure|duration|parameter):\s*', '', row.title, flags=re.I)
    return f'{message} {label}'.casefold()


def classification_counts(items):
    counts = Counter(row.classification or 'unclassified' for row in items)
    return {'all': len(items), **{key: counts[key] for key in ('unclassified', *Classification.__args__)}}


def histogram(items):
    minutes = Counter()
    untimed = 0
    for row in items:
        if row.start_ts is None:
            untimed += 1
        else:
            # Never invent a timestamp for unpositioned evidence. Preserve full dates across midnight.
            minute = datetime.fromisoformat(row.start_ts).replace(second=0, microsecond=0)
            minutes[minute] += 1
    return IncidentHistogram(bins=[{'start': minute.isoformat(), 'end': (minute + timedelta(minutes=1)).isoformat(),
                                    'count': count} for minute, count in sorted(minutes.items())], untimed_count=untimed)
