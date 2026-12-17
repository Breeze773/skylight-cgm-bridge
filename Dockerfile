
FROM python:3.14-slim

LABEL org.opencontainers.image.title="Skylight CGM Bridge"
LABEL org.opencontainers.image.description="Dexcom CGM integration for Skylight Calendar"
#LABEL org.opencontainers.image.version="0.2.0"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    CGM_CREDENTIAL_MODE=secrets \
    CGM_SECRETS_DIR=/run/secrets \
    CGM_LOG_LEVEL=INFO \
    CGM_HEALTH_FILE=/tmp/skylight-cgm-bridge-health.json \
    CGM_HEALTH_MAX_AGE_SECONDS=300

WORKDIR /app

# Create dedicated non-root user and group.
RUN groupadd --gid 10001 skylight \
    && useradd \
        --uid 10001 \
        --gid 10001 \
        --no-create-home \
        --shell /usr/sbin/nologin \
        skylight

# Install Python dependencies.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && pip check

# Copy only production application files.
COPY api_clients.py \
     calendar_manager.py \
     config_loader.py \
     credentials.py \
     glucose_provider.py \
     healthcheck.py \
     observability.py \
     shutdown.py \
     main.py \
     /app/

# Run application as non-root.
USER 10001:10001

# Monitor application heartbeat.
HEALTHCHECK --interval=60s \
            --timeout=5s \
            --start-period=120s \
            --retries=3 \
    CMD ["python", "healthcheck.py"]

STOPSIGNAL SIGTERM

CMD ["python", "-u", "main.py"]
