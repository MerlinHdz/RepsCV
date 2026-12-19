"""Exercise contracts through authenticated HTTP and WebSocket requests."""

from datetime import timedelta

from sqlalchemy import func, select

from backend.database import Workout, WorkoutSession, XPTransaction
from backend.rep_counter import RepCounter
from backend.squat_counter import SquatCounter
from backend.test_helpers import ApiCase
from backend.test_rep_counter import wire
from backend.test_squat_counter import CYCLE, LOWER, RISE, STAND, pose
from backend.test_statistics import save_workout


class ExerciseTests(ApiCase):
    def setUp(self):
        super().setUp()
        self.factory = self.app.state.session_factory
        self.owner = self.register()["id"]

    def squat(self, socket, angles=CYCLE, step=.09):
        for angle in angles:
            self.clock.advance(step)
            message = wire(pose(angle), self.sequence)
            self.sequence += 1
            socket.send_json(message)
            update = socket.receive_json()
        return update

    def finish(self, session):
        result = self.post(f"/api/workouts/{session}/finish")
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def test_default_and_invalid_exercise(self):
        for value in ["squats", "push-up", "auto", None, ["squat"]]:
            result = self.post("/api/workouts/start", {"exercise": value, "mode": "normal"})
            self.assertEqual(result.status_code, 422)
        started = self.post("/api/workouts/start", {"mode": "normal"}).json()
        self.assertEqual(started["exercise"], "pushup")
        self.assertIsInstance(self.app.state.manager.runtimes[started["id"]].counter, RepCounter)
        self.assertEqual(self.finish(started["id"])["exercise"], "pushup")

    def test_exercise_pinned_on_socket_and_finish(self):
        session = self.start(exercise="squat")
        path = f"/api/workouts/{session}"
        self.assertIsInstance(self.app.state.manager.runtimes[session].counter, SquatCounter)
        self.assertEqual(self.client.get(path).json()["exercise"], "squat")
        self.assertEqual(self.client.get("/api/auth/me").json()["active_workout"]["exercise"], "squat")
        with self.websocket(session) as socket:
            socket.send_json(dict(wire(pose(175)), exercise="pushup", rep_count=50))
            update = socket.receive_json()
            self.assertEqual((update["exercise"], update["rep_count"]), ("squat", 0))
            self.assertAlmostEqual(update["knee_angle"], 175)
            self.assertIsNone(update["elbow_angle"])
            self.sequence += 1
            self.assertEqual(self.rep(socket)["rep_count"], 0)
            self.assertEqual(self.squat(socket)["rep_count"], 1)
            self.clock.advance(3600)
            self.assertEqual(self.squat(socket)["rep_count"], 2)
        saved = self.post(path + "/finish", {"exercise": "pushup", "rep_count": 999}).json()
        self.assertEqual((saved["exercise"], saved["rep_count"], saved["xp_earned"]), ("squat", 2, 20))
        self.assertFalse(saved["new_personal_best"])
        self.assertEqual(self.finish(session), saved)
        self.assertEqual(self.client.get("/api/workouts").json(), [saved])
        with self.factory() as db:
            self.assertEqual(db.get(WorkoutSession, session).exercise_type, "squat")
            self.assertEqual(db.scalar(select(Workout.exercise_type)), "squat")
            self.assertEqual(db.scalar(select(func.count()).select_from(XPTransaction)), 1)

    def test_normal_reconnect_drops_unfinished_squat_but_preserves_count(self):
        session = self.start(exercise="squat")
        with self.websocket(session) as socket:
            self.squat(socket)
            self.squat(socket, LOWER)
        with self.websocket(session) as socket:
            self.assertEqual(self.squat(socket, RISE)["rep_count"], 1)
            self.assertEqual(self.squat(socket)["rep_count"], 2)
        self.assertEqual(self.finish(session)["xp_earned"], 20)

    def test_normal_zero_squats_no_rewards_or_streak(self):
        result = self.finish(self.start(exercise="squat"))
        self.assertEqual((result["rep_count"], result["xp_earned"]), (0, 0))
        self.assertFalse(self.client.get("/api/dashboard").json()["active_today"])

    def test_max_set_deadlines_and_zero_record(self):
        first = self.start("max_set", "squat")
        with self.websocket(first) as socket:
            self.assertEqual(self.squat(socket, [175] * 19, step=1)["remaining_ms"], 1000)
            expired = self.squat(socket, [175], step=1)
        self.assertEqual((expired["status"], expired["xp_earned"]), ("completed", 0))
        self.assertFalse(expired["new_personal_best"])
        self.assertIsNone(self.client.get("/api/dashboard").json()["squat_max_set_personal_best"])

        second = self.start("max_set", "squat")
        with self.websocket(second) as socket:
            update = self.squat(socket, CYCLE[:-1])
            self.assertTrue(update["rep_accepted"])
            self.assertEqual(update["remaining_ms"], 5000)
            self.squat(socket, [175] * 4, step=1)
            expired = self.squat(socket, [175], step=1.01)
        self.assertEqual((expired["status"], expired["xp_earned"]), ("completed", 10))
        self.assertTrue(expired["new_personal_best"])
        self.assertEqual(self.finish(second), expired)

    def test_interrupted_sets_never_enter_either_record(self):
        for disconnect in [True, False]:
            session = self.start("max_set", "squat")
            with self.websocket(session) as socket:
                self.squat(socket)
                if not disconnect:
                    self.clock.advance(2.01)
                    self.squat(socket, [175])
            result = self.finish(session)
            self.assertEqual((result["status"], result["rep_count"]), ("interrupted", 1))
            self.assertEqual(result["xp_earned"], 0)
            self.assertFalse(result["new_personal_best"])
        dashboard = self.client.get("/api/dashboard").json()
        self.assertEqual(dashboard["total_squats"], 0)
        self.assertIsNone(dashboard["squat_max_set_personal_best"])
        self.assertFalse(dashboard["active_today"])
        self.assertEqual(self.client.get("/api/workouts").json(), [])

    def test_eligible_personal_best_compares_only_same_exercise(self):
        save_workout(self.factory, self.owner, self.clock.utcnow(), 25, "max_set")
        for reps, improved in [(1, True), (1, False), (2, True)]:
            session = self.start("max_set", "squat")
            with self.websocket(session) as socket:
                self.squat(socket, CYCLE * reps)
                result = self.finish(session)
            self.assertEqual(result["new_personal_best"], improved)
            self.assertEqual(result["exercise"], "squat")
        stats = self.client.get("/api/dashboard").json()
        self.assertEqual((stats["max_set_personal_best"], stats["squat_max_set_personal_best"]), (25, 2))
        self.assertEqual((stats["total_pushups"], stats["total_squats"]), (25, 4))
        self.assertEqual((stats["weekly_xp"], stats["lifetime_xp"]), (290, 290))
        self.assertEqual(stats["current_streak_days"], 1)
        self.assertEqual(stats["recent_workouts"][-1]["exercise"], "pushup")

    def test_overlapping_users_and_sessions(self):
        first = self.start("normal", "squat")
        with self.websocket(first) as a:
            self.squat(a, STAND + LOWER)
            self.register("second")
            second = self.start("normal", "squat")
            with self.websocket(second) as b:
                self.assertEqual(self.squat(b, RISE, step=.06)["rep_count"], 0)
                self.assertEqual(self.squat(a, RISE)["rep_count"], 1)
                self.assertEqual(self.squat(b)["rep_count"], 1)
                self.assertEqual(self.squat(a, STAND)["rep_count"], 1)

    def test_combined_week_streak_and_independent_group_standings(self):
        now = self.clock.utcnow()
        save_workout(self.factory, self.owner, now - timedelta(days=8), 25, "max_set")
        save_workout(self.factory, self.owner, now - timedelta(days=1), 2, "normal", "squat")
        save_workout(self.factory, self.owner, now, 3)
        save_workout(self.factory, self.owner, now, 40, "max_set", "squat")
        save_workout(self.factory, self.owner, now, 42, "normal", "squat")
        stats = self.client.get("/api/dashboard").json()
        self.assertEqual((stats["weekly_xp"], stats["lifetime_xp"]), (870, 1120))
        self.assertEqual((stats["total_pushups"], stats["total_squats"]), (28, 84))
        self.assertEqual(stats["current_streak_days"], 2)
        self.assertEqual((stats["max_set_personal_best"], stats["squat_max_set_personal_best"]), (25, 40))
        group = self.post("/api/groups", {"name": "Two exercises"}).json()["id"]
        path = f"/api/groups/{group}"
        code = self.client.get(path).json()["invite_code"]
        for name in ("alice", "bob"):
            uid = self.register(name)["id"]
            if name == "alice":
                save_workout(self.factory, uid, now, 40, "max_set", "squat")
            else:
                save_workout(self.factory, uid, now, 5, "max_set")
            self.assertEqual(self.client.get(path + "/leaderboard").status_code, 404)
            self.post("/api/groups/join", {"invite_code": code})
        board = self.client.get(path + "/leaderboard").json()
        self.assertEqual(board["weekly"], self.client.get("/api/leaderboard").json())
        self.assertEqual(board["weekly"]["entries"][0]["weekly_xp"], 870)
        self.assertEqual([(r["username"], r["rep_count"], r["rank"]) for r in board["squat_max_set"]],
                         [("alice", 40, 1), ("student_one", 40, 1), ("bob", None, None)])
        self.assertEqual([(r["username"], r["rep_count"]) for r in board["max_set"]],
                         [("student_one", 25), ("bob", 5), ("alice", None)])
