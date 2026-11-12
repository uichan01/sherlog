# SHERLOG Windows 7 x64 시험용 앱

Windows 7 SP1 64비트에서 압축을 폴더에 모두 푼 뒤 `SHERLOG.exe`를 실행합니다. 기존 Win7 도구와 같은 시스템 업데이트 조건을 확인하세요. KB2533623과 Universal C Runtime(KB2999226 또는 Visual C++ 2015–2019 재배포 패키지 x64)이 필요합니다.

1. 설비 로그 경로를 등록하고 **새 분석**에서 모듈과 날짜를 고릅니다.
2. **파싱 기준**에서 **기본 v9**를 확인하고 분석을 실행합니다.
3. 결과의 공정 타임라인에서 원문을 엽니다. AI를 사용하려면 **AI 접속**에 담당자가 안내한 전체 요청 주소와 모델을 입력합니다.

문제가 발생하면 재현 시각과 `%APPDATA%\SHERLOG Win7\logs`의 당일 `sherlog-debug-YYYYMMDD.log`를 공유해 주세요.

이 ZIP은 Windows 11 개발 PC에서 동봉 런타임으로 검증하는 Win7 대상 시험 빌드입니다. 실제 Windows 7 장비와 사내 LLM 검증은 예정되어 있습니다.

## 빌드

Win7 대상은 Electron 22.3.27, CPython 3.8.10, SQLite 3.45.3을 동봉합니다. 빌드 도구는 개발 PC의 기존 Node와 Python 3.12 이상을 사용합니다. 동봉 SQLite에 현재 스키마가 요구하는 STRICT 및 JSON 기능을 사용합니다.

입력 캐시는 [Win7 프로파일 도구](WIN7_PROFILE_TOOL.md)의 입력 구조에 Electron·SQLite ZIP과 `scripts/build_win7_app.py`의 추가 wheel을 더합니다. 패키징 스크립트는 입력 SHA-256을 검증합니다.

```powershell
python scripts/build_win7_app.py --cache .local/win7 --backend-only
Set-Location frontend
$env:SHERLOG_WIN7_BUILD = '1'
npm run build
Remove-Item Env:SHERLOG_WIN7_BUILD
Set-Location ..
python scripts/build_win7_app.py --cache .local/win7
```

산출물은 `.build/win7/desktop/SHERLOG-Win7-x64.zip`과 `SHA256SUMS.txt`입니다.

동봉 Python 3.8에서 제안 제한 시간과 작업자 종료의 회귀를 확인하려면 `.build/win7/backend/python/python.exe -s -B backend/tests/test_win7_async.py`를 실행합니다.
