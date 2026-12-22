"""SQLAlchemy engine, session management, ORM models, and idempotent demo seeding."""

from datetime import datetime, timezone
from typing import Generator

from passlib.context import CryptContext
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

_seed_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class Base(DeclarativeBase):
    """Base class for SQLAlchemy ORM models."""


class User(Base):
    """Registered student or Exam Branch administrator."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    regd_no = Column(String(20), unique=True, index=True, nullable=True)
    email = Column(String(120), unique=True, index=True, nullable=True)
    full_name = Column(String(120), nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default="student")  # student | admin
    regulation = Column(String(16), nullable=True)  # R19 | R20 | R23 | R26 | R29+
    entry_type = Column(String(20), nullable=True)  # regular | lateral
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class Document(Base):
    """Metadata for ingested regulation books and Exam Branch circulars."""

    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    doc_id = Column(String(64), unique=True, index=True, nullable=False)
    title = Column(String(255), nullable=False)
    regulation = Column(String(16), index=True, nullable=False)
    doc_type = Column(String(32), nullable=False)  # regulation | circular
    filename = Column(String(255), nullable=False)
    chunk_count = Column(Integer, default=0, nullable=False)
    uploaded_by = Column(String(120), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class ChatSession(Base):
    """Conversation session belonging to a user."""

    __tablename__ = "chat_sessions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(255), nullable=False, default="Academic Query Session")
    regulation = Column(String(16), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class ChatMessage(Base):
    """Individual user or assistant message storing JSON citations and Two-Gate audit log."""

    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(
        Integer, ForeignKey("chat_sessions.id"), nullable=False, index=True
    )
    role = Column(String(20), nullable=False)  # user | assistant
    content = Column(Text, nullable=False)
    citations_json = Column(Text, nullable=True)
    audit_log_json = Column(Text, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class StaffQueryLog(Base):
    """Audit log of staff scoped queries (single, compare, as_student)."""

    __tablename__ = "staff_query_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    scope = Column(String(20), nullable=False)  # single | compare | as_student
    regulations = Column(Text, nullable=False, default="[]")  # JSON list
    as_student_regd_no = Column(String(20), nullable=True)
    question = Column(Text, nullable=False)
    clarification = Column(Boolean, default=False, nullable=False)
    blocked_count = Column(Integer, default=0, nullable=False)
    latency_ms = Column(Float, default=0.0, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class UserUpload(Base):
    """Private temporary student file upload scoped to a user and chat session."""

    __tablename__ = "user_uploads"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    session_id = Column(
        Integer, ForeignKey("chat_sessions.id"), nullable=False, index=True
    )
    filename = Column(String(255), nullable=False)
    file_type = Column(String(16), nullable=False)  # pdf | docx | txt
    file_path = Column(String(500), nullable=False)
    chunk_count = Column(Integer, default=0, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    expires_at = Column(DateTime(timezone=True), nullable=False)


class GeneratedArtifact(Base):
    """Expiring user-scoped generated PDF or PNG artifact."""

    __tablename__ = "generated_artifacts"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    artifact_type = Column(String(16), nullable=False)  # pdf | image
    file_path = Column(String(500), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    expires_at = Column(DateTime(timezone=True), nullable=False)


class MessageFeedback(Base):
    """Thumbs-up / thumbs-down feedback on assistant answers for analytics."""

    __tablename__ = "message_feedback"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    session_id = Column(Integer, nullable=True, index=True)
    question = Column(Text, nullable=False)
    answer_excerpt = Column(Text, nullable=True)
    rating = Column(String(10), nullable=False)  # up | down
    mode = Column(String(32), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class RegulationAuditLog(Base):
    """Audit trail when HOD/Admin corrects a student's regulation (readmission/transfer)."""

    __tablename__ = "regulation_audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    student_regd_no = Column(String(20), nullable=False, index=True)
    changed_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    changed_by_email = Column(String(255), nullable=False)
    old_regulation = Column(String(16), nullable=True)
    new_regulation = Column(String(16), nullable=False)
    reason = Column(Text, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


engine = create_engine(
    settings.DATABASE_URL,
    connect_args={"check_same_thread": False}
    if settings.DATABASE_URL.startswith("sqlite")
    else {},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def ensure_schema() -> None:
    """Safely create missing tables and add any missing columns without dropping data."""
    Base.metadata.create_all(bind=engine)
    if not settings.DATABASE_URL.startswith("sqlite"):
        return

    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            existing_cols = {
                row[1]
                for row in conn.execute(
                    text(f"PRAGMA table_info({table.name})")
                ).fetchall()
            }
            for col in table.columns:
                if col.name not in existing_cols:
                    col_type = col.type.compile(dialect=engine.dialect)
                    nullable_sql = "" if col.nullable else " DEFAULT ''"
                    conn.execute(
                        text(
                            f"ALTER TABLE {table.name} ADD COLUMN {col.name} {col_type}{nullable_sql}"
                        )
                    )


def init_db() -> None:
    """Create/migrate all SQLite tables safely."""
    ensure_schema()


def seed_demo_users(db: Session) -> None:
    """Idempotently seed the 3 demo accounts (23FE1A0542, 26FE1A0501, admin@college.edu)."""
    demo_students = [
        {
            "regd_no": "23FE1A0542",
            "full_name": "Aarav Sharma",
            "regulation": "R23",
            "entry_type": "regular",
            "password": "student123",
        },
        {
            "regd_no": "26FE1A0501",
            "full_name": "Diya Reddy",
            "regulation": "R26",
            "entry_type": "regular",
            "password": "student123",
        },
    ]

    for item in demo_students:
        if db.query(User).filter(User.regd_no == item["regd_no"]).first() is None:
            db.add(
                User(
                    regd_no=item["regd_no"],
                    email=None,
                    full_name=item["full_name"],
                    hashed_password=_seed_pwd_context.hash(item["password"]),
                    role="student",
                    regulation=item["regulation"],
                    entry_type=item["entry_type"],
                )
            )

    staff_accounts = [
        ("admin@college.edu", "Controller of Examinations", "admin", "admin123"),
        ("faculty@college.edu", "Dr. Meera Krishnan (Faculty)", "faculty", "faculty123"),
        ("hod.cse@college.edu", "Dr. Rajeshwar Rao (HOD CSE)", "hod", "hod123"),
    ]
    for email, full_name, role, password in staff_accounts:
        if db.query(User).filter(User.email == email).first() is None:
            db.add(
                User(
                    regd_no=None,
                    email=email,
                    full_name=full_name,
                    hashed_password=_seed_pwd_context.hash(password),
                    role=role,
                    regulation=None,
                    entry_type=None,
                )
            )

    db.commit()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
