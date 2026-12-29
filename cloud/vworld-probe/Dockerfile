FROM python:3.11-slim
WORKDIR /app
COPY probe.py /app/probe.py
ENV PYTHONUNBUFFERED=1
USER 65532:65532
CMD ["python", "/app/probe.py"]
