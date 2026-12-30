FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    WB_HOST=0.0.0.0 \
    WB_PORT=8090 \
    WB_WORK_ROOT=/workspace \
    WB_DATA_DIR=/data \
    WB_OLLAMA_HOST=host.docker.internal:11434

WORKDIR /app
COPY *.py /app/
COPY index.html favicon.svg requirements.txt README.md /app/
COPY skills/ /app/skills/
RUN mkdir -p /workspace /data

EXPOSE 8090
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8090/api/health',timeout=2)" || exit 1

CMD ["python", "server.py"]
