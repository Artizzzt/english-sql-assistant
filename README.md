# English-to-SQL Assistant

A beginner-friendly, portfolio-ready Python project that translates natural-language English questions into parameterized, read-only SQLite queries—available via both an interactive CLI and a FastAPI web interface.

This version uses a deterministic, rule-based translator (`src/translator.py`) designed so an AI/LLM backend can be swapped in behind the same `translate()` interface later.

**Live Demo:** https://english-sql-assistant.onrender.com (Health check: https://english-sql-assistant.onrender.com/health)

![English-to-SQL Assistant UI](assets/ui-screenshot.png)

---

## Features

- **Rule-based English-to-SQL translation** with parameterized SQLite queries (`?` placeholders)
- **Read-only safety**: blocks `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `REPLACE`, and `TRUNCATE` requests
- **Interactive CLI** (`src/cli.py`) and **FastAPI web UI + REST API** (`src/api.py`, `static/index.html`)
- **Fixed API row cap (`MAX_ROWS = 50`)** with `truncated` indicator to prevent oversized responses
- **Isolated `unittest` test suite** covering translator rules and FastAPI endpoints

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
│   ├── api.py                 # FastAPI app (/, /health, /schema, /query)
│   ├── cli.py                 # Interactive terminal assistant
│   ├── db.py                  # SQLite connection (PRAGMA foreign_keys = ON) & idempotent init
│   └── translator.py          # Rule-based English-to-SQL translator
├── static/
│   └── index.html             # Single-page web UI
├── tests/
│   ├── __init__.py
│   ├── test_api.py            # FastAPI TestClient endpoint tests (uses temporary DB)
│   └── test_translator.py     # Translator rule & edge-case tests
├── .env.example               # Environment variable template (none needed yet)
├── .gitignore
├── main.py                    # Initializes data/university.db and prints row counts
├── README.md
├── requirements-dev.txt       # Runtime + test dependencies (adds httpx2)
└── requirements.txt           # Runtime dependencies (fastapi, uvicorn)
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
3. Deploy, then check the generated `onrender.com` URL and its `/health` endpoint.

The service uses the free plan, which may spin down after inactivity and take longer to respond to the first request. Render's filesystem is ephemeral, so the SQLite database is recreated from `sql/schema.sql` and `sql/seed.sql` on startup. This is suitable for the current sample-data, read-only demo. Use a persistent database before adding user data or write features.

## Supported Example Questions

- `show all students`
- `show students with GPA above 3.5`
- `show students with GPA below 3.0`
- `show students in Information Technology`
- `show courses in Computer Science`
- `how many students per department`
- `show average GPA per department`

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

- **Rule-based matching only**: Only the seven question patterns listed above (and simple phrasing variants) are supported; unrecognized or multi-filter queries return an error instead of guessing.
- **No `enrollments` query rules yet**: The `enrollments` table and sample rows exist in SQLite for schema completeness and future expansion, but no translator rules target `enrollments` yet.
- **Read-only queries**: Write or DDL operations are blocked.
- **Fixed row cap**: `/query` returns at most `50` rows (`MAX_ROWS = 50`) without pagination.
- **No AI/LLM integration yet**: Adding an LLM translator later requires replacing or extending `translate()` in `src/translator.py`.
