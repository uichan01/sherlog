"""ci_notify.py 오프라인 테스트 — GitLab · MM 호출 없이. api-contract 잡이 실행한다.

python -m unittest discover -s .gitlab -p "test_*.py"
"""
import os
import unittest
from unittest import mock

import ci_notify as cn

ENV = {"STATUS": "success", "CI_PIPELINE_SOURCE": "push", "CI_COMMIT_BRANCH": "dev", "CI_COMMIT_REF_NAME": "dev",
       "CI_COMMIT_SHA": "c3", "CI_COMMIT_SHORT_SHA": "c3", "CI_COMMIT_BEFORE_SHA": "c2",
       "CI_PROJECT_URL": "https://lab/p", "CI_PIPELINE_CREATED_AT": "2026-11-02T01:00:00Z",
       "GITLAB_USER_NAME": "이어진", "GITLAB_USER_LOGIN": "yj",
       "CI_COMMIT_MESSAGE": "Merge branch 'b' into 'dev'\n\n[K-81] 기준 API\n\nSee merge request g/p!152"}


def merge(no, title, who):
    return {"author_name": who, "message": f"Merge branch 'x' into 'dev'\n\n{title}\n\nSee merge request g/p!{no}"}


def fake_api(last_success, commits):
    def api(path):
        if path.startswith("pipelines?"):
            return [{"sha": "c3"}, {"sha": last_success}]          # 같은 커밋 재실행은 건너뛴다
        if path.startswith("repository/compare"):
            return {"commits": commits[path.split("from=")[1].split("&")[0]], "diffs": [{"new_path": "a"}]}
    return api


COMMITS = {  # 비교 시작점 → 그 뒤 커밋 (오래된 것부터, GitLab compare 순서)
    "c1": [{"author_name": "강현지", "message": "ci: x"}, merge(151, "[K-247] 태그 버전", "강현지"),
           merge(152, "[K-81] 기준 API", "이어진")],
    "c2": [merge(152, "[K-81] 기준 API", "이어진")],
}


def card(last_success, **env):
    with mock.patch.dict(os.environ, ENV | env, clear=True), \
            mock.patch.object(cn, "api", fake_api(last_success, COMMITS)):
        att = cn.payload()["attachments"][0]
    return att["title"], {f["title"]: f["value"] for f in att["fields"]}


class Card(unittest.TestCase):
    def test_cancelled_merge_rides_next_success(self):
        title, f = card("c1")
        self.assertEqual(title, "🟢 dev 배포 성공 · MR 2개")
        self.assertEqual(f["MR 2개"].splitlines(), ["[!152 [K-81] 기준 API](https://lab/p/-/merge_requests/152) (이어진)",
                                                   "[!151 [K-247] 태그 버전](https://lab/p/-/merge_requests/151) (강현지)"])
        self.assertIn("/-/compare/c1...c3", f["변경 파일"])

    def test_single_merge_card_unchanged(self):
        title, f = card("c2")
        self.assertEqual(title, "🟢 dev 배포 성공")
        self.assertEqual(f["MR"], "[!152 [K-81] 기준 API](https://lab/p/-/merge_requests/152)")
        self.assertIn("/merge_requests/152/diffs", f["변경 파일"])

    def test_failure_compares_from_previous_commit(self):
        title, f = card("c1", STATUS="failed")
        self.assertEqual(title, "🔴 dev 배포 실패")
        self.assertIn("MR", f)

    def test_overflow(self):
        mrs = [merge(i, f"t{i}", "a") for i in range(12)]
        self.assertEqual(len(cn.merged_mrs(mrs)), 12)
        with mock.patch.dict(COMMITS, {"c1": mrs}):
            _, f = card("c1")
        self.assertEqual(f["MR 12개"].splitlines()[-1], "외 2개")


if __name__ == "__main__":
    unittest.main()
