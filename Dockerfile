# RapidSOS brand toolkit: static site + one API (POST /api/review) that posts to Slack.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080 SITE_DIR=/srv/site
WORKDIR /srv

COPY app/requirements.txt app/requirements.txt
RUN pip install --no-cache-dir -r app/requirements.txt

COPY app/ app/
COPY index.html site/index.html
COPY images/ site/images/

RUN useradd --system --uid 10001 web && chown -R web /srv
USER 10001

EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*'"]
