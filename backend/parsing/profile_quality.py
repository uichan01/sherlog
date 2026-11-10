"""Shared partial-profile policy. Coverage is not semantic accuracy."""
from copy import deepcopy
from fractions import Fraction

MIN_PARSE_PERCENT = 90
SOFT_SAMPLE_PROBLEMS = {'no_rule_matched', 'header_mismatch'}


def sufficient(total, passed):
    return total > 0 and 0 <= passed <= total and passed * 100 >= total * MIN_PARSE_PERCENT


def sample_acceptable(result):
    """Only unmatched raw rows may remain; never accept known wrong captures."""
    return (sufficient(result['total'], result['passed'] + result.get('continued', 0))
            and result.get('probe_total', 0) == result.get('probe_passed', 0)
            and all(set(issue['problems']) <= SOFT_SAMPLE_PROBLEMS for issue in result['issues']))


def report_acceptable(report, *, allow_alarm=False):
    """A tiny failed Alarm kind must not be hidden by many normal Sequence rows."""
    return (not any(name.lower().endswith('.log') for name in report.unknown_files) and not report.ambiguous_files
            and all(not row.failed_files and sufficient(row.total, row.passed)
                    and not any(rule.problems for rule in row.rules)
                    for row in report.log_types if not (allow_alarm and row.log_type == 'alarm')))


class CoverageChoice:
    """Keep the best eligible snapshot, try once more, continue only on progress."""
    def __init__(self):
        self.payload = None
        self.score = Fraction(-1)
        self.attempt = None
        self.reason = None

    def consider(self, *, total, passed, eligible, complete, attempt, payload):
        score = Fraction(passed, total) if total else Fraction(-1)
        previous = self.payload is not None
        improved = eligible and score > self.score
        if improved:
            self.payload = deepcopy(payload)
            self.score = score
            self.attempt = attempt
        if eligible and complete:
            self.reason = 'complete'
            return True
        if previous and not improved:
            self.reason = 'no_improvement'
            return True
        return False

    def finish(self):
        if self.payload is not None:
            self.reason = self.reason or 'repair_limit'
        return self.payload
