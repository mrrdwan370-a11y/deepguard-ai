# DEEPGUARD AI - Windows setup, step by step

Every command below is a single line. Run them in **Command Prompt** or
**PowerShell**, in the folder you want the project in.

Tested target: Windows 10/11, 64-bit, Python 3.11, 8 GB RAM (4 GB works for
image-only).

---

## 1. Install Python

1. Download Python 3.11 from <https://www.python.org/downloads/windows/>.
2. On the first installer screen tick **Add python.exe to PATH**, then
   **Install Now**.

Check it:

```bat
py -3.11 --version
```

You should see `Python 3.11.x`.

---

## 2. Get the project

If you received a zip, right-click it, **Extract All**, and open the extracted
folder.

If you cloned it from GitHub instead:

```bat
git clone https://github.com/mrrdwan370-a11y/deepguard-ai.git
```

```bat
cd deepguard-ai
```

---

## 3. Create and activate a virtual environment

```bat
py -3.11 -m venv .venv
```

```bat
.venv\Scripts\activate
```

Your prompt now starts with `(.venv)`. If PowerShell blocks the activate
script, run this once in the same window and try again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

---

## 4. Install the dependencies

```bat
python -m pip install --upgrade pip
```

```bat
pip install -r requirements.txt
```

This takes a few minutes. No GPU, no CUDA, no C++ compiler is needed.

---

## 5. Configure the environment

```bat
copy .env.example .env
```

Open `.env` in Notepad:

```bat
notepad .env
```

Set one line to a random string (at least 40 characters), for example:

```text
DJANGO_SECRET_KEY=replace-this-with-a-long-random-string-1234567890
```

Leave `DETECTION_BACKEND=onnx_local` and `DJANGO_DEBUG=true` as they are.

---

## 6. Download the detection models (one time, ~210 MB)

```bat
python scripts\download_models.py
```

Files land in `models_onnx\`. Image-only (skips the 122 MB audio model):

```bat
python scripts\download_models.py --image
```

If you are behind a slow connection, the script can be re-run; it overwrites
partial files.

---

## 7. Create the database

```bat
python manage.py migrate
```

---

## 8. Create your account

```bat
python manage.py createsuperuser
```

Enter a username, an optional email, and a password. This account is also the
admin account.

---

## 9. Run the site

```bat
python manage.py runserver
```

Open <http://127.0.0.1:8000> in the browser. Log in, then:

* **Detect** - upload an image or an audio file.
* The navbar button switches between English and العربية (right-to-left).
* The footer shows the live engine and whether the image/audio models are
  installed in this install.

Stop the server with `Ctrl+C`.

---

## 10. Optional: full-precision backend with Grad-CAM and video

The ONNX backend is the default because it installs in minutes. The torch
backend adds Grad-CAM heatmaps and video frame sampling:

```bat
pip install -r requirements-local.txt
```

```bat
notepad .env
```

Change the line to:

```text
DETECTION_BACKEND=local
```

```bat
python manage.py runserver
```

The first analysis downloads the full-precision weights from Hugging Face
(~1.5 GB total) and needs about 2 GB of free RAM. Switch back to
`DETECTION_BACKEND=onnx_local` at any time.

---

## 11. Optional: run the tests

```bat
python manage.py test
```

Expected: `Ran 36 tests ... OK`. External model calls are mocked at the
boundary; no network is needed for the suite.

---

## 12. Optional: admin panel

<http://127.0.0.1:8000/django-admin/> - users, detection tasks, plans,
generated media, audit log.

---

## Common problems

**`'py' is not recognized`** - Python is not on PATH. Reinstall Python and tick
"Add python.exe to PATH", or use `python` instead of `py -3.11`.

**`No module named django`** - the virtual environment is not active. Run
`.venv\Scripts\activate` first; the prompt must start with `(.venv)`.

**`models_onnx\image_int8.onnx` missing / "models not installed"** - run
`python scripts\download_models.py` again, or point `ONNX_MODELS_DIR` in
`.env` at the folder that holds the files.

**Port 8000 already in use** - `python manage.py runserver 8001`.

**Arabic text shows as boxes in a PDF** - install a font with Arabic glyphs
(Windows ships with Segoe UI / Arial), then regenerate the report.

---

## ملخص بالعربي

1. نزّل Python 3.11 وعلّم على "Add python.exe to PATH" أثناء التثبيت.
2. افتح مجلد المشروع في Command Prompt.
3. `py -3.11 -m venv .venv` ثم `.venv\Scripts\activate`
4. `pip install -r requirements.txt`
5. `copy .env.example .env` وعدّل `DJANGO_SECRET_KEY` بقيمة عشوائية طويلة.
6. `python scripts\download_models.py` (تحميل الموديلات مرة واحدة، حوالي 210 ميجا).
7. `python manage.py migrate`
8. `python manage.py createsuperuser` لعمل حساب الدخول.
9. `python manage.py runserver` وافتح <http://127.0.0.1:8000>
10. لتشغيل النسخة الكاملة مع Grad-CAM والفيديو: `pip install -r requirements-local.txt` ثم غيّر `DETECTION_BACKEND=local` في ملف `.env`.

الموديلات حقيقية ومُدرَّبة مسبقًا (ViT للصور و wav2vec2 للصوت). لو الموديل مش
قادر يحدد، الموقع بيرجع نتيجة "غير حاسمة" بدل ما يخترع رقم.
