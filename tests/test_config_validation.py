"""Regression tests for INC-2026-05-B: the zero-delay retry deploy.

A deployment shipped retry_schedule [0,0,0,0,0] - five immediate retries -
and recreated the February retry storm in miniature on a code path we had
already fixed. Configuration is now validated on construction and a bad
file produces one complete error report.
"""

import json

import pytest

from aegisgrid.core.config import ConfigError, PlatformConfig
from aegisgrid.worldgen.spec import DEV, NATIONAL


def test_defaults_are_valid():
    config = PlatformConfig()
    assert config.world_tier is DEV
    assert config.retry_schedule == (1, 2, 4, 8, 16)


def test_the_incident_config_is_rejected():
    with pytest.raises(ConfigError, match="no immediate retries"):
        PlatformConfig(retry_schedule=(0, 0, 0, 0, 0))


def test_empty_and_oversized_schedules_rejected():
    with pytest.raises(ConfigError, match="must not be empty"):
        PlatformConfig(retry_schedule=())
    with pytest.raises(ConfigError, match="at most 10"):
        PlatformConfig(retry_schedule=tuple([1] * 11))


def test_descending_schedule_rejected():
    with pytest.raises(ConfigError, match="non-decreasing"):
        PlatformConfig(retry_schedule=(8, 4, 2))


def test_worker_bounds():
    with pytest.raises(ConfigError):
        PlatformConfig(dispatch_workers=0)
    with pytest.raises(ConfigError):
        PlatformConfig(dispatch_workers=65)
    assert PlatformConfig(dispatch_workers=64).dispatch_workers == 64


def test_unknown_world_rejected():
    with pytest.raises(ConfigError, match="world must be one of"):
        PlatformConfig(world="moon_base")
    assert PlatformConfig(world="national").world_tier is NATIONAL


def test_all_violations_reported_together():
    with pytest.raises(ConfigError) as excinfo:
        PlatformConfig(
            world="moon_base",
            dispatch_workers=0,
            retry_schedule=(0,),
            histogram_window=1,
        )
    assert len(excinfo.value.problems) == 4


def test_from_json_roundtrip(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps({"seed": 7, "world": "integration", "retry_schedule": [1, 2, 4]}),
        encoding="utf-8",
    )
    config = PlatformConfig.from_json(path)
    assert config.seed == 7
    assert config.retry_schedule == (1, 2, 4)


def test_unknown_keys_rejected_loudly(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"retry_scheduel": [1, 2]}), encoding="utf-8")
    with pytest.raises(ConfigError, match="unknown configuration keys"):
        PlatformConfig.from_json(path)


def test_config_is_immutable():
    config = PlatformConfig()
    with pytest.raises(Exception):
        config.seed = 1  # type: ignore[misc]
