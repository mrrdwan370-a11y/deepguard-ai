"""DEEPGUARD AI test suite. External models and providers are mocked at the
service boundary; everything inside the platform runs for real."""
import io
import json
from unittest.mock import patch

import cv2
import numpy as np
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.billing.models import Subscription, UsageCredit
from apps.detection.models import DetectionResult, DetectionTask, FrameAnalysis, UploadedMedia
from apps.generation.models import CharacterProfile, GenerationTask
from apps.reports.models import ForensicReport
from services import inference, media as media_utils, quotas
from services.genpipeline import run_generation_task
from services.pipeline import run_detection_task


def jpeg_bytes(color=(200, 120, 40), size=(64, 64)) -> bytes:
    img = np.full((size[1], size[0], 3), color, dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def fake_prediction(score: float) -> inference.Prediction:
    return inference.Prediction(fake_score=score, real_score=1 - score,
                                label_scores={"Fake": score, "Real": 1 - score},
                                model_name="test-model", model_version="t", backend="test")


class BaseCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("omar", "omar@example.com", "pass12345")
        self.client = Client()


class AuthTests(BaseCase):
    def test_register_creates_profile(self):
        resp = self.client.post(reverse("accounts:register"), {
            "username": "newuser", "email": "n@example.com",
            "password1": "strongpass99", "password2": "strongpass99"})
        self.assertEqual(resp.status_code, 302)
        u = User.objects.get(username="newuser")
        self.assertTrue(hasattr(u, "profile"))

    def test_login_page_ok(self):
        self.assertEqual(self.client.get(reverse("accounts:login")).status_code, 200)

    def test_dashboard_requires_login(self):
        resp = self.client.get(reverse("core:dashboard"))
        self.assertEqual(resp.status_code, 302)

    def test_dashboard_ok_when_logged_in(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 200)

    def test_duplicate_email_rejected(self):
        User.objects.create_user("taken", "dup@example.com", "pass12345")
        resp = self.client.post(reverse("accounts:register"), {
            "username": "other", "email": "dup@example.com",
            "password1": "strongpass99", "password2": "strongpass99"})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(User.objects.filter(username="other").exists())


class LabelMappingTests(TestCase):
    def test_fake_real_labels(self):
        p = inference._normalize_label_scores(
            [{"label": "Fake", "score": 0.9}, {"label": "Real", "score": 0.1}], "m", "t")
        self.assertAlmostEqual(p.fake_score, 0.9)

    def test_spoof_bonafide_labels(self):
        p = inference._normalize_label_scores(
            [{"label": "spoof", "score": 0.8}, {"label": "bonafide", "score": 0.2}], "m", "t")
        self.assertAlmostEqual(p.fake_score, 0.8)

    def test_unmappable_labels_refused(self):
        with self.assertRaises(inference.InferenceUnavailable):
            inference._normalize_label_scores(
                [{"label": "cat", "score": 0.5}, {"label": "dog", "score": 0.5}], "m", "t")

    def test_verdict_thresholds(self):
        self.assertEqual(inference.verdict_for(0.9), "likely_fake")
        self.assertEqual(inference.verdict_for(0.1), "likely_real")
        self.assertEqual(inference.verdict_for(0.5), "inconclusive")


class ValidationTests(TestCase):
    def test_reject_bad_mime(self):
        f = SimpleUploadedFile("x.jpg", jpeg_bytes(), content_type="text/plain")
        with self.assertRaises(media_utils.ValidationError):
            media_utils.validate_upload(f, "image", "text/plain")

    def test_reject_oversize(self):
        f = SimpleUploadedFile("x.jpg", b"x", content_type="image/jpeg")
        f.size = 11 * 1024 * 1024
        with self.assertRaises(media_utils.ValidationError):
            media_utils.validate_upload(f, "image", "image/jpeg")

    def test_exif_extraction(self):
        meta = media_utils.extract_exif(jpeg_bytes())
        self.assertEqual(meta.get("format"), "JPEG")
        self.assertEqual(meta.get("width"), 64)


class QuotaTests(BaseCase):
    def test_consume_and_refund(self):
        quotas.consume(self.user, "image_analyses")
        credit = UsageCredit.objects.get(user=self.user, kind="image_analyses")
        self.assertEqual(credit.used, 1)
        quotas.refund(self.user, "image_analyses")
        credit.refresh_from_db()
        self.assertEqual(credit.used, 0)

    def test_quota_exceeded(self):
        UsageCredit.objects.create(user=self.user, month=UsageCredit.current_month(),
                                   kind="video_analyses", used=3)
        with self.assertRaises(quotas.QuotaExceeded):
            quotas.consume(self.user, "video_analyses")

    def test_default_subscription_free(self):
        sub = quotas.get_subscription(self.user)
        self.assertEqual(sub.plan, "free")


class ImagePipelineTests(BaseCase):
    def _make_task(self):
        media = UploadedMedia.objects.create(
            user=self.user, media_type="image", original_name="t.jpg",
            mime_type="image/jpeg", size_bytes=100, sha256="x" * 64,
            file=SimpleUploadedFile("t.jpg", jpeg_bytes()))
        return DetectionTask.objects.create(user=self.user, media=media, kind="image")

    def test_fake_verdict(self):
        task = self._make_task()
        with patch("services.inference.classify_image", return_value=fake_prediction(0.95)):
            run_detection_task(task.pk)
        task.refresh_from_db()
        self.assertEqual(task.status, "completed")
        self.assertEqual(task.result.verdict, "likely_fake")
        self.assertTrue(task.result.limitations)

    def test_inconclusive_verdict(self):
        task = self._make_task()
        with patch("services.inference.classify_image", return_value=fake_prediction(0.5)):
            run_detection_task(task.pk)
        task.refresh_from_db()
        self.assertEqual(task.result.verdict, "inconclusive")

    def test_model_failure_is_honest(self):
        task = self._make_task()
        with patch("services.inference.classify_image",
                   side_effect=inference.InferenceUnavailable("rate limited")):
            run_detection_task(task.pk)
        task.refresh_from_db()
        self.assertEqual(task.status, "failed")
        self.assertIn("rate limited", task.error_message)
        self.assertFalse(DetectionResult.objects.filter(task=task).exists())


class VideoPipelineTests(BaseCase):
    def test_video_frames_and_aggregation(self):
        path = "/tmp/dg_test_video.mp4"
        writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 64))
        for i in range(30):
            writer.write(np.full((64, 64, 3), (i * 8) % 255, dtype=np.uint8))
        writer.release()
        with open(path, "rb") as fh:
            media = UploadedMedia.objects.create(
                user=self.user, media_type="video", original_name="v.mp4",
                mime_type="video/mp4", size_bytes=100, sha256="y" * 64,
                file=SimpleUploadedFile("v.mp4", fh.read()))
        task = DetectionTask.objects.create(user=self.user, media=media, kind="video")
        with patch("services.inference.classify_image", return_value=fake_prediction(0.9)):
            run_detection_task(task.pk)
        task.refresh_from_db()
        self.assertEqual(task.status, "completed")
        self.assertGreater(FrameAnalysis.objects.filter(task=task).count(), 3)
        self.assertEqual(task.result.verdict, "likely_fake")
        self.assertIn("suspicious_timestamps_ms", task.result.explanation)


