#!/usr/bin/env sh
# Release validation gate: static checks, full test suite, then benchmarks
# with their correctness gates. Any failure blocks the release.
set -eu

python -m ruff check aegisgrid tests
python -m pytest -q
python -m aegisgrid.bench
