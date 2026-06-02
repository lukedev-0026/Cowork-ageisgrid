"""Documentation consistency checks.

Runbooks rot when nothing executes them. These tests pin the documentation
to reality: referenced modules must import, referenced commands must exist,
postmortems referenced by the changelog must be present.
"""

import importlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"


def test_expected_runbooks_exist():
    names = {p.name for p in (DOCS / "runbooks").glob("*.md")}
    assert {"recovery.md", "migration.md", "dispatch-degradation.md"} <= names


def test_postmortems_referenced_by_changelog_exist():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    for reference in re.findall(r"docs/incidents/[\w\-./]+\.md", changelog):
        assert (ROOT / reference).exists(), reference


def test_runbook_python_modules_import():
    text = "".join(p.read_text(encoding="utf-8") for p in (DOCS / "runbooks").glob("*.md"))
    modules = set(re.findall(r"python -m ([\w.]+)", text))
    assert modules, "runbooks should reference runnable modules"
    for module in modules:
        importlib.import_module(module)


def test_runbook_dotted_references_resolve():
    """A dotted reference may name a module or an attribute within one."""
    text = "".join(p.read_text(encoding="utf-8") for p in (DOCS / "runbooks").glob("*.md"))
    for dotted in set(re.findall(r"`(aegisgrid(?:\.\w+)+)`", text)):
        parts = dotted.split(".")
        resolved = None
        for cut in range(len(parts), 0, -1):
            candidate = ROOT / Path(*parts[:cut])
            if candidate.with_suffix(".py").exists() or (candidate / "__init__.py").exists():
                resolved = ".".join(parts[:cut])
                break
        assert resolved is not None, dotted
        module = importlib.import_module(resolved)
        for attribute in parts[len(resolved.split(".")):]:
            module = getattr(module, attribute)  # raises if the doc is stale


def test_readme_documents_every_package():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    packages = sorted(
        p.parent.name
        for p in (ROOT / "aegisgrid").glob("*/__init__.py")
        if p.parent.name != "__pycache__"
    )
    assert packages, "package scan must find subpackages"
    for package in packages:
        assert f"aegisgrid/{package}" in readme, f"README missing aegisgrid/{package}"


def test_readme_states_the_core_invariants():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "never crashed" in readme
    assert "Same seed" in readme


def test_incident_postmortems_have_root_cause_sections():
    for postmortem in (DOCS / "incidents").glob("*.md"):
        text = postmortem.read_text(encoding="utf-8")
        assert "## Root cause" in text, postmortem.name
        assert "## Impact" in text, postmortem.name


def test_changelog_is_reverse_chronological():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    months = re.findall(r"## (\d{4})-(\d{2})", changelog)
    ordered = [int(y) * 12 + int(m) for y, m in months]
    assert ordered == sorted(ordered, reverse=True)
