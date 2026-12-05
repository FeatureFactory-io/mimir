"""Semantic real-response HTML helpers shared across Experts acceptance tests."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from http import HTTPStatus

from django.http import HttpResponse
from django.test.html import Element, HTMLParseError, parse_html

_OTHER_EMPTY_MESSAGE = "No experts in Other yet — release a playbook to be the first"
_SOURCE_TABLE_PRESENTATION_BY_TOTAL_ID = {
    "profile-karma-total": ("profile-karma-source-breakdown", "d"),
    "expert-karma-total": ("karma-source-breakdown", ",d"),
}
_SOURCE_ROW_COUNT = 4
_SOURCE_ROW_GROUPS = ("thead", "tbody", "tfoot")


def find_by_test_id(html: str | bytes, test_id: str) -> Element:
    """Find exactly one matching element, including a matching parsed root.

    :param html: Actual response HTML. Example: response.content.
    :param test_id: Exact stable selector value. Example: "experts-leaderboard".
    :return: Matching Django Element. Example: the ranked section element.
    :raises AssertionError: If zero or multiple elements match.
    :raises ValueError: For blank selector or malformed input type.
    """
    if not isinstance(test_id, str) or not test_id.strip():
        raise ValueError("A nonblank test ID is required.")
    matches = [
        element
        for element in _walk_elements(_parse_root(html))
        if ("data-testid", test_id) in element.attributes
    ]
    assert len(matches) == 1, (
        f"Expected one data-testid={test_id!r}, found {len(matches)}"
    )
    return matches[0]


def element_text(element: Element) -> str:
    """Collect descendant text in DOM order and normalize whitespace.

    :param element: Parsed element. Example: a contributor card.
    :return: Normalized visible textual content. Example: "Maria Rodriguez 8,200".
    :raises ValueError: For an invalid element.
    """
    return " ".join(" ".join(_text_fragments(element)).split())


def _walk_elements(root: Element) -> Iterator[Element]:
    """Traverse root and descendant Elements in document order.

    :param root: Parsed document or sole top-level element. Example: an article.
    :return: Iterator including root. Example: iterated article then children.
    :raises ValueError: For a non-Element root.
    """
    if not isinstance(root, Element):
        raise ValueError("A Django HTML Element is required.")  # noqa: TRY004
    yield root
    for child in root.children:
        if isinstance(child, Element):
            yield from _walk_elements(child)


def _parse_root(html: str | bytes) -> Element:
    """Decode actual HTML and use Django's existing semantic parser.

    :param html: Actual HTML content. Example: response.content.
    :return: Parsed root. Example: an Element named "section".
    :raises ValueError: For unsupported type or invalid decoding.
    """
    if not isinstance(html, (str, bytes)):
        raise ValueError("HTML must be text or UTF-8 bytes.")  # noqa: TRY004
    try:
        return parse_html(html.decode("utf-8") if isinstance(html, bytes) else html)
    except (UnicodeDecodeError, HTMLParseError) as error:
        raise ValueError("Could not parse the response as HTML.") from error


def _text_fragments(element: Element) -> Iterator[str]:
    """Yield text children recursively without reordering nested content.

    :param element: Parsed element. Example: a score span.
    :return: Ordered string fragments. Example: iterated "8,200".
    :raises ValueError: For a non-Element input.
    """
    if not isinstance(element, Element):
        raise ValueError("A Django HTML Element is required.")  # noqa: TRY004
    for child in element.children:
        if isinstance(child, Element):
            yield from _text_fragments(child)
        else:
            yield child


def assert_no_expert_cards(response: HttpResponse) -> None:
    """Assert a successful leaderboard has no contributor cards.

    :param response: Real Django response. Example: client.get("/experts/?category=other").
    :return: None when HTTP 200 and zero experts-card-* nodes are present.
    :raises AssertionError: If status, leaderboard or card absence differs.
    """
    assert response.status_code == HTTPStatus.OK
    leaderboard = find_by_test_id(response.content, "experts-leaderboard")
    cards = [
        value
        for node in _walk_elements(leaderboard)
        for name, value in node.attributes
        if name == "data-testid" and value.startswith("experts-card-")
    ]
    assert not cards, f"Expected an empty leaderboard, found {cards!r}"


def assert_other_empty_message(response: HttpResponse) -> None:
    """Assert exact Other explanation and current category.

    :param response: Real Django response. Example: client.get("/experts/?category=other").
    :return: None when experts-empty text is exact and Other is current.
    :raises AssertionError: If status, element text or aria-current differs.
    """
    assert response.status_code == HTTPStatus.OK
    empty = find_by_test_id(response.content, "experts-empty")
    assert element_text(empty) == _OTHER_EMPTY_MESSAGE
    from tests.support.experts_category_html import selected_category_test_id

    assert (
        selected_category_test_id(response.content.decode()) == "experts-category-other"
    )


def assert_karma_source_rows(
    html: str, expected: Mapping[str, int], total_test_id: str, expected_total: int
) -> None:
    """Assert four source body rows reconcile with footer and displayed total.

    :param html: Actual production response HTML. Example: response.content.decode().
    :param expected: Ordered labels and nonnegative integer amounts for the page.
        Example: {"Released": 5000, "PIP": 1600, "Consumption": 1200, "Learning": 400}.
    :param total_test_id: Own or public score selector. Example: "profile-karma-total".
    :param expected_total: Required integer total. Example: 8200.
    :return: None. Example: all body, footer and card assertions pass.
    :raises AssertionError: For invalid amounts or unexpected labels, structure or formatting.
    :raises ValueError: For a score selector without a registered source table.
    """
    presentation = _SOURCE_TABLE_PRESENTATION_BY_TOTAL_ID.get(total_test_id)
    if presentation is None:
        raise ValueError(f"No Karma source table is registered for {total_test_id!r}.")
    table_id, points_format = presentation
    assert len(expected) == _SOURCE_ROW_COUNT
    assert all(
        isinstance(points, int) and not isinstance(points, bool) and points >= 0
        for points in (*expected.values(), expected_total)
    ), "Expected Karma amounts must be nonnegative integers"
    assert sum(expected.values()) == expected_total
    chart = find_by_test_id(html, table_id)
    displayed_total = f"{expected_total:,}"
    expected_spokes = [
        f"{label} {format(points, points_format)}" for label, points in expected.items()
    ]
    actual_spokes = spoke_texts(chart)
    assert actual_spokes == expected_spokes, (
        f"Expected {expected_spokes!r}, found {actual_spokes!r}"
    )
    total = find_by_test_id(html, total_test_id)
    assert total not in _walk_elements(chart), (
        "The score must be separate from the chart"
    )
    assert element_text(total) == displayed_total


def spoke_texts(section: Element) -> list[str]:
    """Read spoke name-and-amount lines in chart order.

    :param section: Parsed radar container. Example: karma-source-breakdown.
    :return: Visible spoke lines. Example: ["Released playbooks 5,000"].
    :raises AssertionError: If the container has no spoke labels.
    """
    labels = [
        element_text(node)
        for node in _walk_elements(section)
        if node.name == "p" and ("class", "karma-radar-label") in node.attributes
    ]
    assert labels, "Expected karma radar spoke labels."
    return labels


def _assert_source_row_group(
    group: Element, expected_rows: list[tuple[str, str]]
) -> None:
    """Assert the table row group's text, order and accessible cell roles.

    :param group: Actual table section. Example: a parsed tbody.
    :param expected_rows: Ordered label and value pairs. Example: [("Learning", "400")].
    :return: None when the section exactly matches the expected rows.
    :raises AssertionError: If actual row structure or display text differs.
    """
    rows = [row for row in group.children if isinstance(row, Element)]
    assert len(rows) == len(expected_rows), f"Wrong number of {group.name} rows"
    is_header = group.name == "thead"
    for row, expected_cells in zip(rows, expected_rows, strict=True):
        cells = [cell for cell in row.children if isinstance(cell, Element)]
        assert row.name == "tr"
        assert [cell.name for cell in cells] == ["th", "th" if is_header else "td"]
        assert ("scope", "col" if is_header else "row") in cells[0].attributes
        if is_header:
            assert ("scope", "col") in cells[1].attributes
        actual_cells = tuple(element_text(cell) for cell in cells)
        assert actual_cells == expected_cells, (
            f"Expected {expected_cells!r}, found {actual_cells!r}"
        )
