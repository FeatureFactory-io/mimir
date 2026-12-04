"""Acceptance bindings for Experts privacy controls and Recommend mailto."""

from __future__ import annotations

from urllib.parse import parse_qs, unquote, urlparse

from behave import given, then, when
from behave.runner import Context
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from methodology.models import EventChannel, KarmaAward
from methodology.services.expert_profile_preferences import save_privacy_preferences
from tests.support.experts_html import (
    _parse_root,
    _walk_elements,
    element_text,
    find_by_test_id,
)

_MARIA = "mrodriguez"
_HIDDEN = "Expert chose not to share contact information."
_EMAIL = "maria.rodriguez@example.com"


def _checked(element) -> bool:
    return any(name == "checked" for name, _value in element.attributes)


def _recommend_href(context: Context) -> str:
    link = find_by_test_id(context.response.content, f"experts-recommend-{_MARIA}")
    href = dict(link.attributes).get("href", "")
    assert isinstance(href, str) and href.startswith("mailto:?"), href
    return href


def _mailto_parts(href: str) -> tuple[str, str]:
    query = parse_qs(urlparse(href).query)
    return unquote(query["subject"][0]), unquote(query["body"][0])


def _hide_email(context: Context) -> None:
    maria = context.cedar_dataset.users_by_username[_MARIA]
    save_privacy_preferences(
        maria,
        show_on_experts=True,
        share_email=False,
        request_id="at-privacy-email",
    )


def _leave_board(context: Context) -> None:
    maria = context.cedar_dataset.users_by_username[_MARIA]
    assert maria is not None
    save_privacy_preferences(
        maria,
        show_on_experts=False,
        share_email=True,
        request_id="at-privacy-board",
    )


@then('"{test_id}" is checked')
def checkbox_is_checked(context: Context, test_id: str) -> None:
    """Assert a privacy checkbox is checked in the rendered profile.

    :param context: Profile response. Example: Maria's own profile.
    :param test_id: Checkbox hook. Example: "profile-show-on-experts".
    :return: None. Example: None.
    :raises AssertionError: If the checkbox is missing or unchecked.
    """
    box = find_by_test_id(context.response.content, test_id)
    assert _checked(box), f"{test_id} is not checked."


@then('her Karma total remains "{total}"')
def karma_total_remains(context: Context, total: str) -> None:
    """Assert the own-profile Karma total display.

    :param context: Profile response. Example: Maria after opening her profile.
    :param total: Displayed total. Example: "8,200".
    :return: None. Example: None.
    :raises AssertionError: If the displayed total differs.
    """
    assert element_text(find_by_test_id(context.response.content, "profile-karma-total")) == total


@given('she turns off "{label}"')
@when('she turns off "{label}"')
def maria_turns_off_preference(context: Context, label: str) -> None:
    """POST the Karma-card form with one preference cleared.

    :param context: Authenticated Maria. Example: profile session.
    :param label: Visible checkbox label. Example: "Show me on Experts".
    :return: None. Example: None.
    :raises AssertionError: If the label is unknown or the save fails.
    """
    fields = {"privacy_form": "1", "show_on_experts": "on", "share_email": "on"}
    if label == "Show me on Experts":
        fields.pop("show_on_experts")
    elif label == "Share my email for Reach out":
        fields.pop("share_email")
    else:
        raise AssertionError(f"Unknown privacy control {label!r}.")
    response = context.client.post(reverse("profile"), fields)
    assert response.status_code == 302, response.status_code


@then("a later public award still increases that total")
def later_award_increases_total(context: Context) -> None:
    """Add one learning award and confirm the profile total moves.

    :param context: Maria's session. Example: after board-off save.
    :return: None. Example: None.
    :raises AssertionError: If the displayed total does not increase.
    """
    maria = context.cedar_dataset.users_by_username[_MARIA]
    before = element_text(find_by_test_id(context.response.content, "profile-karma-total"))
    KarmaAward.objects.create(
        recipient=maria,
        event_identity="at-privacy-later-award",
        source_kind=KarmaAward.SourceKind.LEARNING,
        event_channel=EventChannel.GUI_COPY,
        points=5,
        category="design",
        occurred_at=timezone.now(),
    )
    context.response = context.client.get(reverse("profile"))
    after = element_text(find_by_test_id(context.response.content, "profile-karma-total"))
    assert before == "8,200", before
    assert after == "8,205", after


@given('Maria has positive Karma and turns off "{label}"')
def maria_positive_karma_turns_off(context: Context, label: str) -> None:
    """Save a privacy preference for listed Maria without using her session.

    :param context: Cedar baseline. Example: loaded dataset.
    :param label: Control label. Example: "Show me on Experts".
    :return: None. Example: None.
    :raises AssertionError: If the control is not the board switch.
    """
    assert label == "Show me on Experts"
    _leave_board(context)


