"""Private groups. All authorization and reads share a SQLite transaction."""

from contextlib import contextmanager
import re
import secrets

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.sqlite import insert

from backend.database import Group, GroupMembership, User, Workout, WorkoutSession
from backend.statistics import ranked_entries, weekly_standings
from backend.workouts import iso


class CreateGroup(BaseModel):
    name: str = Field(max_length=256)


class JoinGroup(BaseModel):
    invite_code: str = Field(max_length=128)


@contextmanager
def group_transaction(factory, *, write=False):
    # SQLite's legacy transaction mode skips BEGIN for SELECT. Take a snapshot
    # before checking membership and serialize read-modify-write operations.
    with factory.begin() as db:
        db.execute(text("BEGIN IMMEDIATE" if write else "BEGIN"))
        yield db


def create_group(factory, user_id, body, now):
    name = body.name.strip()
    if not 1 <= len(name) <= 60 or not name.isprintable():
        raise HTTPException(422, "Use 1–60 printable characters for the group name.")
    with group_transaction(factory, write=True) as db:
        group = Group(name=name, owner_id=user_id, created_at=now,
                      invite_code=secrets.token_hex(8).upper())
        db.add(group)
        db.flush()
        db.add(GroupMembership(group_id=group.id, user_id=user_id, joined_at=now))
        return {"id": group.id}


def join_group(factory, user_id, body, now):
    code = re.sub(r"[\s-]", "", body.invite_code).upper()
    if not re.fullmatch(r"[A-F0-9]{16}", code):
        raise HTTPException(422, "Enter the 16-character invitation code.")
    with group_transaction(factory, write=True) as db:
        group_id = db.scalar(select(Group.id).where(Group.invite_code == code))
        if group_id is None:
            raise HTTPException(404, "Invitation code invalid or group deleted.")
        db.execute(insert(GroupMembership).values(
            group_id=group_id, user_id=user_id, joined_at=now
        ).on_conflict_do_nothing(index_elements=["group_id", "user_id"]))
        return {"id": group_id}


def member_group(db, group_id, user_id):
    if not 1 <= group_id <= 2**63 - 1:  # SQLite integer primary key
        raise HTTPException(404, "Group unavailable.")
    group = db.scalar(select(Group).join(GroupMembership).where(
        Group.id == group_id, GroupMembership.user_id == user_id))
    if group is None:
        raise HTTPException(404, "Group unavailable. Check your membership or invitation.")
    return group


def summary(group, user_id, count):
    return {
        "id": group.id, "name": group.name, "member_count": count,
        "role": "owner" if group.owner_id == user_id else "member",
    }


def list_groups(factory, user_id):
    mine = select(GroupMembership.group_id).where(GroupMembership.user_id == user_id)
    query = (select(Group, func.count(GroupMembership.user_id))
             .join(GroupMembership).where(Group.id.in_(mine))
             .group_by(Group.id).order_by(Group.name, Group.id))
    with factory() as db:
        return [summary(group, user_id, count) for group, count in db.execute(query)]


def group_details(factory, user_id, group_id):
    with group_transaction(factory) as db:
        group = member_group(db, group_id, user_id)
        query = (select(User.id, User.username).join(GroupMembership)
                 .where(GroupMembership.group_id == group_id).order_by(User.username))
        members = [{"user_id": uid, "username": name} for uid, name in db.execute(query)]
        return {
            **summary(group, user_id, len(members)),
            "created_at": iso(group.created_at), "invite_code": group.invite_code,
            "owner_id": group.owner_id, "members": members,
        }


def group_leaderboard(factory, user_id, group_id, now):
    with group_transaction(factory) as db:
        member_group(db, group_id, user_id)
        members = select(GroupMembership.user_id).where(GroupMembership.group_id == group_id)
        weekly = weekly_standings(db, user_id, now, members)
        # Join only eligible results, retaining members with no personal best.
        best = (select(Workout.user_id, func.max(Workout.rep_count).label("reps"))
                .join(WorkoutSession, Workout.session_id == WorkoutSession.id)
                .where(Workout.user_id.in_(members), Workout.mode == "max_set",
                       Workout.rep_count > 0, WorkoutSession.status == "completed")
                .group_by(Workout.user_id).subquery())
        query = (select(User.id, User.username, best.c.reps)
                 .outerjoin(best, best.c.user_id == User.id)
                 .where(User.id.in_(members))
                 .order_by(best.c.reps.desc(), User.username, User.id))
        return {"weekly": weekly, "max_set": ranked_entries(db.execute(query), user_id, "rep_count")}


def leave_group(factory, user_id, group_id):
    with group_transaction(factory, write=True) as db:
        group = member_group(db, group_id, user_id)
        if group.owner_id == user_id:
            raise HTTPException(409, "Owners must delete their group to leave it.")
        db.execute(delete(GroupMembership).where(
            GroupMembership.group_id == group_id, GroupMembership.user_id == user_id))
    return {"status": "left"}


def delete_group(factory, user_id, group_id):
    with group_transaction(factory, write=True) as db:
        group = member_group(db, group_id, user_id)
        if group.owner_id != user_id:
            raise HTTPException(403, "Only the owner can delete this group.")
        db.delete(group)  # Foreign-key cascade removes only this group's memberships.
    return {"status": "deleted"}
