"""Face detection: which photos show people. YuNet through OpenCV (model in face_model/, MIT license)."""
from __future__ import annotations

from pathlib import Path

MODEL = Path(__file__).parent / "face_model" / "face_detection_yunet_2023mar.onnx"
_MAX_SIDE = 640
_detector = None   # shortcut: one shared detector, not thread-safe; the analysis job runs one photo at a time


def largest_face_area(jpeg: bytes) -> tuple[int, float]:
    """(number of faces, share of the picture the largest face covers) for a JPEG."""
    import cv2   # heavy: only the analysis job needs it
    import numpy as np

    global _detector
    img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("not a readable picture")
    scale = min(1.0, _MAX_SIDE / max(img.shape[:2]))
    if scale < 1.0:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    if _detector is None:
        _detector = cv2.FaceDetectorYN.create(str(MODEL), "", (320, 320), 0.7, 0.3, 5000)
    h, w = img.shape[:2]
    _detector.setInputSize((w, h))
    _, faces = _detector.detect(img)
    if faces is None:
        return 0, 0.0
    return len(faces), float(max(f[2] * f[3] for f in faces)) / (w * h)
