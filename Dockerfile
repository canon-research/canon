# Canon Research: one image, app at http://localhost:8000, data in the /data volume.
#   docker build -t canon . && docker run -p 8000:8000 -v canon-data:/data canon
# Demo build (read-only, fictional corpus):  docker run -p 8000:8000 -e CANON_DEMO=1 canon

FROM node:20-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
ARG VITE_REPO_URL
ENV VITE_REPO_URL=$VITE_REPO_URL
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY backend/pyproject.toml ./backend/pyproject.toml
COPY backend/canon ./backend/canon
COPY backend/scripts ./backend/scripts
RUN pip install "./backend[llm]"
COPY sample_corpus ./sample_corpus
COPY --from=frontend /build/dist ./frontend/dist

RUN useradd --create-home --uid 1000 canon && mkdir /data && chown canon /data
USER canon
ENV DATABASE_URL=sqlite:////data/canon.db \
    CANON_FRONTEND_DIST=/app/frontend/dist \
    CANON_SAMPLE_CORPUS=/app/sample_corpus \
    CANON_DEMO_DB=/data/canon-demo.db
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health').status == 200 else 1)"
CMD ["uvicorn", "canon.api:app", "--host", "0.0.0.0", "--port", "8000"]