@given('Maria shares her Experts listing and turns off "{label}"')
@given('Maria is listed on Experts and has turned off "{label}"')
def maria_hides_email(context: Context, label: str) -> None:
    """Turn off email sharing while Maria stays listed.

    :param context: Cedar baseline. Example: loaded dataset.
    :param label: Control label. Example: "Share my email for Reach out".
    :return: None. Example: None.
    :raises AssertionError: If the control is not email sharing.
    """
    assert label == "Share my email for Reach out"
    _hide_email(context)


@then('"{username}" is absent')
def username_card_absent(context: Context, username: str) -> None:
    """Assert a leaderboard card is not rendered.

    :param context: List response. Example: Design board.
    :param username: Account name. Example: "mrodriguez".
    :return: None. Example: None.
    :raises AssertionError: If the card is present.
    """
    html = context.response.content.decode()
    assert f'data-testid="experts-card-{username}"' not in html


@then("the next eligible Design contributor can occupy the open rank")
def theo_fills_open_rank(context: Context) -> None:
    """Assert Theo Martin is inside the five after Maria leaves.

    :param context: Design list response. Example: HTTP 200.
    :return: None. Example: None.
    :raises AssertionError: If Theo is missing or the board is not five cards.
    """
    board = find_by_test_id(context.response.content, "experts-leaderboard")
    cards = [node for node in _walk_elements(board) if node.name == "article"]
    assert len(cards) == 5
    find_by_test_id(context.response.content, "experts-card-tmartin")


@then("the response is 404")
def response_is_generic_404(context: Context) -> None:
    """Assert the generic expert-unavailable page.

    :param context: Detail response. Example: unlisted Maria.
    :return: None. Example: None.
    :raises AssertionError: If status or the unavailable heading differs.
    """
    assert context.response.status_code == 404
    assert element_text(find_by_test_id(context.response.content, "expert-unavailable")) == (
        "Expert unavailable"
    )


@then('card "{card_id}" is present')
def card_is_present(context: Context, card_id: str) -> None:
    """Assert a leaderboard card hook exists.

    :param context: List response. Example: Design board.
    :param card_id: Card test id. Example: "experts-card-mrodriguez".
    :return: None. Example: None.
    :raises AssertionError: If the card is missing.
    """
    find_by_test_id(context.response.content, card_id)


@then("Reach out is disabled")
def reach_out_disabled_on_page(context: Context) -> None:
    """Assert Maria's Reach out control is a disabled button.

    :param context: List or detail response. Example: Design list.
    :return: None. Example: None.
    :raises AssertionError: If the disabled control is missing.
    """
    button = find_by_test_id(
        context.response.content, f"experts-reach-out-disabled-{_MARIA}"
    )
    assert "disabled" in dict(button.attributes) or any(
        name == "disabled" for name, _value in button.attributes
    )


@then("the page contains no email address for Maria")
def page_omits_maria_email(context: Context) -> None:
    """Assert Maria's mailbox is absent from the current page and stored pages.

    :param context: Current response. Example: hidden-email list.
    :return: None. Example: None.
    :raises AssertionError: If the address appears.
    """
    pages = list(getattr(context, "privacy_pages", []))
    response = getattr(context, "response", None)
    if response is not None:
        pages.append(response.content.decode())
    assert pages, "No page was available to check for Maria's email."
    for html in pages:
        assert _EMAIL not in html


@when("Bob inspects the same actions as an anonymous visitor")
def bob_inspects_hidden_reach_out(context: Context) -> None:
    """Load Maria's list and detail as a fresh anonymous client.

    :param context: Cedar dataset. Example: after Elena's inspection.
    :return: None. Example: None.
    :raises AssertionError: If either page fails or still exposes the mailbox.
    """
    guest = Client()
    listing = guest.get(reverse("experts_list"), {"category": "design"})
    detail = guest.get(reverse("expert_detail", args=[_MARIA]))
    assert listing.status_code == 200
    assert detail.status_code == 200
    context.privacy_pages = [
        *getattr(context, "privacy_pages", []),
        listing.content.decode(),
        detail.content.decode(),
    ]
    context.bob_reach_out = (
        find_by_test_id(listing.content, f"experts-reach-out-disabled-{_MARIA}"),
        find_by_test_id(detail.content, f"experts-reach-out-disabled-{_MARIA}"),
    )


@then("Reach out is disabled for both visitors")
def reach_out_disabled_for_both(context: Context) -> None:
    """Assert Elena's stored actions and Bob's controls are disabled buttons.

    :param context: Inspection results. Example: four disabled buttons.
    :return: None. Example: None.
    :raises AssertionError: If any Reach out control is an active link.
    """
    for _surface, action in context.maria_contact_actions:
        assert action.name == "button"
    for action in context.bob_reach_out:
        assert action.name == "button"


