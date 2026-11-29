"""Upload validation, metadata extraction, face detection, frame and audio
extraction. All local, deterministic, no AI here."""
from __future__ import annotations

import io
import subprocess
from dataclasses import dataclass

import numpy as np
from django.conf import settings
from PIL import Image, ExifTags

try:  # OpenCV is optional: free hosts cannot spare ~130 MB for it.
    import cv2
    CV2_AVAILABLE = True
except Exception:  # pragma: no cover - depends on the install
    cv2 = None
    CV2_AVAILABLE = False

Image.MAX_IMAGE_PIXELS = 40_000_000  # decompression-bomb guard


class ValidationError(Exception):
    pass


def validate_upload(fileobj, media_type: str, content_type: str) -> None:
    size = fileobj.size
    limits = {
        "image": (settings.MAX_IMAGE_UPLOAD_MB, settings.ALLOWED_IMAGE_TYPES),
        "video": (settings.MAX_VIDEO_UPLOAD_MB, settings.ALLOWED_VIDEO_TYPES),
        "audio": (settings.MAX_AUDIO_UPLOAD_MB, settings.ALLOWED_AUDIO_TYPES),
    }
    max_mb, allowed = limits[media_type]
    if size > max_mb * 1024 * 1024:
        raise ValidationError(f"file exceeds the {max_mb} MB limit for {media_type} uploads")
    if content_type not in allowed:
        raise ValidationError(f"unsupported {media_type} type: {content_type}")
    if media_type == "image":
        try:
            pos = fileobj.tell()
            img = Image.open(fileobj)
            img.verify()
            fileobj.seek(pos)
        except Exception as exc:
            raise ValidationError("file is not a valid image") from exc


def extract_exif(image_bytes: bytes) -> dict:
    out = {}
    try:
        img = Image.open(io.BytesIO(image_bytes))
        exif = img.getexif()
        for tag_id, value in exif.items():
            tag = ExifTags.TAGS.get(tag_id, str(tag_id))
            out[str(tag)] = str(value)[:200]
        out["format"] = img.format or ""
        out["width"] = img.width
        out["height"] = img.height
        out["has_software_tag"] = "Software" in out
    except Exception:
        pass
    return out


_face_cascade = None


def detect_faces(image_bgr: np.ndarray) -> list[tuple[int, int, int, int]]:
    """OpenCV Haar cascade face detection. Returns [(x, y, w, h)]."""
    global _face_cascade
    if not CV2_AVAILABLE:
        return []
    if _face_cascade is None:
        _face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    faces = _face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(48, 48))
    return [(int(x), int(y), int(w), int(h)) for (x, y, w, h) in faces]


def bytes_to_cv(image_bytes: bytes) -> np.ndarray:
    """Decode to BGR uint8. Uses OpenCV when present, Pillow otherwise."""
    if CV2_AVAILABLE:
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise ValidationError("could not decode image")
        return img
    try:
        with Image.open(io.BytesIO(image_bytes)) as im:
            rgb = np.asarray(im.convert("RGB"), dtype=np.uint8)
    except Exception as exc:
        raise ValidationError("could not decode image") from exc
    return rgb[:, :, ::-1].copy()


def cv_to_jpeg_bytes(image_bgr: np.ndarray, quality: int = 88) -> bytes:
    if CV2_AVAILABLE:
        ok, buf = cv2.imencode(".jpg", image_bgr, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not ok:
            raise ValidationError("could not encode jpeg")
        return buf.tobytes()
    buf = io.BytesIO()
    Image.fromarray(image_bgr[:, :, ::-1]).save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


@dataclass
class FrameSample:
    index: int
    timestamp_ms: int
    image_bgr: np.ndarray


def sample_video_frames(video_path: str, max_frames: int) -> tuple[list[FrameSample], dict]:
    """Evenly sample up to max_frames frames. Returns (frames, video_info)."""
    if not CV2_AVAILABLE:
        raise ValidationError(
            "video analysis needs OpenCV, which is not installed on this deployment"
        )
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValidationError("could not open video file")
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    duration_s = (total / fps) if fps > 0 else 0.0
    info = {"frame_count": total, "fps": round(fps, 3), "width": width, "height": height,
            "duration_seconds": round(duration_s, 2)}
    frames: list[FrameSample] = []
    if total <= 0:
        # Stream-read fallback when container does not report a frame count.
        idx = 0
        step = 24
        while len(frames) < max_frames:
            ok, frame = cap.read()
            if not ok:
                break
            if idx % step == 0:
                ts = int((idx / fps) * 1000) if fps > 0 else idx * 1000
                frames.append(FrameSample(idx, ts, frame))
            idx += 1
        cap.release()
        return frames, info
    count = min(max_frames, max(total, 1))
    indices = np.linspace(0, max(total - 1, 0), num=count, dtype=int)
    for idx in sorted(set(int(i) for i in indices)):
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        ts = int((idx / fps) * 1000) if fps > 0 else 0
        frames.append(FrameSample(idx, ts, frame))
    cap.release()
    return frames, info


def _ffmpeg_exe() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def extract_audio_wav(video_path: str) -> tuple[bytes, int]:
    """Extract the audio track as 16 kHz mono WAV bytes. Returns (wav, rate)."""
    cmd = [_ffmpeg_exe(), "-y", "-i", video_path, "-vn", "-ac", "1", "-ar", "16000",
           "-f", "wav", "pipe:1"]
    proc = subprocess.run(cmd, capture_output=True, timeout=180)
    if proc.returncode != 0 or not proc.stdout:
        raise ValidationError("no usable audio track found in the video")
    return proc.stdout, 16000


def convert_audio_wav(src_path: str) -> tuple[bytes, int]:
    """Normalize any audio upload to 16 kHz mono WAV bytes."""
    cmd = [_ffmpeg_exe(), "-y", "-i", src_path, "-ac", "1", "-ar", "16000",
           "-f", "wav", "pipe:1"]
    proc = subprocess.run(cmd, capture_output=True, timeout=180)
    if proc.returncode != 0 or not proc.stdout:
        raise ValidationError("could not decode the audio file")
    return proc.stdout, 16000


def audio_duration_seconds(wav_bytes: bytes) -> float:
    import wave
    try:
        with wave.open(io.BytesIO(wav_bytes)) as w:
            return round(w.getnframes() / float(w.getframerate()), 2)
    except Exception:
        return 0.0


def overlay_boxes(image_bgr: np.ndarray, boxes: list[tuple[int, int, int, int]]) -> np.ndarray:
    out = image_bgr.copy()
    if not CV2_AVAILABLE:
        return out
    for (x, y, w, h) in boxes:
        cv2.rectangle(out, (x, y), (x + w, y + h), (0, 200, 255), 2)
    return out
