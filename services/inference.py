"""Real inference backends for deepfake detection.

Two backends, selected by settings.DETECTION_BACKEND:

* ``hf_api`` - Hugging Face serverless Inference API. Low memory, needs a
  token. Any transport/model failure raises InferenceUnavailable; callers
  surface an honest inconclusive/error state. Nothing is ever fabricated.
* ``local`` - transformers + torch on CPU. Used on a developer machine with
  requirements-local.txt installed.

Both return a normalized Prediction: fake_score in [0, 1] for the synthetic
class plus the raw label scores.
"""
from __future__ import annotations

import io
import logging
import time
from dataclasses import dataclass, field

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

FAKE_LABEL_HINTS = ("fake", "artificial", "ai", "deepfake", "synthetic", "spoof", "generated")
REAL_LABEL_HINTS = ("real", "human", "natural", "bonafide", "genuine", "authentic")


class InferenceUnavailable(Exception):
    """The model could not produce an answer (network, rate limit, load)."""


@dataclass
class Prediction:
    fake_score: float
    real_score: float
    label_scores: dict = field(default_factory=dict)
    model_name: str = ""
    model_version: str = ""
    backend: str = ""


def _normalize_label_scores(raw: list[dict], model_name: str, backend: str) -> Prediction:
    """Map arbitrary classifier labels onto {fake, real} without inventing."""
    label_scores = {str(item.get("label", "")): float(item.get("score", 0.0)) for item in raw}
    fake_score = None
    real_score = None
    for label, score in label_scores.items():
        low = label.lower().replace("_", " ").replace("-", " ")
        if fake_score is None and any(h in low for h in FAKE_LABEL_HINTS) and "real" not in low:
            fake_score = score
        if real_score is None and any(h in low for h in REAL_LABEL_HINTS):
            real_score = score
    if fake_score is None and real_score is None and len(label_scores) == 2:
        # Deterministic fallback: with two labels, sorted by score we still
        # cannot know which is fake -> refuse rather than guess.
        raise InferenceUnavailable(f"cannot map labels {list(label_scores)} to fake/real classes")
    if fake_score is None:
        fake_score = 1.0 - real_score
    if real_score is None:
        real_score = 1.0 - fake_score
    return Prediction(
        fake_score=float(fake_score),
        real_score=float(real_score),
        label_scores=label_scores,
        model_name=model_name,
        model_version=settings.DETECTOR_MODEL_VERSION,
        backend=backend,
    )


class HFApiBackend:
    """Hugging Face serverless Inference API client."""

    def __init__(self):
        self.session = requests.Session()
        if settings.HF_API_TOKEN:
            self.session.headers["Authorization"] = f"Bearer {settings.HF_API_TOKEN}"

    def _post(self, model: str, payload: bytes, content_type: str) -> list[dict]:
        url = f"https://api-inference.huggingface.co/models/{model}"
        deadline = time.monotonic() + settings.INFERENCE_TIMEOUT_SECONDS
        headers = {"Content-Type": content_type, "X-Wait-For-Model": "true"}
        last_error = "unknown"
        while time.monotonic() < deadline:
            try:
                resp = self.session.post(url, data=payload, headers=headers, timeout=60)
            except requests.RequestException as exc:
                last_error = f"network: {exc.__class__.__name__}"
                time.sleep(3)
                continue
            if resp.status_code == 200:
                try:
                    data = resp.json()
                except ValueError:
                    raise InferenceUnavailable("model returned non-JSON response")
                if isinstance(data, list) and data and isinstance(data[0], list):
                    data = data[0]
                if not isinstance(data, list) or not data or "label" not in data[0]:
                    raise InferenceUnavailable(f"unexpected model response shape: {str(data)[:200]}")
                return data
            if resp.status_code in (429, 502, 504):
                last_error = f"HTTP {resp.status_code}"
                time.sleep(5)
                continue
            if resp.status_code == 503:
                # model loading; honor estimated_time
                try:
                    wait = min(float(resp.json().get("estimated_time", 20)), 45)
                except ValueError:
                    wait = 20
                last_error = "model loading"
                time.sleep(max(wait, 5))
                continue
            if resp.status_code in (401, 403):
                raise InferenceUnavailable("Hugging Face token rejected (401/403)")
            if resp.status_code == 404:
                raise InferenceUnavailable(f"model {model} not found on the Inference API")
            raise InferenceUnavailable(f"HTTP {resp.status_code}: {resp.text[:200]}")
        raise InferenceUnavailable(f"timed out waiting for model ({last_error})")

    def classify_image(self, image_bytes: bytes, model: str) -> Prediction:
        raw = self._post(model, image_bytes, "application/octet-stream")
        return _normalize_label_scores(raw, model, backend="hf_api")

    def classify_audio(self, audio_bytes: bytes, model: str) -> Prediction:
        raw = self._post(model, audio_bytes, "application/octet-stream")
        return _normalize_label_scores(raw, model, backend="hf_api")


