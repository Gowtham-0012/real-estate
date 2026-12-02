FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend /app/backend
COPY jurisdiction /app/jurisdiction
COPY pipelines /app/pipelines
COPY frontend/public/cook-county.geojson /app/frontend/public/cook-county.geojson
RUN useradd --uid 10001 --system estateiq && mkdir -p /runtime && chown estateiq /runtime
USER estateiq
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "backend.main:api", "--host", "0.0.0.0", "--port", "8000"]



