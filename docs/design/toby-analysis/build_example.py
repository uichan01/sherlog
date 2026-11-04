"""Build the offline example using only the committed synthetic fixture."""
import json
from pathlib import Path


def main():
    here = Path(__file__).resolve().parent
    cases = json.loads((here / 'cases.synthetic.json').read_text(encoding='utf-8'))
    data = json.dumps(cases, ensure_ascii=False).replace('<', '\\u003c')
    template = (here / 'toby_analysis_minimal.template.html').read_text(encoding='utf-8')
    (here / 'toby_analysis_minimal.html').write_text(
        template.replace('/*DATA*/', data), encoding='utf-8')
    print('Built offline example from three saved synthetic cases; no API calls.')


if __name__ == '__main__':
    main()
