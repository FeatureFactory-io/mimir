from io import BytesIO
from unittest.mock import Mock

from botocore.exceptions import ClientError
import pytest

from scripts.operations.qualification_alarm import preserve_transition


def test_preserve_transition_with_new_event_uses_conditional_creation():
    store=Mock()
    preserve_transition(store,{"b":2,"a":1},"22e60a8f-9362-adfa-2bdb-64eb58faba88")
    written=store.put_object.call_args.kwargs
    assert written["IfNoneMatch"]=="*" and written["Body"]==b'{"a":1,"b":2}'


@pytest.mark.parametrize("previous,conflict", [(b'{"a":1}',False),(b'{"a":0}',True)])
def test_preserve_transition_with_reused_identity_verifies_original(previous,conflict):
    store=Mock()
    store.put_object.side_effect=ClientError({"Error":{"Code":"PreconditionFailed"}},"PutObject")
    store.get_object.return_value={"Body":BytesIO(previous)}
    if conflict:
        with pytest.raises(ValueError,match="different"):
            preserve_transition(store,{"a":1},"22e60a8f-9362-adfa-2bdb-64eb58faba88")
    else:
        preserve_transition(store,{"a":1},"22e60a8f-9362-adfa-2bdb-64eb58faba88")
    assert store.put_object.call_count==1
