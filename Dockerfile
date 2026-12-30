FROM node:22-alpine AS frontend-build
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATABASE_PATH=/app/data/chinook.sqlite
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY data/chinook.sqlite ./data/chinook.sqlite
COPY --from=frontend-build /frontend/dist ./frontend/dist
RUN pip install --no-cache-dir .
RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser
EXPOSE 8000
CMD ["uvicorn", "t2s.api:app", "--host", "0.0.0.0", "--port", "8000"]
