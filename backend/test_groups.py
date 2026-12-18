"""Private groups, score isolation, and upgrade contracts."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import event, func, inspect, select
from sqlalchemy.exc import IntegrityError

from backend.database import (
    Base, Group, GroupMembership, LoginSession, User, Workout, WorkoutSession,
    XPTransaction, make_database,
)
from backend.main import create_app
from backend.statistics import dashboard
from backend.test_helpers import ApiCase, FakeClock
from backend.test_statistics import add_user, save_workout


class GroupTests(ApiCase):
    def setUp(self):
        super().setUp()
        self.factory = self.app.state.session_factory

    def account(self, name):
        account = self.register(name)
        return account["id"], {
            "cookie": f"repscv_session={self.client.cookies['repscv_session']}",
            "X-CSRF-Token": account["csrf_token"],
        }

    def create(self, owner, name="Morning crew"):
        result = self.client.post("/api/groups", headers=owner, json={"name": name})
        self.assertEqual(result.status_code, 201, result.text)
        path = f"/api/groups/{result.json()['id']}"
        detail = self.client.get(path, headers=owner)
        self.assertEqual(detail.status_code, 200, detail.text)
        return path, detail.json()

    def join(self, member, code):
        return self.client.post("/api/groups/join", headers=member, json={"invite_code": code})

    def count(self, model):
        with self.factory() as db:
            return db.scalar(select(func.count()).select_from(model))

    def test_all_routes_require_login(self):
        for method, path, body in [
            ("GET", "", None), ("POST", "", {"name": "Test"}),
            ("POST", "/join", {"invite_code": "A" * 16}),
            ("GET", "/1", None), ("GET", "/1/leaderboard", None),
            ("POST", "/1/leave", None), ("DELETE", "/1", None),
        ]:
            with self.subTest(method=method, path=path):
                response = self.client.request(method, "/api/groups" + path, json=body)
                self.assertEqual(response.status_code, 401)

    def test_all_writes_check_csrf_and_origin(self):
        _, owner = self.account("owner")
        path, group = self.create(owner)
        for method, url, body in [
            ("POST", "/api/groups", {"name": "Another"}),
            ("POST", "/api/groups/join", {"invite_code": group["invite_code"]}),
            ("POST", path + "/leave", None), ("DELETE", path, None),
        ]:
            for headers in ({}, {"X-CSRF-Token": "wrong"}, {**owner, "origin": "https://other.invalid"}):
                with self.subTest(url=url, method=method):
                    response = self.client.request(method, url, headers=headers, json=body)
                    self.assertEqual(response.status_code, 403)
        self.assertEqual(self.count(Group), 1)

    def test_creation_owner_codes_and_summary(self):
        uid, owner = self.account("owner")
        path, group = self.create(owner, "  Team 一  ")
        self.assertEqual(group["name"], "Team 一")
        self.assertEqual(group["owner_id"], uid)
        self.assertEqual(group["role"], "owner")
        self.assertEqual(group["members"], [{"user_id": uid, "username": "owner"}])
        self.assertRegex(group["invite_code"], "^[A-F0-9]{16}$")
        self.assertTrue(group["created_at"].endswith("Z"))
        self.assertEqual(self.client.get("/api/groups").json(), [
            {"id": group["id"], "name": "Team 一", "role": "owner", "member_count": 1}
        ])
        _, second = self.create(owner)
        self.assertNotEqual(second["invite_code"], group["invite_code"])
        self.assertEqual(self.client.post(path + "/leave", headers=owner).status_code, 409)
        self.assertEqual(self.count(GroupMembership), 2)

    def test_invalid_names_and_codes_do_not_write(self):
        _, owner = self.account("owner")
        for name in ["", "   ", "a" * 61, "bad\nname", None]:
            result = self.client.post("/api/groups", headers=owner, json={"name": name})
            self.assertEqual(result.status_code, 422)
        for code in ["", "???", "XYZ", "0" * 17]:
            self.assertEqual(self.join(owner, code).status_code, 422)
        self.assertEqual(self.join(owner, "0" * 16).status_code, 404)
        self.assertEqual(self.count(Group), 0)
        self.assertEqual(self.count(GroupMembership), 0)

    def test_failed_owner_insert_rolls_back_group(self):
        _, owner = self.account("owner")

        def fail_membership(mapper, connection, target):
            raise IntegrityError("simulated insert", {}, Exception("private details"))

        event.listen(GroupMembership, "before_insert", fail_membership)
        try:
            response = self.client.post("/api/groups", headers=owner, json={"name": "Test"})
        finally:
            event.remove(GroupMembership, "before_insert", fail_membership)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private details", response.text)
        self.assertEqual(self.count(Group), 0)
        self.assertEqual(self.count(GroupMembership), 0)

    def test_invite_collision_cannot_create_a_second_group(self):
        _, owner = self.account("owner")
        with patch("backend.groups.secrets.token_hex", return_value="a" * 16):
            self.create(owner)
            result = self.client.post("/api/groups", headers=owner, json={"name": "Other"})
        self.assertEqual(result.status_code, 503)
        self.assertEqual(self.count(Group), 1)
        self.assertEqual(self.count(GroupMembership), 1)

    def test_private_details_and_member_permissions(self):
        _, owner = self.account("owner")
        path, group = self.create(owner)
        _, member = self.account("member")
        self.assertEqual(self.client.get("/api/groups", headers=member).json(), [])
        for invalid in (0, -1, 2**63):
            self.assertEqual(self.client.get(f"/api/groups/{invalid}", headers=member).status_code, 404)
        for suffix in ["", "/leaderboard"]:
            result = self.client.get(path + suffix, headers=member)
            self.assertEqual(result.status_code, 404)
            self.assertNotIn(group["invite_code"], result.text)
            self.assertNotIn(group["name"], result.text)
        self.assertEqual(self.client.delete(path, headers=member).status_code, 404)
        self.assertEqual(self.join(member, group["invite_code"]).status_code, 200)
        self.assertEqual(self.client.delete(path, headers=member).status_code, 403)
        detail = self.client.get(path, headers=member).json()
        self.assertEqual(detail["role"], "member")
        self.assertEqual(detail["invite_code"], group["invite_code"])
        self.assertEqual(detail["member_count"], 2)
        for person in detail["members"]:
            self.assertEqual(set(person), {"user_id", "username"})

    def test_parallel_join_is_idempotent_and_accepts_pasted_codes(self):
        _, owner = self.account("owner")
        path, group = self.create(owner)
        _, member = self.account("member")
        code = group["invite_code"].lower()
        pasted = f" {code[:8]}- {code[8:]} "
        with ThreadPoolExecutor(max_workers=4) as pool:
            attempts = list(pool.map(lambda _: self.join(member, pasted), range(4)))
        for response in attempts:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"id": group["id"]})
        self.assertEqual(self.join(member, code).status_code, 200)
        self.assertEqual(self.count(GroupMembership), 2)
        self.assertEqual(self.client.get(path, headers=owner).json()["member_count"], 2)

    def test_leave_rejoin_and_delete_preserve_other_groups_and_user_records(self):
        uid, owner = self.account("owner")
        mid, member = self.account("member")
        for user_id in (uid, mid):
            save_workout(self.factory, user_id, self.clock.utcnow(), 9, "max_set")
        accounts = [owner, member]

        def records():
            return [self.client.get(url, headers=headers).json() for headers in accounts
                    for url in ("/api/auth/me", "/api/dashboard", "/api/workouts", "/api/leaderboard")]

        original = records()
        path, group = self.create(owner)
        other, _ = self.create(member, "Second group")
        self.join(member, group["invite_code"])
        mine = self.client.get("/api/groups", headers=member).json()
        self.assertEqual([item["role"] for item in mine], ["member", "owner"])
        self.assertEqual(len(self.client.get("/api/groups", headers=owner).json()), 1)
        self.assertEqual(self.client.post(path + "/leave", headers=member).status_code, 200)
        self.assertEqual(self.client.get(path, headers=member).status_code, 404)
        self.assertEqual(self.client.get(path + "/leaderboard", headers=member).status_code, 404)
        self.assertEqual(records(), original)
        self.assertEqual(self.join(member, group["invite_code"]).status_code, 200)
        self.assertEqual(self.client.delete(path, headers=owner).status_code, 200)
        self.assertEqual(self.count(GroupMembership), 1)
        self.assertEqual(self.count(Group), 1)
        self.assertEqual(self.client.get(other, headers=member).status_code, 200)
        self.assertEqual(self.client.get(path, headers=owner).status_code, 404)
        self.assertEqual(self.join(member, group["invite_code"]).status_code, 404)
        self.assertEqual(records(), original)

    def test_member_rankings_match_global_week_and_include_prior_records(self):
        monday = datetime(2026, 12, 27, 16, tzinfo=timezone.utc)
        self.clock.base = monday + timedelta(hours=1)
        uid, owner = self.account("zoe")
        mid, member = self.account("alice")
        _, third = self.account("bob")
        outsider = add_user(self.factory, "outsider")
        for user_id in [uid, mid]:
            save_workout(self.factory, user_id, monday - timedelta(seconds=1), 23, "max_set")
            save_workout(self.factory, user_id, monday, 80)
            save_workout(self.factory, user_id, monday, 5, "max_set")
        save_workout(self.factory, outsider, monday, 99, "max_set")
        path, group = self.create(owner)
        self.join(third, group["invite_code"])

        def rankings():
            response = self.client.get(path + "/leaderboard", headers=owner)
            self.assertEqual(response.status_code, 200)
            return response.json()

        before = rankings()
        self.join(member, group["invite_code"])
        scores = rankings()
        weekly = scores["weekly"]
        self.assertEqual([(e["username"], e["rank"], e["weekly_xp"]) for e in weekly["entries"]],
                         [("alice", 1, 850), ("zoe", 1, 850), ("bob", 3, 0)])
        self.assertEqual(weekly["current_user_rank"], 1)
        global_rows = self.client.get("/api/leaderboard", headers=owner).json()["entries"]
        totals = {row["user_id"]: row["weekly_xp"] for row in global_rows}
        for row in weekly["entries"]:
            self.assertEqual(row["weekly_xp"], totals[row["user_id"]])
        self.assertEqual([(e["username"], e["rank"], e["rep_count"]) for e in scores["max_set"]],
                         [("alice", 1, 23), ("zoe", 1, 23), ("bob", None, None)])
        self.assertEqual(self.client.post(path + "/leave", headers=member).status_code, 200)
        self.assertEqual(rankings(), before)
        self.clock.advance(7 * 86400)
        self.assertEqual([e["weekly_xp"] for e in rankings()["weekly"]["entries"]], [0, 0])
        self.assertEqual(rankings()["max_set"], before["max_set"])

    def test_workout_socket_updates_both_groups_only_after_eligible_finish(self):
        _, owner = self.account("owner")
        paths = [self.create(owner, name)[0] for name in ("One", "Two")]

        def check_scores(xp, best):
            for path in paths:
                board = self.client.get(path + "/leaderboard", headers=owner).json()
                self.assertEqual(board["weekly"]["entries"][0]["weekly_xp"], xp)
                self.assertEqual(board["max_set"][0]["rep_count"], best)
            stats = self.client.get("/api/dashboard", headers=owner).json()
            self.assertEqual(stats["weekly_xp"], xp)
            self.assertEqual(stats["max_set_personal_best"], best)

        interrupted = self.start("max_set")
        with self.websocket(interrupted) as socket:
            self.assertEqual(self.rep(socket)["rep_count"], 1)
            check_scores(0, None)
        self.assertEqual(self.client.get(f"/api/workouts/{interrupted}").json()["status"], "interrupted")
        check_scores(0, None)

        completed = self.start("max_set")
        finish = f"/api/workouts/{completed}/finish"
        with self.websocket(completed) as socket:
            self.assertEqual(self.rep(socket)["rep_count"], 1)
            self.assertEqual(self.post(finish).json()["xp_earned"], 10)
        check_scores(10, 1)
        self.assertEqual(self.post(finish).json()["xp_earned"], 10)
        check_scores(10, 1)
        self.assertEqual(self.count(XPTransaction), 1)

    def test_max_set_order_and_ineligible_attempts(self):
        uid, owner = self.account("owner")
        mid, member = self.account("member")
        now = self.clock.utcnow()
        save_workout(self.factory, uid, now, 45)
        save_workout(self.factory, uid, now, 0, "max_set")
        with self.factory.begin() as db:
            for status in ("active", "interrupted", "abandoned"):
                db.add(WorkoutSession(user_id=uid, mode="max_set", status=status,
                                      started_at=now, rep_count=99))
        save_workout(self.factory, mid, now, 10, "max_set")
        path, group = self.create(owner)
        self.join(member, group["invite_code"])
        url = path + "/leaderboard"
        rows = self.client.get(url, headers=owner).json()["max_set"]
        self.assertEqual([row["rep_count"] for row in rows], [10, None])
        save_workout(self.factory, uid, now, 15, "max_set")
        rows = self.client.get(url, headers=owner).json()["max_set"]
        self.assertEqual([row["rep_count"] for row in rows], [15, 10])
        self.assertTrue(rows[0]["is_current_user"])


class GroupUpgradeTests(unittest.TestCase):
    def test_previous_five_table_database_survives_two_startups(self):
        clock = FakeClock()
        with TemporaryDirectory() as directory:
            url = f"sqlite:///{Path(directory) / 'previous.db'}"
            engine, factory = make_database(url)
            old = [User, LoginSession, WorkoutSession, Workout, XPTransaction]
            Base.metadata.create_all(engine, tables=[model.__table__ for model in old])
            self.assertEqual(len(inspect(engine).get_table_names()), 5)
            uid = add_user(factory, "existing")
            save_workout(factory, uid, clock.utcnow(), 17, "max_set")
            with factory() as db:
                original = dashboard(factory, db.get(User, uid), clock.utcnow())
            self.assertEqual(original["current_streak_days"], 1)
            self.assertEqual(original["max_set_personal_best"], 17)
            self.assertEqual(original["lifetime_xp"], 170)
            for _ in range(2):
                with TestClient(create_app(url, clock=clock)) as client:
                    self.assertEqual(client.get("/api/health").status_code, 200)
                self.assertEqual(set(inspect(engine).get_table_names()),
                                 {m.__tablename__ for m in old} | {"groups", "group_memberships"})
                with factory() as db:
                    self.assertEqual(dashboard(factory, db.get(User, uid), clock.utcnow()), original)
                with engine.connect() as connection:
                    self.assertEqual(connection.exec_driver_sql("PRAGMA integrity_check").scalar(), "ok")
                    self.assertEqual(connection.exec_driver_sql("PRAGMA foreign_key_check").all(), [])
            engine.dispose()
