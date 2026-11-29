#!/usr/bin/env bash
# One-shot deploy script for a PythonAnywhere free account (bash console).
# No secrets inside: the Django secret key is generated on the server.
set -e
cd "$HOME/deepguard-ai"
PY=python3.10
[ -d .venv ] || "$PY" -m venv .venv
./.venv/bin/pip install --upgrade pip -q
./.venv/bin/pip install -r requirements-deploy.txt
mkdir -p models_onnx; cp -n model_configs/*.json models_onnx/ 2>/dev/null || true
[ -f models_onnx/image_int8.onnx ] || ./.venv/bin/python scripts/download_models.py --image
if [ ! -f .env ]; then
  SECRET=$(./.venv/bin/python -c "import secrets;print(secrets.token_urlsafe(50))")
  cat > .env <<EOF
DJANGO_SECRET_KEY=$SECRET
DJANGO_DEBUG=false
DJANGO_ALLOWED_HOSTS=deepguardai.pythonanywhere.com
DETECTION_BACKEND=onnx_local
GENERATION_PROVIDER=pollinations
EOF
fi
./.venv/bin/python manage.py migrate
./.venv/bin/python manage.py collectstatic --noinput
cat > /var/www/deepguardai_pythonanywhere_com_wsgi.py <<EOF
import os
import sys

path = '/home/deepguardai/deepguard-ai'
if path not in sys.path:
    sys.path.insert(0, path)
venv = '/home/deepguardai/deepguard-ai/.venv/lib/python3.10/site-packages'
if venv not in sys.path:
    sys.path.insert(0, venv)

os.environ['DJANGO_SETTINGS_MODULE'] = 'deepguard.settings'

from django.core.wsgi import get_wsgi_application
application = get_wsgi_application()
EOF
pa_reload_webapp.py deepguardai.pythonanywhere.com || true
du -sh "$HOME/deepguard-ai" "$HOME/deepguard-ai/.venv" 2>/dev/null || true
echo DEPLOY_DONE
