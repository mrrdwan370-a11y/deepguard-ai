FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 gettext && \
    rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH
WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=user . .
RUN python manage.py collectstatic --noinput || true

EXPOSE 7860
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn deepguard.wsgi --bind 0.0.0.0:7860 --workers 1 --threads 8 --timeout 300"]
