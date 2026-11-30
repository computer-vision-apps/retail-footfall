# Retail Footfall: the public demo image.
#   docker build -t retail-footfall .
#   docker run --rm -p 8010:8010 -e FOOTFALL_PUBLIC_ORIGIN=http://localhost:8010 retail-footfall
# The image runs in demo mode: cameras off, uploads and runs deleted within 30 minutes, per-visitor limits.
# It contains no PyTorch: the person detector runs with onnxruntime on the CPU.

# ---- 1. Build the web app -------------------------------------------------------------------------------------
FROM node:22-slim AS web
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY index.html tsconfig.json vite.config.ts ./
COPY public ./public
COPY src ./src
# Type checks and tests run in CI; the image only needs the bundle.
RUN npx vite build

# ---- 2. Runtime -------------------------------------------------------------------------------------------------
FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

COPY backend/requirements.runtime.txt backend/requirements.runtime.txt
RUN pip install --no-deps -r backend/requirements.runtime.txt
COPY backend/pyproject.toml backend/pyproject.toml
COPY backend/src backend/src
RUN pip install --no-deps ./backend

# Licensed assets, each checked against its pinned SHA-256 while the image is built:
#  - YOLOX-s weights (Apache-2.0) from the OpenCV Zoo;
#  - the synthetic sample clips, rendered by this project;
#  - four 720p Pexels doorway clips (Pexels License). MOT17 (non-commercial) is never put in the image.
COPY tools/fetch_model.py tools/fetch_model.py
COPY evaluation/real evaluation/real
COPY evaluation/results/results.json evaluation/results/results.json
RUN python tools/fetch_model.py \
 && python -m footfall.synthetic.generate samples \
 && python -m footfall.evaluation.fetch --manifest evaluation/real/manifest.json --dest stock \
      --only pexels-6641527,pexels-6641343,pexels-4352807,pexels-3647789

COPY --from=web /src/dist ./dist
COPY LICENSE ./LICENSE

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin footfall
USER footfall

ENV FOOTFALL_MODE=demo \
    FOOTFALL_HOST=0.0.0.0 \
    FOOTFALL_PORT=8010 \
    FOOTFALL_DATA_DIR=/tmp/footfall \
    FOOTFALL_STATIC_DIR=/app/dist \
    FOOTFALL_STOCK_DIR=/app/stock \
    FOOTFALL_DETECTOR_THREADS=2 \
    FOOTFALL_MAX_CONCURRENT_SESSIONS=2
EXPOSE 8010
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(urllib.request.urlopen('http://127.0.0.1:8010/health/live', timeout=4).status != 200)"]
CMD ["python", "-m", "footfall"]
