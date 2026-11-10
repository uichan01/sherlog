"""미리보기 API 연결판용 BE 시작 (S15P31B107-189).

Electron은 `python -m api`에 stdin으로 세션 토큰을 넘기지만, 컨테이너에는 부모 프로세스가 없으므로 환경 변수로 받는다.
앱 코드(create_app · LocalBoundary)는 그대로 쓴다. 토큰 · Host 127.0.0.1 · Origin 없음은 서버 Caddy가 맞춰 준다.
"""
import os
import threading

import uvicorn

from api.app import create_app
from api.config import LocalConfig
from api.job_executor import run_job
from seed_live import seed

if __name__ == '__main__':
    config = LocalConfig(session_token=os.environ['SHERLOG_SESSION'],
                         result_directory=os.environ.get('SHERLOG_RESULT_DIR', '/data/results'), default_profile=True)
    threading.Thread(target=seed, daemon=True).start()  # 빈 DB면 합성 모듈 등록 (-253). 프로파일은 BE가 '기본'을 넣는다 (-310)
    # compose 네트워크 안에서만 열린다(ports 없음). 밖에서는 Caddy를 거쳐야 들어온다.
    uvicorn.run(create_app(config, job_executor=run_job), host='0.0.0.0', port=8000, access_log=False, proxy_headers=False,
                log_level='warning', timeout_graceful_shutdown=8)