@then("neither action has a mailto destination")
def neither_reach_out_has_mailto(context: Context) -> None:
    """Assert none of the inspected Reach out controls carry a mailto href.

    :param context: Elena and Bob controls. Example: disabled buttons.
    :return: None. Example: None.
    :raises AssertionError: If a mailto href is present.
    """
    actions = [action for _surface, action in context.maria_contact_actions]
    actions.extend(context.bob_reach_out)
    for action in actions:
        href = dict(action.attributes).get("href", "")
        assert "mailto:" not in str(href)


@then('the focusable wrapper explains "{explanation}"')
def hidden_wrapper_explains(context: Context, explanation: str) -> None:
    """Assert the hidden-email sentence is on Elena's and Bob's pages.

    :param context: Stored pages plus the current response. Example: Design HTML.
    :param explanation: Exact sentence. Example: the chosen-not-to-share line.
    :return: None. Example: None.
    :raises AssertionError: If the sentence is missing.
    """
    assert explanation == _HIDDEN
    pages = list(getattr(context, "privacy_pages", []))
    response = getattr(context, "response", None)
    if response is not None:
        pages.append(response.content.decode())
    assert pages
    for html in pages:
        assert explanation in html


@then('Maria\'s Recommend subject is "{subject}"')
def recommend_subject_is(context: Context, subject: str) -> None:
    """Assert the Recommend subject on the current page.

    :param context: List or detail response. Example: Maria's profile.
    :param subject: Exact subject. Example: "My recommendation: Maria Rodriguez".
    :return: None. Example: None.
    :raises AssertionError: If the subject differs.
    """
    actual, _body = _mailto_parts(_recommend_href(context))
    assert actual == subject


@then('Maria\'s Recommend body contains "{fragment}"')
def recommend_body_contains(context: Context, fragment: str) -> None:
    """Assert a public fragment is in the Recommend body.

    :param context: Page with Maria's Recommend link. Example: public detail.
    :param fragment: Required text. Example: "8,200".
    :return: None. Example: None.
    :raises AssertionError: If the fragment is missing.
    """
    _subject, body = _mailto_parts(_recommend_href(context))
    assert fragment in body, body


@then('Maria\'s Recommend body does not contain "{fragment}"')
def recommend_body_omits(context: Context, fragment: str) -> None:
    """Assert the Recommend body omits a private fragment.

    :param context: Page with Maria's Recommend link. Example: public detail.
    :param fragment: Forbidden text. Example: Maria's email.
    :return: None. Example: None.
    :raises AssertionError: If the fragment appears.
    """
    _subject, body = _mailto_parts(_recommend_href(context))
    assert fragment not in body


@then("Maria's Recommend link has an empty To")
def recommend_has_empty_to(context: Context) -> None:
    """Assert Recommend is a mailto with no recipient.

    :param context: Page with Maria's Recommend link. Example: Design card.
    :return: None. Example: None.
    :raises AssertionError: If a recipient is present.
    """
    href = _recommend_href(context)
    assert urlparse(href).path in ("", None)


@then('the category select is labeled "{label}"')
def category_select_label(context: Context, label: str) -> None:
    """Assert the compact category control's label.

    :param context: Experts list response. Example: /experts/.
    :param label: Visible label. Example: "Category".
    :return: None. Example: None.
    :raises AssertionError: If the label differs.
    """
    labels = [
        element_text(node)
        for node in _walk_elements(_parse_root(context.response.content))
        if node.name == "label"
        and dict(node.attributes).get("for") == "experts-category-select"
    ]
    assert labels == [label], labels


@then('the first category option is "{label}"')
def first_category_option(context: Context, label: str) -> None:
    """Assert the first select option.

    :param context: Experts list response. Example: default Development page.
    :param label: Option text. Example: "All categories".
    :return: None. Example: None.
    :raises AssertionError: If the first option differs.
    """
    select = find_by_test_id(context.response.content, "experts-category-select")
    options = [node for node in _walk_elements(select) if node.name == "option"]
    assert options and element_text(options[0]) == label


@then("the leaderboard shows five ranked cards")
def leaderboard_has_five_cards(context: Context) -> None:
    """Assert the web board cap.

    :param context: List response. Example: category=all.
    :return: None. Example: None.
    :raises AssertionError: If the card count is not five.
    """
    board = find_by_test_id(context.response.content, "experts-leaderboard")
    cards = [node for node in _walk_elements(board) if node.name == "article"]
    assert len(cards) == 5


def _api(context: Context) -> APIClient:
    elena = context.cedar_dataset.users_by_username["esvensson"]
    token, _created = Token.objects.get_or_create(user=elena)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    return client


