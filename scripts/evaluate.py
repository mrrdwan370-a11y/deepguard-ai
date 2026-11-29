#!/usr/bin/env python3
"""Evaluate the detection model on a labeled folder and print precision,
recall, F1, ROC-AUC, confusion matrix, FPR and FNR.

Folder layout (labels are your ground truth):
    data/real/   authentic images
    data/fake/   AI-generated / manipulated images

Bring your own data (e.g. samples from FaceForensics++, Celeb-DF or DFDC,
subject to each dataset's license). Nothing is bundled.

Usage:
    python scripts/evaluate.py --data /path/to/data --max-per-class 200

Needs the local backend: pip install -r requirements-local.txt
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "deepguard.settings")
os.environ["DETECTION_BACKEND"] = "local"

import django
django.setup()

from services import inference


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, help="folder with real/ and fake/ subfolders")
    parser.add_argument("--max-per-class", type=int, default=200)
    args = parser.parse_args()

    y_true, y_score = [], []
    for label_dir, truth in (("real", 0), ("fake", 1)):
        folder = os.path.join(args.data, label_dir)
        if not os.path.isdir(folder):
            print(f"missing folder: {folder}", file=sys.stderr)
            sys.exit(2)
        files = [f for f in sorted(os.listdir(folder))
                 if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))][: args.max_per_class]
        for name in files:
            with open(os.path.join(folder, name), "rb") as fh:
                try:
                    pred = inference.classify_image(fh.read())
                except inference.InferenceUnavailable as exc:
                    print(f"skip {name}: {exc}")
                    continue
            y_true.append(truth)
            y_score.append(pred.fake_score)

    if not y_true:
        print("no images evaluated", file=sys.stderr)
        sys.exit(2)

    from sklearn.metrics import (
        accuracy_score, confusion_matrix, f1_score, precision_score,
        recall_score, roc_auc_score,
    )
    y_pred = [1 if s >= 0.5 else 0 for s in y_score]
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred).ravel()
    print(f"evaluated: {len(y_true)} images")
    print(f"accuracy : {accuracy_score(y_true, y_pred):.4f}")
    print(f"precision: {precision_score(y_true, y_pred):.4f}")
    print(f"recall   : {recall_score(y_true, y_pred):.4f}")
    print(f"f1       : {f1_score(y_true, y_pred):.4f}")
    print(f"roc-auc  : {roc_auc_score(y_true, y_score):.4f}")
    print(f"fpr      : {fp / max(fp + tn, 1):.4f}")
    print(f"fnr      : {fn / max(fn + tp, 1):.4f}")
    print("confusion matrix [[tn fp] [fn tp]]:")
    print(f"  [[{tn} {fp}] [{fn} {tp}]]")


if __name__ == "__main__":
    main()
