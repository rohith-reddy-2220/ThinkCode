import json

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlmodel import Session, select

from model import engine, TutorSession, DialogueTurn
from schemas import Diagnosis, Turn, Evaluation
from llm import ask_json
from tutor_logic import validate_turn, next_hint_level, update_streak

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DIAGNOSE_SYS = """You are a debugging analyst for a Socratic programming tutor.
Analyze the student's code. Return ONLY JSON with these keys:
"issue_category": one of "syntax", "runtime", "logic", "boundary", "indexing"
"suspected_location": where the bug is
"concept": the programming concept involved
"explanation": a short explanation of the bug
"reference_fix": the corrected line(s) of code
"confidence": a number from 0 to 1
This output is hidden from the student."""

TUTOR_SYS = """You are a Socratic programming tutor. You are given a hidden diagnosis.
NEVER reveal corrected code or state the fix directly.
Ask ONE focused question or give ONE hint.
Hint levels: 1 = observation about the symptom, 2 = name the underlying concept,
3 = point to the specific line or behavior to examine,
4 = a worked micro-example on COMPLETELY DIFFERENT code (different variable names, different data, different task). Never reuse variable names, loops, or lines from the student's code or the diagnosis.
Match the requested level exactly. Adapt to the student's level.
Use at most ONE question mark. Do not use code fences unless the hint level is 4.
Return ONLY JSON: {"type": "question" or "hint", "text": "...", "hint_level": N}"""

EVAL_SYS = """You judge a student's latest reply in a Socratic debugging session,
using the hidden diagnosis. Return ONLY JSON: {"evaluation": "understood" or "partial" or "off_track"}
- understood: the reply shows they grasp the actual cause of the bug
- partial: the reply is on the right track but incomplete
- off_track: the reply is wrong, irrelevant, or empty"""


def history_text(db, sid):
    turns = db.exec(select(DialogueTurn).where(DialogueTurn.session_id == sid)).all()
    return "\n".join(f"{t.role}: {t.text}" for t in turns)


def generate_turn(s, db, level):
    """Ask the LLM for a tutor turn, validate it, retry up to 3 times."""
    diag = Diagnosis(**json.loads(s.diagnosis_json))
    prompt = (
        f"Student level: {s.level}\nLanguage: {s.language}\nCode:\n{s.code}\n"
        f"Error: {s.error_text}\nHidden diagnosis: {diag.model_dump_json()}\n"
        f"Conversation so far:\n{history_text(db, s.id)}\n"
        f"Required hint level: {level}\n"
        f'Return exactly: {{"type": "question" or "hint", "text": "...", "hint_level": {level}}}'
    )
    for attempt_no in range(3):
        try:
            turn = Turn(**ask_json(TUTOR_SYS, prompt))
        except Exception as e:
            print(f"[generate_turn] attempt {attempt_no + 1} LLM/parse error: {type(e).__name__}: {str(e)[:200]}")
            continue
        reason = validate_turn(turn, level, diag.reference_fix)
        if reason is None:
            return turn, "passed"
        print(f"[generate_turn] attempt {attempt_no + 1} rejected: {reason}")
        prompt += f"\n\nYour last answer was rejected: {reason}. Try again."
    fallback = Turn(
        type="question",
        hint_level=level,
        text="Walk me through what you expect this code to do, line by line.",
    )
    return fallback, "fallback"


class StartReq(BaseModel):
    code: str
    error_text: str = ""
    problem_context: str = ""
    level: str = "beginner"


@app.post("/sessions")
def start(req: StartReq):
    with Session(engine) as db:
        s = TutorSession(**req.model_dump())
        diag = Diagnosis(
            **ask_json(
                DIAGNOSE_SYS,
                f"Code:\n{req.code}\nError: {req.error_text}\nContext: {req.problem_context}",
            )
        )
        s.diagnosis_json = diag.model_dump_json()
        db.add(s)
        db.commit()
        db.refresh(s)
        turn, validation = generate_turn(s, db, 1)
        db.add(DialogueTurn(session_id=s.id, role="tutor", text=turn.text, hint_level=1))
        db.commit()
        return {
            "session_id": s.id,
            "turn": turn.model_dump(),
            "validation": validation,
            "diagnosis_visible_to_judges": {
                "category": diag.issue_category,
                "concept": diag.concept,
                "confidence": diag.confidence,
            },
        }


class ReplyReq(BaseModel):
    answer: str
    asked_help: bool = False


@app.post("/sessions/{sid}/reply")
def reply(sid: int, req: ReplyReq):
    with Session(engine) as db:
        s = db.get(TutorSession, sid)
        if not s:
            raise HTTPException(404, "session not found")

        # 1. Judge the student's answer
        try:
            ev = Evaluation(
                **ask_json(
                    EVAL_SYS,
                    f"Hidden diagnosis: {s.diagnosis_json}\n"
                    f"Conversation:\n{history_text(db, sid)}\n"
                    f"Student reply: {req.answer}",
                )
            )
            evaluation = ev.evaluation
        except Exception:
            evaluation = "partial"  # safe default if the LLM answer is malformed

        # 2. Save the student's message
        db.add(
            DialogueTurn(
                session_id=sid,
                role="student",
                text=req.answer,
                hint_level=s.hint_level,
                evaluation=evaluation,
            )
        )

        # 3. Update streak and hint level (plain code, not the LLM)
        s.wrong_streak = update_streak(s.wrong_streak, evaluation)
        s.hint_level = next_hint_level(s.hint_level, req.asked_help, s.wrong_streak)
        if s.wrong_streak >= 2:
            s.wrong_streak = 0
        db.add(s)
        db.commit()

        # 4. Generate and save the next tutor turn
        turn, validation = generate_turn(s, db, s.hint_level)
        db.add(
            DialogueTurn(
                session_id=sid, role="tutor", text=turn.text, hint_level=s.hint_level
            )
        )
        db.commit()
        return {
            "turn": turn.model_dump(),
            "evaluation": evaluation,
            "hint_level": s.hint_level,
            "validation": validation,
        }