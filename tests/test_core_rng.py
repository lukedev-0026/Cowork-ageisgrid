import pytest

from aegisgrid.core.rng import RngHub, derive_seed


def test_same_seed_same_stream_sequence():
    a = RngHub(1234).stream("incidents")
    b = RngHub(1234).stream("incidents")
    assert [a.random() for _ in range(50)] == [b.random() for _ in range(50)]


def test_different_stream_names_are_independent_sequences():
    hub = RngHub(1234)
    weather = [hub.stream("weather").random() for _ in range(20)]
    roads = [hub.stream("roads").random() for _ in range(20)]
    assert weather != roads


def test_drawing_from_one_stream_does_not_affect_another():
    clean = RngHub(99).stream("dispatch")
    reference = [clean.random() for _ in range(10)]
    hub = RngHub(99)
    for _ in range(500):
        hub.stream("noise").random()
    assert [hub.stream("dispatch").random() for _ in range(10)] == reference


def test_different_root_seeds_diverge():
    a = [RngHub(1).stream("incidents").random() for _ in range(10)]
    b = [RngHub(2).stream("incidents").random() for _ in range(10)]
    assert a != b


def test_stream_instance_is_cached_and_preserves_position():
    hub = RngHub(7)
    first = hub.stream("x")
    first.random()
    assert hub.stream("x") is first


def test_fork_produces_independent_namespace():
    hub = RngHub(42)
    child = hub.fork("region-001")
    again = RngHub(42).fork("region-001")
    assert child.stream("weather").random() == again.stream("weather").random()
    assert child.root_seed != hub.root_seed


def test_derive_seed_is_stable_and_distinct():
    assert derive_seed(5, "a") == derive_seed(5, "a")
    assert derive_seed(5, "a") != derive_seed(5, "b")
    assert derive_seed(5, "a") != derive_seed(6, "a")


def test_invalid_inputs_rejected():
    with pytest.raises(TypeError):
        RngHub("not-a-seed")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        RngHub(1).stream("")
