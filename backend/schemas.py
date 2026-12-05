from pydantic import BaseModel, Field
from typing import Literal


class Diagnosis(BaseModel):
    """The tutor's private analysis of the student's bug. Never shown to the student."""
    issue_category: Literal["syntax", "runtime", "logic", "boundary", "indexing"]
    suspected_location: str
    concept: str
    explanation: str
    reference_fix: str  # hidden: used only by the validator to detect leaks
    confidence: float = Field(ge=0, le=1)


class Turn(BaseModel):
    """One tutor message: a question or a hint."""
    type: Literal["question", "hint"]
    text: str
    hint_level: int = Field(ge=1, le=4)


class Evaluation(BaseModel):
    """How well the student's reply shows understanding."""
    evaluation: Literal["understood", "partial", "off_track"]


class AttemptFeedback(BaseModel):
    """Feedback on the student's revised code."""
    resolved: bool
    feedback: str