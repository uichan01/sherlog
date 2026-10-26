"""파이프라인 결과를 Mattermost에 카드로 보낸다. .gitlab-ci.yml의 notify-* 잡이 실행한다.

표준 라이브러리만 쓴다. GITLAB_API_TOKEN(read_api)이 없으면 실패 잡 · 로그 · 변경 파일 없이 보낸다.
카드 순서: (실패 잡 · 빌드 로그 | 미리보기) → MR · 파이프라인 → 커밋 · 브랜치 → 소요 시간 · 작업자 → 변경 파일 → 로그 끝
로컬 확인: MM_WEBHOOK_URL 없이 실행하면 보낼 JSON을 출력만 한다.
"""
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone

E = os.environ.get
LOG_LINES = 5    # 실패 잡 로그는 끝에서 이만큼 (전체는 빌드 로그 링크)


def api(path, raw=False):
    token = E("GITLAB_API_TOKEN")
    if not token:
        print("GITLAB_API_TOKEN 없음 — 실패 잡 · 로그 · 변경 파일 생략", file=sys.stderr)
        return None
    req = urllib.request.Request(
        f"{E('CI_API_V4_URL')}/projects/{E('CI_PROJECT_ID')}/{path}",
        headers={"PRIVATE-TOKEN": token},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            body = r.read().decode("utf-8", "replace")
    except OSError as e:  # 정보가 덜 가도 알림 자체는 보낸다
        print(f"API 실패 {path}: {e}", file=sys.stderr)
        return None
    return body if raw else json.loads(body)


def changes():
    """(작업자 이름들, 변경 파일들, 비교 시작 커밋). MR은 dev와 갈라진 곳부터, push는 직전 커밋부터."""
    sha = E("CI_COMMIT_SHA")
    base = next((s for s in (E("CI_MERGE_REQUEST_DIFF_BASE_SHA"), E("CI_COMMIT_BEFORE_SHA"))
                 if s and set(s) != {"0"}), None)
    if not base:
        commit = api(f"repository/commits/{sha}") or {}
        base = (commit.get("parent_ids") or [None])[0]
    diff = api(f"repository/compare?from={base}&to={sha}") if base else None
    if not diff:
        return [], [], base
    authors = list(dict.fromkeys(c["author_name"] for c in diff["commits"]))
    files = [d["new_path"] for d in diff["diffs"]]
    return authors, files, base


def merge_request():
    """(MR 번호, MR 제목). dev 머지 커밋이면 메시지에서 꺼낸다. MR이 없으면 (None, 커밋 제목)."""
    if E("CI_MERGE_REQUEST_IID"):
        return E("CI_MERGE_REQUEST_IID"), E("CI_MERGE_REQUEST_TITLE")
    msg = E("CI_COMMIT_MESSAGE", "")
    mr = re.search(r"See merge request \S*!(\d+)", msg)
    lines = [l for l in msg.splitlines() if l.strip()]
    if mr and len(lines) > 1:
        return mr.group(1), lines[1]
    return None, E("CI_COMMIT_TITLE")


def log_tail(job_id):
    trace = api(f"jobs/{job_id}/trace", raw=True) or ""
    trace = re.sub(r"\x1b\[[0-9;]*[A-Za-z]|section_(start|end):\d+:\S+", "", trace)
    lines = [l.split("\r")[-1].rstrip() for l in trace.splitlines()]
    return "\n".join([l for l in lines if l][-LOG_LINES:])


def duration():
    start = datetime.fromisoformat(E("CI_PIPELINE_CREATED_AT").replace("Z", "+00:00"))
    s = int((datetime.now(timezone.utc) - start).total_seconds())
    return f"{s // 60} min {s % 60} sec"


def payload():
    ok = E("STATUS") == "success"
    project, sha, login = E("CI_PROJECT_URL"), E("CI_COMMIT_SHA"), E("GITLAB_USER_LOGIN")
    mr_iid = E("CI_MERGE_REQUEST_IID")
    kind = "dev 배포" if E("CI_COMMIT_BRANCH") == "dev" else "MR 파이프라인" if mr_iid else f"{E('CI_COMMIT_REF_NAME')} 파이프라인"
    title = f"{'🟢' if ok else '🔴'} {kind} {'성공' if ok else '실패'}"
    mr_no, mr_title = merge_request()
    mr_url = f"{project}/-/merge_requests/{mr_no}"
    authors, files, base = changes()

    fields, log = [], ""
    if not ok:
        failed = api(f"pipelines/{E('CI_PIPELINE_ID')}/jobs?scope%5B%5D=failed") or []
        if failed:
            fields.append({"short": True, "title": "실패 잡",
                           "value": "\n".join(f"[{j['name']}]({j['web_url']}) · {j['stage']}" for j in failed)})
            fields.append({"short": True, "title": "빌드 로그", "value": f"[전체 로그 보기]({failed[0]['web_url']})"})
            log = log_tail(failed[0]["id"])
        else:
            fields.append({"short": False, "title": "실패 잡", "value": f"[확인 링크]({E('CI_PIPELINE_URL')})"})
    elif E("PREVIEW_URL"):
        fields.append({"short": False, "title": "미리보기", "value": E("PREVIEW_URL")})

    branch = (f"{E('CI_MERGE_REQUEST_SOURCE_BRANCH_NAME')} → {E('CI_MERGE_REQUEST_TARGET_BRANCH_NAME')}"
              if mr_iid else E("CI_COMMIT_REF_NAME"))
    fields += [
        {"short": True, "title": "MR" if mr_no else "커밋 메시지",
         "value": f"[!{mr_no} {mr_title}]({mr_url})" if mr_no else mr_title},
        {"short": True, "title": "파이프라인", "value": f"[#{E('CI_PIPELINE_ID')}]({E('CI_PIPELINE_URL')})"},
        {"short": True, "title": "커밋", "value": f"[{E('CI_COMMIT_SHORT_SHA')}]({project}/-/commit/{sha})"},
        {"short": True, "title": "브랜치", "value": branch},
        {"short": True, "title": "소요 시간", "value": duration()},
        {"short": True, "title": "작업자",
         "value": ", ".join(dict.fromkeys([f"{E('GITLAB_USER_NAME')} ({login})",
                                           *(a for a in authors if a != E("GITLAB_USER_NAME"))]))},
    ]
    if files:
        diff_url = f"{mr_url}/diffs" if mr_no else f"{project}/-/compare/{base}...{sha}"
        fields.append({"short": False, "title": "변경 파일", "value": f"[{len(files)}개 보기]({diff_url})"})
    if log:  # 맨 밑에 짧게. 전체는 위의 빌드 로그 링크
        fields.append({"short": False, "title": f"로그 끝 {LOG_LINES}줄", "value": f"```\n{log}\n```"})

    return {
        # 멘션은 첨부(attachments) 안에서는 알림이 안 가서 본문에 둔다. 성공은 멘션 없음
        # 팀 전원 GitLab 아이디 = MM 아이디 (10/26 확인)
        "text": "" if ok else f"@{login}",
        "attachments": [{
            "fallback": title,
            "color": "#2e7d32" if ok else "#d32f2f",
            "title": title,
            "title_link": E("CI_PIPELINE_URL"),
            "fields": fields,
        }],
    }


if __name__ == "__main__":
    body = json.dumps(payload(), ensure_ascii=False)
    url = E("MM_WEBHOOK_URL")
    if not url:
        print(body)
    else:
        req = urllib.request.Request(url, data=body.encode(), headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10)  # 실패하면 잡이 빨갛게 → 알림이 안 간 걸 알 수 있다
