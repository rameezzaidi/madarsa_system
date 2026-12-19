FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV INSTANCE_DIR=/data
VOLUME /data
CMD gunicorn app:app --bind 0.0.0.0:${PORT:-8000} --workers 2 --timeout 60
