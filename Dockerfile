# Stage 1: Build React frontend
FROM node:22-alpine AS frontend-build
WORKDIR /app/client
COPY client/package.json client/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY client/ ./
RUN npm run build

# Stage 2: Production Python backend serving API, MCP, and built frontend
FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    TWIGGY_DATASET_URL="https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip"

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py alembic.ini start.sh ./
COPY app ./app
COPY alembic ./alembic
COPY --from=frontend-build /app/client/dist ./client/dist

# Note: twiggy_genie_v1/ is gitignored; start.sh fetches the official dataset
# into /app/twiggy_genie_v1 if it is not already mounted or baked in.
RUN chmod +x /app/start.sh

EXPOSE 8000
CMD ["/app/start.sh"]
