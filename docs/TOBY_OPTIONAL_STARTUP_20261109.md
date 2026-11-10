# Toby 없는 백엔드 배포의 기동 보완

- 이슈: S15P31B107-491. -486 이후 dev 5625d075의 미리보기 API 컨테이너가 `ModuleNotFoundError: No module named 'ai'`로 시작되지 않았다(pipeline 280428, job 885713).
- 원인: 공통 `AnalysisService`가 최상위에서 Toby 전용 오류 클래스를 import했다. `deploy/preview/Dockerfile.api`는 백엔드만 포함하고 실제 AI provider를 설정하지 않는다.
- 수정: 실제 provider가 Toby일 때만 오류 클래스를 불러온다. 오류 코드별 처리와 그 외 provider 경로는 유지하며, 미리보기 이미지에 AI나 키를 추가하지 않는다. 공개 API·DB·토큰 예산은 그대로다.
- 회귀 검증: 격리 Python 프로세스에서 `ai` 패키지 import를 차단하고 앱 생성·lifespan·인증된 `/api/health`가 성공하는지 검사한다. 기존 Toby의 인증/모델/토큰 오류와 일반 분석 경로도 함께 검증한다.
- 실제 Docker 배포 결과는 병합 후 CI로 확인한다. 이 문서 자체는 배포 성공을 미리 선언하지 않는다.
