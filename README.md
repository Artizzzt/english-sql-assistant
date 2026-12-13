# English-to-SQL Assistant

A beginner-friendly, portfolio-ready Python project that translates natural-language English questions into parameterized, read-only SQLite queries—available via both an interactive CLI and a FastAPI web interface.

This project supports **optional Gemini AI translation** (`src/ai_translator.py`) using structured Pydantic query plans (`google-genai`), while keeping a deterministic **rule-based translator** (`src/translator.py`) as the automatic fallback whenever `GEMINI_API_KEY` is unset or an AI call fails.

**Live Demo:** https://english-sql-assistant.onrender.com (Health check: https://english-sql-assistant.onrender.com/health)

![English-to-SQL Assistant UI](assets/ui-screenshot.png)

---

## Features

- **Optional Gemini AI translation (`QueryPlan`)**: asks Gemini (`gemini-3.5-flash-lite` by default) for a structured Pydantic query plan—never raw SQL—validates tables, columns, joins, operators, and values in Python, and compiles fixed parameterized SQLite queries (`?` placeholders)
- **Automatic rule-based fallback**: runs cleanly with zero AI keys configured, and falls back to `translate_rule_based()` if `GEMINI_API_KEY` is missing or the Gemini request fails
- **Read-only safety**: blocks `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `REPLACE`, and `TRUNCATE` requests before calling AI or SQLite
- **Interactive CLI** (`src/cli.py`) and **FastAPI web UI + REST API** (`src/api.py`, `static/index.html`)
- **Fixed API row cap (`MAX_ROWS = 50`)** with `truncated` indicator to prevent oversized responses
- **Isolated `unittest` test suite** covering rule-based translation, mocked Gemini query plans, and FastAPI endpoints

---

## Project Structure

```text
english-sql-assistant/
├── assets/
│   └── ui-screenshot.png      # Screenshot of the web UI
├── data/
│   └── university.db          # Auto-generated SQLite DB (git-ignored)
├── sql/
│   ├── schema.sql             # Table definitions, primary keys, foreign keys, CHECK constraints
│   └── seed.sql               # Sample rows for departments, students, courses, and enrollments
├── src/
│   ├── __init__.py
│   ├── ai_translator.py       # Optional Gemini QueryPlan validator & parameterized SQL builder
│   ├── api.py                 # FastAPI app (/, /health, /schema, /query)
│   ├── cli.py                 # Interactive terminal assistant
│   ├── db.py                  # SQLite connection (PRAGMA foreign_keys = ON) & idempotent init
│   └── translator.py          # Translator entry point (Gemini with rule-based fallback)
├── static/
│   └── index.html             # Single-page web UI
├── tests/
│   ├── __init__.py
│   ├── test_ai_translator.py  # Mocked Gemini QueryPlan & schema-validation tests
│   ├── test_api.py            # FastAPI TestClient endpoint tests (uses temporary DB)
│   └── test_translator.py     # Rule-based translator & edge-case tests
├── .env.example               # Environment variable template (GEMINI_API_KEY, GEMINI_MODEL)
├── .gitignore
├── main.py                    # Initializes data/university.db and prints row counts
├── README.md
├── render.yaml                # Render Blueprint deployment configuration
├── requirements-dev.txt       # Runtime + test dependencies (adds httpx2)
└── requirements.txt           # Runtime dependencies (fastapi, uvicorn, google-genai)
```

---

## Database Schema & Fresh-Clone Recreation

`data/university.db` is excluded from Git so every clone starts clean. On a fresh clone, the database is recreated automatically from two SQL files:

1. **`sql/schema.sql`** creates four tables using `CREATE TABLE IF NOT EXISTS`:
   - `departments`: `dept_id` (PK), `dept_name` (unique), `building`
   - `students`: `student_id` (PK), `name`, `email` (unique), `year` (`1`–`4`), `gpa` (`0.0`–`4.0`), `dept_id` (FK -> `departments.dept_id`)
   - `courses`: `course_id` (PK), `course_code` (unique), `title`, `credits` (`> 0`), `dept_id` (FK -> `departments.dept_id`)
   - `enrollments`: `enrollment_id` (PK), `student_id` (FK -> `students.student_id`), `course_id` (FK -> `courses.course_id`), `semester`, `grade` (nullable, `0.0`–`100.0`), unique `(student_id, course_id, semester)`
2. **`sql/seed.sql`** loads sample records (3 departments, 6 students, 5 courses, 10 enrollments) using explicit primary keys and `INSERT OR IGNORE`.

Calling `init_db()` (via `python main.py` or automatically when the FastAPI app starts) creates the `data/` folder if missing, enables `PRAGMA foreign_keys = ON` on every connection, and runs `schema.sql` then `seed.sql` safely without duplicating rows on repeat runs.

---

## Setup Instructions (Windows)

```powershell
# 1. Clone the repository and enter the folder
git clone https://github.com/Artizzzt/english-sql-assistant.git
cd english-sql-assistant