class LocalBackend:
    """transformers + torch on CPU. Heavy; only for local installs."""

    def __init__(self):
        self._pipelines = {}

    def _pipeline(self, task: str, model: str):
        if model not in self._pipelines:
            try:
                from transformers import pipeline
            except ImportError as exc:
                raise InferenceUnavailable(
                    "local backend needs requirements-local.txt (torch, transformers)"
                ) from exc
            self._pipelines[model] = pipeline(task, model=model, device="cpu")
        return self._pipelines[model]

    def classify_image(self, image_bytes: bytes, model: str) -> Prediction:
        from PIL import Image
        pipe = self._pipeline("image-classification", model)
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        raw = pipe(image, top_k=None)
        return _normalize_label_scores(raw, model, backend="local")

    def classify_audio(self, audio_bytes: bytes, model: str) -> Prediction:
        # Requires a 16 kHz mono wav; media utils produce exactly that.
        import soundfile as sf
        pipe = self._pipeline("audio-classification", model)
        data, samplerate = sf.read(io.BytesIO(audio_bytes), dtype="float32")
        raw = pipe({"array": data, "sampling_rate": samplerate}, top_k=None)
        return _normalize_label_scores(raw, model, backend="local")


class OnnxLocalBackend:
    """ONNX Runtime on CPU with int8-quantized weights.

    Real inference with the same published checkpoints, exported to ONNX and
    quantized once by the maintainer. Light enough for free shared hosting
    (no torch). Model files live in settings.ONNX_MODELS_DIR:
      image_int8.onnx + image_config.json + image_preprocessor_config.json
      audio_int8.onnx + audio_config.json
    A missing file disables only that modality and raises
    InferenceUnavailable, which the pipeline surfaces honestly.
    """

    IMAGE_ONNX = "image_int8.onnx"
    AUDIO_ONNX = "audio_int8.onnx"
    AUDIO_CHUNK_SECONDS = 4

    def __init__(self):
        self._sessions = {}
        self._configs = {}

    # -- loading ----------------------------------------------------------
    def _dir(self):
        from pathlib import Path
        return Path(settings.ONNX_MODELS_DIR)

    def _session(self, kind: str, filename: str):
        if kind in self._sessions:
            return self._sessions[kind]
        path = self._dir() / filename
        if not path.exists():
            raise InferenceUnavailable(
                f"{kind} model file {filename} not installed; run scripts/download_models.py"
            )
        try:
            import onnxruntime as ort
        except ImportError as exc:
            raise InferenceUnavailable("onnx_local backend needs onnxruntime installed") from exc
        sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        self._sessions[kind] = sess
        return sess

    def _config(self, name: str) -> dict:
        if name not in self._configs:
            import json
            path = self._dir() / name
            if not path.exists():
                raise InferenceUnavailable(f"model config {name} missing; run scripts/download_models.py")
            self._configs[name] = json.loads(path.read_text())
        return self._configs[name]

    @staticmethod
    def _softmax(logits):
        import numpy as np
        e = np.exp(logits - np.max(logits))
        return e / e.sum()

    def _to_prediction(self, probs, id2label: dict, model: str) -> Prediction:
        raw = [{"label": id2label[str(i)], "score": float(probs[i])} for i in range(len(probs))]
        return _normalize_label_scores(raw, model, backend="onnx_local")

    # -- image ------------------------------------------------------------
    def classify_image(self, image_bytes: bytes, model: str) -> Prediction:
        import numpy as np
        from PIL import Image
        cfg = self._config("image_preprocessor_config.json")
        size = cfg.get("size", {"height": 224, "width": 224})
        mean = np.array(cfg.get("image_mean", [0.5, 0.5, 0.5]), dtype="float32")
        std = np.array(cfg.get("image_std", [0.5, 0.5, 0.5]), dtype="float32")
        rescale = float(cfg.get("rescale_factor", 1 / 255.0))
        # resample codes follow PIL: 0 nearest, 1 lanczos, 2 bilinear, 3 bicubic, 4 box, 5 hamming
        filters = {0: Image.NEAREST, 1: Image.LANCZOS, 2: Image.BILINEAR, 3: Image.BICUBIC, 4: Image.BOX, 5: Image.HAMMING}
        resample = filters.get(int(cfg.get("resample", 2)), Image.BILINEAR)
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        img = img.resize((int(size["width"]), int(size["height"])), resample)
        x = np.asarray(img, dtype="float32") * rescale
        x = (x - mean) / std
        x = np.transpose(x, (2, 0, 1))[None, ...]  # NCHW
        sess = self._session("image", self.IMAGE_ONNX)
        inp = sess.get_inputs()[0].name
        logits = sess.run(None, {inp: x})[0][0]
        probs = self._softmax(logits)
        id2label = self._config("image_config.json")["id2label"]
        return self._to_prediction(probs, id2label, model)

    # -- audio ------------------------------------------------------------
    def classify_audio(self, audio_bytes: bytes, model: str) -> Prediction:
        import numpy as np
        try:
            import soundfile as sf
        except ImportError as exc:
            raise InferenceUnavailable("audio analysis needs soundfile installed") from exc
        data, samplerate = sf.read(io.BytesIO(audio_bytes), dtype="float32")
        if data.ndim > 1:
            data = data.mean(axis=1)
        if samplerate != 16000:
            # media layer normalizes to 16 kHz; resample defensively.
            n = int(len(data) * 16000 / samplerate)
            data = np.interp(np.linspace(0, len(data), n), np.arange(len(data)), data).astype("float32")
        if len(data) < 4000:
            raise InferenceUnavailable("audio clip too short to analyse")
        sess = self._session("audio", self.AUDIO_ONNX)
        inp = sess.get_inputs()[0].name
        chunk = 16000 * self.AUDIO_CHUNK_SECONDS
        chunks = [data[i:i + chunk] for i in range(0, len(data), chunk) if len(data[i:i + chunk]) >= 16000]
        if not chunks:
            chunks = [data]
        probs_list = []
        for c in chunks[:20]:  # cap work per request
            c = c - c.mean()
            std = c.std()
            if std > 0:
                c = c / std
            logits = sess.run(None, {inp: c[None, ...].astype("float32")})[0][0]
            probs_list.append(self._softmax(logits))
        probs = np.mean(probs_list, axis=0)
        id2label = self._config("audio_config.json")["id2label"]
        return self._to_prediction(probs, id2label, model)


