"""Size and faces of an image where the Vision framework of macOS is missing (see focus.swift).

Faces need OpenCV (requirements-linux.txt). Without it only the size is known, and the crop
keeps the upper middle of the image.
"""
import json
import subprocess

try:
    import cv2
except ImportError:
    cv2 = None


def look(path):
    """{size, faces, focus} as from focus.swift; no size when the file is unreadable."""
    row = {"faces": [], "focus": [0, 0, 1, 1]}
    if cv2 is None:
        done = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                               "stream=width,height", "-of", "json", path], capture_output=True, text=True)
        streams = json.loads(done.stdout or "{}").get("streams")
        return {**row, "size": [streams[0]["width"], streams[0]["height"]]} if streams else row
    image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if image is None:
        return row
    h, w = image.shape
    # ponytail: Haar finds frontal faces only; YuNet is better, but needs a model file.
    finder = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    found = finder.detectMultiScale(image, 1.1, 8, minSize=(max(24, w // 16),) * 2)
    return {**row, "size": [w, h],
            "faces": [[round(float(v), 4) for v in (x / w, y / h, a / w, b / h)] for x, y, a, b in found]}
