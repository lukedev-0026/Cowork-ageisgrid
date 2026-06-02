import pytest

from aegisgrid.comms.network import BackoffSender, CommsNetwork, Message, MessageBus, SendFailed
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.spec import DEV


def build(seed=2025):
    country = Country.generate(seed, DEV)
    return country, CommsNetwork(country.facilities)


def message(region_id, mid="MSG-001"):
    return Message(message_id=mid, region_id=region_id, kind="dispatch_order", payload={})


def test_all_regions_start_connected():
    country, network = build()
    for region in country.regions:
        assert network.is_region_connected(region.region_id)
    assert network.disconnected_regions() == []


def test_region_disconnects_when_all_towers_fail():
    country, network = build()
    region = country.regions[0]
    towers = list(network.healthy_towers(region.region_id))
    for tower_id in towers:
        network.fail_tower(tower_id)
    assert not network.is_region_connected(region.region_id)
    assert region.region_id in network.disconnected_regions()


def test_one_healthy_tower_keeps_region_connected():
    country, network = build()
    region = max(country.regions, key=lambda r: len(network.healthy_towers(r.region_id)))
    towers = sorted(network.healthy_towers(region.region_id))
    if len(towers) < 2:
        pytest.skip("region has a single tower in this seed")
    for tower_id in towers[:-1]:
        network.fail_tower(tower_id)
    assert network.is_region_connected(region.region_id)


def test_restore_reconnects_region():
    country, network = build()
    region = country.regions[0]
    towers = sorted(network.healthy_towers(region.region_id))
    for tower_id in towers:
        network.fail_tower(tower_id)
    network.restore_tower(towers[0])
    assert network.is_region_connected(region.region_id)


def test_send_to_connected_region_delivers():
    country, network = build()
    bus = MessageBus(network)
    bus.send(message(country.regions[0].region_id))
    assert len(bus.delivered) == 1


def test_send_to_disconnected_region_fails():
    country, network = build()
    region = country.regions[0]
    for tower_id in sorted(network.healthy_towers(region.region_id)):
        network.fail_tower(tower_id)
    bus = MessageBus(network)
    with pytest.raises(SendFailed):
        bus.send(message(region.region_id))


def test_other_regions_unaffected_by_partition():
    country, network = build()
    down, up = country.regions[0], country.regions[1]
    for tower_id in sorted(network.healthy_towers(down.region_id)):
        network.fail_tower(tower_id)
    bus = MessageBus(network)
    bus.send(message(up.region_id))
    assert len(bus.delivered) == 1


def test_unknown_tower_rejected():
    _, network = build()
    with pytest.raises(KeyError):
        network.fail_tower("TWR-nope")


def test_backoff_sender_succeeds_on_healthy_region():
    country, network = build()
    sender = BackoffSender(MessageBus(network))
    assert sender.send(message(country.regions[0].region_id), tick=0)
    assert sender.pending_count == 0
    assert sender.dead_letters == []
