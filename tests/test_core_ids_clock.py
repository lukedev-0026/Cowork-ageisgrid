import pytest

from aegisgrid.core.clock import SIM_EPOCH, SimClock
from aegisgrid.core.ids import SequentialAllocator, entity_id


def test_entity_id_is_stable_for_same_inputs():
    assert entity_id("HOSP", "region-1", 4) == entity_id("HOSP", "region-1", 4)


def test_entity_id_differs_for_different_inputs():
    ids = {entity_id("HOSP", "region-1", n) for n in range(100)}
    assert len(ids) == 100


def test_entity_id_requires_prefix():
    with pytest.raises(ValueError):
        entity_id("", "x")


def test_sequential_allocator_orders_and_counts():
    alloc = SequentialAllocator("INC")
    assert alloc.allocate() == "INC-000001"
    assert alloc.allocate() == "INC-000002"
    assert alloc.allocated_count == 2


def test_clock_starts_at_epoch_and_advances():
    clock = SimClock()
    assert clock.timestamp() == SIM_EPOCH
    clock.advance(90)
    assert clock.tick == 90
    assert clock.minute_of_day() == 90
    assert clock.day() == 0


def test_clock_rejects_backwards_or_zero_movement():
    clock = SimClock()
    with pytest.raises(ValueError):
        clock.advance(0)
    with pytest.raises(ValueError):
        clock.advance(-5)


def test_clock_day_rollover():
    clock = SimClock(start_tick=24 * 60 - 1)
    clock.advance(2)
    assert clock.day() == 1
    assert clock.minute_of_day() == 1


def test_clock_night_window():
    assert SimClock(start_tick=23 * 60).is_night()
    assert SimClock(start_tick=3 * 60).is_night()
    assert not SimClock(start_tick=12 * 60).is_night()
