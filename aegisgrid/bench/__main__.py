"""Run the benchmark suite: ``python -m aegisgrid.bench [case ...]``."""

import json
import sys

from aegisgrid.bench.harness import BenchmarkSuite, results_to_dict


def main(argv: list[str]) -> int:
    suite = BenchmarkSuite()
    names = argv or None
    results = suite.run(names)
    print(json.dumps(results_to_dict(results), indent=2, sort_keys=True))
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
