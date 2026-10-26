"""파이프라인 결과를 Mattermost에 카드로 보낸다. .gitlab-ci.yml의 notify-* 잡이 실행한다.

표준 라이브러리만 쓴다. GITLAB_API_TOKEN(read_api)이 없으면 실패 잡 · 로그 · 변경 파일 없이 보낸다.
로컬 확인: MM_WEBHOOK_URL 없이 실행하면 보낼 JSON을 출력만 한다.
"""
import json
import os
import re
import urllib.request
from datetime import datetime, timezone

E = os.environ.get
MAX_FILES = 10   # 변경 파일은 이만큼만 나열하고 나머지는 "외 N개"
LOG_LINES = 15   # 실패 잡 로그는 끝에서 이만큼


def api(path, raw=False):
    token = E("GITLAB_API_TOKEN")
    if not token:
        return None
    req = urllib.request.Request(
        f"{E('CI_API_V4_URL')}/projects/{E('CI_PROJECT_ID')}/{path}",
        headers={"PRIVATE-TOKEN": token},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            body = r.read().decode("utf-8", "replace")
    except OSError as e:  # 정보가 덜 가도 알림 자체는 보낸다
        print(f"API 실패 {path}: {e}")
        return None
    return body if raw else json.loads(body)


def changes():
    """(작업자 이름들, 변경 파일들). MR은 dev와 갈라진 곳부터, push는 직전 커밋부터."""
    sha = E("CI_COMMIT_SHA")
    base = next((s for s in (E("CI_MERGE_REQUEST_DIFF_BASE_SHA"), E("CI_COMMIT_BEFORE_SHA"))
                 if s and set(s) != {"0"}), None)
    if not base:
        commit = api(f"repository/commits/{sha}") or {}
        base = (commit.get("parent_ids") or [None])[0]
    diff = api(f"repository/compare?from={base}&to={sha}") if base else None
    if not diff:
        return [], []
    authors = list(dict.fromkeys(c["author_name"] for c in diff["commits"]))
    files = [d["new_path"] for d in diff["diffs"]]
    return authors, files


def work():
    """(작업 제목, 링크). dev 머지 커밋이면 메시지에서 MR 제목 · 번호를 꺼낸다."""
    project = E("CI_PROJECT_URL")
    if E("CI_MERGE_REQUEST_IID"):
        return E("CI_MERGE_REQUEST_TITLE"), f"{project}/-/merge_requests/{E('CI_MERGE_REQUEST_IID')}"
    msg = E("CI_COMMIT_MESSAGE", "")
    mr = re.search(r"See merge request \S*!(\d+)", msg)
    lines = [l for l in msg.splitlines() if l.strip()]
    if mr and len(lines) > 1:
        return lines[1], f"{project}/-/merge_requests/{mr.group(1)}"
    return E("CI_COMMIT_TITLE"), f"{project}/-/commit/{E('CI_COMMIT_SHA')}"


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
    mr_iid = E("CI_MERGE_REQUEST_IID")
    where = f"MR !{mr_iid}" if mr_iid else E("CI_COMMIT_REF_NAME")
    kind = "배포" if E("CI_COMMIT_BRANCH") == "dev" else "파이프라인"
    title = f"{'🟢' if ok else '🔴'} {where} {kind} {'성공' if ok else '실패'} · #{E('CI_PIPELINE_IID')}"
    work_title, work_url = work()
    authors, files = changes()
    login = E("GITLAB_USER_LOGIN")

    fields, text = [], f"[{work_title}]({work_url})"
    if not ok:
        failed = api(f"pipelines/{E('CI_PIPELINE_ID')}/jobs?scope%5B%5D=failed") or []
        if failed:
            fields.append({"short": True, "title": "실패 잡",
                           "value": "\n".join(f"[{j['name']}]({j['web_url']}) · {j['stage']}" for j in failed)})
            fields.append({"short": True, "title": "빌드 로그", "value": f"[전체 로그 보기]({failed[0]['web_url']})"})
            tail = log_tail(failed[0]["id"])
            if tail:
                text += f"\n```\n{tail}\n```"
        else:
            fields.append({"short": False, "title": "실패 잡", "value": f"[파이프라인에서 확인]({E('CI_PIPELINE_URL')})"})
    elif E("PREVIEW_URL"):
        fields.append({"short": False, "title": "미리보기", "value": E("PREVIEW_URL")})

    commit_url = f"{E('CI_PROJECT_URL')}/-/commit/{E('CI_COMMIT_SHA')}"
    branch = (f"{E('CI_MERGE_REQUEST_SOURCE_BRANCH_NAME')} → {E('CI_MERGE_REQUEST_TARGET_BRANCH_NAME')}"
              if mr_iid else E("CI_COMMIT_REF_NAME"))
    fields += [
        {"short": True, "title": "커밋", "value": f"[{E('CI_COMMIT_SHORT_SHA')}]({commit_url})"},
        {"short": True, "title": "브랜치", "value": branch},
        {"short": True, "title": "소요 시간", "value": duration()},
        {"short": True, "title": "작업자",
         "value": ", ".join(dict.fromkeys([f"{E('GITLAB_USER_NAME')} ({login})", *authors]))},
    ]
    if files:
        more = f"\n외 {len(files) - MAX_FILES}개" if len(files) > MAX_FILES else ""
        fields.append({"short": False, "title": f"변경 파일 {len(files)}개",
                       "value": "\n".join(files[:MAX_FILES]) + more})

    return {
        # 멘션은 첨부(attachments) 안에서는 알림이 안 가서 본문에 둔다. 성공은 멘션 없음
        "text": "" if ok else f"@{login} 파이프라인이 실패했어요. 아래 로그를 확인해 주세요.",
        "attachments": [{
            "fallback": title,
            "color": "#2e7d32" if ok else "#d32f2f",
            "title": title,
            "title_link": E("CI_PIPELINE_URL"),
            "text": text,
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
