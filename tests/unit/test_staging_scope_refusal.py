import pytest
from scripts.operations.cloud_stage_incident import OUTSIDE_RESOURCES, confirm_refusal


def result(decision="implicitDeny"):
    return {"EvalActionName":"ssm:SendCommand","EvalDecision":"implicitDeny",
            "ResourceSpecificResults":[dict(EvalResourceName=name,EvalResourceDecision=decision) for name in OUTSIDE_RESOURCES]}


def test_confirm_refusal_with_denied_outside_targets_returns_their_identities():
    assert confirm_refusal(result())==sorted(OUTSIDE_RESOURCES)


@pytest.mark.parametrize("payload",["allowed","incomplete","missing-context"])
def test_confirm_refusal_with_inconclusive_or_broader_rights_denies_recovery(payload):
    r=result("allowed" if payload=="allowed" else "implicitDeny")
    if payload=="incomplete":r["ResourceSpecificResults"].pop()
    if payload=="missing-context":r["MissingContextValues"]=["missing"]
    with pytest.raises(ValueError):
        confirm_refusal(r)
