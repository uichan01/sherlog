"""Pre-registration DATA discovery in a bounded child; no settings/DB writes."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from parsing.catalog import discover_modules
from parsing.profile import ParsingProfile
from parsing import debug_log

DEFAULT_PROFILE = Path(__file__).parents[1] / 'parsing/profiles/dummy_etch.json'


def discover(data):
    profile = ParsingProfile.model_validate_json(DEFAULT_PROFILE.read_text(encoding='utf-8'))
    return discover_modules(data['selected_path'], profile, target_date=data.get('target_date'), recent=data.get('recent', 30))


def respond(data):
    try:
        return {'data': discover(data)}
    except PermissionError:
        return {'error': 'denied'}
    except FileNotFoundError:
        return {'error': 'missing'}
    except Exception:
        debug_log.exception('module_discovery_worker')
        return {'error': 'unavailable'}


def main():
    try:
        data = json.loads(sys.stdin.buffer.read(8 * 1024 * 1024 + 1))
        output = respond(data)
    except Exception:
        debug_log.exception('module_discovery_worker')
        output = {'error': 'unavailable'}
    sys.stdout.buffer.write(json.dumps(output, ensure_ascii=True).encode('ascii'))


if __name__ == '__main__':
    main()
