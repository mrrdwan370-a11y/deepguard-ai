#!/usr/bin/env python3
"""Download the quantized ONNX detection models into models_onnx/.

The weights are the real published checkpoints
(dima806/deepfake_vs_real_image_detection and
MelodyMachine/Deepfake-audio-detection-V2), exported to ONNX and int8
quantized. They are hosted on the Hugging Face hub so this repository stays
small.

Usage:
    python scripts/download_models.py            # both modalities
    python scripts/download_models.py --image    # image model only
    python scripts/download_models.py --audio    # audio model only

Set HF_TOKEN if the hub repo ever becomes private/gated.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import requests

REPO = os.environ.get("DEEPGUARD_ONNX_REPO", "omar-99/deepguard-onnx")
BASE = f"https://huggingface.co/{REPO}/resolve/main"

IMAGE_FILES = ["image_int8.onnx", "image_config.json", "image_preprocessor_config.json"]
AUDIO_FILES = ["audio_int8.onnx", "audio_config.json"]


def download(url: str, dest: Path, token: str | None) -> None:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    tmp = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, headers=headers, stream=True, timeout=60) as resp:
        if resp.status_code != 200:
            raise SystemExit(f"download failed ({resp.status_code}) for {url}")
        total = int(resp.headers.get("content-length", 0))
        got = 0
        with open(tmp, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=1 << 20):
                fh.write(chunk)
                got += len(chunk)
                if total:
                    print(f"\r  {dest.name}: {got * 100 // total}%", end="", flush=True)
    tmp.rename(dest)
    print(f"\r  {dest.name}: done ({got / 1e6:.1f} MB)")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", action="store_true")
    parser.add_argument("--audio", action="store_true")
    parser.add_argument("--dest", default=str(Path(__file__).resolve().parent.parent / "models_onnx"))
    args = parser.parse_args()
    want_image = args.image or not (args.image or args.audio)
    want_audio = args.audio or not (args.image or args.audio)

    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)
    token = os.environ.get("HF_TOKEN") or os.environ.get("HF_API_TOKEN")

    files = (IMAGE_FILES if want_image else []) + (AUDIO_FILES if want_audio else [])
    for name in files:
        print(f"downloading {name}")
        download(f"{BASE}/{name}", dest / name, token)
    print("models installed in", dest)


if __name__ == "__main__":
    sys.exit(main())