class GenerationTests(BaseCase):
    def test_image_generation_real_record(self):
        task = GenerationTask.objects.create(user=self.user, kind="image",
                                             prompt="a lighthouse", width=256, height=256)
        info = {"width": 256, "height": 256, "seed": 42, "provider_url": "http://x",
                "content_type": "image/jpeg", "bytes": 10}
        with patch("services.pollinations.generate_image", return_value=(jpeg_bytes(), info)):
            run_generation_task(task.pk)
        task.refresh_from_db()
        self.assertEqual(task.status, "completed")
        self.assertEqual(task.media.provider, "pollinations")
        self.assertTrue(task.media.labeled_ai_generated)
        self.assertTrue(task.media.provenance["ai_generated"])

    def test_video_generation_not_simulated(self):
        task = GenerationTask.objects.create(user=self.user, kind="video", prompt="waves")
        run_generation_task(task.pk)
        task.refresh_from_db()
        self.assertEqual(task.status, "unavailable")
        self.assertIn("not available", task.error_message)

    def test_generation_failure_honest(self):
        from services import pollinations
        task = GenerationTask.objects.create(user=self.user, kind="image", prompt="x",
                                             width=256, height=256)
        with patch("services.pollinations.generate_image",
                   side_effect=pollinations.GenerationUnavailable("HTTP 502")):
            run_generation_task(task.pk)
        task.refresh_from_db()
        self.assertEqual(task.status, "failed")
        self.assertIn("502", task.error_message)

    def test_character_requires_fictional_flag(self):
        self.client.force_login(self.user)
        resp = self.client.post(reverse("generation:character_create"),
                                {"name": "Zee", "description": "silver hair"})
        self.assertEqual(CharacterProfile.objects.count(), 0)
        resp = self.client.post(reverse("generation:character_create"),
                                {"name": "Zee", "description": "silver hair",
                                 "confirmed_fictional": "on"})
        self.assertEqual(CharacterProfile.objects.count(), 1)
        self.assertNotEqual(CharacterProfile.objects.get().seed, 0)

    def test_character_prompt_composition(self):
        c = CharacterProfile.objects.create(user=self.user, name="Zee",
                                            description="silver hair explorer",
                                            style="anime", confirmed_fictional=True)
        prompt = c.composed_prompt("riding a boat")
        self.assertIn("silver hair", prompt)
        self.assertIn("riding a boat", prompt)
        self.assertIn("anime", prompt)


