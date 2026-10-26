"""Loghub-2k 수정판 A를 받는다(docs/architecture/PUBLIC_LOG_DATASETS.md 1장).

출처: logpai/logparser의 data/loghub_2k_corrected, 커밋을 고정해 같은 판본만 받는다.
받은 파일은 /datasets/ 아래에 두고 Git에 넣지 않는다. 이용 조건(research or academic work)은 따로 확인한다.

실행: python scripts/fetch_loghub_2k.py [시스템 ...]   (기본: Windows Android HealthApp Proxifier)
채점: backend에서 python -m parsing.scoring <로그> <*_structured_corrected.csv> <프로파일 JSON> <로그 종류>
"""

import argparse
import urllib.request
from pathlib import Path

COMMIT = "d9d4180784cde9afef990eeeb458591011933f9b"  # 2025-06-10
BASE = f"https://raw.githubusercontent.com/logpai/logparser/{COMMIT}/data/loghub_2k_corrected"
SYSTEMS = ("Android", "Apache", "BGL", "HDFS", "HPC", "Hadoop", "HealthApp", "Linux", "Mac", "OpenSSH",
           "OpenStack", "Proxifier", "Spark", "Thunderbird", "Windows", "Zookeeper")
DEFAULT = ("Windows", "Android", "HealthApp", "Proxifier")
SUFFIXES = ("_2k.log", "_2k.log_structured_corrected.csv", "_2k.log_templates_corrected.csv")
DEST = Path(__file__).resolve().parents[1] / "datasets" / "public" / "loghub_2k_corrected" / COMMIT[:7]


def fetch(system: str, dest: Path = DEST) -> None:
    for suffix in SUFFIXES:
        target = dest / system / (system + suffix)
        if target.exists():  # .part로 받은 뒤 이름을 바꾸므로 있으면 다 받은 파일이다
            print(f"있음 {target}")
            continue
        with urllib.request.urlopen(f"{BASE}/{system}/{target.name}", timeout=60) as response:
            data = response.read()
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        part.write_bytes(data)
        part.replace(target)
        print(f"받음 {target} ({len(data):,} bytes)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("systems", nargs="*", default=list(DEFAULT), choices=SYSTEMS, metavar="시스템")
    for system in parser.parse_args().systems:
        fetch(system)


if __name__ == "__main__":
    main()
