# 팀이 같이 쓰는 합성 로그

실제 설비 로그가 아니라 `log_generator/generate_site.py`가 만든 합성 데이터다. 최신 `dev`를 받으면 이 폴더의 로그도 최신이 된다.

| 폴더 | 무엇 | 다시 만드는 명령 |
|---|---|---|
| `team/` | 팀 공통 로컬 개발용(S15P31B107-306). PM 3대 × 5일, 날짜마다 사건·정상 기준·비교·패치 역할. 등록 방법과 기능별 시험 방법은 `team/README.md` | `python log_generator/generate_site.py --team` |

- 손으로 고치지 않는다. 생성기(시나리오·노이즈 등)를 바꾸면 위 명령으로 다시 만들어 같은 MR에 함께 올린다. `backend/tests/test_site_generator.py`가 이 폴더와 생성기 출력이 바이트까지 같은지 확인하므로, 다시 만들지 않으면 CI가 실패한다.
- 줄별 정답(`truth/labels.jsonl`)은 60MB가 넘고 개발에 쓰지 않아 올리지 않는다. 필요하면 위 명령으로 만든다.
- 줄바꿈은 생성기가 쓴 그대로 둔다(로그 CRLF, 정답·README LF, `.gitattributes`).
- 로컬 Electron에 등록하는 방법은 `docs/architecture/DATA_HANDOFF.md` 8장에 있다.
