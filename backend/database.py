"""SQLite schema and session factory. create_all only adds missing tables; it never drops data."""

from datetime import datetime, timezone
import os

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, create_engine, event, inspect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    department: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Group(Base):
    __tablename__ = "groups"
    # A stale group link must never point to a later group.
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    invite_code: Mapped[str] = mapped_column(String(16), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GroupMembership(Base):
    __tablename__ = "group_memberships"

    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LoginSession(Base):
    __tablename__ = "login_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WorkoutSession(Base):
    __tablename__ = "workout_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    exercise_type: Mapped[str] = mapped_column(
        String(20), CheckConstraint("exercise_type IN ('pushup', 'squat')"),
        default="pushup", server_default="pushup",
    )
    mode: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="active")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rep_count: Mapped[int] = mapped_column(Integer, default=0)
    tracking_status: Mapped[str] = mapped_column(String(20), default="waiting")


Index("uq_one_active_workout_per_user", WorkoutSession.user_id, unique=True,
      sqlite_where=WorkoutSession.status == "active")


class Workout(Base):
    __tablename__ = "workouts"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("workout_sessions.id"), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    exercise_type: Mapped[str] = mapped_column(String(20))
    mode: Mapped[str] = mapped_column(String(20))
    rep_count: Mapped[int] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    new_personal_best: Mapped[bool] = mapped_column(Boolean, default=False)


class XPTransaction(Base):
    __tablename__ = "xp_transactions"
    id: Mapped[int] = mapped_column(primary_key=True)
    workout_id: Mapped[int] = mapped_column(ForeignKey("workouts.id"), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    amount: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


def database_url():
    return os.environ.get("REPSCV_DATABASE_URL", "sqlite:///./repscv.db")


def make_database(url=None):
    url = url or database_url()
    engine = create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {})
    @event.listens_for(engine, "connect")
    def sqlite_options(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")
    return engine, sessionmaker(engine, expire_on_commit=False)


def initialize_schema(engine):
    """Upgrade pre-exercise SQLite files atomically, including both workout tables."""
    with engine.begin() as connection:
        # SQLite legacy mode does not automatically start transactions for DDL.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        Base.metadata.create_all(connection)
        inspector = inspect(connection)
        for table in ("workout_sessions", "workouts"):
            columns = {col["name"] for col in inspector.get_columns(table)}
            if "exercise_type" not in columns:
                connection.exec_driver_sql(
                    f"ALTER TABLE {table} ADD COLUMN exercise_type VARCHAR(20) "
                    "NOT NULL DEFAULT 'pushup' CHECK (exercise_type IN ('pushup', 'squat'))"
                )
            # Never silently rewrite a populated or ambiguous exercise identifier.
            invalid = connection.exec_driver_sql(
                f"SELECT 1 FROM {table} WHERE exercise_type IS NULL "
                "OR exercise_type NOT IN ('pushup', 'squat') LIMIT 1"
            ).first()
            if invalid:
                raise ValueError(f"Invalid exercise in {table}. Check the database before startup.")
        mismatch = connection.exec_driver_sql(
            "SELECT 1 FROM workouts w JOIN workout_sessions s ON w.session_id = s.id "
            "WHERE w.exercise_type != s.exercise_type LIMIT 1"
        ).first()
        if mismatch:
            raise ValueError("Workout and session exercises disagree. Check the database before startup.")
