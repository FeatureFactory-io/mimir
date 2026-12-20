import pytest
from scripts.operations.queued_listener import RUNBOOK_HASH, confirm_runbook


def test_confirm_runbook_with_verified_account_and_version_admits_dispatch():
    doc=dict(Name="MimirRecoverOriginalStagingJob",Owner="411113550285",Status="Active",Hash=RUNBOOK_HASH,DocumentVersion="1",DocumentType="Automation")
    confirm_runbook(doc)


@pytest.mark.parametrize("field",["Name","Owner","Status","Hash","DocumentVersion","DocumentType"])
def test_confirm_runbook_with_drift_refuses_dispatch(field):
    doc=dict(Name="MimirRecoverOriginalStagingJob",Owner="411113550285",Status="Active",Hash=RUNBOOK_HASH,DocumentVersion="1",DocumentType="Automation")
    with pytest.raises(ValueError):
        confirm_runbook(doc|{field:"different"})
