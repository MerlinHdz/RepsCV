"""Generated linked segments in image space, with a fixed ankle and moving hip."""

import math
import unittest

from backend.squat_counter import SquatCounter, SquatThresholds


STAND = [175] * 3
LOWER = [150, 125, 105, 90, 85, 85]
RISE = [105, 130, 151, *STAND]
CYCLE = STAND + LOWER + RISE


def pose(angle, *, aspect=9/16, side="left", direction=1, confidence=.97,
         shift=0, lean=None, scale=1):
    flexion = 180 - angle
    shin = math.radians(flexion * .29)
    thigh = math.radians(flexion * .71)
    trunk = math.radians(flexion * .4 if lean is None else lean)
    ankle = (aspect * .5 + shift, .90)

    def segment(origin, length, tilt):
        return (origin[0] + direction * scale * length * math.sin(tilt),
                origin[1] - scale * length * math.cos(tilt))

    knee = segment(ankle, .205, shin)
    hip = segment(knee, .215, -thigh)
    shoulder = segment(hip, .265, trunk)
    points = {}
    for name, (x, y) in zip(("shoulder", "hip", "knee", "ankle"), (shoulder, hip, knee, ankle)):
        points[f"{side}_{name}"] = {"x": x / aspect, "y": y,
                                    "visibility": confidence, "presence": confidence}
    return {"landmarks": points, "aspect_ratio": aspect}


