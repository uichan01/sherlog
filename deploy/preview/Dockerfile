# 미리보기 화면: React 웹 빌드를 정적 파일로 서빙한다. (S15P31B107-189)
#   /          API 연결판 — 같은 사이트의 /api는 서버 Caddy가 api 컨테이너로 넘긴다
#   /mockup/   목업판 — BE 없이 화면 · 디자인 확인
FROM node:24-slim AS build
ENV ELECTRON_SKIP_BINARY_DOWNLOAD=1
WORKDIR /repo/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY docs/design/ /repo/docs/design/
COPY docs/api/ /repo/docs/api/
COPY frontend/ ./
RUN npm run build:web -- --base /mockup/ --outDir /repo/frontend/out/mockup \
 && VITE_SHERLOG_API=1 npx vite build --config vite.web.config.ts
# 미리보기에 올라간 버전 확인용: https://<미리보기>/version.txt
ARG COMMIT=local
RUN echo "$COMMIT" | tee out/web/version.txt > out/mockup/version.txt

FROM caddy:2
COPY --from=build /repo/frontend/out/web /srv
COPY --from=build /repo/frontend/out/mockup /srv/mockup
CMD ["caddy", "file-server", "--root", "/srv", "--listen", ":80"]