# 2. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install dependencies (use requirements-dev.txt if you also want to run API tests)
python -m pip install -r requirements-dev.txt

# 4. Initialize the SQLite database (optional if starting the API, required for CLI)
python main.py
```

### Optional: Enabling Gemini AI Translation Locally

Gemini is **optional**—if `GEMINI_API_KEY` is not set, the app automatically uses the rule-based translator. To enable AI translation locally:

```powershell
# Copy the template (never commit .env; it is ignored by .gitignore)
Copy-Item .env.example .env
```

Open `.env` and set your key (and optionally override `GEMINI_MODEL`, which defaults to `gemini-3.5-flash-lite`):

```text
GEMINI_API_KEY=your_actual_key_here
# GEMINI_MODEL=gemini-3.5-flash-lite
```

The server loads `.env` automatically and never exposes `GEMINI_API_KEY` to the frontend. If the AI call fails or the key is blank, `translate()` falls back to the rule-based translator.

---

## Running the Project

### Option A: Interactive CLI

The CLI uses only Python's standard library (after `python main.py` initializes `data/university.db`):

```powershell
python -m src.cli
```

Available CLI commands: `help`, `exit` (or `quit`).

### Option B: FastAPI Web UI & API

```powershell
python -m uvicorn src.api:app --reload
```

Then open:
- **Web UI**: `http://127.0.0.1:8000/`
- **Interactive API Docs (Swagger)**: `http://127.0.0.1:8000/docs`

---

## Deploying to Render

Live deployment: https://english-sql-assistant.onrender.com

This repository includes a `render.yaml` Blueprint for a Python web service.

1. Sign in to Render and create a new Blueprint instance from this GitHub repository.
2. Select the `main` branch and review the service settings from `render.yaml`.
3. *(Optional AI)* Open your service’s **Environment** page in Render, add `GEMINI_API_KEY` (keep the key out of Git and `render.yaml`), then save and deploy. Without `GEMINI_API_KEY`, Render runs the rule-based fallback automatically.
4. Deploy, then check the generated `onrender.com` URL and its `/health` endpoint.

The service uses the free plan, which may spin down after inactivity and take longer to respond to the first request. Render's filesystem is ephemeral, so the SQLite database is recreated from `sql/schema.sql` and `sql/seed.sql` on startup. This is suitable for the current sample-data, read-only demo. Use a persistent database before adding user data or write features.

## Supported Example Questions

Always supported (rule-based fallback, no API key required):
- `show all students`
- `show students with GPA above 3.5`
- `show students with GPA below 3.0`
- `show students in Information Technology`
- `show courses in Computer Science`
- `how many students per department`
- `show average GPA per department`

Additional queries supported when `GEMINI_API_KEY` is configured (over `departments`, `students`, `courses`, and `enrollments`):
- `show students who took CS204`
- `average grade per course`

---

## API Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/` | Serves the single-page web UI (`static/index.html`). |
| `GET` | `/health` | Health check returning `{"status": "ok"}`. |
| `GET` | `/schema` | Inspects `PRAGMA table_info(...)` for all tables and returns column metadata (`name`, `type`, `nullable`, `primary_key`). |
| `POST` | `/query` | Accepts `{"question": "..."}`, runs `translate()`, and returns HTTP `200` with `supported`, `sql`, `params`, `columns`, `rows` (capped at `MAX_ROWS = 50`), `limit`, and `truncated`—or HTTP `400` with `{"supported": false, "error": "..."}` without querying SQLite. |

Example PowerShell check:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/query `
  -ContentType "application/json" `
  -Body '{"question": "show students with GPA above 3.5"}'
```

---

## Running Tests

Run the full `unittest` suite (translator rules + FastAPI endpoint tests using an isolated temporary database):

```powershell
python -m unittest discover -s tests -v
```

---

## Current Limitations

- **Fallback scope without AI**: When `GEMINI_API_KEY` is unset (or if the AI call fails), only the seven rule-based patterns listed above are supported; unrecognized or multi-filter queries return an error instead of guessing.
- **Structured query-plan scope**: Even with Gemini enabled, queries are restricted to read-only `SELECT`, `COUNT`, and `AVG` plans across the four schema tables (`departments`, `students`, `courses`, `enrollments`); subqueries, `OR` filters, `HAVING`, and write/DDL operations are not supported.
- **Read-only queries**: Write or DDL operations are always blocked before querying AI or SQLite.
- **Fixed row cap**: `/query` returns at most `50` rows (`MAX_ROWS = 50`) without pagination.
