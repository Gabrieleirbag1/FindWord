# ---------- Application Django (daphne : HTTP + WebSocket) ----------
FROM python:3.12-slim AS app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Fichiers statiques collectés au build, puis copiés dans l'image "static"
RUN STATIC_ROOT=/app/staticfiles python manage.py collectstatic --noinput \
    && chmod +x docker/entrypoint.sh

EXPOSE 8000
ENTRYPOINT ["docker/entrypoint.sh"]


# ---------- Fichiers statiques (nginx) ----------
FROM nginx:1.27-alpine AS static

COPY docker/nginx-static.conf /etc/nginx/conf.d/default.conf
COPY --from=app /app/staticfiles /usr/share/nginx/html/static
