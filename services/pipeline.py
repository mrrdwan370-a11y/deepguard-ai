"""Detection pipeline orchestration. Every verdict comes from real model
calls; failures become honest FAILED tasks or INCONCLUSIVE results."""
from __future__ import annotations

import logging
import time

from django.conf import settings
from django.core.files.base import ContentFile
from django.utils import timezone

from apps.detection.models import (
    AudioAnalysis, DetectionResult, DetectionTask, FrameAnalysis,
)
from services import inference, media

logger = logging.getLogger(__name__)

MODEL_LIMITATIONS = [
    "The image detector (Organika/sdxl-detector) separates SDXL/Flux-style generated images from real photographs; a newer generator family, heavy re-compression or upscaling can still fool it.",
    "The audio detector (mo-thecreator/Deepfake-audio-detection) flagged most of our synthetic test clips and passed real speech, but one modern neural voice was scored as real; unseen voices can be missed.",
    "A confidence score is the model's synthetic-class score, not the probability that the content is fake.",
    "Temporal inconsistency for video is a heuristic over per-frame scores, not a dedicated temporal model.",
    "No single automated result is proof of authenticity or manipulation; treat inconclusive or borderline results as needing human review.",
]


def run_detection_task(task_id: int) -> None:
    task = DetectionTask.objects.select_related("media", "user").get(pk=task_id)
    task.status = DetectionTask.Status.RUNNING
    task.started_at = timezone.now()
    task.error_message = ""
    task.save(update_fields=["status", "started_at", "error_message"])
    started = time.monotonic()
    try:
        if task.kind == DetectionTask.Kind.IMAGE:
            _run_image(task)
        elif task.kind == DetectionTask.Kind.VIDEO:
            _run_video(task)
        elif task.kind == DetectionTask.Kind.AUDIO:
            _run_audio(task, from_video=False)
        task.status = DetectionTask.Status.COMPLETED
    except inference.InferenceUnavailable as exc:
        task.status = DetectionTask.Status.FAILED
        task.error_message = f"Model unavailable: {exc}"
    except media.ValidationError as exc:
        task.status = DetectionTask.Status.FAILED
        task.error_message = f"Invalid media: {exc}"
    except Exception as exc:  # honest failure, never a fabricated result
        logger.exception("detection task %s failed", task_id)
        task.status = DetectionTask.Status.FAILED
        task.error_message = f"Analysis error: {exc.__class__.__name__}"
    task.finished_at = timezone.now()
    task.save(update_fields=["status", "error_message", "finished_at"])
    if task.status == DetectionTask.Status.FAILED:
        try:
            from services import quotas
            quotas.refund(task.user, f"{task.kind}_analyses")
        except Exception:
            logger.exception("quota refund failed for task %s", task_id)
    elapsed_ms = int((time.monotonic() - started) * 1000)
    if hasattr(task, "result"):
        task.result.processing_ms = elapsed_ms
        task.result.save(update_fields=["processing_ms"])


def _save_result(task, prediction: inference.Prediction, faces: int, explanation: dict):
    verdict = inference.verdict_for(prediction.fake_score)
    return DetectionResult.objects.create(
        task=task,
        verdict=verdict,
        fake_score=round(prediction.fake_score, 4),
        real_score=round(prediction.real_score, 4),
        model_name=prediction.model_name,
        model_version=prediction.model_version,
        backend=prediction.backend,
        faces_detected=faces,
        explanation=explanation,
        limitations=MODEL_LIMITATIONS,
    )


def _run_image(task: DetectionTask) -> None:
    image_bytes = task.media.file.read()
    img_cv = media.bytes_to_cv(image_bytes)
    faces = media.detect_faces(img_cv)
    pred = inference.classify_image(image_bytes)
    explanation = {
        "label_scores": pred.label_scores,
        "face_regions": faces,
        "exif": task.media.exif_metadata,
        "notes": _image_notes(task.media.exif_metadata, faces),
    }
    _save_result(task, pred, len(faces), explanation)


def _image_notes(exif: dict, faces) -> list[str]:
    notes = []
    if not exif:
        notes.append("No EXIF metadata found. Many generators strip metadata, but so do messengers and cameras apps.")
    elif exif.get("has_software_tag"):
        notes.append(f"Software tag present: {exif.get('Software', '')[:80]}")
    if not faces:
        notes.append("No face detected; the model evaluated the full frame.")
    return notes


