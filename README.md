# DEEPGUARD AI

Advanced deepfake detection & synthetic media generation platform.
Bilingual (English / العربية, with full RTL), real pretrained models, honest limits.

منصة كشف التزييف العميق وتوليد الوسائط الاصطناعية - بنماذج حقيقية وواجهة عربية/إنجليزية كاملة.

---

## What it does

**Detection engine**
- **Images** - AI-generated / deepfake detection with a real pretrained ViT model
  (`dima806/deepfake_vs_real_image_detection`), face detection (OpenCV), EXIF review,
  and explicit verdicts: likely fake / likely real / **inconclusive**.
- **Videos** - OpenCV frame sampling, per-frame scoring, suspicious timestamps,
  temporal score jumps, plus audio-track analysis when a track exists.
- **Audio** - synthetic speech detection with a fine-tuned wav2vec2 model
  (`MelodyMachine/Deepfake-audio-detection-V2`) on 16 kHz mono audio.
- **Multimodal** - video results blend frame evidence (0.7) with audio evidence (0.3),
  and the blend rule is printed in the report. One suspicious frame never convicts a video.

**Generation studio**
- Real text-to-image via the free [Pollinations](https://image.pollinations.ai) FLUX API.
- Fictional character studio: description + fixed seed for repeatable characters
  (prompt/seed consistency - honestly not identity embeddings).
- Every generated image is labeled AI-generated, carries a provenance JSON record,
  and downloads with a visible burned-in label.
- Consent records gate any real-person identity feature (the transformation itself is
  disabled on this deployment).

**Platform**
- Django 5 + Django REST Framework, token + session auth, Swagger at `/api/docs/`.
- Dashboard with live charts from the real database (Chart.js).
- Forensic PDF reports in English or Arabic (reportlab + Amiri font), with hashes,
  model versions, frame evidence, limitations and final assessment.
- Free / Pro / Business plans with monthly usage quotas enforced from the real DB.
  **Payments are not integrated** - plan requests go to an admin, nothing is charged.
- Audit log, rate limiting, upload validation, per-user media access control.

## Honest limitations (by design, not hidden)

- Text-to-video is **not available** on free infrastructure. The video studio says so
  instead of simulating tasks.
- C2PA signing is not integrated; the platform stores its own provenance JSON instead.
- Grad-CAM needs local torch hooks; the occlusion-sensitivity explainer
  (`services/explain.py`) is the model-agnostic alternative and is labeled as such.
- Audio-video sync scoring is not implemented; audio is scored independently and the
  report says so.
- Detection models carry their authors' caveats (concept drift on newer generators).
  A score is a model score, not the probability that content is fake.

## Tech stack

Django 5, DRF, drf-spectacular, PyTorch/transformers (local backend), OpenCV,
reportlab, Bootstrap 5 + Chart.js, Docker, Nginx/Gunicorn-ready, optional
Celery/Redis/PostgreSQL via docker-compose.

## Quick start (local, light - API inference backend)

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env      # add HF_API_TOKEN (free at huggingface.co/settings/tokens)
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000 - the site runs in English; the navbar button switches to العربية.

## Local with on-device models (needs ~2 GB RAM)

```bash
pip install -r requirements-local.txt
# in .env: DETECTION_BACKEND=local
python manage.py runserver
```

The first analysis downloads the model weights from Hugging Face.

## Full stack with Docker (PostgreSQL + Redis + Celery)

```bash
docker compose up --build
```

## Evaluation harness

`scripts/evaluate.py --data /path/to/data --max-per-class 200` computes precision,
recall, F1, ROC-AUC, confusion matrix, FPR and FNR on a labeled folder
(`real/` and `fake/` subfolders). Bring your own licensed samples
(FaceForensics++, Celeb-DF, DFDC). Nothing is bundled.

## Tests

```bash
python manage.py test        # 36 tests, external models/providers mocked at the boundary
```

## Deploy (Render free tier, as shipped)

1. Push this repo to GitHub.
2. On Render: New Web Service from the repo (or use `render.yaml` as a blueprint).
   - Build: `pip install -r requirements.txt && python manage.py migrate --noinput && python manage.py collectstatic --noinput`
   - Start: `gunicorn deepguard.wsgi --bind 0.0.0.0:$PORT --workers 1 --threads 8 --timeout 300`
3. Environment variables:
   - `DJANGO_SECRET_KEY` (any long random string)
   - `DJANGO_ALLOWED_HOSTS` = your Render hostname
   - `CSRF_TRUSTED_ORIGINS` = `https://your-app.onrender.com`
   - `DETECTION_BACKEND=hf_api`
   - `HF_API_TOKEN` = a free Hugging Face token
   - `GENERATION_PROVIDER=pollinations`

Free-tier notes: the instance sleeps after inactivity (first load takes a few
seconds), and the free disk is ephemeral, so the SQLite database and uploads reset
on redeploy. For persistence, set `DATABASE_URL` to a managed PostgreSQL and put
media on object storage.

## API quick reference

| Endpoint | What |
|---|---|
| `POST /api/v1/auth/register/` | create account, returns token |
| `POST /api/v1/auth/login/` | returns token + profile |
| `POST /api/v1/detection/upload/` | multipart `file` + `kind` (image/video/audio) |
| `GET /api/v1/detection/tasks/<id>/` | status + full result |
| `POST /api/v1/generation/create/` | `prompt`, `width`, `height`, optional `seed`, `character` |
| `GET /api/v1/generation/tasks/<id>/` | status + media URL + provenance |
| `GET /api/docs/` | Swagger UI (full schema at `/api/schema/`) |

## Safety commitments

- No random or hardcoded predictions, ever. Model failures surface as honest
  `failed` tasks or `inconclusive` verdicts.
- Generated media is always labeled and carries provenance.
- Real-person transformations require a recorded consent record and are disabled
  on this deployment regardless.
- API keys live in environment variables only; nothing secret is in source.
