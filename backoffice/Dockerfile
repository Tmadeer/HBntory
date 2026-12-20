FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt gunicorn

COPY app ./app
COPY migrations ./migrations
COPY wsgi.py docker-entrypoint.sh ./

RUN chmod +x docker-entrypoint.sh \
 && useradd --create-home --shell /usr/sbin/nologin appuser
USER appuser

EXPOSE 8000

ENTRYPOINT ["./docker-entrypoint.sh"]
