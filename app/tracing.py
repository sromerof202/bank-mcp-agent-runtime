"""SQLite-backed structured trace logging for agent runs.

Each agent run has one trace row (question + final answer + validation) and
many tool-call rows (inputs, output summary, errors, retries, latency).
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from typing import Any, Iterator, Optional

from .settings import get_settings

_LOCK = threading.Lock()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(get_settings().trace_db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _LOCK, _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS traces (
                trace_id TEXT PRIMARY KEY,
                question TEXT NOT NULL,
                selected_tools TEXT NOT NULL,
                final_answer TEXT,
                validation TEXT,
                total_latency_ms REAL,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tool_calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trace_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                tool_input TEXT,
                output_summary TEXT,
                error TEXT,
                retry_count INTEGER DEFAULT 0,
                latency_ms REAL,
                created_at REAL NOT NULL,
                FOREIGN KEY (trace_id) REFERENCES traces(trace_id)
            );
            """
        )


class Trace:
    """Collects events for a single agent run and persists them."""

    def __init__(self, question: str) -> None:
        self.trace_id = uuid.uuid4().hex
        self.question = question
        self.selected_tools: list[str] = []
        self.tool_calls: list[dict[str, Any]] = []
        self._start = time.perf_counter()
        self.final_answer: Optional[str] = None
        self.validation: Optional[dict[str, Any]] = None

    def record_tool_call(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
        output_summary: str,
        error: Optional[str],
        retry_count: int,
        latency_ms: float,
    ) -> None:
        if tool_name not in self.selected_tools:
            self.selected_tools.append(tool_name)
        self.tool_calls.append(
            {
                "tool_name": tool_name,
                "tool_input": tool_input,
                "output_summary": output_summary,
                "error": error,
                "retry_count": retry_count,
                "latency_ms": latency_ms,
            }
        )

    def finish(self, final_answer: str, validation: dict[str, Any]) -> None:
        self.final_answer = final_answer
        self.validation = validation
        total_latency_ms = (time.perf_counter() - self._start) * 1000
        now = time.time()
        with _LOCK, _connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO traces VALUES (?,?,?,?,?,?,?)",
                (
                    self.trace_id,
                    self.question,
                    json.dumps(self.selected_tools),
                    final_answer,
                    json.dumps(validation),
                    total_latency_ms,
                    now,
                ),
            )
            for c in self.tool_calls:
                conn.execute(
                    "INSERT INTO tool_calls "
                    "(trace_id, tool_name, tool_input, output_summary, error, "
                    "retry_count, latency_ms, created_at) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        self.trace_id,
                        c["tool_name"],
                        json.dumps(c["tool_input"]),
                        c["output_summary"],
                        c["error"],
                        c["retry_count"],
                        c["latency_ms"],
                        now,
                    ),
                )


@contextmanager
def timed_tool(
    trace: Trace, tool_name: str, tool_input: dict[str, Any]
) -> Iterator[dict[str, Any]]:
    """Context manager that times a tool call and records it on the trace.

    Yields a mutable dict; set ``ctx['summary']``, ``ctx['error']`` and
    ``ctx['retry_count']`` inside the block.
    """
    ctx: dict[str, Any] = {"summary": "", "error": None, "retry_count": 0}
    start = time.perf_counter()
    try:
        yield ctx
    finally:
        latency_ms = (time.perf_counter() - start) * 1000
        trace.record_tool_call(
            tool_name=tool_name,
            tool_input=tool_input,
            output_summary=str(ctx.get("summary", ""))[:2000],
            error=ctx.get("error"),
            retry_count=int(ctx.get("retry_count", 0)),
            latency_ms=latency_ms,
        )


def get_trace(trace_id: str) -> Optional[dict[str, Any]]:
    with _LOCK, _connect() as conn:
        row = conn.execute(
            "SELECT * FROM traces WHERE trace_id = ?", (trace_id,)
        ).fetchone()
        if row is None:
            return None
        calls = conn.execute(
            "SELECT * FROM tool_calls WHERE trace_id = ? ORDER BY id", (trace_id,)
        ).fetchall()

    return {
        "trace_id": row["trace_id"],
        "question": row["question"],
        "selected_tools": json.loads(row["selected_tools"]),
        "total_latency_ms": row["total_latency_ms"],
        "final_answer": row["final_answer"],
        "validation": json.loads(row["validation"]) if row["validation"] else None,
        "tool_calls": [
            {
                "tool_name": c["tool_name"],
                "tool_input": json.loads(c["tool_input"]) if c["tool_input"] else {},
                "output_summary": c["output_summary"],
                "error": c["error"],
                "retry_count": c["retry_count"],
                "latency_ms": c["latency_ms"],
            }
            for c in calls
        ],
    }
