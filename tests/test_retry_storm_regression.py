"""Regression tests for INC-2026-02-B: the February retry storm.

During a tower outage every queued dispatch order was retried up to 100
times per call; bus traffic went 40x over normal and the dispatch loop blew
its tick budget. Retries are now spaced on an exponential schedule with a
hard attempt cap and a dead-letter queue.
"""

from aegisgrid.comms.network import BackoffSender, CommsNetwork, Message, MessageBus
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.spec import DEV


def partitioned_setup(seed=2025):
    country = Country.generate(seed, DEV)
    network = CommsNetwork(country.facilities)
    region = country.regions[0]
    for tower_id in sorted(network.healthy_towers(region.region_id)):
        network.fail_tower(tower_id)
    bus = MessageBus(network)
    return country, network, region, bus, BackoffSender(bus)


def msg(region_id, n=1):
    return Message(message_id=f"MSG-{n:04d}", region_id=region_id, kind="dispatch_order", payload={})


def test_failed_send_makes_exactly_one_attempt():
    _, _, region, bus, sender = partitioned_setup()
    assert not sender.send(msg(region.region_id), tick=0)
    assert bus.send_attempts == 1
    assert sender.pending_count == 1


def test_retries_follow_the_backoff_schedule():
    _, _, region, bus, sender = partitioned_setup()
    sender.send(msg(region.region_id), tick=0)
    attempts_by_tick = {}
    for tick in range(1, 40):
        before = bus.send_attempts
        sender.process_tick(tick)
        if bus.send_attempts > before:
            attempts_by_tick[tick] = bus.send_attempts - before
    # First attempt at tick 0, retries at 1, 1+2=3, 3+4=7, 7+8=15, 15+16=31.
    assert sorted(attempts_by_tick) == [1, 3, 7, 15, 31]


def test_message_dead_letters_after_exhausting_schedule():
    _, _, region, bus, sender = partitioned_setup()
    sender.send(msg(region.region_id), tick=0)
    for tick in range(1, 64):
        sender.process_tick(tick)
    assert sender.pending_count == 0
    assert len(sender.dead_letters) == 1
    assert bus.send_attempts == 1 + len(BackoffSender.SCHEDULE)


def test_total_attempts_bounded_during_storm():
    _, _, region, bus, sender = partitioned_setup()
    for n in range(50):
        sender.send(msg(region.region_id, n), tick=0)
    for tick in range(1, 64):
        sender.process_tick(tick)
    assert bus.send_attempts == 50 * (1 + len(BackoffSender.SCHEDULE))
    assert len(sender.dead_letters) == 50


def test_delivery_resumes_after_partition_heals():
    _, network, region, _, sender = partitioned_setup()
    sender.send(msg(region.region_id), tick=0)
    sender.process_tick(1)  # first retry fails
    tower = sorted(t for towers in [network._towers_by_region[region.region_id]] for t in towers)[0]
    network.restore_tower(tower)
    result = sender.process_tick(3)
    assert result["delivered"] == 1
    assert sender.pending_count == 0
    assert sender.dead_letters == []


def test_not_due_messages_are_left_alone():
    _, _, region, bus, sender = partitioned_setup()
    sender.send(msg(region.region_id), tick=0)
    before = bus.send_attempts
    sender.process_tick(0)  # retry due at tick 1, not now
    assert bus.send_attempts == before


def test_processing_is_deterministic_across_runs():
    def run():
        _, _, region, bus, sender = partitioned_setup()
        for n in range(10):
            sender.send(msg(region.region_id, n), tick=0)
        trace = []
        for tick in range(1, 40):
            trace.append((tick, tuple(sorted(sender.process_tick(tick).items()))))
        return trace

    assert run() == run()
