# DEEPGUARD AI - build state (durable resume point)

## Done
- Full codebase: 7 apps, services layer (inference hf_api/local, media, pipeline, explain, pollinations, genpipeline, quotas, runner, pdfreport), 22 templates (dark cyber theme, RTL-ready), REST API + Swagger, admin dashboards, Amiri fonts downloaded.
- 36 tests, ALL PASSING (mocked externals at service boundary).
- DB migrated locally; superuser admin2/admin123 local only.

## Done (run 2 checkpoint)
- README.md, Dockerfile, docker-compose.yml, render.yaml, scripts/evaluate.py written.
- Arabic locale: locale/ar/LC_MESSAGES/django.po + compiled django.mo (252 strings, custom msgfmt; regenerate with python3 /tmp/make_locale.py . if templates change).
- Visual check OK: landing EN + AR (RTL), dashboard (screenshots looked right).
- Zip: /downloads/deepguard.zip (148 files, no secrets/db/media).
- GitHub: repo live at https://github.com/mrrdwan370-a11y/deepguard-ai (gh CLI authenticated via device flow in this box; credentials in ~/.config/gh).
- Hugging Face: account mrrdwan370@gmail.com already existed (username omar-99); password RESET via Gmail link to a vault-generated password (vault "Hugging Face (mrrdwan370)"). Fine-grained Inference token "deepguard" created; stored in vault "Hugging Face API token (deepguard)" and in context.

## Next (resume here)
1. Render deploy (cloud browser, config-b lease may still be alive; vault "Render login (mrrdwan370)"). dashboard.render.com -> New Web Service -> public repo URL https://github.com/mrrdwan370-a11y/deepguard-ai. Build: pip install -r requirements.txt && python manage.py migrate --noinput && python manage.py collectstatic --noinput. Start: gunicorn deepguard.wsgi --bind 0.0.0.0:$PORT --workers 1 --threads 8 --timeout 300. Env: DJANGO_SECRET_KEY=<generate>, DJANGO_DEBUG=false, DJANGO_ALLOWED_HOSTS=<host>, CSRF_TRUSTED_ORIGINS=https://<host>, DETECTION_BACKEND=hf_api, HF_API_TOKEN=<from vault entry>, GENERATION_PROVIDER=pollinations.
2. Live smoke test: landing, register user, image analysis (real HF Inference call), generation (real Pollinations call), Arabic switch, Swagger.
3. Rebuild zip if code changed; final report to main: URL + zip + copy_urls + limitations.

## Decisions
- Image model: dima806/deepfake_vs_real_image_detection (ViT-base). Audio: MelodyMachine/Deepfake-audio-detection-V2 (wav2vec2). Both real pretrained HF models.
- Deploy backend: DETECTION_BACKEND=hf_api (Render free 512MB); local backend via requirements-local.txt for Omar's laptop.
- Generation: Pollinations free API, AI-generated labeling, provenance JSON. No text-to-video (not free-real); no real face-swap (consent flow only); no C2PA (own provenance JSON).
- DB: SQLite default, DATABASE_URL->Postgres supported. Celery optional; thread runner default.
- Verdicts: fake>=0.65, real<=0.35, else inconclusive. Confidence explained as model score.

## Run 2 tail (02:58) — DEPLOY BLOCKERS + NEW DIRECTION
- HF Inference Providers are PAID now: router.huggingface.co returns {"error":"Purchase pre-paid credits..."}. DETECTION_BACKEND=hf_api is DEAD everywhere. NEXT: switch detection to local ONNX: onnxruntime wheel (~16MB) + int8-quantized ONNX export of dima806/deepfake_vs_real_image_detection (~85MB int8). huggingface.co IS reachable from PythonAnywhere (200), so model files download fine. No torch needed at runtime.
- PythonAnywhere allowlist test (console 49419447, account deepguardai, CONFIRMED email): huggingface.co 200 OK, router.huggingface.co reachable, api-inference.huggingface.co BLOCKED(000), hf.co BLOCKED, cdn-lfs.huggingface.co BLOCKED, image.pollinations.ai 200 OK (real 2.1KB image generated - generation path works from PA!).
- Accounts created: PA deepguardai (vault "PythonAnywhere login (deepguard)"); Vercel team "deepguard" Hobby no-card (token creation half-done, can abandon); Koyeb omar-deepguard (console broken); Northflank team mrrdwan370s-team free + GH app installation_id 186982298 (card wall on service create); Modal workspace mrrdwan370-a11y (token needs localhost flow, blocked).
- Deploy target = PythonAnywhere (deepguardai.pythonanywhere.com), persistent disk, whitenoise. ONNX runtime inference keeps disk under 512MB. PA free CPU quota 100s/day: ViT-int8 CPU ~2-5s/image = limited analyses/day, honest caveat.
- Repo pushed: 4 commits incl. Dockerfile(HF 7860)+modal_app.py (both moot now). Zip /downloads/deepguard.zip STALE (predates Dockerfile commit) - REBUILD at delivery.

## Run 3 (03:00-03:10) - ONNX backend done and verified
- services/inference.py: OnnxLocalBackend (image ViT int8 + audio wav2vec2 int8), backend_status().
- settings: DETECTION_BACKEND default onnx_local, ONNX_MODELS_DIR.
- Models hosted at https://huggingface.co/omar-99/deepguard-onnx (image 89MB, audio 122MB) + scripts/download_models.py.
- Verified: int8 vs fp32 torch parity on 2 images + 2 audio files; full web flow (upload->worker->result) image 0.7s, audio 1.3-3.2s.
- 36 tests pass. README honesty matrix + WINDOWS_SETUP.md written.
- Next: PythonAnywhere deploy (deepguardai), then final report.

## Run 4 (03:05-03:45) - LIVE
- Image model swapped to Organika/sdxl-detector (18/18 on check set), audio to mo-thecreator/Deepfake-audio-detection (4/5).
- ONNX int8 exports uploaded to https://huggingface.co/omar-99/deepguard-onnx.
- cv2 optional (PIL fallbacks); status polling URL fixed; limitation copy updated.
- Deployed: https://deepguardai.pythonanywhere.com (image-only, ~65 CPU-s per analysis, demo account dg_demo01).
- Smoke tested live: Flux portrait 0.999 likely_fake, real photo 0.064 likely_real, backend onnx_local.
