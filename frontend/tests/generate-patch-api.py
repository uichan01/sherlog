"""Synthetic S3/S5 logs in one module root, no pre-seeded result database."""
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

repo=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(repo/'log_generator'))
import generate_dataset as generator

request=json.load(sys.stdin)
output=Path(request['output'])
dates=[]
now=datetime.now()
for index,scenario in enumerate(('S3','S5')):
    generator.BASE_TIME=datetime(now.year,now.month,6+index,8)
    run=generator.generate(scenario,1,42,output/scenario,0.15,0.05)[0]
    for day in (run/'logs').iterdir():
        if day.is_dir():
            shutil.copytree(day,output/'logs'/day.name)
            dates.append(day.name)
    for alarm in (run/'alarm').glob('*.log'):
        (output/'alarm').mkdir(parents=True,exist_ok=True)
        shutil.copy2(alarm,output/'alarm'/alarm.name)
profile=json.loads((repo/'backend/parsing/profiles/dummy_etch.json').read_text(encoding='utf-8'))
profile.update(name='fe-patch-api',version=1,status='draft')
print(json.dumps(dict(root=str(output/'logs'/'{날짜}'),alarm=str(output/'alarm'/'{날짜}.log'),dates=sorted(set(dates)),profile=profile),ensure_ascii=False))
