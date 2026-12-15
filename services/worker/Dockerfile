# Build context: the services/ folder, e.g.
#   az acr build -r <acr> -t uc3/worker:<tag> -f services/worker/Dockerfile services
FROM python:3.12-slim-bookworm

# Microsoft ODBC Driver 18 for Azure SQL (token-based login, no password).
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl gnupg ca-certificates unixodbc \
 && curl -fsSL https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor -o /usr/share/keyrings/microsoft-prod.gpg \
 && echo "deb [arch=amd64 signed-by=/usr/share/keyrings/microsoft-prod.gpg] https://packages.microsoft.com/debian/12/prod bookworm main" > /etc/apt/sources.list.d/mssql-release.list \
 && apt-get update \
 && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18 \
 && apt-get purge -y --auto-remove gnupg curl \
 && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PYTHONPATH=/app
WORKDIR /app

COPY common/requirements.txt common/requirements.txt
COPY worker/requirements.txt worker/requirements.txt
RUN pip install -r worker/requirements.txt

COPY common/uc3common uc3common
COPY worker/uc3jobs uc3jobs

RUN useradd --uid 10001 --no-create-home appuser
USER 10001
ENTRYPOINT ["python", "-m", "uc3jobs"]
