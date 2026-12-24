FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
# Chainlit creates .files and .chainlit/translations in the working directory
RUN useradd --create-home app && chown app .
COPY frontend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=app frontend/ ./
USER app
EXPOSE 8510
CMD ["sh", "-c", "exec chainlit run app.py --headless --host 0.0.0.0 --port ${PORT:-8510}"]
