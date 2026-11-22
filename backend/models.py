from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_runs_status",
        ),
        CheckConstraint("mode IN ('single', 'multi')", name="ck_runs_mode"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    goal: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), server_default="queued")
    mode: Mapped[str | None] = mapped_column(String(8))
    current_stage: Mapped[str | None] = mapped_column(String(64))
    result: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Subtask(Base):
    __tablename__ = "subtasks"
    __table_args__ = (
        UniqueConstraint("run_id", "id", name="uq_subtasks_run_id_id"),
        CheckConstraint("jsonb_typeof(brief) = 'object'", name="ck_subtasks_brief_object"),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_subtasks_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    brief: Mapped[dict[str, object]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), server_default="queued")
    result: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    branch_name: Mapped[str | None] = mapped_column(Text)
    commit_sha: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SubtaskDependency(Base):
    __tablename__ = "subtask_dependencies"
    __table_args__ = (
        ForeignKeyConstraint(
            ["run_id", "subtask_id"],
            ["subtasks.run_id", "subtasks.id"],
            name="fk_subtask_dependencies_subtask",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["run_id", "depends_on_subtask_id"],
            ["subtasks.run_id", "subtasks.id"],
            name="fk_subtask_dependencies_prerequisite",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "subtask_id <> depends_on_subtask_id",
            name="ck_subtask_dependencies_no_self",
        ),
        Index("ix_subtask_dependencies_prerequisite", "depends_on_subtask_id"),
    )

    run_id: Mapped[UUID]
    subtask_id: Mapped[UUID] = mapped_column(primary_key=True)
    depends_on_subtask_id: Mapped[UUID] = mapped_column(primary_key=True)


class SubtaskAttempt(Base):
    __tablename__ = "subtask_attempts"
    __table_args__ = (
        UniqueConstraint("subtask_id", "attempt_no", name="uq_subtask_attempts_number"),
        CheckConstraint("attempt_no > 0", name="ck_subtask_attempts_number"),
        CheckConstraint("tier IN ('small', 'medium', 'large')", name="ck_subtask_attempts_tier"),
        CheckConstraint(
            "status IN ('running', 'succeeded', 'failed', 'cancelled')",
            name="ck_subtask_attempts_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    subtask_id: Mapped[UUID] = mapped_column(ForeignKey("subtasks.id", ondelete="CASCADE"))
    attempt_no: Mapped[int]
    tier: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16), server_default="running")
    evaluation: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
