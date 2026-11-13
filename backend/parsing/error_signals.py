"""Explicit error observations independent of a message's parsed data shape.

These are investigation candidates, not fault or causality decisions. Header
letters have meaning only through an approved profile's level mapping.
"""
import re

_PREFIX = re.compile(r'^\s*(?:\[[^\]\r\n]+\]\s*)?(?:ERROR|FATAL|FAULT|EXCEPTION)\b\s*(?::|\[)', re.I)
_FIELD = re.compile(r'^\s*(?:[\w.-]+\s+){0,3}(?:ERROR|FAULT)\s+(?:code|state)\s*[:=]', re.I)
# 못 읽은 줄 중 오류 후보로 볼 낱말. 프로파일이 오류로 읽지 못한 새 형태의 오류(FATAL :, Exception …)를 드러낸다
ERROR_WORDS = re.compile(r"\b(?:error|fatal|fail(?:ed|ure)?|exception|abort(?:ed)?|fault)\b|오류|에러|실패|고장", re.IGNORECASE)
_STRUCTURAL = {'process_run','process_end','process_result','process_note','step_run',
               'function_run','function_end','subfunction_start','subfunction_end',
               'alarm_act','alarm_rcv','alarm_clr'}


def error_signal(message, *, event_type=None, attrs=None):
    """Return a recorded signal basis, preserving the original parsed type."""
    if event_type in _STRUCTURAL or event_type == 'error':
        return None
    if (attrs or {}).get('observed_header_level') == 'ERROR':
        return 'mapped_header_error'
    if _PREFIX.search(message):
        return 'explicit_error_prefix'
    if _FIELD.search(message):
        return 'error_status_field'
    return None
