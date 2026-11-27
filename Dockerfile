FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 HF_HOME=/models DATA_DIR=/data
WORKDIR /srv
COPY requirements.txt .
# Cache mount: wheels already downloaded survive a failed/retried build.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --retries 10 --timeout 120 -r requirements.txt
COPY app ./app
EXPOSE 9000
# One process only: the model, queue and per-key limits live in memory.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "9000", "--workers", "1"]
