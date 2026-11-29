"""Modal deployment wrapper for DEEPGUARD AI.

Deploy:  modal deploy modal_app.py
Requires a Modal secret named "deepguard-secrets" with the Django env vars.
"""
import modal

app = modal.App("deepguard-ai")

image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("libgl1", "libglib2.0-0", "gettext")
    .pip_install_from_requirements("requirements.txt")
    .add_local_dir(".", remote_path="/app", ignore=[".git", "media", "staticfiles", "db.sqlite3", "__pycache__", "*.zip"])
    .run_commands("cd /app && python manage.py collectstatic --noinput || true")
)

data = modal.Volume.from_name("deepguard-data", create_if_missing=True)


@app.function(
    image=image,
    volumes={"/data": data},
    secrets=[modal.Secret.from_name("deepguard-secrets")],
    timeout=3600,
)
@modal.concurrent(max_inputs=100)
@modal.web_server(8000, startup_timeout=180)
def web():
    import os
    import subprocess

    os.chdir("/app")
    os.makedirs("/data/media", exist_ok=True)
    subprocess.run(["python", "manage.py", "migrate", "--noinput"], check=True)
    subprocess.Popen(
        [
            "gunicorn", "deepguard.wsgi",
            "--bind", "0.0.0.0:8000",
            "--workers", "1", "--threads", "8", "--timeout", "300",
        ]
    )
