"""Disposable seven-table databases with historical rows and pre-upgrade DDL."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

from backend.database import (
    Base, Group, GroupMembership, User, WorkoutSession, initialize_schema, make_database,
)
from backend.main import create_app
from backend.statistics import dashboard
from backend.test_helpers import FakeClock
from backend.test_statistics import add_user, save_workout
from backend.squat_counter import SquatCounter


class ExerciseUpgradeTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.url = f"sqlite:///{Path(directory.name) / 'upgrade.db'}"
        self.engine, self.factory = make_database(self.url)
        self.addCleanup(self.engine.dispose)
        self.clock = FakeClock()

    def historical_database(self, with_exercise):
        # Explicit old workout DDL avoids testing a migration against today's ORM defaults.
        exercise = "exercise_type VARCHAR(20) NOT NULL," if with_exercise else ""
        with self.engine.begin() as connection:
            connection.exec_driver_sql(f"""
                CREATE TABLE workout_sessions (
                  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
                  {exercise} mode TEXT NOT NULL, status TEXT NOT NULL,
                  started_at DATETIME NOT NULL, ended_at DATETIME, duration_ms INTEGER,
                  rep_count INTEGER NOT NULL, tracking_status TEXT NOT NULL
                )""")
            connection.exec_driver_sql(f"""
                CREATE TABLE workouts (
                  id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL UNIQUE REFERENCES workout_sessions(id),
                  user_id INTEGER NOT NULL REFERENCES users(id), {exercise} mode TEXT NOT NULL,
                  rep_count INTEGER NOT NULL, duration_ms INTEGER NOT NULL,
                  completed_at DATETIME NOT NULL, new_personal_best BOOLEAN NOT NULL
                )""")
        Base.metadata.create_all(self.engine)
        uid = add_user(self.factory, "previous_user")
        member = add_user(self.factory, "other_user")
        now = self.clock.utcnow()
        with self.factory.begin() as db:
            group = Group(name="Existing crew", owner_id=uid, invite_code="0123456789ABCDEF", created_at=now)
            db.add(group)
            db.flush()
            for user in (uid, member):
                db.add(GroupMembership(group_id=group.id, user_id=user, joined_at=now))
        value = "'pushup'," if with_exercise else ""
        timestamp = now.replace(tzinfo=None).isoformat(sep=" ")
        with self.engine.begin() as connection:
            connection.exec_driver_sql(
                f"INSERT INTO workout_sessions VALUES (19, ?, {value} 'max_set', 'completed', ?, ?, 3000, 25, 'tracked')",
                (uid, timestamp, timestamp))
            connection.exec_driver_sql(
                f"INSERT INTO workouts VALUES (42, 19, ?, {value} 'max_set', 25, 3000, ?, 1)",
                (uid, timestamp))
            connection.exec_driver_sql(
                "INSERT INTO xp_transactions (id, workout_id, user_id, amount, created_at) VALUES (11, 42, ?, 250, ?)",
                (uid, timestamp))
        return uid

    def snapshot(self):
        rows = {}
        with self.engine.connect() as connection:
            for table in inspect(connection).get_table_names():
                names = [c["name"] for c in inspect(connection).get_columns(table)
                         if c["name"] != "exercise_type"]
                rows[table] = connection.exec_driver_sql(
                    f"SELECT {', '.join(names)} FROM {table} ORDER BY rowid"
                ).all()
        return rows

    def verify_upgrade(self, with_exercise):
        uid = self.historical_database(with_exercise)
        before = self.snapshot()
        self.assertEqual(len(before), 7)
        for _ in range(2):
            with TestClient(create_app(self.url, clock=self.clock)) as client:
                self.assertEqual(client.get("/api/health").status_code, 200)
            self.assertEqual(self.snapshot(), before)
            with self.engine.connect() as connection:
                for table in ("workout_sessions", "workouts"):
                    self.assertEqual(connection.exec_driver_sql(
                        f"SELECT exercise_type FROM {table}").all(), [("pushup",)])
                self.assertEqual(connection.exec_driver_sql("PRAGMA foreign_key_check").all(), [])
                self.assertEqual(connection.exec_driver_sql("PRAGMA integrity_check").scalar(), "ok")
            with self.factory() as db:
                stats = dashboard(self.factory, db.get(User, uid), self.clock.utcnow())
            self.assertEqual(stats["current_streak_days"], 1)
            self.assertEqual(stats["max_set_personal_best"], 25)
            self.assertEqual(stats["lifetime_xp"], 250)
            self.assertEqual(stats["total_squats"], 0)
            self.assertEqual(stats["recent_workouts"][0]["exercise"], "pushup")
        save_workout(self.factory, uid, self.clock.utcnow(), 40, "max_set", "squat")
        initialize_schema(self.engine)
        with self.factory() as db:
            self.assertEqual(db.scalars(select(WorkoutSession.exercise_type)
                                        .order_by(WorkoutSession.id)).all(), ["pushup", "squat"])
            stats = dashboard(self.factory, db.get(User, uid), self.clock.utcnow())
            self.assertEqual(stats["squat_max_set_personal_best"], 40)
            self.assertEqual(stats["max_set_personal_best"], 25)
            self.assertEqual(stats["current_streak_days"], 1)

    def test_previous_release_preserves_all_rows(self):
        self.verify_upgrade(with_exercise=True)

    def test_missing_columns_added_with_pushup_default(self):
        self.verify_upgrade(with_exercise=False)
        self.assert_valid_exercise_constraint()

    def assert_valid_exercise_constraint(self):
        uid = add_user(self.factory, "constraint_user")
        with self.assertRaises(IntegrityError), self.factory.begin() as db:
            db.add(WorkoutSession(user_id=uid, exercise_type="invalid", mode="normal"))

    def test_fresh_and_repeated_initialization(self):
        initialize_schema(self.engine)
        initialize_schema(self.engine)
        self.assert_valid_exercise_constraint()

    def test_inconsistent_existing_exercise_aborts_without_overwrite(self):
        self.historical_database(with_exercise=True)
        with self.engine.begin() as connection:
            connection.exec_driver_sql("UPDATE workouts SET exercise_type='squat'")
        with self.assertRaisesRegex(ValueError, "disagree"):
            initialize_schema(self.engine)
        with self.engine.connect() as connection:
            self.assertEqual(connection.exec_driver_sql("SELECT exercise_type FROM workouts").scalar(), "squat")

    def test_failed_upgrade_rolls_back_first_alter(self):
        self.historical_database(with_exercise=False)
        with self.engine.begin() as connection:
            connection.exec_driver_sql("ALTER TABLE workouts ADD COLUMN exercise_type TEXT DEFAULT 'unknown'")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Invalid exercise"):
            initialize_schema(self.engine)
        columns = inspect(self.engine).get_columns("workout_sessions")
        self.assertNotIn("exercise_type", {column["name"] for column in columns})
        self.assertEqual(self.snapshot(), before)

    def test_restarted_normal_session_recovers_its_detector(self):
        with TestClient(create_app(self.url, clock=self.clock)) as first:
            account = first.post("/api/auth/register", json={
                "username": "recovery", "password": "password123"}).json()
            headers = {"X-CSRF-Token": account["csrf_token"]}
            session = first.post("/api/workouts/start", headers=headers,
                                 json={"exercise": "squat", "mode": "normal"}).json()["id"]
            cookies = dict(first.cookies)
        app = create_app(self.url, clock=self.clock)
        with TestClient(app) as second:
            second.cookies.update(cookies)
            with second.websocket_connect(f"/ws/workouts/{session}", headers={"Origin": "http://testserver"}):
                self.assertIsInstance(app.state.manager.runtimes[session].counter, SquatCounter)
                result = second.post(f"/api/workouts/{session}/finish", headers=headers).json()
                self.assertEqual(result["exercise"], "squat")
