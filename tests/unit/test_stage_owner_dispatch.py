import json
from unittest.mock import Mock
from uuid import uuid4

from botocore.exceptions import ClientError

from scripts.operations.stage_owner_dispatch import DELIVERY,deliver,retained
from scripts.operations.stage_owner_routing import BUILD,MACHINE,owner_message


def test_deliver_with_original_execution_already_accepted_saves_same_provider_id():
    event=str(uuid4()); message=owner_message(event,MACHINE+event,BUILD+str(uuid4()),"escalated")
    states,store=Mock(),Mock()
    states.start_execution.side_effect=ClientError({"Error":{"Code":"ExecutionAlreadyExists"}},"StartExecution")
    states.describe_execution.return_value=dict(input=json.dumps(message,sort_keys=True),status="SUCCEEDED",
                                                output=json.dumps({"MessageId":"provider-id"}))
    assert deliver(states,store,"trial/owner/",message)
    assert json.loads(store.put_object.call_args.kwargs["Body"])["message_id"]=="provider-id"


def test_retained_with_unrelated_original_worker_refuses_notification():
    event=str(uuid4()); signal={"event":event,"state":"ALARM"}
    states=Mock(); states.describe_execution.return_value={"input":json.dumps(signal)}
    history=[{"type":"TaskSubmitted","taskSubmittedEventDetails":{"output":json.dumps({"Build":{"Arn":"other"}})}},
             {"type":"TaskFailed"},{"type":"TaskStateExited","stateExitedEventDetails":{"name":"RetainFailure",
              "output":json.dumps({**signal,"fallbackReceipt":{"MessageId":"native-id"}})}}]
    states.get_paginator.return_value.paginate.return_value=[{"events":history}]
    assert not retained(states,MACHINE+event,signal,"original")
    assert retained(states,MACHINE+event,signal,"other")
