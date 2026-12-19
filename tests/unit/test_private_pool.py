"""Reject drift before the provisioning broker reports the private delivery pool."""
from copy import deepcopy

import pytest

from scripts.operations import private_pool


@pytest.fixture
def repository_binding():
    return ({"id": 3, "name": "mimir-cutover", "visibility": "selected",
             "restricted_to_workflows": True, "selected_workflows": sorted(private_pool.WORKFLOWS),
             "allows_public_repositories": True, "inherited": False, "default": False},
            {"total_count": 1, "repositories": [{"id": 1067951860, "full_name": "FeatureFactory-io/mimir"}]},
            {"total_count": 1, "runners": [{"id": 7, "name": "mimir-cutover-private", "status": "offline",
                                            "busy": False, "os": "linux", "labels": [{"name": "mimir-cutover"}]}]})


def test_read_pool_with_offline_private_member_reports_actual_worker(repository_binding):
    assert private_pool.read_pool(*repository_binding) == {"id": 7, "status": "offline", "busy": False}


@pytest.mark.parametrize("part,field,value", [
    (0, "restricted_to_workflows", False), (0, "selected_workflows", []),
    (0, "visibility", "all"), (0, "id", 4), (0, "inherited", True),
    (1, "total_count", 2), (1, "repositories", [{"id": 5, "full_name": "FeatureFactory-io/mimir"}]),
    (2, "total_count", 2), (2, "runners", []),
])
def test_read_pool_with_drift_fails_closed(repository_binding, part, field, value):
    fixture = deepcopy(repository_binding)
    fixture[part][field] = value
    with pytest.raises(ValueError):
        private_pool.read_pool(*fixture)


def test_read_pool_with_empty_group_reports_absent_only_after_restrictions_match(repository_binding):
    group, repos, _ = repository_binding
    assert private_pool.read_pool(group, repos, {"total_count": 0, "runners": []}) is None
