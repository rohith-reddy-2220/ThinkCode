import json
import re
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlmodel import Session, select

from model import engine, TutorSession, DialogueTurn, Attempt
from schemas import Diagnosis, Turn, Evaluation, AttemptFeedback
from llm import ask_json
from tutor_logic import validate_turn, next_hint_level, update_streak

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

ALLOWED_LANGUAGES = {"python", "javascript", "java", "c"}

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
Any example or code you mention must use the student's programming language, which is given in the prompt.
Return ONLY JSON: {"type": "question" or "hint", "text": "...", "hint_level": N}"""

EVAL_SYS = """You judge a student's latest reply in a Socratic debugging session,
using the hidden diagnosis. Return ONLY JSON: {"evaluation": "understood" or "partial" or "off_track"}
- understood: the reply shows they grasp the actual cause of the bug
- partial: the reply is on the right track but incomplete
- off_track: the reply is wrong, irrelevant, or empty"""

FEEDBACK_SYS = """You review a student's revised code in a Socratic debugging session.
Compare the revised code and its observed output with the hidden diagnosis.
Do NOT write corrected code and do NOT quote the fix.
When resolved is false, never name the exact missing or wrong token or line. Describe the symptom only.
Say what improved and what is still wrong, in 2-3 sentences.
Return ONLY JSON: {"resolved": true or false, "feedback": "..."}"""

SUMMARY_SYS = """Write a short, honest session summary for a student, and ONE similar practice exercise
(a different problem on the same concept, not the same code).
Use ONLY the facts given. Do not claim mastery unless resolved is true.
Return ONLY JSON: {"summary": "...", "exercise": "..."}"""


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
    language: str = "python"
    error_text: str = ""
    problem_context: str = ""
    level: str = "beginner"


@app.post("/sessions")
def start(req: StartReq):
    if req.language not in ALLOWED_LANGUAGES:
        raise HTTPException(400, "unsupported language")
    with Session(engine) as db:
        s = TutorSession(**req.model_dump())
        diag = Diagnosis(
            **ask_json(
                DIAGNOSE_SYS,
                f"Language: {req.language}\nCode:\n{req.code}\n"
                f"Error: {req.error_text}\nContext: {req.problem_context}",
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


class AttemptReq(BaseModel):
    code: str
    output: str = ""


@app.post("/sessions/{sid}/attempt")
def attempt(sid: int, req: AttemptReq):
    with Session(engine) as db:
        s = db.get(TutorSession, sid)
        if not s:
            raise HTTPException(404, "session not found")
        try:
            fb = AttemptFeedback(
                **ask_json(
                    FEEDBACK_SYS,
                    f"Language: {s.language}\n"
                    f"Hidden diagnosis: {s.diagnosis_json}\n"
                    f"Original code:\n{s.code}\n"
                    f"Revised code:\n{req.code}\n"
                    f"Observed output:\n{req.output}",
                )
            )
        except Exception as e:
            print(f"[attempt] LLM/parse error: {type(e).__name__}: {str(e)[:300]}")
            raise HTTPException(502, "Could not review the attempt. Please try again.")

        # Safety net: feedback must never contain a line of the reference fix
        diag = Diagnosis(**json.loads(s.diagnosis_json))
        reason = validate_turn(
            Turn(type="hint", text=fb.feedback, hint_level=4), 4, diag.reference_fix
        )
        if reason is not None:
            fb.feedback = "Re-read the error and compare your change with what the code should do."

        db.add(Attempt(session_id=sid, code=req.code, output=req.output, resolved=fb.resolved))
        if fb.resolved:
            s.completed_at = datetime.now(timezone.utc)
            db.add(s)
        db.commit()
        return fb.model_dump()


@app.get("/sessions/{sid}/summary")
def summary(sid: int):
    with Session(engine) as db:
        s = db.get(TutorSession, sid)
        if not s:
            raise HTTPException(404, "session not found")
        attempts = db.exec(select(Attempt).where(Attempt.session_id == sid)).all()
        turns = db.exec(select(DialogueTurn).where(DialogueTurn.session_id == sid)).all()
        tutor_levels = [t.hint_level for t in turns if t.role == "tutor"]
        facts = {
            "concept": json.loads(s.diagnosis_json)["concept"],
            "attempts": len(attempts),
            "resolved": any(a.resolved for a in attempts),
            "max_hint_level": max(tutor_levels or [1]),
        }
        try:
            out = ask_json(SUMMARY_SYS, json.dumps(facts))
        except Exception as e:
            print(f"[summary] LLM/parse error: {type(e).__name__}: {str(e)[:300]}")
            out = {"summary": "Summary unavailable right now.", "exercise": ""}
        return {**facts, **out}


# ---- Run Java and C on the free Wandbox compiler service (never on our server) ----
WANDBOX = "https://wandbox.org/api"
_compilers = {}


def _pick_compiler(language):
    if language in _compilers:
        return _compilers[language]
    req = urllib.request.Request(WANDBOX + "/list.json", headers={"User-Agent": "ThinkCode"})
    with urllib.request.urlopen(req, timeout=20) as r:
        items = json.loads(r.read())
    want = {"c": "C", "java": "Java"}[language]
    names = [i["name"] for i in items if i.get("language") == want]
    stable = [n for n in names if "head" not in n]
    preferred = [n for n in stable if n.startswith("gcc")] or stable or names
    _compilers[language] = preferred[0]
    return _compilers[language]


class RunReq(BaseModel):
    language: str
    code: str


@app.post("/run")
def run_code(req: RunReq):
    if req.language not in ("c", "java"):
        raise HTTPException(400, "unsupported language")
    if len(req.code) > 20000:
        raise HTTPException(413, "code too long")

    code_to_run = req.code
    if req.language == "java":
        # Wandbox saves the file as prog.java, so a public class would be rejected
        code_to_run = re.sub(r"\bpublic\s+(class|interface|enum|record)\b", r"\1", code_to_run)

    d = None
    last_err = None
    for _ in range(3):
        try:
            payload = json.dumps(
                {"code": code_to_run, "compiler": _pick_compiler(req.language), "save": False}
            ).encode()
            r = urllib.request.Request(
                WANDBOX + "/compile.json",
                data=payload,
                method="POST",
                headers={"Content-Type": "application/json", "User-Agent": "ThinkCode"},
            )
            with urllib.request.urlopen(r, timeout=40) as resp:
                d = json.loads(resp.read())
            text = (d.get("program_error") or "") + (d.get("compiler_error") or "")
            if "OCI runtime error" in text or "Resource temporarily unavailable" in text:
                last_err = "sandbox busy"
                d = None
                time.sleep(2)
                continue
            break
        except Exception as e:
            last_err = f"{type(e).__name__}: {str(e)[:200]}"
            time.sleep(2)
    if d is None:
        print(f"[run] compiler service error: {last_err}")
        raise HTTPException(502, "compiler service unavailable")

    out = (d.get("program_output") or "") + (d.get("program_error") or "")
    if not out.strip():
        out = d.get("compiler_error") or d.get("compiler_message") or ""
    return {"output": out.strip()[:4000] or "(no output)"}


# Must stay LAST: serves the frontend from the same address as the API.
app.mount(
    "/",
    StaticFiles(directory=Path(__file__).resolve().parent.parent / "frontend", html=True),
    name="frontend",
)