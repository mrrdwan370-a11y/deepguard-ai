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


_backend = None


def get_backend():
    global _backend
    if _backend is None:
        if settings.DETECTION_BACKEND == "local":
            _backend = LocalBackend()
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
