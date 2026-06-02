"""Structured logging.

Investigations were taking hours because log lines were free text: you could
not follow one incident across dispatch, routing and hospital admission.
Every log record is now a JSON-safe dict with a level, a simulated tick, a
message and arbitrary fields; loggers can be bound to context (most
importantly ``correlation_id``, which carries the incident id across
subsystems) so the context appears on every record automatically.

Records carry simulation time, never wall-clock time, so logs from two runs
of the same seed are byte-identical.
"""

from __future__ import annotations

import json
from pathlib import Path

LEVELS = ("debug", "info", "warning", "error")


class LogSink:
    """Collects records in memory; optionally mirrors them to a JSONL file."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.records: list[dict] = []
        self._path = Path(path) if path is not None else None

    def emit(self, record: dict) -> None:
        self.records.append(record)
        if self._path is not None:
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, sort_keys=True) + "\n")

    def by_correlation(self, correlation_id: str) -> list[dict]:
        return [r for r in self.records if r.get("correlation_id") == correlation_id]

    def by_level(self, level: str) -> list[dict]:
        return [r for r in self.records if r["level"] == level]


class StructuredLogger:
    def __init__(self, subsystem: str, sink: LogSink, context: dict | None = None) -> None:
        if not subsystem:
            raise ValueError("logger needs a subsystem name")
        self._subsystem = subsystem
        self._sink = sink
        self._context = dict(context or {})

    def bind(self, **fields) -> "StructuredLogger":
        """Child logger whose records always include ``fields``."""
        merged = dict(self._context)
        merged.update(fields)
        return StructuredLogger(self._subsystem, self._sink, merged)

    def log(self, level: str, message: str, *, tick: int, **fields) -> dict:
        if level not in LEVELS:
            raise ValueError(f"unknown log level: {level}")
        record: dict = {
            "subsystem": self._subsystem,
            "level": level,
            "tick": tick,
            "message": message,
        }
        record.update(self._context)
        record.update(fields)
        json.dumps(record)  # fail fast on non-serializable fields
        self._sink.emit(record)
        return record

    def debug(self, message: str, *, tick: int, **fields) -> dict:
        return self.log("debug", message, tick=tick, **fields)

    def info(self, message: str, *, tick: int, **fields) -> dict:
        return self.log("info", message, tick=tick, **fields)

    def warning(self, message: str, *, tick: int, **fields) -> dict:
        return self.log("warning", message, tick=tick, **fields)

    def error(self, message: str, *, tick: int, **fields) -> dict:
        return self.log("error", message, tick=tick, **fields)