class SquatTests(unittest.TestCase):
    def setUp(self):
        self.counter = SquatCounter()
        self.now = 0

    def send(self, frame, step=.09):
        self.now += step
        return self.counter.update(frame, now=self.now)

    def move(self, angles, step=.09, **options):
        for angle in angles:
            result = self.send(pose(angle, **options), step)
        return result

    def test_invalid_calibration_fails_before_tracking(self):
        for changes in ({"standing_angle": 90}, {"hysteresis": 35}, {"min_visibility": math.nan},
                        {"stable_frames": 1}, {"max_sample_gap": 1.2}, {"min_rep_seconds": 0}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                SquatThresholds(**changes)

    def test_stricter_depth_is_local_to_one_detector(self):
        strict = SquatCounter(SquatThresholds(bottom_angle=80))
        for index, angle in enumerate(CYCLE):
            strict.update(pose(angle), now=index * .09)
        self.assertEqual(strict.reps, 0)
        self.assertEqual(self.move(CYCLE)["reps"], 1)

    def test_phase_sequence_and_exactly_one_at_standing(self):
        self.assertEqual(self.move(STAND)["state"], "UP")
        self.assertEqual(self.move([135])["state"], "DESCENDING")
        self.assertEqual(self.move([90, 87])["state"], "DOWN")
        self.assertEqual(self.move([125])["state"], "ASCENDING")
        self.assertEqual(self.move([170])["reps"], 0)
        result = self.move([171])
        self.assertEqual((result["state"], result["reps"]), ("UP", 1))

    def test_slow_fast_and_repeated_cycles(self):
        for seconds in (.22, .05, .09):
            self.move(CYCLE, step=seconds)
        self.assertEqual(self.counter.reps, 3)

    def test_aspect_and_reflection_preserve_knee_angle(self):
        for aspect in (9/16, 1, 4/3, 16/9):
            for direction in (-1, 1):
                with self.subTest(aspect=aspect, direction=direction):
                    self.counter = SquatCounter()
                    measurement = self.move([87], aspect=aspect, direction=direction)
                    self.assertAlmostEqual(measurement["knee_angle"], 87)
                    self.assertEqual(self.move(CYCLE, aspect=aspect, direction=direction)["reps"], 1)

    def test_right_only_and_different_camera_distance(self):
        result = self.move(CYCLE, side="right", scale=.65)
        self.assertEqual((result["reps"], result["measured_side"]), (1, "right"))

    def test_more_confident_leg_remains_locked(self):
        for index, angle in enumerate(CYCLE):
            frame = pose(angle + 4, confidence=.65 if index == 0 else .99)
            frame["landmarks"].update(pose(angle, side="right")["landmarks"])
            result = self.send(frame)
            self.assertEqual(result["measured_side"], "right")
        self.assertEqual(result["reps"], 1)

    def test_obvious_one_leg_bend_requires_clear_evidence_from_both_sides(self):
        for confidence, expected in [(.96, 0), (.60, 1)]:
            with self.subTest(far_side_confidence=confidence):
                self.counter = SquatCounter()
                for angle in CYCLE:
                    frame = pose(angle)
                    frame["landmarks"].update(pose(175, side="right", confidence=confidence)["landmarks"])
                    result = self.send(frame)
                self.assertEqual(result["reps"], expected)

    def test_isolated_bottom_samples_across_a_stall_do_not_establish_depth(self):
        self.move(STAND + [130, 85])
        self.send(pose(85), step=.5)
        self.assertEqual(self.move(RISE)["reps"], 0)

    def test_exact_depth_boundary(self):
        self.assertEqual(self.move(STAND + [130, 95, 95] + RISE)["reps"], 1)

    def test_switching_sides_cannot_complete_rep(self):
        self.move(STAND + LOWER)
        self.assertEqual(self.move(RISE, side="right")["reps"], 0)
        self.assertEqual(self.move(CYCLE, side="right")["reps"], 1)

    def test_holding_each_endpoint(self):
        self.assertEqual(self.move([175] * 60)["reps"], 0)
        self.assertEqual(self.move(LOWER + [85] * 60)["reps"], 0)
        self.assertEqual(self.move(RISE + [175] * 60)["reps"], 1)

    def test_bottom_start_and_incomplete_ascent(self):
        self.assertEqual(self.move([85] * 10 + RISE)["reps"], 0)
        self.assertEqual(self.move(LOWER + [140, 159] * 10)["reps"], 0)

    def test_partial_bends_and_single_frame_depth(self):
        partial = STAND + [145, 115, 105, 99, 92, 103, 125] + STAND
        self.assertEqual(self.move(partial * 4)["reps"], 0)

    def test_threshold_jitter(self):
        self.assertEqual(self.move(STAND + [97, 94] * 12 + RISE)["reps"], 0)
        self.assertEqual(self.move(LOWER + [159, 161] * 12)["reps"], 0)
        self.assertEqual(self.move(STAND + [159, 161] * 12)["reps"], 1)

    def test_tracking_loss_at_every_stage_requires_a_new_cycle(self):
        for phase in (STAND + [135], STAND + LOWER, STAND + LOWER + [130, 165]):
            with self.subTest(phase=phase):
                self.counter = SquatCounter()
                self.move(phase)
                result = self.send({"landmarks": None, "aspect_ratio": 1})
                self.assertEqual((result["tracking"], result["state"]), ("lost", "UNKNOWN"))
                self.assertEqual(self.move(RISE)["reps"], 0)
                self.assertEqual(self.move(CYCLE)["reps"], 1)

    def test_silent_gap_and_batched_frames(self):
        self.move(STAND + LOWER)
        self.now += 1
        self.assertEqual(self.move(RISE)["reps"], 0)
        self.assertEqual(self.move(CYCLE, step=.001)["reps"], 0)

    def test_invalid_required_landmarks(self):
        for field, value in [("x", math.inf), ("y", math.nan), ("visibility", .1),
                             ("presence", .2), ("x", True), ("x", 10**500),
                             ("visibility", 1.5), ("y", None), ("x", -0.1)]:
            with self.subTest(field=field, value=value):
                self.move(STAND + LOWER)
                frame = pose(90)
                frame["landmarks"]["left_knee"][field] = value
                self.assertFalse(self.send(frame)["form_valid"])
                self.assertEqual(self.move(RISE)["reps"], 0)

    def test_degenerate_geometry_and_malformed_frame(self):
        frame = pose(120)
        frame["landmarks"]["left_hip"] = frame["landmarks"]["left_knee"]
        for invalid in (frame, None, {}, {"landmarks": []}, dict(pose(85), aspect_ratio=math.nan)):
            self.assertFalse(self.send(invalid)["form_valid"])

    def test_frontal_projection_prompts_side_view(self):
        frame = pose(170, aspect=1)
        frame["landmarks"]["right_shoulder"] = dict(frame["landmarks"]["left_shoulder"], x=.8)
        self.assertIn("sideways", self.send(frame)["feedback"])

    def test_arm_movements_and_hip_hinges(self):
        for tilt in range(0, 75, 5):
            frame = pose(173, lean=tilt)
            frame["landmarks"]["left_wrist"] = {"x": .4, "y": tilt / 100, "visibility": 1}
            self.send(frame)
        self.assertEqual(self.move(STAND)["reps"], 0)

    def test_walking_or_lifting_a_foot_is_not_a_squat(self):
        self.move(STAND)
        self.move(LOWER, shift=.13)
        self.assertEqual(self.move(RISE)["reps"], 0)
        for angle in LOWER:
            frame = pose(angle)
            for point in frame["landmarks"].values():
                point["y"] -= .15
            self.send(frame)
        self.assertEqual(self.move(RISE)["reps"], 0)

    def test_top_requires_torso_extension_but_bottom_allows_lean(self):
        self.move(STAND)
        self.assertEqual(self.move(LOWER, lean=60)["state"], "DOWN")
        self.assertEqual(self.move(RISE, lean=70)["reps"], 0)
        self.assertEqual(self.move(STAND)["reps"], 1)

    def test_rotation_mid_squat_requires_a_new_standing_reference(self):
        self.move(STAND + LOWER, aspect=1)
        self.assertEqual(self.move(RISE, aspect=1.05)["reps"], 0)
        self.assertEqual(self.move(CYCLE, aspect=1.05)["reps"], 1)

    def test_sudden_apparent_leg_length_change_invalidates_depth(self):
        self.move(STAND)
        self.move(LOWER, scale=.55)
        self.assertEqual(self.move(RISE)["reps"], 0)
        self.assertEqual(self.move(CYCLE)["reps"], 1)

    def test_same_leg_must_lower_hip_even_when_knee_angle_reaches_depth(self):
        self.move(STAND)
        for angle in [93] * 4:
            frame = pose(angle)
            # Translate a flexed knee forward, keeping the hip high above the ankle.
            joints = frame["landmarks"]
            for part, x, y in [("hip", .5, .54), ("knee", .81, .72),
                               ("shoulder", .5, .28)]:
                joints[f"left_{part}"].update(x=x, y=y)
            result = self.send(frame)
            self.assertLessEqual(result["knee_angle"], 95)
            self.assertEqual(result["state"], "DESCENDING")
        self.assertEqual(self.move(RISE)["reps"], 0)

    def test_separate_sessions_do_not_share_depth(self):
        self.move(STAND + LOWER)
        other = SquatCounter()
        for index, angle in enumerate(RISE):
            other.update(pose(angle), now=index * .1)
        self.assertEqual(other.reps, 0)
        self.assertEqual(self.move(RISE)["reps"], 1)
