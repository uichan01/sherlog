# Toby 고정 합성 평가 30건

`cases.json`에 2026-10-30 평가에서 고른 **30개 합성 사례**를 고정했다. 기존에 실패했던 사례를 우선 선정했으며, 일반 설비 로그에서 무작위로 뽑은 표본이 아니다. 사례별 로그 원문은 `cases/<dataset>/<case>/logs.zip`에 들어 있다. `ground_truth.json`과 `event_mapping.json.gz`는 채점용으로 로그와 분리했고, LLM이나 Toby 조회 도구에는 전달하지 않는다.

## 폴더 구조

```text
ai/toby/evaluation/
  cases.json                         # 30건 목록, 유형, 압축 파일 SHA-256
  cases/<dataset>/<case>/
    logs.zip                         # 원래 logs/ 구조의 합성 원문
    ground_truth.json                # 주입한 사건의 정답
    event_mapping.json.gz           # 합성 이벤트 ID와 원문 파일·행 대응
    metadata.json                    # 생성 시드와 합성 조건
  run_evaluation.py                  # 고정 30건 평가 실행
  RESULTS.md                         # 기존 실호출 결과와 한계
```

원래 사례의 `logs/`에는 대상 Process와 여러 정상·배경 Process가 함께 기록되어 있다. 이를 임의로 `normal/target/`으로 분리하면 기존 실험 조건이 달라지므로 원형을 보존했다. 각 사례의 성공 Process에서 만드는 정상 기준은 **평가용 미승인 기준**이며 운영 환경의 승인 정상 기준과 다르다. 압축은 저장소 크기를 줄이기 위한 것이며 실행 시 임시 폴더에만 풀린다. 실행 결과는 루트의 Git 제외 폴더 `datasets/toby-evaluation-output/`에 저장된다.

## 실행

저장소 루트에서 Python 3.11 이상으로 실행한다. 기본 동작은 **LLM 호출 없는** 파싱·사건 선택·초기 검색 점검이다.

```powershell
python -m ai.toby.evaluation.run_evaluation --case RS1_001 --dataset synthetic
python -m ai.toby.evaluation.run_evaluation
```

실제 모델 평가를 원할 때만 `--live`를 붙인다. GMS 연결은 로컬 환경 변수 `GMS_API_KEY`를 사용하며 키를 파일이나 커밋에 넣지 않는다. 로컬 vLLM 등은 `--base-url`과 `--model`을 지정한다.

```powershell
$env:GMS_API_KEY = '<로컬 환경에서 설정>'
python -m ai.toby.evaluation.run_evaluation --live --model gpt-4o --search-ledger --output datasets/toby-evaluation-live
```

위 예시는 현재 서비스처럼 탐색 기억을 사용하도록 `--search-ledger`를 명시했다. **평가 스크립트는 이 옵션이 없으면 `search_ledger=False`, 서비스는 기본 `True`**다. 초기 입력·직전 결과만 쓰는 비교 실험에서는 옵션을 빼되 결과에 설정을 기록한다. 서비스와 같은 기억 설정을 사용해도 정상 표본 선택·BE 입력 경로·토큰 계산기까지 같아지는 것은 아니다. 이 평가 스크립트는 표준 서비스의 사전 토큰 계산기를 주입하지 않으므로 문자 수 제한만으로 요청당 30,000토큰을 보장하지 않는다.

탐색은 현재 기본 최대 10라운드이며, 이후 최종 판단 1회와 조건부 관련성 검토·응답 수정 요청이 추가된다. **전체 LLM 호출 최대 10회라는 뜻이 아니다.** `--rounds 5`로 이전 라운드 예산을 지정할 수 있으며 결과의 `max_search_rounds`에 설정을 남긴다. 다른 라운드 예산의 결과는 `--resume`에서 재사용하지 않는다. 과거 RESULTS.md의 5라운드 결과는 당시 측정 조건이며 10라운드 성능을 뜻하지 않는다. 실제 호출·토큰 사용량은 실행 결과에서 확인한다.

`--dataset`, `--case`, `--resume` 옵션도 사용할 수 있다. `--resume`은 저장된 사례별 점수를 다시 사용한다. 모델·코드·프롬프트·탐색 기억 설정을 바꿨다면 **새 출력 폴더**를 지정해 이전 결과와 섞지 않는다. `--live` 실행은 사례별 여러 번 LLM을 호출하므로 모델 사용량을 확인하고 실행한다.

## 채점 범위

평가 코드는 정답의 `target_process_start_event_id`로 **평가할 사건을 선택**한다. 이 ID와 정답 이벤트 ID는 LLM 초기 입력이나 조회 도구에 주지 않는다. 따라서 이 평가는 목표 사건이 이미 선택된 Toby의 원인 탐색·설명 능력을 측정한다. 하루 전체에서 목표 사건을 자동 선택하는 성능을 측정하지 않는다.

`first_anomaly_event_id`는 합성 생성기가 주입한 첫 관측 근거다. 단절 유형은 첫 이상 이벤트가 아니라 마지막 관측 이벤트가 정답이다. 출력의 `first_in_llm_raw`는 정답 원문을 LLM에게 보여줬는지, `role_appropriate_location_correct`는 해당 역할의 ID를 맞혔는지를 구분한다. 인용 ID 유효성과 물리적 원인 정확성도 별개다. 자세한 기존 수치는 [RESULTS.md](RESULTS.md)를 참고한다.

사례는 모두 `ground_truth_scope=synthetic_scenario`, `synthetic_assumption=true`로 확인했다. 실제 설비 로그와 API 키는 포함하지 않았다.
