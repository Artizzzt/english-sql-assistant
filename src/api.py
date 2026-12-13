"""FastAPI web API for the rule-based English-to-SQL assistant."""

from contextlib import asynccontextmanager
import sqlite3
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from src.db import BASE_DIR, TABLES, get_connection, init_db
from src.translator import translate

MAX_ROWS = 50
INDEX_PATH = BASE_DIR / "static" / "index.html"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure the SQLite database exists and is seeded on app startup."""
    init_db()
    yield


app = FastAPI(
    title="English-to-SQL Assistant API",
    description="Rule-based English-to-SQL assistant backed by SQLite.",
    lifespan=lifespan,
)


class QueryRequest(BaseModel):
    """Request body for translating and running a natural-language question."""

    question: str


@app.get("/")
def serve_home() -> FileResponse:
    """Serve the web interface for asking English-to-SQL questions."""
    return FileResponse(INDEX_PATH)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Confirm the API service is running."""
    return {"status": "ok"}


@app.get("/schema")
def get_schema() -> dict[str, Any]:
    """Describe the available SQLite tables and their columns."""
    conn = get_connection()
    try:
        tables: dict[str, list[dict[str, Any]]] = {}
        for table in TABLES:
            rows = conn.execute(f"PRAGMA table_info({table});").fetchall()
            tables[table] = [
                {
                    "name": row["name"],
                    "type": row["type"],
                    "nullable": not bool(row["notnull"]),
                    "primary_key": bool(row["pk"]),
                }
                for row in rows
            ]
        return {"tables": tables}
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {exc}") from exc
    finally:
        conn.close()


@app.post("/query")
def run_query(payload: QueryRequest) -> Any:
    """Translate an English question and execute it if supported."""
    result = translate(payload.question)
    if not result.is_supported:
        return JSONResponse(
            status_code=400,
            content={"supported": False, "error": result.error},
        )

    conn = get_connection()
    try:
        cursor = conn.execute(result.sql, result.params)
        columns = [desc[0] for desc in cursor.description] if cursor.description else []
        fetched = cursor.fetchmany(MAX_ROWS + 1)
        truncated = len(fetched) > MAX_ROWS
        rows = [dict(row) for row in fetched[:MAX_ROWS]]
        return {
            "supported": True,
            "sql": result.sql,
            "params": list(result.params),
            "columns": columns,
            "rows": rows,
            "limit": MAX_ROWS,
            "truncated": truncated,
        }
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {exc}") from exc
    finally:
        conn.close()
