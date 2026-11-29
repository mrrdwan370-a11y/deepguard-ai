"""Pollinations.ai free text-to-image client (real FLUX generation, no key).
https://image.pollinations.ai - community free tier; can be slow under load."""
from __future__ import annotations

import urllib.parse

import requests
from django.conf import settings


class GenerationUnavailable(Exception):
    pass


def generate_image(prompt: str, width: int, height: int, seed: int | None,
                   timeout: int | None = None) -> tuple[bytes, dict]:
    """Returns (jpeg_bytes, response_info). Raises GenerationUnavailable on
    any failure - callers record an honest failed task, never a fake image."""
    if not prompt.strip():
        raise GenerationUnavailable("empty prompt")
    edge = settings.GENERATION_MAX_EDGE
    width = max(256, min(int(width), edge))
    height = max(256, min(int(height), edge))
    params = {"width": width, "height": height, "nologo": "true", "model": "flux"}
    if seed is not None:
        params["seed"] = int(seed)
    url = f"{settings.POLLINATIONS_BASE_URL}/prompt/{urllib.parse.quote(prompt)}"
    timeout = timeout or settings.GENERATION_TIMEOUT_SECONDS
    try:
        resp = requests.get(url, params=params, timeout=timeout)
    except requests.RequestException as exc:
        raise GenerationUnavailable(f"network: {exc.__class__.__name__}") from exc
    if resp.status_code != 200:
        raise GenerationUnavailable(f"provider returned HTTP {resp.status_code}")
    content_type = resp.headers.get("Content-Type", "")
    if "image" not in content_type:
        raise GenerationUnavailable(f"provider returned non-image content ({content_type})")
    info = {
        "provider_url": resp.url,
        "content_type": content_type,
        "bytes": len(resp.content),
        "width": width,
        "height": height,
        "seed": seed,
    }
    return resp.content, info
