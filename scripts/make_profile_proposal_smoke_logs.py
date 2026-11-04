"""Create small, explicitly synthetic inputs for the profile provider integration check.

This tests connection/contract/storage, not SEMES format coverage or parsing accuracy
on real equipment. No reference profile is created or given to the model.
"""
import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='New synthetic input directory')
    args = parser.parse_args()
    day = args.output / '20261006'
    day.mkdir(parents=True, exist_ok=False)
    files = {'sequence.log': [], 'submodule.log': [], 'alarm.log': []}
    for i in range(5):
        prefix = f'[2026/10/06 10:00:{i:02d}.000][Module1] '
        files['sequence.log'].extend([
            prefix + '[CTRL] Run TRANSFER mode.',
            prefix.replace('.000', '.100') + '[CTRL] End TRANSFER mode [SUCCESS]',
        ])
        files['submodule.log'].extend([
            prefix + f'[CTRL] Pressure = {10 + i / 10:.1f} Pa',
            prefix.replace('.000', '.100') + f'[CTRL] Temperature = {30 + i / 10:.1f} C',
        ])
        files['alarm.log'].extend([
            prefix + f'ACT alarm_id=A{i:03d} message=Synthetic warning',
            prefix.replace('.000', '.100') + f'CLR alarm_id=A{i:03d}',
        ])
    for name, rows in files.items():
        (day / name).write_text('\n'.join(rows) + '\n', encoding='utf-8')
    print(f'Wrote {sum(map(len, files.values()))} synthetic lines in {len(files)} files')


if __name__ == '__main__':
    main()
