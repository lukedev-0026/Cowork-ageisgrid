# Release validation gate: static checks, full test suite, then benchmarks
# with their correctness gates. Any failure blocks the release.
$ErrorActionPreference = "Stop"

python -m ruff check aegisgrid tests
if (-not $?) { exit 1 }
python -m pytest -q
if (-not $?) { exit 1 }
python -m aegisgrid.bench
if (-not $?) { exit 1 }
