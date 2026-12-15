"""Opt-in pytest plugin for duration-balanced release CI, grouped by module."""

import json
from collections import Counter
from pathlib import Path
from statistics import median

import pytest

RUNNERS = range(1, 5)
TIMINGS = Path(__file__).with_name("ci_module_milliseconds.json")


def assign_shards(counts: dict[str, int], timings: dict[str, int]) -> dict[str, int]:
    """Assign longest modules first to the least-loaded runner.

    :param counts: Current collected item count per module.
    :param timings: Recorded elapsed milliseconds per module.
    :return: One runner number per currently collected module.
    """
    per_item = [timings[path] / count for path, count in counts.items() if path in timings]
    typical = median(per_item) if per_item else 1
    weights = {path: timings.get(path, count * typical) for path, count in counts.items()}
    loads = dict.fromkeys(RUNNERS, 0.0)
    owners = {}
    for path in sorted(weights, key=lambda path: (-weights[path], path)):
        runner = min(RUNNERS, key=loads.__getitem__)
        owners[path] = runner
        loads[runner] += weights[path]
    return owners


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register the CI runner number, for example --ci-shard=2."""
    parser.addoption("--ci-shard", type=int, choices=RUNNERS, required=True)


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Keep this runner's modules in their original pytest execution order."""
    paths = [item.path.relative_to(config.rootpath).as_posix() for item in items]
    owners = assign_shards(Counter(paths), json.loads(TIMINGS.read_text()))
    selected, deselected = [], []
    for item, path in zip(items, paths, strict=True):
        target = selected if owners[path] == config.getoption("--ci-shard") else deselected
        target.append(item)
    config.hook.pytest_deselected(items=deselected)
    items[:] = selected
