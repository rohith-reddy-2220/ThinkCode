from datetime import datetime, timezone
from typing import Optional

from sqlmodel import SQLModel, Field, create_engine


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class TutorSession(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    language: str = "python"
    level: str = "beginner"
    code: str
    error_text: str = ""
    problem_context: str = ""
    diagnosis_json: str = ""      # the hidden Diagnosis, stored as JSON text
    hint_level: int = 1
    wrong_streak: int = 0
    started_at: datetime = Field(default_factory=now_utc)
    completed_at: Optional[datetime] = None


class DialogueTurn(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    session_id: int
    role: str                     # "tutor" or "student"
    text: str
    hint_level: int = 1
    evaluation: str = ""


class Attempt(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    session_id: int
    code: str
    output: str = ""
    resolved: bool = False
    timestamp: datetime = Field(default_factory=now_utc)


engine = create_engine("sqlite:///thinkcode.db")
SQLModel.metadata.create_all(engine)