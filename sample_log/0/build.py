"""Reproduce the team-format synthetic incident and normal reference days."""
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'log_generator'))
from generate_site import generate_site  # noqa: E402

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / 'logs'


def main():
    generate_site(OUTPUT, pms=4, days=3, seed=42, variation=0.15,
        alarm_layout='equipment', scenarios={
            1: ('S1', '08:00'),
            2: ('RS0', '10:00'),
            3: ('RS1', '12:00'),
            4: ('RS2', '14:00'),
        })
    # The 50+ MiB per-event label export is unnecessary for this app fixture.
    # Incident and process truth remain available for verification.
    (OUTPUT / 'truth' / 'labels.jsonl').unlink()
    source = OUTPUT / 'alarm'
    target = HERE / 'alarms'
    if target.is_symlink():
        raise ValueError('Unexpected alarm destination')
    target.mkdir(exist_ok=True)
    for path in source.glob('*.log'):
        shutil.copy2(path, target / path.name)


if __name__ == '__main__':
    main()
