FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1
WORKDIR /srv
COPY requirements-common.txt .
RUN pip install --no-cache-dir -r requirements-common.txt \
    && adduser --system --no-create-home contentshield

FROM base AS worker
COPY requirements-worker.txt .
RUN pip install --no-cache-dir -r requirements-worker.txt
COPY app ./app
USER contentshield
CMD ["python", "-m", "app.worker"]

FROM base AS api
COPY requirements.txt requirements-model.txt fetch_model.py ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-model.txt \
    && python fetch_model.py /opt/toxicity-model
COPY app ./app
USER contentshield
CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000"]

FROM api AS test
USER root
COPY requirements-dev.txt requirements-worker.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY tests ./tests
USER contentshield
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
