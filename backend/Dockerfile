FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 clarity
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
RUN mkdir -p /srv/data && chown -R clarity:clarity /srv
USER clarity
EXPOSE 8000
# run behind a TLS-terminating reverse proxy (nginx/Caddy/Cloud load balancer); keep 1 worker per SQLite file
# client IPs come from CLARITY_TRUST_PROXY_HOPS (right-most X-Forwarded-For entries), not from uvicorn
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
