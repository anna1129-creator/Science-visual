# SVS 서버(FastAPI). 저장소 맨 위에서: docker compose up --build
# Blender 까지 넣으려면: docker compose build --build-arg WITH_BLENDER=1 backend
FROM python:3.11-slim

ARG WITH_BLENDER=0
ARG BLENDER_VERSION=4.5.16

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATABASE_URL=sqlite+aiosqlite:////data/svs.db \
    STORAGE_DIR=/data/storage \
    CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000

# VTK · PyVista · RDKit 가 화면 없이 돌 때 필요한 라이브러리
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgl1 libglib2.0-0 libxrender1 libxext6 libsm6 libx11-6 libxt6 libxkbcommon0 xz-utils curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/backend
COPY backend/requirements.txt .
RUN pip install -r requirements.txt

RUN if [ "$WITH_BLENDER" = "1" ]; then \
        name="blender-${BLENDER_VERSION}-linux-x64" && mkdir -p /app/tools && cd /app/tools && \
        curl -fsSLO "https://download.blender.org/release/Blender4.5/${name}.tar.xz" && \
        curl -fsSL "https://download.blender.org/release/Blender4.5/blender-${BLENDER_VERSION}.sha256" | grep "${name}.tar.xz" | sha256sum -c - && \
        tar -xf "${name}.tar.xz" && rm "${name}.tar.xz"; \
    fi

COPY backend/app ./app
COPY cloud/svs_pod_server.py /app/cloud/svs_pod_server.py
RUN mkdir -p /data/storage

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"
CMD ["python", "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
