"""파이프라인 결과를 Mattermost에 카드로 보낸다. .gitlab-ci.yml의 notify-* 잡이 실행한다.

표준 라이브러리만 쓴다. GITLAB_API_TOKEN(read_api)이 없으면 실패 잡 · 변경 파일 없이 보낸다.
카드 순서: (실패 잡 · 빌드 로그 | 미리보기 · 테스트) → MR · 파이프라인 → 커밋 · 브랜치 → 소요 시간 · 작업자 → 변경 파일
로그 끝 몇 줄은 넣지 않는다 — 대개 "Job failed: exit code 1" 같은 마무리 줄이라 원인이 안 보인다. 빌드 로그 링크 · MR Tests 탭을 본다.
로컬 확인: MM_WEBHOOK_URL 없이 실행하면 보낼 JSON을 출력만 한다.
"""
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone

E = os.environ.get
MAX_MRS = 10                            # dev 성공 카드에 싣는 MR 수. 넘치면 "외 N개"


def api(path):
    token = E("GITLAB_API_TOKEN")
    if not token:
        print("GITLAB_API_TOKEN 없음 — 실패 잡 · 변경 파일 생략", file=sys.stderr)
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
    return json.loads(body)


def last_success_sha():
    """dev 성공 카드의 비교 시작점 = 마지막으로 성공한 dev 파이프라인 커밋 (-249).
    dev 잡은 interruptible이라 머지가 몰리면 옛 파이프라인이 취소되고 그 머지는 알림이 안 간다.
    취소 · 실패한 머지도 이번 배포에 들어 있으니 이 카드에 같이 싣는다. 실패 카드는 지금처럼 직전 커밋부터."""
    if E("STATUS") != "success" or E("CI_PIPELINE_SOURCE") != "push" or E("CI_COMMIT_BRANCH") != "dev":
        return None
    # 지금 파이프라인은 아직 running이라 목록에 없다. 같은 커밋 재실행만 거른다
    return next((p["sha"] for p in api("pipelines?ref=dev&status=success&per_page=5") or []
                 if p["sha"] != E("CI_COMMIT_SHA")), None)


def changes():
    """(작업자 이름들, 변경 파일들, 비교 시작 커밋, 범위 안 커밋들). MR은 dev와 갈라진 곳부터, push는 직전 커밋부터."""
    sha = E("CI_COMMIT_SHA")
    base = next((s for s in (E("CI_MERGE_REQUEST_DIFF_BASE_SHA"), last_success_sha(), E("CI_COMMIT_BEFORE_SHA"))
                 if s and set(s) != {"0"}), None)
    if not base:
        commit = api(f"repository/commits/{sha}") or {}
        base = (commit.get("parent_ids") or [None])[0]
    diff = api(f"repository/compare?from={base}&to={sha}") if base else None
    if not diff:
        return [], [], base, []
    authors = list(dict.fromkeys(c["author_name"] for c in diff["commits"]))
    files = [d["new_path"] for d in diff["diffs"]]
    return authors, files, base, diff["commits"]


def parse_merge(msg):
    """dev 머지 커밋 메시지 → (MR 번호, MR 제목). 머지 커밋이 아니면 None."""
    mr = re.search(r"See merge request \S*!(\d+)", msg)
    lines = [l for l in msg.splitlines() if l.strip()]
    return (mr.group(1), lines[1]) if mr and len(lines) > 1 else None


def merged_mrs(commits):
    """범위 안 머지 커밋들 → [(MR 번호, 제목, 머지한 사람)], 최근 것이 위."""
    return [(*m, c["author_name"]) for c in reversed(commits) if (m := parse_merge(c.get("message", "")))]


def merge_request():
    """(MR 번호, MR 제목). dev 머지 커밋이면 메시지에서 꺼낸다. MR이 없으면 (None, 커밋 제목)."""
    if E("CI_MERGE_REQUEST_IID"):
        return E("CI_MERGE_REQUEST_IID"), E("CI_MERGE_REQUEST_TITLE")
    return parse_merge(E("CI_COMMIT_MESSAGE", "")) or (None, E("CI_COMMIT_TITLE"))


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
    authors, files, base, commits = changes()
    mrs = [] if mr_iid else merged_mrs(commits)
    if len(mrs) > 1:                    # 앞 파이프라인이 취소 · 실패해 이번 배포에 MR이 여러 개 실렸다
        title += f" · MR {len(mrs)}개"

    fields = []
    if not ok:
        failed = api(f"pipelines/{E('CI_PIPELINE_ID')}/jobs?scope%5B%5D=failed") or []
        if failed:
            fields.append({"short": True, "title": "실패 잡",
                           "value": "\n".join(f"[{j['name']}]({j['web_url']}) · {j['stage']}" for j in failed)})
            fields.append({"short": True, "title": "빌드 로그", "value": f"[전체 로그 보기]({failed[0]['web_url']})"})
        else:
            fields.append({"short": False, "title": "실패 잡", "value": f"[확인 링크]({E('CI_PIPELINE_URL')})"})
    elif E("PREVIEW_URL"):
        fields.append({"short": False, "title": "미리보기", "value": E("PREVIEW_URL")})
        # TESTED_IN_MR은 tested-in-mr 잡의 dotenv. 28초 같은 짧은 소요 시간이 취소로 오해받지 않게
        fields.append({"short": False, "title": "테스트",
                       "value": "MR에서 통과 → 건너뜀" if E("TESTED_IN_MR") == "1"
                       else "dev에서 다시 실행 (MR 뒤에 dev가 바뀜)"})

    branch = (f"{E('CI_MERGE_REQUEST_SOURCE_BRANCH_NAME')} → {E('CI_MERGE_REQUEST_TARGET_BRANCH_NAME')}"
              if mr_iid else E("CI_COMMIT_REF_NAME"))
    if len(mrs) > 1:
        fields.append({"short": False, "title": f"MR {len(mrs)}개", "value": "\n".join(
            [f"[!{n} {t}]({project}/-/merge_requests/{n}) ({who})" for n, t, who in mrs[:MAX_MRS]]
            + ([f"외 {len(mrs) - MAX_MRS}개"] if len(mrs) > MAX_MRS else []))})
    else:
        fields.append({"short": True, "title": "MR" if mr_no else "커밋 메시지",
                       "value": f"[!{mr_no} {mr_title}]({mr_url})" if mr_no else mr_title})
    fields += [
        {"short": True, "title": "파이프라인", "value": f"[#{E('CI_PIPELINE_ID')}]({E('CI_PIPELINE_URL')})"},
        {"short": True, "title": "커밋", "value": f"[{E('CI_COMMIT_SHORT_SHA')}]({project}/-/commit/{sha})"},
        {"short": True, "title": "브랜치", "value": branch},
        {"short": True, "title": "소요 시간", "value": duration()},
        {"short": True, "title": "작업자",
         "value": ", ".join(dict.fromkeys([f"{E('GITLAB_USER_NAME')} ({login})",
                                           *(a for a in authors if a != E("GITLAB_USER_NAME"))]))},
    ]
    if files:
        diff_url = f"{mr_url}/diffs" if mr_no and len(mrs) < 2 else f"{project}/-/compare/{base}...{sha}"
        fields.append({"short": False, "title": "변경 파일", "value": f"[{len(files)}개 보기]({diff_url})"})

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
