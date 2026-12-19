"""Read-only workout summaries and Taiwan-week XP rankings.

Only completed workouts and persisted XP transactions contribute to public
statistics. SQLite stores UTC datetimes as naive values, so query boundaries
are normalized to UTC before comparison.
"""

from collections.abc import Iterable
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from backend.database import User, Workout, WorkoutSession, XPTransaction
from backend.workouts import iso, personal_bests, result_payload


TAIPEI = ZoneInfo("Asia/Taipei")
UTC = timezone.utc


def taiwan_date(timestamp: datetime) -> date:
    """SQLite returns stored UTC timestamps without an offset."""
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    return timestamp.astimezone(TAIPEI).date()


def activity_streak(completions: Iterable[datetime], now_utc: datetime) -> dict:
    """Count consecutive active dates, allowing today to remain unfinished."""
    today = taiwan_date(now_utc)
    active = {taiwan_date(completed_at) for completed_at in completions}
    one_day = timedelta(days=1)
    cursor = today if today in active else today - one_day
    streak = 0
    while cursor in active:
        streak += 1
        cursor -= one_day

    recent = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
    return {
        "current_streak_days": streak,
        "active_today": today in active,
        "activity_days": [
            {"date": day.isoformat(), "active": day in active} for day in recent
        ],
    }


def taiwan_week_bounds(now_utc: datetime) -> tuple[datetime, datetime]:
    """Return inclusive Monday and exclusive next Monday, both in UTC."""
    local_today = taiwan_date(now_utc)
    monday = local_today - timedelta(days=local_today.weekday())
    start_local = datetime.combine(monday, time.min, TAIPEI)
    return start_local.astimezone(UTC), (start_local + timedelta(days=7)).astimezone(UTC)


def _saved_workouts(db, user_id: int, limit: int | None = None) -> list[dict]:
    statement = (select(Workout, WorkoutSession, XPTransaction)
                 .join(WorkoutSession, WorkoutSession.id == Workout.session_id)
                 .join(XPTransaction, XPTransaction.workout_id == Workout.id)
                 .where(Workout.user_id == user_id)
                 .order_by(Workout.completed_at.desc(), Workout.id.desc()))
    if limit is not None:
        statement = statement.limit(limit)
    return [result_payload(session, workout, xp)
            for workout, session, xp in db.execute(statement).all()]


def workout_history(session_factory, user_id: int) -> list[dict]:
    with session_factory() as db:
        return _saved_workouts(db, user_id)


def dashboard(session_factory, user: User, now_utc: datetime) -> dict:
    week_start, week_end = taiwan_week_bounds(now_utc)
    with session_factory() as db:
        lifetime_xp = db.scalar(select(func.coalesce(func.sum(XPTransaction.amount), 0))
                                .where(XPTransaction.user_id == user.id))
        weekly_xp = db.scalar(select(func.coalesce(func.sum(XPTransaction.amount), 0))
                              .where(XPTransaction.user_id == user.id,
                                     XPTransaction.created_at >= week_start,
                                     XPTransaction.created_at < week_end))
        totals = dict(db.execute(
            select(Workout.exercise_type, func.sum(Workout.rep_count))
            .where(Workout.user_id == user.id).group_by(Workout.exercise_type)
        ).all())
        records = {row.exercise_type: row.reps for row in db.execute(
            personal_bests().where(Workout.user_id == user.id)
        )}
        completions = db.scalars(
            select(Workout.completed_at)
            .join(WorkoutSession, WorkoutSession.id == Workout.session_id)
            .where(Workout.user_id == user.id, Workout.rep_count > 0,
                   WorkoutSession.status == "completed")
        )
        return {
            **activity_streak(completions, now_utc),
            "username": user.username,
            "lifetime_xp": int(lifetime_xp),
            "weekly_xp": int(weekly_xp),
            "total_pushups": totals.get("pushup", 0),
            "total_squats": totals.get("squat", 0),
            "max_set_personal_best": records.get("pushup"),
            "squat_max_set_personal_best": records.get("squat"),
            "recent_workouts": _saved_workouts(db, user.id, limit=5),
            "week_start": iso(week_start),
            "week_end": iso(week_end),
            "timezone": "Asia/Taipei",
        }


def ranked_entries(rows, current_user_id: int, metric: str) -> list[dict]:
    """Rows arrive in descending score order. Ties share a rank, missing PBs have none."""
    entries = []
    previous = rank = None
    for position, (user_id, username, score) in enumerate(rows, start=1):
        if score != previous:
            rank = position if score is not None else None
            previous = score
        entries.append({
            "rank": rank, "user_id": user_id, "username": username,
            metric: score, "is_current_user": user_id == current_user_id,
        })
    return entries


def weekly_standings(db, current_user_id: int, now_utc: datetime, member_ids=None) -> dict:
    week_start, week_end = taiwan_week_bounds(now_utc)
    totals = (select(XPTransaction.user_id, func.sum(XPTransaction.amount).label("total"))
              .where(XPTransaction.created_at >= week_start, XPTransaction.created_at < week_end)
              .group_by(XPTransaction.user_id))
    if member_ids is not None:
        totals = totals.where(XPTransaction.user_id.in_(member_ids))
    weekly = totals.subquery()
    xp = func.coalesce(weekly.c.total, 0)
    query = (select(User.id, User.username, xp)
             .outerjoin(weekly, weekly.c.user_id == User.id)
             .order_by(xp.desc(), User.username, User.id))
    if member_ids is not None:
        query = query.where(User.id.in_(member_ids))
    entries = ranked_entries(db.execute(query), current_user_id, "weekly_xp")
    return {
        "period": "weekly",
        "week_start": iso(week_start),
        "week_end": iso(week_end),
        "timezone": "Asia/Taipei",
        "current_user_rank": next((e["rank"] for e in entries if e["is_current_user"]), None),
        "entries": entries,
    }


def weekly_leaderboard(session_factory, current_user_id: int, now_utc: datetime) -> dict:
    with session_factory() as db:
        return weekly_standings(db, current_user_id, now_utc)
