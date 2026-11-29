"""Occlusion-sensitivity heatmaps: a real, model-agnostic visual explanation.

A coarse grid mask slides over the image; the drop in the synthetic-class
score when a cell is hidden marks regions the model relies on. This replaces
Grad-CAM on the API backend (Grad-CAM needs local torch hooks); the report
and UI name it exactly what it is.
"""
from __future__ import annotations

import io

import numpy as np
from PIL import Image

from services import inference, media


def occlusion_heatmap(image_bytes: bytes, grid: int = 5) -> tuple[bytes, list[list[float]]]:
    """Returns (heatmap_jpeg_bytes, grid_deltas). Expensive: grid^2 extra
    inferences, so callers keep the grid small and the feature opt-in."""
    base = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    w, h = base.size
    base_score = inference.classify_image(image_bytes).fake_score
    deltas = []
    img_cv = media.bytes_to_cv(image_bytes)
    for gy in range(grid):
        row = []
        for gx in range(grid):
            x0, x1 = int(gx * w / grid), int((gx + 1) * w / grid)
            y0, y1 = int(gy * h / grid), int((gy + 1) * h / grid)
            masked = base.copy()
            patch = Image.new("RGB", (x1 - x0, y1 - y0), (128, 128, 128))
            masked.paste(patch, (x0, y0))
            buf = io.BytesIO()
            masked.save(buf, format="JPEG", quality=85)
            score = inference.classify_image(buf.getvalue()).fake_score
            row.append(round(base_score - score, 4))
        deltas.append(row)
    arr = np.array(deltas, dtype=np.float32)
    arr = arr - arr.min()
    if arr.max() > 0:
        arr = arr / arr.max()
    heat = cv2_apply(arr, img_cv)
    return media.cv_to_jpeg_bytes(heat), deltas


def cv2_apply(norm_grid: np.ndarray, img_cv: np.ndarray) -> np.ndarray:
    if not media.CV2_AVAILABLE:
        # No OpenCV: return the original frame untouched rather than fake a heatmap.
        return img_cv
    import cv2
    heat = cv2.resize(norm_grid, (img_cv.shape[1], img_cv.shape[0]), interpolation=cv2.INTER_CUBIC)
    heat = (heat * 255).astype(np.uint8)
    heat = cv2.applyColorMap(heat, cv2.COLORMAP_JET)
    return cv2.addWeighted(img_cv, 0.55, heat, 0.45, 0)
