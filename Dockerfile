FROM python:3.12-slim

WORKDIR /srv

RUN useradd --create-home --uid 1000 appuser

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY config.example.json /app/config.json

ENV PYTHONPATH=/srv
ENV DATABASE_PATH=/data/forecasts.sqlite3
ENV CONFIG_PATH=/app/config.json
ENV HOST=0.0.0.0
ENV PORT=8000

RUN mkdir -p /data && chown appuser:appuser /data \
    && chown -R appuser:appuser /srv/app /app

USER appuser

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