def _run_video(task: DetectionTask) -> None:
    path = task.media.file.path
    frames, info = media.sample_video_frames(path, settings.VIDEO_MAX_FRAMES)
    if not frames:
        raise media.ValidationError("no decodable frames in the video")
    scores = []
    prev_score = None
    temporal_jumps = 0
    for sample in frames:
        jpeg = media.cv_to_jpeg_bytes(sample.image_bgr)
        pred = inference.classify_image(jpeg)
        faces = media.detect_faces(sample.image_bgr)
        suspicious = pred.fake_score >= settings.DETECTION_FAKE_THRESHOLD
        fa = FrameAnalysis(
            task=task, frame_index=sample.index, timestamp_ms=sample.timestamp_ms,
            fake_score=round(pred.fake_score, 4), faces_found=len(faces), suspicious=suspicious,
        )
        if suspicious:
            thumb = media.overlay_boxes(sample.image_bgr, faces) if faces else sample.image_bgr
            thumb = _shrink(thumb, 480)
            fa.thumbnail.save(f"frame_{task.pk}_{sample.index}.jpg", ContentFile(media.cv_to_jpeg_bytes(thumb)), save=False)
        fa.save()
        scores.append(pred.fake_score)
        if prev_score is not None and abs(pred.fake_score - prev_score) > 0.4:
            temporal_jumps += 1
        prev_score = pred.fake_score
    mean_score = sum(scores) / len(scores)
    max_score = max(scores)
    # Aggregate: one suspicious frame never convicts the whole video.
    if sum(1 for s in scores if s >= settings.DETECTION_FAKE_THRESHOLD) >= max(2, len(scores) // 3):
        agg = max(mean_score, settings.DETECTION_FAKE_THRESHOLD)
    elif mean_score <= settings.DETECTION_REAL_THRESHOLD and max_score < settings.DETECTION_FAKE_THRESHOLD:
        agg = mean_score
    else:
        agg = 0.5  # forces inconclusive
    pred = inference.Prediction(
        fake_score=agg, real_score=1 - agg,
        label_scores={"frame_mean": mean_score, "frame_max": max_score},
        model_name=settings.HF_IMAGE_MODEL, model_version=settings.DETECTOR_MODEL_VERSION,
        backend=settings.DETECTION_BACKEND,
    )
    faces_total = FrameAnalysis.objects.filter(task=task, faces_found__gt=0).count()
    explanation = {
        "video_info": info,
        "frames_analyzed": len(scores),
        "frame_mean_score": round(mean_score, 4),
        "frame_max_score": round(max_score, 4),
        "suspicious_timestamps_ms": list(
            FrameAnalysis.objects.filter(task=task, suspicious=True).values_list("timestamp_ms", flat=True)
        ),
        "temporal_score_jumps": temporal_jumps,
        "aggregation_rule": "fake only if >=1/3 of frames (min 2) cross the fake threshold; a single suspicious frame is never enough",
    }
    _save_result(task, pred, faces_total, explanation)
    # Multimodal: analyze the audio track too when present.
    try:
        _run_audio(task, from_video=True)
    except media.ValidationError:
        pass
    except inference.InferenceUnavailable:
        AudioAnalysis.objects.create(
            task=task, av_sync_note="Audio model unavailable; audio was not analyzed.")


def _run_audio(task: DetectionTask, from_video: bool) -> None:
    path = task.media.file.path
    wav, rate = media.extract_audio_wav(path) if from_video else media.convert_audio_wav(path)
    pred = inference.classify_audio(wav)
    duration = media.audio_duration_seconds(wav)
    AudioAnalysis.objects.update_or_create(
        task=task,
        defaults=dict(duration_seconds=duration, sample_rate=rate, channels=1,
                      fake_score=round(pred.fake_score, 4), model_name=pred.model_name,
                      av_sync_note="Audio-video sync analysis is not implemented; audio is scored independently.",
                      details={"label_scores": pred.label_scores, "source": "video track" if from_video else "upload"}),
    )
    if not from_video:
        _save_result(task, pred, 0, {"audio": {"duration_seconds": duration, "sample_rate": rate,
                                               "label_scores": pred.label_scores}})
    else:
        # Blend audio evidence into the existing video result (multimodal).
        result = task.result
        blended = 0.7 * result.fake_score + 0.3 * pred.fake_score
        result.explanation["audio_fake_score"] = round(pred.fake_score, 4)
        result.explanation["multimodal_blend"] = "final = 0.7 * video_frames + 0.3 * audio"
        result.fake_score = round(blended, 4)
        result.verdict = inference.verdict_for(blended)
        result.save(update_fields=["explanation", "fake_score", "verdict"])


def _shrink(img_cv, max_edge: int):
    h, w = img_cv.shape[:2]
    scale = min(1.0, max_edge / max(h, w))
    if scale < 1.0:
        from PIL import Image
        im = Image.fromarray(img_cv[:, :, ::-1]).resize((int(w * scale), int(h * scale)), Image.BILINEAR)
        import numpy as np
        img_cv = np.asarray(im, dtype="uint8")[:, :, ::-1]
    return img_cv
