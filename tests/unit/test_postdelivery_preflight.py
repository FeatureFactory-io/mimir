import pytest
from scripts.operations.postdelivery_preflight import label_to_certify

STAGE={"EnvironmentId":"e-nqpq6zmmpb","ApplicationName":"mimir-qualification",
       "EnvironmentName":"mimir-stage-qual","Status":"Ready","Health":"Green","VersionLabel":"qual-ci-123"}


def test_label_to_certify_with_healthy_isolated_release_selects_exact_version():
    assert label_to_certify(STAGE)=="qual-ci-123"


@pytest.mark.parametrize(("key","value"),[("Status","Updating"),("Health","Red"),("VersionLabel","bootstrap")])
def test_label_to_certify_with_unqualified_state_defers(key,value):
    assert label_to_certify({**STAGE,key:value}) is None


def test_label_to_certify_with_crossed_environment_refuses():
    with pytest.raises(ValueError):label_to_certify({**STAGE,"ApplicationName":"mimir"})
