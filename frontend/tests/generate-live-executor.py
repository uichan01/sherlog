"""Generate shareable synthetic logs for FE real-executor tests; no stored result rows are seeded."""
import json
import sys
from pathlib import Path
from datetime import datetime
repo=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(repo/'log_generator'))
import generate_dataset as generator
request=json.load(sys.stdin)
now=datetime.now();generator.BASE_TIME=datetime(now.year,now.month,6,8)
run=generator.generate('S1',1,42,Path(request['output']),0.15,0.05)[0]
profile=json.loads((repo/'backend/parsing/profiles/dummy_etch.json').read_text(encoding='utf-8'))
profile.update(name='fe-live-executor',version=1,status='draft')
dates=sorted(x.name for x in (run/'logs').iterdir() if x.is_dir())
print(json.dumps({'root':str(run/'logs'/'{날짜}'),'alarm':str(run/'alarm'/'{날짜}.log'),'date':dates[0],'profile':profile},ensure_ascii=False))
