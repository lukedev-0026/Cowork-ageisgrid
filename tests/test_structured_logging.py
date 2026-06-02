import json

import pytest

from aegisgrid.observability.logging import LogSink, StructuredLogger


def test_records_carry_subsystem_level_tick_and_fields():
    sink = LogSink()
    logger = StructuredLogger("dispatch", sink)
    logger.info("unit assigned", tick=42, resource_id="RES-001")
    record = sink.records[0]
    assert record["subsystem"] == "dispatch"
    assert record["level"] == "info"
    assert record["tick"] == 42
    assert record["resource_id"] == "RES-001"


def test_bound_context_appears_on_every_record():
    sink = LogSink()
    logger = StructuredLogger("dispatch", sink).bind(correlation_id="INC-000007")
    logger.info("ranked candidates", tick=10, count=3)
    logger.warning("shortfall", tick=11, missing=1)
    assert all(r["correlation_id"] == "INC-000007" for r in sink.records)


def test_correlation_query_follows_one_incident():
    sink = LogSink()
    dispatch = StructuredLogger("dispatch", sink).bind(correlation_id="INC-A")
    hospital = StructuredLogger("hospital", sink).bind(correlation_id="INC-A")
    other = StructuredLogger("dispatch", sink).bind(correlation_id="INC-B")
    dispatch.info("assigned", tick=1)
    hospital.info("admitted", tick=9)
    other.info("assigned", tick=2)
    trail = sink.by_correlation("INC-A")
    assert [r["subsystem"] for r in trail] == ["dispatch", "hospital"]


def test_bind_does_not_mutate_parent():
    sink = LogSink()
    parent = StructuredLogger("dispatch", sink)
    parent.bind(correlation_id="INC-X")
    parent.info("no context", tick=1)
    assert "correlation_id" not in sink.records[0]


def test_unknown_level_rejected():
    logger = StructuredLogger("dispatch", LogSink())
    with pytest.raises(ValueError):
        logger.log("fatal", "boom", tick=1)


def test_non_serializable_fields_fail_fast():
    logger = StructuredLogger("dispatch", LogSink())
    with pytest.raises(TypeError):
        logger.info("bad", tick=1, payload=object())


def test_file_mirroring_writes_jsonl(tmp_path):
    path = tmp_path / "ops.jsonl"
    sink = LogSink(path)
    logger = StructuredLogger("recovery", sink)
    logger.error("checkpoint corrupt", tick=99, sequence=12)
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["message"] == "checkpoint corrupt"


def test_level_filtering():
    sink = LogSink()
    logger = StructuredLogger("dispatch", sink)
    logger.debug("d", tick=1)
    logger.error("e", tick=2)
    assert [r["message"] for r in sink.by_level("error")] == ["e"]
