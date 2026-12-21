import json
import logging

import pytest

from core.settings import Settings
from observability.logging import StructuredFormatter, setup_logging, trace_id_var


def _record(exc_info=None):
    return logging.LogRecord("x", logging.INFO, __file__, 1, "msg", None, exc_info)


def test_formatter_outputs_json_with_exception():
    try:
        1 / 0
    except ZeroDivisionError:
        import sys

        rec = _record(exc_info=sys.exc_info())
    out = json.loads(StructuredFormatter().format(rec))
    assert out["event"] == "msg" and "ZeroDivisionError" in out["exception"]


def test_formatter_serializes_non_json_values():
    from datetime import datetime
    from uuid import uuid4

    rec = _record()
    rec.details = {"when": datetime.now(), "id": uuid4()}
    json.loads(StructuredFormatter().format(rec))  # must not raise


def test_setup_logging_rejects_invalid_level():
    with pytest.raises(ValueError):
        setup_logging("NOPE")


def test_log_level_defaults_by_env(monkeypatch):
    monkeypatch.delenv("LOG_LEVEL", raising=False)  # conftest sets LOG_LEVEL for the whole session
    assert Settings(_env_file=None, database_url="x", env="prod").log_level == "WARNING"
    assert Settings(_env_file=None, database_url="x", env="dev").log_level == "INFO"
    explicit = Settings(_env_file=None, database_url="x", env="prod", log_level="debug")
    assert explicit.log_level == "DEBUG"


async def test_trace_id_is_echoed_and_generated(client):
    r = await client.get("/healthz", headers={"x-trace-id": "abc123"})
    assert r.headers["x-trace-id"] == "abc123"
    r = await client.get("/healthz")
    assert len(r.headers["x-trace-id"]) == 32
    assert trace_id_var.get() is None  # the contextvar is reset after the request
