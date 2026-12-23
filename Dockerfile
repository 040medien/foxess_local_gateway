FROM python:3.15-slim

# openssl CLI is used to generate the self-signed "cloud" certificate on first start.
RUN apt-get update \
    && apt-get install -y --no-install-recommends openssl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 1000 --home-dir /data foxess \
    && mkdir -p /data && chown foxess /data

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY foxess_local_cloud ./foxess_local_cloud
COPY docker/entrypoint.py ./entrypoint.py

ENV PYTHONUNBUFFERED=1 DATA_DIR=/data
USER foxess
VOLUME ["/data"]
EXPOSE 14431/tcp

ENTRYPOINT ["python", "/app/entrypoint.py"]
