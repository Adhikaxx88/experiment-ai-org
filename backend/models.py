from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("name", name="uq_projects_name"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(Text)
    repo_path: Mapped[str | None] = mapped_column(Text)
    default_branch: Mapped[str] = mapped_column(String(64), server_default="main")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        UniqueConstraint("project_id", "id", name="uq_runs_project_run"),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled', "
            "'waiting_approval', 'stopping', 'needs_review')",
            name="ck_runs_status",
        ),
        CheckConstraint("mode IN ('single', 'multi')", name="ck_runs_mode"),
        Index("ix_runs_project_id", "project_id"),
        Index("ix_runs_parent_run_id", "parent_run_id"),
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
    project_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("projects.id", name="fk_runs_project", ondelete="NO ACTION")
    )
    parent_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("runs.id", name="fk_runs_parent_run", ondelete="SET NULL")
    )
    parent_subtask_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("subtasks.id", name="fk_runs_parent_subtask", ondelete="SET NULL", use_alter=True)
    )
    langsmith_trace_id: Mapped[str | None] = mapped_column(Text)
    total_input_tokens: Mapped[int | None] = mapped_column(BigInteger)
    total_output_tokens: Mapped[int | None] = mapped_column(BigInteger)
    total_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    output_shown_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    output_merged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    output_kb_saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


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
    model: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int | None] = mapped_column(BigInteger)
    output_tokens: Mapped[int | None] = mapped_column(BigInteger)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    langsmith_run_id: Mapped[str | None] = mapped_column(Text)


class MergeBatch(Base):
    __tablename__ = "merge_batches"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'testing', 'passed', 'failed', 'split')",
            name="ck_merge_batches_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", name="fk_merge_batches_project", ondelete="NO ACTION")
    )
    parent_batch_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("merge_batches.id", name="fk_merge_batches_parent", ondelete="NO ACTION")
    )
    status: Mapped[str] = mapped_column(String(16), server_default="queued")
    test_result: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MergeBatchItem(Base):
    __tablename__ = "merge_batch_items"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'merged', 'broken')",
            name="ck_merge_batch_items_status",
        ),
        Index("ix_merge_batch_items_subtask_id", "subtask_id"),
    )

    batch_id: Mapped[UUID] = mapped_column(
        ForeignKey("merge_batches.id", name="fk_merge_batch_items_batch", ondelete="CASCADE"),
        primary_key=True,
    )
    subtask_id: Mapped[UUID] = mapped_column(
        ForeignKey("subtasks.id", name="fk_merge_batch_items_subtask", ondelete="CASCADE"),
        primary_key=True,
    )
    position: Mapped[int]
    status: Mapped[str] = mapped_column(String(16), server_default="queued")
