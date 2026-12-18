# Provena AI: one image that serves the API, the admin console and widget.js.
# Used by Render (render.yaml) but works on any Docker host.

# --- Stage 1: build the React console and the visitor widget ----------------
FROM node:26-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- Stage 2: the Python API -------------------------------------------------
# 3.14: every pinned package has Linux wheels for it (orjson has none for 3.15 yet)
FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv

# Tesseract reads text in pictures (image-only PDF pages, PNG/JPG uploads).
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY scripts ./scripts
COPY --from=ui /ui/dist ./frontend/dist

# Run as a normal user, not root.
RUN useradd --create-home --uid 10001 provena
USER provena

# Hosts like Render set PORT; 8000 is the local default.
ENV PORT=8000 APP_ENV=production
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