class ReportTests(BaseCase):
    def _completed_task(self):
        media = UploadedMedia.objects.create(
            user=self.user, media_type="image", original_name="t.jpg",
            mime_type="image/jpeg", size_bytes=100, sha256="z" * 64,
            file=SimpleUploadedFile("t.jpg", jpeg_bytes()))
        task = DetectionTask.objects.create(user=self.user, media=media, kind="image")
        with patch("services.inference.classify_image", return_value=fake_prediction(0.9)):
            run_detection_task(task.pk)
        task.refresh_from_db()
        return task

    def test_pdf_report_en(self):
        from django.utils import timezone
        task = self._completed_task()
        task.finished_at = timezone.now()
        task.save(update_fields=["finished_at"])
        from services.pdfreport import build_report
        pdf = build_report(task, "en")
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 3000)

    def test_pdf_report_ar(self):
        from django.utils import timezone
        task = self._completed_task()
        task.finished_at = timezone.now()
        task.save(update_fields=["finished_at"])
        from services.pdfreport import build_report
        pdf = build_report(task, "ar")
        self.assertTrue(pdf.startswith(b"%PDF"))

    def test_report_view_creates_record(self):
        from django.utils import timezone
        task = self._completed_task()
        task.finished_at = timezone.now()
        task.save(update_fields=["finished_at"])
        self.client.force_login(self.user)
        resp = self.client.get(reverse("reports:generate", args=[task.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(ForensicReport.objects.filter(task=task).count(), 1)


class ApiTests(BaseCase):
    def test_register_api(self):
        resp = self.client.post("/api/v1/auth/register/", {
            "username": "apiuser", "email": "a@b.com", "password": "pass12345"},
            content_type="application/json")
        self.assertEqual(resp.status_code, 201)
        self.assertIn("token", resp.json())

    def test_login_api(self):
        resp = self.client.post("/api/v1/auth/login/",
                                {"username": "omar", "password": "pass12345"},
                                content_type="application/json")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("token", resp.json())

    def test_upload_requires_auth(self):
        resp = self.client.post("/api/v1/detection/upload/", {"kind": "image"})
        self.assertEqual(resp.status_code, 401)

    def test_upload_and_poll(self):
        self.client.force_login(self.user)
        with patch("services.runner.submit_detection") as submit:
            resp = self.client.post("/api/v1/detection/upload/", {
                "kind": "image",
                "file": SimpleUploadedFile("t.jpg", jpeg_bytes(), content_type="image/jpeg")})
        self.assertEqual(resp.status_code, 201)
        self.assertTrue(submit.called)

    def test_video_generation_refused_over_api(self):
        self.client.force_login(self.user)
        resp = self.client.post("/api/v1/generation/create/", {
            "kind": "video", "prompt": "waves"}, content_type="application/json")
        self.assertEqual(resp.status_code, 422)

    def test_swagger_docs(self):
        self.assertEqual(self.client.get("/api/docs/").status_code, 200)
        self.assertEqual(self.client.get("/api/schema/").status_code, 200)

    def test_admin_stats_forbidden_for_user(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get("/api/v1/admin/stats/").status_code, 403)


class BillingViewTests(BaseCase):
    def test_plan_request_flow(self):
        self.client.force_login(self.user)
        resp = self.client.post(reverse("billing:request_plan", args=["pro"]))
        self.assertEqual(resp.status_code, 302)
        from apps.billing.models import PlanRequest
        self.assertEqual(PlanRequest.objects.filter(user=self.user, plan="pro").count(), 1)
        sub = quotas.get_subscription(self.user)
        self.assertEqual(sub.plan, "free")  # nothing granted without admin

    def test_plans_page(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("billing:plans")).status_code, 200)
