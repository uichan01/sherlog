"""Distribution of code candidates, using their earliest evidence, before pagination."""
from collections import Counter
from datetime import datetime, timedelta

from api.incident_models import Classification, IncidentHistogram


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
