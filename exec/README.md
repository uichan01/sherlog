# SHERLOG 포팅 매뉴얼 (exec)

SHERLOG는 Windows 기반 반도체 설비 사후 로그 분석 데스크톱 앱이다(Electron + 동봉 Python FastAPI + SQLite). 이 폴더는 최종 산출물 제출용 포팅 매뉴얼이다. 소스코드는 저장소 루트에 있다.

| 순서 | 문서 | 내용 |
|---|---|---|
| 1 | [빌드·배포 매뉴얼](1_PORTING_MANUAL.md) | 사용한 제품·버전(IDE 포함), 빌드 명령, 환경 변수, 배포 특이사항, 주요 설정·계정 파일 목록 |
| 2 | [외부 서비스](2_EXTERNAL_SERVICES.md) | LLM(OpenAI 호환) 접속, GitLab·EC2·Mattermost·Claude Code·Jira, 빌드 때 받는 공개 파일 |
| 3 | [DB 덤프](3_DB_DUMP.md) · [`DB_DUMP.sql`](DB_DUMP.sql) | 현재 백엔드가 처음 만드는 SQLite DB(스키마 v3)의 덤프와 복원 방법 |
| 4 | [시연 시나리오](4_DEMO_SCENARIO.md) | 시연 데이터 준비, 사건 1~3의 화면별·클릭별 순서(그림 `images/`) |

기준일 2026-11-18, 기준 브랜치 `main`. 키·토큰 값은 이 폴더에 넣지 않는다.
