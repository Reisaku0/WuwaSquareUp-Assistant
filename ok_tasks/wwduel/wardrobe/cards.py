"""Local visual checks for saved rows. Keep icon features only, never player screenshots."""
import re

import cv2
import numpy as np


def slot_rows(task, frame):
    """Map unambiguous two-digit labels to the vertical centre of their slot number."""
    rows = {}
    for box in task.ocr(.427, .19, .486, .934, frame=frame, threshold=.58):
        number = ''.join(box.name.split())
        if re.fullmatch(r'0[1-9]|1[0-9]', number):
            y = box.center()[1] / frame.shape[0]
            if number in rows:
                return {}
            rows[number] = y
    return rows


def selected(frame, y):
    """A selected row has a long light horizontal rim above and below the icons."""
    h, w = frame.shape[:2]
    for line in (y - .143, y + .038):
        patch = frame[round((line - .014) * h):round((line + .014) * h),
                      round(.176 * w):round(.404 * w), :3]
        if not patch.size:
            return False
        b, g, r = cv2.split(patch)
        if ((b > 84) & (g > 152) & (r > 176)).mean(axis=1).max() < .60:
            return False
    return True


def card_features(frame, y):
    """Capture a tiny descriptor of the emblem, six dice and three curio slots."""
    points = [(.104, y - .084, .022)]
    points.extend((.161 + i * .0455, y - .084, .0148) for i in range(6))
    points.extend((.072 + i * .033, y, .0114) for i in range(3))
    return _features(frame, points)


def challenge_features(frame):
    """In-memory only. Consecutive encounters often share exactly the same gear."""
    points = [(.097, .493, .023)]
    points.extend((.171 + i * .036, .568, .013) for i in range(6))
    points.extend((.073 + i * .024, .591, .009) for i in range(3))
    return _features(frame, points)


def _features(frame, points):
    h, w = frame.shape[:2]
    data = bytearray()
    for x, cy, size in points:
        radius = round(size * w)
        px, py = round(x * w), round(cy * h)
        patch = frame[py - radius:py + radius, px - radius:px + radius, :3]
        if patch.shape[:2] != (2 * radius, 2 * radius):
            return ''
        sample = cv2.resize(patch, (4, 4), interpolation=cv2.INTER_AREA)
        data.extend(sample.mean(axis=(0, 1)).astype('uint8').tobytes())
        data.extend(cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY).tobytes())
    return data.hex()


def same_icons(frame, y, saved):
    """Require every icon to match, allowing small vertical OCR shifts and video compression."""
    if not isinstance(saved, str) or not re.fullmatch('[0-9a-f]{380}', saved):
        return False
    ref = np.frombuffer(bytes.fromhex(saved), np.uint8).reshape(10, 19).astype('int16')
    if ref[:7, 3:].std(axis=1).min() < 5:
        return False
    for dy in (0, -.002, .002, -.004, .004):
        raw = card_features(frame, y + dy)
        if not raw:
            continue
        cur = np.frombuffer(bytes.fromhex(raw), np.uint8).reshape(10, 19)
        delta = np.abs(cur - ref)
        if (delta[:, :3].max() <= 27 and delta[:, 3:].mean(axis=1).max() <= 20
                and delta.mean() <= 12):
            return True
    return False
