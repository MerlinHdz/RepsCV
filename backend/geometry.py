"""MediaPipe confidence and aspect-corrected 2D joint geometry."""

import math


def _point(landmarks, name, thresholds):
    value = landmarks.get(name)
    if not isinstance(value, dict):
        return None
    fields = [value.get("x"), value.get("y"), value.get("visibility"),
              value.get("presence", value.get("visibility"))]
    # Check integer coordinates by range below, avoiding float overflow on large JSON integers.
    if any(type(v) not in (int, float) or (type(v) is float and not math.isfinite(v)) for v in fields):
        return None
    x, y, visibility, presence = fields
    if not (-0.25 <= x <= 1.25 and -0.25 <= y <= 1.25):
        return None
    if visibility < thresholds.min_visibility or presence < thresholds.min_presence:
        return None
    return (float(x), float(y))


def _angle(a, b, c, aspect):
    ax, ay = (a[0] - b[0]) * aspect, a[1] - b[1]
    cx, cy = (c[0] - b[0]) * aspect, c[1] - b[1]
    length = math.hypot(ax, ay) * math.hypot(cx, cy)
    if length < 1e-8:
        return None
    return math.degrees(math.acos(max(-1.0, min(1.0, (ax * cx + ay * cy) / length))))


def _confidence(landmarks, side, parts):
    """Weakest landmark confidence; called only after point validation."""
    return min(min(landmarks[f"{side}_{part}"]["visibility"],
                   landmarks[f"{side}_{part}"].get("presence", landmarks[f"{side}_{part}"]["visibility"]))
               for part in parts)
