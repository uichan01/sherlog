# 미리보기 화면: React 웹 빌드(build:web)를 정적 파일로 서빙한다.
# 첫 API가 생기면 FastAPI가 화면 + /api를 같이 서빙하도록 교체 (CI-CD 검토 8-3)
FROM node:24-slim AS build
ENV ELECTRON_SKIP_BINARY_DOWNLOAD=1
WORKDIR /repo/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY docs/design/ /repo/docs/design/
COPY docs/api/ /repo/docs/api/
COPY frontend/ ./
RUN npm run build:web
# 미리보기에 올라간 버전 확인용: https://<미리보기>/version.txt
ARG COMMIT=local
RUN echo "$COMMIT" > out/web/version.txt

FROM caddy:2
COPY --from=build /repo/frontend/out/web /srv
CMD ["caddy", "file-server", "--root", "/srv", "--listen", ":80"]