@when('Elena calls list_experts for "{category}"')
def elena_calls_list_experts(context: Context, category: str) -> None:
    """Call the Experts list REST endpoint as Elena.

    :param context: Cedar baseline. Example: loaded dataset.
    :param category: Category slug. Example: "design".
    :return: None. Example: None.
    :raises AssertionError: If the call fails.
    """
    context.karma_before = KarmaAward.objects.count()
    response = _api(context).get(reverse("api-expert-list"), {"category": category})
    assert response.status_code == 200, response.data
    context.expert_tool_rows = response.data


@when('Elena calls search_experts for "{query}" in "{category}"')
def elena_calls_search_experts(context: Context, query: str, category: str) -> None:
    """Call the Experts search REST endpoint as Elena.

    :param context: Cedar baseline. Example: loaded dataset.
    :param query: Public text. Example: "keyboard".
    :param category: Category slug or all. Example: "all".
    :return: None. Example: None.
    :raises AssertionError: If the call fails.
    """
    context.karma_before = KarmaAward.objects.count()
    response = _api(context).get(
        reverse("api-expert-search"), {"q": query, "category": category}
    )
    assert response.status_code == 200, response.data
    context.expert_tool_rows = response.data


@when('Elena calls get_expert for "{username}"')
def elena_calls_get_expert(context: Context, username: str) -> None:
    """Call the expert detail REST endpoint as Elena.

    :param context: Cedar baseline. Example: loaded dataset.
    :param username: Account name. Example: "mrodriguez".
    :return: None. Example: None.
    """
    context.karma_before = KarmaAward.objects.count()
    response = _api(context).get(
        reverse("api-expert-detail", kwargs={"pk": username})
    )
    context.expert_tool_response = response


@then('the expert tool result includes "{username}"')
def tool_result_includes(context: Context, username: str) -> None:
    """Assert a username is in the last list or search payload.

    :param context: Tool rows. Example: Design list.
    :param username: Account name. Example: "tmartin".
    :return: None. Example: None.
    :raises AssertionError: If the username is missing.
    """
    assert username in [row["username"] for row in context.expert_tool_rows]


@then('the expert tool result omits "{username}"')
def tool_result_omits(context: Context, username: str) -> None:
    """Assert a username is absent from the last list or search payload.

    :param context: Tool rows. Example: Design list after board-off.
    :param username: Account name. Example: "mrodriguez".
    :return: None. Example: None.
    :raises AssertionError: If the username is present.
    """
    assert username not in [row["username"] for row in context.expert_tool_rows]


@then("the expert tool result has more than five experts")
def tool_result_uncapped(context: Context) -> None:
    """Assert the API list is not the web five-person cap.

    :param context: Tool rows. Example: Design list.
    :return: None. Example: None.
    :raises AssertionError: If five or fewer rows came back.
    """
    assert len(context.expert_tool_rows) > 5


@then("Karma totals are unchanged by the expert tool call")
def karma_unchanged(context: Context) -> None:
    """Assert the ledger row count did not change.

    :param context: Snapshot from the tool call. Example: count before list.
    :return: None. Example: None.
    :raises AssertionError: If an award was written.
    """
    assert KarmaAward.objects.count() == context.karma_before


@then('the expert tool profile includes "{value}"')
def tool_profile_includes(context: Context, value: str) -> None:
    """Assert a public or shared field value is in the detail payload.

    :param context: get_expert response. Example: Maria while sharing email.
    :param value: Expected address. Example: Maria's email.
    :return: None. Example: None.
    :raises AssertionError: If the payload omits the value.
    """
    assert context.expert_tool_response.status_code == 200
    assert context.expert_tool_response.data.get("email") == value


@then("the expert tool profile includes a Recommend mailto")
def tool_profile_has_recommend(context: Context) -> None:
    """Assert the detail payload includes an empty-To Recommend link.

    :param context: get_expert response. Example: Maria's profile.
    :return: None. Example: None.
    :raises AssertionError: If the mailto is missing or addressed.
    """
    href = context.expert_tool_response.data["recommend_mailto"]
    assert href.startswith("mailto:?")


@then("the expert tool profile omits the email address")
def tool_profile_omits_email(context: Context) -> None:
    """Assert the address field is absent.

    :param context: get_expert response. Example: Maria with sharing off.
    :return: None. Example: None.
    :raises AssertionError: If email is present.
    """
    assert context.expert_tool_response.status_code == 200
    assert "email" not in context.expert_tool_response.data


@then("the expert tool reports not found")
def tool_reports_not_found(context: Context) -> None:
    """Assert get_expert uses the page's not-found status.

    :param context: get_expert response. Example: unlisted Maria.
    :return: None. Example: None.
    :raises AssertionError: If the status is not 404.
    """
    assert context.expert_tool_response.status_code == 404
