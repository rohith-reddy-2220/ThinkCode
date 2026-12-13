# ThinkCode: Socratic Debugging Tutor

An AI agent that helps students debug Python code by asking guided questions and giving progressive hints, never the corrected code. Built for Syntax2Code Genesis2026 (Project 4).

## How it works

1. The student pastes code; it runs in a browser sandbox (Pyodide in a Web Worker).
2. The agent diagnoses the bug privately (category, concept, hidden reference fix).
3. The tutor asks one focused question or gives one hint. The hint level (1 to 4) rises only when the student asks for help or gets two replies in a row wrong.
4. A validator checks every tutor message before display and rejects it if it leaks the fix, uses code too early, asks several questions, or has the wrong level. Rejected messages are regenerated (up to 3 times), then a safe fallback question is used.
5. The student submits a revised attempt, which is run in the sandbox and reviewed against the original issue.
6. A session summary is built from logged facts only, with one practice exercise.

## Tech stack

- Frontend: HTML/JavaScript, Monaco Editor, Pyodide (CDN)
- Backend: FastAPI, Pydantic, SQLModel, SQLite
- AI: Google Gemini API (free tier), called only from the backend

## Setup

Requirements: Python 3.11+, internet access (editor and Python runtime load from a CDN).

```powershell
cd backend
python -m venv venv
venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt google-genai
```

Create `backend/.env`:

```
GEMINI_API_KEY=your-free-key-from-aistudio.google.com
MODEL=gemini-3.5-flash-lite
```

Run the backend:

```powershell
python -m uvicorn main:app --reload
```

Run the frontend (second terminal):

```powershell
cd frontend
python -m http.server 3000
```

Open http://localhost:3000

## Tests

```powershell
cd backend
python -m pytest
```

10 tests cover the validator (leak detection, double questions, early code blocks, level mismatch) and the hint controller.

## Environment variables

| Name | Purpose |
|---|---|
| GEMINI_API_KEY | Gemini API key, kept on the server only |
| MODEL | Gemini model name |

## Estimated operating cost

$0. Free Gemini tier, SQLite, in-browser code execution, free hosting.

## Known limitations

- Python and JavaScript run in the browser sandbox. Java and C use tutor-only mode: the student runs the code in their own IDE and pastes the error or output. Running compilers would need a server-side sandbox, which breaks the zero-cost and no-server-execution rules.
- The free Gemini tier has a small daily request limit per model; each student reply uses 2 to 4 requests. If it is exceeded the app shows a rate limit message.
- The leak check compares normalized lines of the hidden fix, so a very different phrasing of the fix is not caught.
- No user login in the MVP; sessions are anonymous.
- The code sandbox has a 5 second time limit and no network access.
- Needs internet for the CDN-hosted editor and Python runtime.

## Human oversight and safety

The tutor never sends external messages. Student code runs only in the browser, never on the server. API keys are server-side and excluded from Git.
## Architecture

```mermaid
flowchart LR
  subgraph Browser["Browser (student's machine)"]
    UI["Monaco editor + chat UI"]
    SBX["Pyodide sandbox<br/>Web Worker, 5 s limit, no network"]
  end

  subgraph Backend["Backend (FastAPI, localhost:8000)"]
    API["API endpoints<br/>/sessions /reply /attempt /summary"]
    SCH["Pydantic schema checks"]
    VAL["Hint controller + validator<br/>plain Python, no LLM"]
  end

  DB[("SQLite<br/>TutorSession, DialogueTurn, Attempt")]
  LLM["Gemini API<br/>free tier, backend only"]

  UI -- "student code" --> SBX
  SBX -- "output / error" --> UI
  UI -- "HTTP / JSON" --> API
  API -- "diagnose, hint, evaluate, summarise" --> LLM
  LLM -- "JSON output" --> SCH
  SCH -- "typed turn" --> VAL
  VAL -- "approved turn (or retry up to 3x, then fallback)" --> API
  API -- "save sessions, turns, attempts" --> DB
```

The validator rejects a leaked fix, an early code block, more than one question, and a wrong hint level. Student code never runs on the server.
## Data model

![ERD](docs/erd.png.png)