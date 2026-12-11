FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY worker.py providers.py cloud_worker.py cloud_v5.py v5_core.py v5_sources.json collaborative_v5.py adaptive_v5.py tavily_v5.py ./
ENV PYTHONUNBUFFERED=1
USER 65534:65534
ENTRYPOINT ["python","worker.py"]
