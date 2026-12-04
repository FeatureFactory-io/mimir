"""Extract actual category controls for HTTP acceptance assertions."""

from __future__ import annotations

from dataclasses import dataclass

from tests.support.experts_html import _walk_elements, element_text, find_by_test_id


@dataclass(frozen=True)
class CategoryAnchor:
    """Immutable rendered category option. Example: Design, ?category=design, selected."""

    label: str
    href: str
    test_id: str
    aria_current: str | None


def category_anchors(html: str) -> tuple[CategoryAnchor, ...]:
    """Extract category options from the compact select control.

    :param html: Response HTML as str. Example: response.content.decode().
    :return: Immutable anchors in DOM order. Example: All categories then Design.
    :raises TypeError: If html is not str.
    :raises AssertionError: If category navigation is absent or malformed.
    """
    if not isinstance(html, str):
        raise TypeError("Category navigation HTML must be text.")
    select = find_by_test_id(html, "experts-category-select")
    assert select.name == "select", "Expected a category select element."

    anchors: list[CategoryAnchor] = []
    for element in _walk_elements(select):
        if element.name != "option":
            continue
        attributes = dict(element.attributes)
        label = element_text(element)
        href = attributes.get("value")
        test_id = attributes.get("data-testid")
        selected = any(name == "selected" for name, _ in element.attributes)
        assert label and href and test_id, "Expected labeled category option hooks."
        anchors.append(
            CategoryAnchor(
                label,
                href,
                test_id,
                "page" if selected else None,
            )
        )
    assert anchors, "Expected at least one category option."
    return tuple(anchors)


def selected_category_test_id(html: str) -> str:
    """Return the data-testid of the currently selected category option.

    :param html: Response HTML. Example: Design list page.
    :return: Option test id. Example: "experts-category-design".
    :raises AssertionError: If no selected option exists.
    """
    select = find_by_test_id(html, "experts-category-select")
    for element in _walk_elements(select):
        if element.name == "option" and any(
            name == "selected" for name, _ in element.attributes
        ):
            test_id = dict(element.attributes).get("data-testid")
            assert test_id, "Selected category option needs a test id."
            return test_id
    raise AssertionError("No selected category option was found.")