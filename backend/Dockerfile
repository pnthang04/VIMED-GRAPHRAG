FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
# uploads belongs to the app user; a new Compose volume mounted there copies that owner
RUN useradd --create-home app && mkdir uploads && chown app uploads
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
USER app
EXPOSE 8508
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8508}"]
