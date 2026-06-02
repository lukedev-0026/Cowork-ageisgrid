"""Regression tests for INC-2025-11-B: cross-process replay divergence.

Two replicas generating the same seed produced different incident streams.
Root cause: the generator iterated a *set* of city ids, so iteration order —
and therefore the order of RNG draws — depended on the per-process string
hash seed (PYTHONHASHSEED). In-process determinism tests could never catch
it; these tests compare digests across subprocesses with different hash
seeds.
"""

import os
import subprocess
import sys

from aegisgrid.core.clock import SimClock
from aegisgrid.core.rng import RngHub
from aegisgrid.incidents.generator import IncidentGenerator, incident_stream_digest
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.spec import DEV

DIGEST_SCRIPT = """
import sys
from aegisgrid.core.clock import SimClock
from aegisgrid.core.rng import RngHub
from aegisgrid.incidents.generator import IncidentGenerator, incident_stream_digest
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.spec import DEV

country = Country.generate(2025, DEV)
generator = IncidentGenerator(country, RngHub(2025))
incidents = generator.generate_window(SimClock(), 360)
sys.stdout.write(incident_stream_digest(incidents))
"""


def digest_in_subprocess(hash_seed: str) -> str:
    env = dict(os.environ, PYTHONHASHSEED=hash_seed)
    result = subprocess.run(
        [sys.executable, "-c", DIGEST_SCRIPT],
        capture_output=True,
        text=True,
        env=env,
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        check=True,
    )
    return result.stdout.strip()


def test_incident_stream_identical_across_hash_seeds():
    assert digest_in_subprocess("0") == digest_in_subprocess("1")


def test_incident_stream_identical_across_random_hash_seed():
    assert digest_in_subprocess("0") == digest_in_subprocess("random")


def test_in_process_digest_matches_itself():
    def run():
        country = Country.generate(2025, DEV)
        generator = IncidentGenerator(country, RngHub(2025))
        return incident_stream_digest(generator.generate_window(SimClock(), 360))

    assert run() == run()


def test_generator_iterates_cities_in_sorted_order():
    country = Country.generate(7, DEV)
    generator = IncidentGenerator(country, RngHub(7))
    assert generator._city_ids == sorted(generator._city_ids)
    assert isinstance(generator._city_ids, list)


def test_digest_is_order_sensitive():
    country = Country.generate(11, DEV)
    generator = IncidentGenerator(country, RngHub(11))
    incidents = generator.generate_window(SimClock(), 720)
    assert len(incidents) >= 2
    assert incident_stream_digest(incidents) != incident_stream_digest(list(reversed(incidents)))


def test_digest_of_empty_stream_is_stable():
    assert incident_stream_digest([]) == incident_stream_digest([])


def test_different_seeds_produce_different_digests():
    def run(seed):
        country = Country.generate(seed, DEV)
        generator = IncidentGenerator(country, RngHub(seed))
        return incident_stream_digest(generator.generate_window(SimClock(), 720))

    assert run(1) != run(2)
