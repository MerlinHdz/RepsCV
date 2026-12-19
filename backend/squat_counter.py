"""Side-view bodyweight squats from MediaPipe landmarks, using server time."""

from dataclasses import dataclass
import math
import time

from backend.geometry import _angle, _confidence, _point


@dataclass(frozen=True)
class SquatThresholds:
    min_visibility: float = 0.55
    min_presence: float = 0.55
    secondary_confidence: float = 0.85
    max_knee_difference: float = 55.0
    standing_angle: float = 160.0
    bottom_angle: float = 95.0
    hysteresis: float = 6.0
    stable_frames: int = 2
    stable_seconds: float = 0.065
    max_sample_gap: float = 0.30
    min_rep_seconds: float = 0.38
    lost_after_seconds: float = 0.75
    # Fractions of projected leg length, independent of distance from camera.
    min_hip_drop: float = 0.16
    max_foot_drift: float = 0.24
    min_leg_length: float = 0.10  # fraction of frame height
    max_shoulder_span: float = 0.44
    min_torso_vertical: float = 0.20
    min_standing_vertical: float = 0.85
    min_standing_torso_vertical: float = 0.75
    max_leg_length_change: float = 0.32
    min_segment_fraction: float = 0.22
    min_torso_length: float = 0.15
    min_shin_vertical: float = 0.35

    def __post_init__(self):
        """Reject unsafe calibration before a workout can start."""
        fractions = {
            "min_visibility": self.min_visibility,
            "min_presence": self.min_presence,
            "secondary_confidence": self.secondary_confidence,
            "min_hip_drop": self.min_hip_drop,
            "max_foot_drift": self.max_foot_drift,
            "min_leg_length": self.min_leg_length,
            "max_shoulder_span": self.max_shoulder_span,
            "min_torso_vertical": self.min_torso_vertical,
            "min_standing_vertical": self.min_standing_vertical,
            "min_standing_torso_vertical": self.min_standing_torso_vertical,
            "max_leg_length_change": self.max_leg_length_change,
            "min_segment_fraction": self.min_segment_fraction,
            "min_torso_length": self.min_torso_length,
            "min_shin_vertical": self.min_shin_vertical,
        }
        for name, value in fractions.items():
            if not 0 < value <= 1:
                raise ValueError(f"{name} must be in (0, 1].")
        if not 0 < self.bottom_angle < self.standing_angle <= 180:
            raise ValueError("Squat depth must be below the standing knee angle.")
        if not 0 < 2 * self.hysteresis < self.standing_angle - self.bottom_angle:
            raise ValueError("Squat transition bands must stay separate.")
        if not 0 < self.max_knee_difference <= 180:
            raise ValueError("Invalid knee symmetry tolerance.")
        if self.min_segment_fraction >= 0.5:
            raise ValueError("Each leg segment must be able to fit within the leg length.")
        if type(self.stable_frames) is not int or self.stable_frames < 2:
            raise ValueError("Squat endpoints require at least two observations.")
        if not 0 < self.stable_seconds <= self.max_sample_gap <= self.lost_after_seconds < math.inf:
            raise ValueError("Check squat endpoint, sample gap and tracking loss times.")
        if not 0 < self.min_rep_seconds < math.inf:
            raise ValueError("A squat needs a positive minimum cycle duration.")


PARTS = ("shoulder", "hip", "knee", "ankle")


@dataclass(frozen=True)
class Leg:
    side: str
    confidence: float
    angle: float
    length: float
    height: float
    foot: tuple[float, float]
    torso_vertical: float
    aspect: float

    def upright(self, limits):
        return (self.angle >= limits.standing_angle
                and self.height >= limits.min_standing_vertical * self.length
                and self.torso_vertical >= limits.min_standing_torso_vertical)

    def movement_error(self, reference, limits):
        # A rotated phone changes the coordinate system of the standing reference.
        if not math.isclose(self.aspect, reference.aspect, rel_tol=0.01):
            return "Camera rotated. Stand upright to restart."
        if abs(self.length - reference.length) > limits.max_leg_length_change * reference.length:
            return "Tracking changed. Stand upright to restart."
        if math.dist(reference.foot, self.foot) > limits.max_foot_drift * reference.length:
            return "Keep your feet in place. Stand upright to restart."
        return None


def read_leg(points, side, aspect, limits):
    joints = [_point(points, f"{side}_{part}", limits) for part in PARTS]
    if None in joints:
        return None
    for part, (x, y) in zip(PARTS, joints):
        source = points[f"{side}_{part}"]
        if not (0 <= x <= 1 and 0 <= y <= 1 and source["visibility"] <= 1
                and source.get("presence", 1) <= 1):
            return None

    shoulder, hip, knee, ankle = joints
    angle = _angle(hip, knee, ankle, aspect)
    # Express both axes in units of image height. Mirroring preserves distances.
    shoulder, hip, knee, ankle = [(x * aspect, y) for x, y in joints]
    thigh = math.dist(hip, knee)
    shin = math.dist(knee, ankle)
    length = thigh + shin
    torso = math.dist(shoulder, hip)
    if (angle is None or length < limits.min_leg_length
            or min(thigh, shin) < limits.min_segment_fraction * length
            or torso < limits.min_torso_length * length
            or hip[1] - shoulder[1] < limits.min_torso_vertical * torso
            or ankle[1] - knee[1] < limits.min_shin_vertical * shin or ankle[1] <= hip[1]):
        return None
    return Leg(side, _confidence(points, side, PARTS), angle, length,
               ankle[1] - hip[1], ankle, (hip[1] - shoulder[1]) / torso, aspect)


