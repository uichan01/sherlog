# Badge

상태나 출처를 짧은 글자로 붙이는 표지. `sl-badge` + 종류. 로그 행 안의 레벨 글자는 `sl-lv`.

| 종류 | 언제 | 글자 |
|---|---|---|
| `--danger` | 규칙이 확인한 이상: [ABORTED], End 누락, ERROR | `이상`, `ABORTED`, `End 누락` |
| `--warning` | 기준 대비 지연, 값 이상, 판단 필요 | `확인 필요`, `+0.87s` |
| `--success` | 정상 종료, 기준선 이내 | `정상` |
| `--accent` | 현재 위치, 새로 생긴 패턴 | `새 패턴` |
| (기본) | 중립 정보 | `Submodule 3개` |
| `--fact` | 로그 원문에서 그대로 온 사실 | `원문` |
| `--infer` | LLM이 만든 해석 — 점선 테두리 | `AI 추정` |

- 배지는 언제나 글자를 가진다. 색 점만 찍지 않는다.
- `--infer`는 `AiSummary` 밖에서 쓸 때도 점선을 유지한다. 규칙 판정과 같은 꽉 찬 모양으로 바꾸지 않는다.
- 로그 레벨 글자: `sl-lv--error`(`danger`), `sl-lv--warn`(`warning`), 기본 INFO(`fg-secondary`), `sl-lv--debug`(`fg-tertiary`).