_backend = None


def get_backend():
    global _backend
    if _backend is None:
        if settings.DETECTION_BACKEND == "local":
            _backend = LocalBackend()
        elif settings.DETECTION_BACKEND == "onnx_local":
            _backend = OnnxLocalBackend()
        else:
            _backend = HFApiBackend()
    return _backend


def classify_image(image_bytes: bytes) -> Prediction:
    return get_backend().classify_image(image_bytes, settings.HF_IMAGE_MODEL)


def classify_audio(audio_bytes: bytes) -> Prediction:
    return get_backend().classify_audio(audio_bytes, settings.HF_AUDIO_MODEL)


def verdict_for(fake_score: float) -> str:
    from apps.detection.models import DetectionResult
    if fake_score >= settings.DETECTION_FAKE_THRESHOLD:
        return DetectionResult.Verdict.LIKELY_FAKE
    if fake_score <= settings.DETECTION_REAL_THRESHOLD:
        return DetectionResult.Verdict.LIKELY_REAL
    return DetectionResult.Verdict.INCONCLUSIVE


def backend_status() -> dict:
    """What this deployment can actually do right now.

    Shown in the UI so nobody has to guess which engine is running: free
    deployments ship the image model only, the local install has both.
    """
    from pathlib import Path

    backend = settings.DETECTION_BACKEND
    out = {
        "backend": backend,
        "label": {
            "onnx_local": "ONNX Runtime (CPU, int8)",
            "local": "PyTorch (CPU, full precision)",
            "hf_api": "Hugging Face Inference API",
        }.get(backend, backend),
        "image_ready": False,
        "audio_ready": False,
        "video_ready": False,
        "note": "",
    }
    try:
        from services import media as _media
        out["video_ready"] = bool(_media.CV2_AVAILABLE)
    except Exception:
        out["video_ready"] = False
    if backend == "onnx_local":
        d = Path(settings.ONNX_MODELS_DIR)
        out["image_ready"] = (d / OnnxLocalBackend.IMAGE_ONNX).exists()
        out["audio_ready"] = (d / OnnxLocalBackend.AUDIO_ONNX).exists()
        missing = [n for n, ok in (("image", out["image_ready"]), ("audio", out["audio_ready"])) if not ok]
        if missing:
            out["note"] = "models not installed: " + ", ".join(missing) + " (run scripts/download_models.py)"
    elif backend == "local":
        out["image_ready"] = out["audio_ready"] = True
        out["note"] = "developer install: torch + transformers"
    else:
        out["image_ready"] = out["audio_ready"] = bool(settings.HF_API_TOKEN)
        out["note"] = "requires a paid Hugging Face inference subscription"
    return out
