# DEEPGUARD AI - build state (durable resume point)

## Done
- Full codebase: 7 apps, services layer (inference hf_api/local, media, pipeline, explain, pollinations, genpipeline, quotas, runner, pdfreport), 22 templates (dark cyber theme, RTL-ready), REST API + Swagger, admin dashboards, Amiri fonts downloaded.
- 36 tests, ALL PASSING (mocked externals at service boundary).
- DB migrated locally; superuser admin2/admin123 local only.

## Next (resume here)
1. README.md (full install docs EN), Dockerfile, docker-compose.yml, render.yaml, scripts/evaluate.py.
2. locale/ar django.po full translation + compile with `python -m django compilemessages` (check gettext available; else pip msgfmt alternative: `polib` save as .mo).
3. runserver smoke test + screenshot landing/dashboard; check visual quality.
4. Zip (no secrets, no db.sqlite3, no media/) -> /downloads/deepguard.zip.
5. GitHub push under @mrrdwan370-a11y via tools github (check tools help github).
6. HF account on mrrdwan370@gmail.com via cloud browser (gmail verify via tools gmail), create token "deepguard".
7. Render free web service from GitHub repo (vault "Render login (mrrdwan370)"), env: DJANGO_SECRET_KEY, DETECTION_BACKEND=hf_api, HF_API_TOKEN, DJANGO_ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS, GENERATION_PROVIDER=pollinations. Build cmd: pip install -r requirements.txt && python manage.py migrate --noinput && python manage.py compilemessages && python manage.py collectstatic --noinput. Start: gunicorn deepguard.wsgi --bind 0.0.0.0:$PORT.
8. Live smoke test: register, image analysis (real HF call), generation (real pollinations call).
9. Final report to main: URL + zip + honest limitations.

## Decisions
- Image model: dima806/deepfake_vs_real_image_detection (ViT-base). Audio: MelodyMachine/Deepfake-audio-detection-V2 (wav2vec2). Both real pretrained HF models.
- Deploy backend: DETECTION_BACKEND=hf_api (Render free 512MB); local backend via requirements-local.txt for Omar's laptop.
- Generation: Pollinations free API, AI-generated labeling, provenance JSON. No text-to-video (not free-real); no real face-swap (consent flow only); no C2PA (own provenance JSON).
- DB: SQLite default, DATABASE_URL->Postgres supported. Celery optional; thread runner default.
- Verdicts: fake>=0.65, real<=0.35, else inconclusive. Confidence explained as model score.