def measure(frame, preferred_side, limits):
    if not isinstance(frame, dict):
        return None, "error", "Invalid pose frame."
    points = frame.get("landmarks")
    aspect = frame.get("aspect_ratio")
    if points is None:
        return None, "lost", "Tracking lost. Step back into view."
    if not isinstance(points, dict) or type(aspect) not in (float, int) or not 0.3 <= aspect <= 4:
        return None, "error", "Invalid pose frame."

    legs = {}
    for side in ("left", "right"):
        candidate = read_leg(points, side, aspect, limits)
        if candidate is not None:
            legs[side] = candidate
    if not legs or (preferred_side and preferred_side not in legs):
        return None, "limited", "Keep your shoulders, hips, knees and feet in view."

    leg = legs[preferred_side] if preferred_side else max(legs.values(), key=lambda item: item.confidence)
    # A clear view of both legs can distinguish a step from lowering both knees.
    # Do not average angles or rely on a partially occluded far leg.
    if len(legs) == 2 and min(item.confidence for item in legs.values()) >= limits.secondary_confidence:
        difference = abs(legs["left"].angle - legs["right"].angle)
        if difference > limits.max_knee_difference:
            return None, "tracked", "Keep both feet planted and bend both knees together."
    left = _point(points, "left_shoulder", limits)
    right = _point(points, "right_shoulder", limits)
    if left and right and abs(left[0] - right[0]) * aspect > limits.max_shoulder_span * leg.length:
        return None, "tracked", "Stand sideways to the camera."
    return leg, "tracked", ""


class SquatCounter:
    """Require a fresh standing reference after any loss of the tracked leg."""

    def __init__(self, thresholds=SquatThresholds()):
        self.thresholds = thresholds
        self.reps = 0
        self.reset_phase()

    def reset_phase(self):
        self.state = "UNKNOWN"
        self._side = None
        self._standing = None
        self._last_frame = None
        self._started = None
        self._samples = 0

    def _response(self, tracking, feedback, leg=None):
        return {
            "reps": self.reps, "state": self.state, "tracking": tracking,
            "form_valid": leg is not None, "feedback": feedback,
            "knee_angle": round(leg.angle, 1) if leg else None,
            "measured_side": self._side,
        }

    def on_disconnect(self):
        self.reset_phase()

    def error_response(self, message):
        self.reset_phase()
        return {**self._response("error", message), "error": message}

    def _stable(self, reached, now):
        # Each phase watches one endpoint. Invalid evidence breaks the run.
        if not reached:
            self._samples = 0
            return False
        if self._samples == 0:
            self._since = now
        self._samples += 1
        return (self._samples >= self.thresholds.stable_frames
                and now - self._since >= self.thresholds.stable_seconds)

    def _transition(self, state):
        self.state = state
        self._samples = 0

    def update(self, frame, now=None):
        now = time.monotonic() if now is None else now
        limits = self.thresholds
        if self._last_frame is not None:
            gap = now - self._last_frame
            if gap > limits.lost_after_seconds:
                self.reset_phase()
            elif gap > limits.max_sample_gap:
                self._samples = 0
        leg, tracking, message = measure(frame, self._side, limits)
        if leg is None:
            self.reset_phase()
            return self._response(tracking, message)
        self._side = leg.side
        self._last_frame = now
        upright = leg.upright(limits)
        if self.state == "DESCENDING" and upright:
            # A shallow squat ended. This frame can start a new standing hold.
            self._transition("UNKNOWN")
        if self.state == "UNKNOWN":
            if not self._stable(upright, now):
                return self._response(tracking, "Stand upright to begin.", leg)
            self._transition("UP")

        if self.state == "UP":
            if upright:
                self._standing = leg
                self._started = now
            if leg.angle > limits.standing_angle - limits.hysteresis:
                return self._response(tracking, "Lower into the squat.", leg)
            self._transition("DESCENDING")

        reference = self._standing
        problem = leg.movement_error(reference, limits)
        if problem:
            self.reset_phase()
            return self._response("tracked", problem)

        if self.state == "DESCENDING":
            dropped = reference.height - leg.height >= limits.min_hip_drop * reference.length
            if self._stable(leg.angle <= limits.bottom_angle + 1e-9 and dropped, now):
                self._transition("DOWN")
            else:
                return self._response(tracking, "Lower a little further.", leg)

        if self.state == "DOWN" and leg.angle >= limits.bottom_angle + limits.hysteresis:
            self._transition("ASCENDING")
        if self.state == "ASCENDING" and self._stable(upright, now):
            accepted = now - self._started >= limits.min_rep_seconds
            self._transition("UP")
            self._standing = leg
            self._started = now
            if accepted:
                self.reps += 1
                return self._response(tracking, "Rep counted. Ready for the next squat.", leg)
            return self._response(tracking, "Slow down and repeat the full movement.", leg)
        return self._response(tracking, "Return to standing.", leg)
