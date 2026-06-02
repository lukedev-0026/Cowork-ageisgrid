"""Release validation for v1.0.0.

The checks that gate a production release: version coherence, packaging
artifacts present and sane, national-scale generation healthy, and the
end-to-end consistency invariant on a fresh run.
"""

import re
import tomllib
from pathlib import Path

import aegisgrid
from aegisgrid.core.config import PlatformConfig
from aegisgrid.runner import SimulationRunner
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.spec import NATIONAL

ROOT = Path(__file__).resolve().parent.parent


def test_version_is_semver():
    assert re.fullmatch(r"\d+\.\d+\.\d+", aegisgrid.__version__)


def test_package_version_matches_pyproject():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == aegisgrid.__version__


def test_dockerfile_runs_the_test_suite_by_default():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "pytest" in dockerfile
    assert dockerfile.strip().splitlines()[-1].startswith("CMD")
    assert "COPY aegisgrid" in dockerfile


def test_dockerignore_excludes_local_state():
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").split()
    for entry in (".git", "__pycache__", "var", ".pytest_cache"):
        assert entry in ignored


def test_ci_scripts_run_tests_and_benchmarks():
    for script in ("ci.sh", "ci.ps1"):
        text = (ROOT / "scripts" / script).read_text(encoding="utf-8")
        assert "pytest" in text
        assert "aegisgrid.bench" in text


def test_national_scale_world_is_healthy():
    country = Country.generate(2026, NATIONAL)
    assert len(country.regions) == 20
    assert len(country.cities()) == 100
    assert country.roads.is_connected()
    assert sum(c.population for c in country.cities()) == sum(
        r.population for r in country.regions
    )


def test_release_smoke_run_is_consistent():
    config = PlatformConfig(seed=10_000, world="dev", dispatch_workers=2)
    report = SimulationRunner(config, with_faults=True).run(240)
    assert report.replay_consistent
    assert report.worker_errors == 0
    assert report.incidents_created > 0


def test_no_unreleased_breaking_markers_in_changelog():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "1.0.0" in changelog
    assert "TODO" not in changelog
