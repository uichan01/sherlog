"""MR 파이프라인이 시작되면 같은 브랜치 · 같은 커밋의 push 파이프라인을 취소한다 (S15P31B107-160).

push 직후 MR을 열면, push 파이프라인이 생기는 순간엔 아직 MR이 없어서 workflow의 $CI_OPEN_MERGE_REQUESTS 규칙이 못 막는다.
그러면 같은 커밋을 두 번 테스트한다 (10/29 ~ 10/30 feat push 12번 전부). 병합 조건은 MR 파이프라인이라 push 쪽을 끈다.
표준 라이브러리만 쓴다. PIPELINE_CANCEL_TOKEN(Developer, api)이 없으면 아무것도 안 하고, API가 실패해도 MR은 막지 않는다(allow_failure).
"""
import json
import os
import sys
import urllib.parse
import urllib.request

E = os.environ.get
ACTIVE = {"created", "waiting_for_resource", "preparing", "pending", "running"}


def api(path, method="GET"):
    req = urllib.request.Request(
        f"{E('CI_API_V4_URL')}/projects/{E('CI_PROJECT_ID')}/{path}",
        method=method,
        headers={"PRIVATE-TOKEN": E("PIPELINE_CANCEL_TOKEN")},
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


if not E("PIPELINE_CANCEL_TOKEN"):
    print("PIPELINE_CANCEL_TOKEN 없음 — 취소하지 않음")
    sys.exit(0)

branch = urllib.parse.quote(E("CI_MERGE_REQUEST_SOURCE_BRANCH_NAME"), safe="")
for p in api(f"pipelines?ref={branch}&sha={E('CI_COMMIT_SHA')}&source=push"):
    if p["status"] in ACTIVE:
        api(f"pipelines/{p['id']}/cancel", "POST")
        print(f"push 파이프라인 #{p['id']} 취소 ({p['status']}) — 같은 커밋을 이 MR 파이프라인이 테스트한다")
