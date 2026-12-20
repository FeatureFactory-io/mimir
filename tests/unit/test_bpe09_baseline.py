from xml.etree.ElementTree import fromstring

from scripts.operations.bpe09_baseline import route_failures


def test_route_failures_with_ephemeral_port_normalizes_local_journey():
    node = fromstring("""<testcase classname="test_search" name="test_open"><failure>AssertionError: Page URL expected to be 'http://localhost:123/dashboard/'
E   Actual value: http://localhost:123/login/ </failure></testcase>""")
    assert route_failures([node]) == {"tests/e2e/test_search.py::test_open": ["/dashboard/", "/login/"]}


def test_route_failures_with_external_or_unbounded_path_ignores_case():
    node = fromstring('<testcase classname="../bad" name="test_x"><failure>unrelated</failure></testcase>')
    assert route_failures([node]) == {}
