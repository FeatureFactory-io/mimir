from unittest.mock import Mock
import pytest

from scripts.operations.cloud_watch_custody import watch


def test_watch_with_unconfirmed_queue_writes_no_heartbeat():
    session = Mock()
    def fail(*args):
        raise ValueError("pending transport")
    with pytest.raises(ValueError):
        watch(session, {"state":"healthy"}, fail)
    session.client.return_value.put_metric_data.assert_not_called()


@pytest.mark.parametrize(("state","values"),[("healthy",[1,1]),("impaired",[1,0]),("unknown",[])])
def test_watch_with_drained_queue_publishes_only_observed_health(state,values):
    session = Mock()
    drain = Mock()
    watch(session, {"state":state}, drain)
    drain.assert_called_once()
    put = session.client.return_value.put_metric_data
    if values:
        assert [m["Value"] for m in put.call_args.kwargs["MetricData"]] == values
    else:
        put.assert_not_called()
