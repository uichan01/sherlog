"""Generate DATA's site A/B truth set only in the test's isolated directory."""
import json
import sys
from pathlib import Path

repo = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(repo / 'log_generator'))
from generate_site import generate_ab

output = Path(json.load(sys.stdin)['output'])
metadata = generate_ab(output, pms=1, days=1, seed=42)
item, = metadata['pms']
date = metadata['start_date'].replace('-', '')
profile = json.loads((repo / 'backend/parsing/profiles/dummy_etch.json').read_text(encoding='utf-8'))
profile.update(name='fe-patch-ab', version=1, status='draft')
sides = [dict(root=str(output / side / item['path_template']),
              alarm=str(output / side / item['alarm_root'] / '{날짜}.log'), date=date) for side in ('A', 'B')]
truth = json.loads((output / 'B/truth/patch_diff.json').read_text(encoding='utf-8'))['differences']
print(json.dumps(dict(root=sides[0]['root'], alarm=sides[0]['alarm'], dates=[date, date],
                     sides=sides, aliases=[item['alarm_pm']], profile=profile, truth=truth), ensure_ascii=False))
