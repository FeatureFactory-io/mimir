"""DEBUG-only Playbook Map prototype (FOB-PLAYBOOKS-VIEW_MAP-1), no datastore reads.

Design reference only. The link and finding rules mirror
``docs/features/act-19-playbook-map/playbook-map.feature``; production logic
belongs in a service and is not written here.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from urllib.parse import urlencode

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

logger = logging.getLogger(__name__)

SCREEN_ID = "FOB-PLAYBOOKS-VIEW_MAP-1"
VIEW_ACTIVITIES = "activities"
VIEW_ARTIFACTS = "artifacts"
SAMPLE_DEFAULT = "featurefactory"
FIXTURE_PATH = Path(__file__).parent / "fixtures" / "playbook_map_featurefactory.json"
NO_PHASE_ID = 0


def _spanning_sample() -> dict:
    """Return a fictional RUP-like playbook whose workflows span phases.

    :return: Fixture shaped like the FeatureFactory export. Example: {"name": "Iterative Delivery", ...}
    """
    phases = [{"id": 1, "name": "Elaboration"}, {"id": 2, "name": "Construction"}, {"id": 3, "name": "Transition"}]
    workflows = [{"id": 1, "code": "REQ", "name": "Requirements"}, {"id": 2, "code": "DES", "name": "Design"},
                 {"id": 3, "code": "IMP", "name": "Implement"}, {"id": 4, "code": "TST", "name": "Test"}]
    rows = [(1, 1, 1, "Write use cases"), (2, 2, 1, "Design architecture"), (3, 4, 1, "Plan testing"),
            (4, 1, 2, "Refine use cases"), (5, 2, 2, "Design solution"), (6, 3, 2, "Implement tasks"),
            (7, 4, 2, "Test build"), (8, 3, 3, "Fix defects"), (9, 4, 3, "Accept release"),
            (10, 3, None, "Work overtime")]
    activities = [{"id": i, "workflow": w, "phase": p, "order": i, "name": n, "predecessor": None}
                  for i, w, p, n in rows]
    made = [(1, "Use-case model", 1, [(2, True), (3, True), (4, True)]), (2, "Architecture", 2, [(5, True)]),
            (3, "Test plan", 3, [(7, True)]), (4, "Updated use cases", 4, [(5, True)]),
            (5, "Design model", 5, [(6, True)]), (6, "Build", 6, [(7, True), (9, True)]),
            (7, "Change requests", 7, [(8, True), (4, False)]), (8, "Release notes", 9, [])]
    artifacts = [{"id": i, "name": n, "type": "Document", "required": True, "producer": p,
                  "consumers": [{"activity": a, "required": r} for a, r in c]} for i, n, p, c in made]
    return {"name": "Iterative Delivery (fictional)", "version": "1.0", "phases": phases,
            "workflows": workflows, "activities": activities, "artifacts": artifacts}


def _load_sample(sample: str) -> dict:
    """Load one fixture by key.

    :param sample: "featurefactory", "spanning" or "empty". Example: "spanning"
    :return: Playbook fixture. Example: {"name": "FeatureFactory", ...}
    """
    if sample == "spanning":
        return _spanning_sample()
    if sample == "empty":
        return {"name": "New Playbook", "version": "0.1", "phases": [], "workflows": [],
                "activities": [], "artifacts": []}
    return json.loads(FIXTURE_PATH.read_text())


def _index(data: dict) -> dict:
    """Add lookup tables and display codes to a fixture.

    :param data: Playbook fixture. Example: {"activities": [...], ...}
    :return: Same dict with "act" and "wf" maps. Example: data["act"][39]["code"] == "ESM-6"
    """
    data["wf"] = {w["id"]: w for w in data["workflows"]}
    data["phase_rank"] = {p["id"]: n for n, p in enumerate(data["phases"])}
    data["act"] = {a["id"]: a for a in data["activities"]}
    for activity in data["activities"]:
        activity["code"] = f"{data['wf'][activity['workflow']]['code']}-{activity['order']}"
    return data


def _activity_links(data: dict) -> list[dict]:
    """Derive activity links from artifacts and predecessors.

    :param data: Indexed fixture.
    :return: Links. Example: [{"from": "act-1", "to": "act-2", "required": True, "via": "Build"}]
    """
    links = [{"from": f"act-{art['producer']}", "to": f"act-{use['activity']}",
              "required": use["required"], "via": art["name"]}
             for art in data["artifacts"] for use in art["consumers"]]
    links += [{"from": f"act-{a['predecessor']}", "to": f"act-{a['id']}", "required": True, "via": "predecessor"}
              for a in data["activities"] if a["predecessor"]]
    return links


def _artifact_links(data: dict) -> list[dict]:
    """Derive artifact links: X feeds Y when one activity consumes X and produces Y.

    :param data: Indexed fixture.
    :return: Links. Example: [{"from": "art-1", "to": "art-2", "required": True, "via": "ESM-2"}]
    """
    outputs: dict[int, list[int]] = {}
    for art in data["artifacts"]:
        outputs.setdefault(art["producer"], []).append(art["id"])
    return [{"from": f"art-{art['id']}", "to": f"art-{made}", "required": use["required"],
             "via": data["act"][use["activity"]]["code"]}
            for art in data["artifacts"] for use in art["consumers"]
            for made in outputs.get(use["activity"], [])]


def _loop_members(links: list[dict]) -> list[str]:
    """Return nodes that can reach themselves through required links.

    :param links: Activity links.
    :return: Sorted node keys on a cycle. Example: ["act-4", "act-5"]
    """
    successors: dict[str, set] = {}
    for link in links:
        if link["required"]:
            successors.setdefault(link["from"], set()).add(link["to"])

    def reaches_itself(start: str) -> bool:
        stack, seen = list(successors.get(start, ())), set()
        while stack:
            node = stack.pop()
            if node == start:
                return True
            if node not in seen:
                seen.add(node)
                stack.extend(successors.get(node, ()))
        return False

    return sorted(node for node in successors if reaches_itself(node))


def _later_inputs(data: dict, required: bool) -> list[dict]:
    """List inputs produced in a later phase than their consumer.

    :param data: Indexed fixture.
    :param required: Filter on the input's required flag. Example: True
    :return: Finding items. Example: [{"node": "act-5", "text": "DSP-2 needs X from BPE-1"}]
    """
    rank, items = data["phase_rank"], []
    for art in data["artifacts"]:
        maker = data["act"][art["producer"]]
        for use in art["consumers"]:
            user = data["act"][use["activity"]]
            if use["required"] != required or maker["phase"] not in rank or user["phase"] not in rank:
                continue
            if rank[maker["phase"]] > rank[user["phase"]]:
                items.append({"node": f"act-{user['id']}", "art": f"art-{art['id']}",
                              "text": f"{user['code']} uses “{art['name']}” made later by {maker['code']}"})
    return items


def _activity_item(data: dict, key: str) -> dict:
    """Build a finding item for one activity node key.

    :param data: Indexed fixture.
    :param key: Node key. Example: "act-39"
    :return: Item. Example: {"node": "act-39", "text": "ESM-6 Create Mockups"}
    """
    activity = data["act"][int(key.split("-")[1])]
    return {"node": key, "text": f"{activity['code']} {activity['name']}"}


def _findings(data: dict, links: list[dict]) -> list[dict]:
    """Build the Needs attention groups.

    :param data: Indexed fixture.
    :param links: Activity links.
    :return: Non-empty groups. Example: [{"key": "isolated", "title": "Isolated activities", "entries": [...]}]
    """
    linked = {link[end] for link in links for end in ("from", "to")}
    groups = [
        ("later", "Required input arrives later", _later_inputs(data, True)),
        ("loop", "In a dependency loop", [_activity_item(data, k) for k in _loop_members(links)]),
        ("isolated", "Isolated activities",
         [_activity_item(data, f"act-{a['id']}") for a in data["activities"] if f"act-{a['id']}" not in linked]),
        ("unused", "Unused artifacts",
         [{"node": f"art-{x['id']}", "text": x["name"]} for x in data["artifacts"] if not x["consumers"]]),
        ("nophase", "No phase",
         [_activity_item(data, f"act-{a['id']}") for a in data["activities"] if a["phase"] is None]),
    ]
    return [{"key": k, "title": t, "entries": e} for k, t, e in groups if e]


def _cards(data: dict, view: str, flagged: set) -> list[dict]:
    """Build the cards for the chosen view, each with its grid cell.

    :param data: Indexed fixture.
    :param view: "activities" or "artifacts". Example: "activities"
    :param flagged: Node keys that have a finding.
    :return: Cards. Example: [{"key": "act-1", "workflow": 3, "phase": 6, "code": "ESM-1", ...}]
    """
    if view == VIEW_ARTIFACTS:
        return [{"key": f"art-{x['id']}", "code": data["act"][x["producer"]]["code"], "name": x["name"],
                 "workflow": data["act"][x["producer"]]["workflow"], "phase": data["act"][x["producer"]]["phase"],
                 "note": x["type"], "flag": f"art-{x['id']}" in flagged} for x in data["artifacts"]]
    return [{"key": f"act-{a['id']}", "code": a["code"], "name": a["name"], "workflow": a["workflow"],
             "phase": a["phase"], "note": "", "flag": f"act-{a['id']}" in flagged} for a in data["activities"]]


def _grid(data: dict, cards: list[dict], focus: int | None) -> dict:
    """Arrange cards into phase rows and workflow columns.

    :param data: Indexed fixture.
    :param cards: Cards for the current view.
    :param focus: Focused phase id, or None. Example: 7
    :return: {"columns": [...], "rows": [...]}
    """
    columns = data["workflows"]
    if focus is not None:
        active = {a["workflow"] for a in data["activities"] if (a["phase"] or NO_PHASE_ID) == focus}
        columns = [w for w in columns if w["id"] in active]
    phases = list(data["phases"])
    if any(a["phase"] is None for a in data["activities"]):
        phases.append({"id": NO_PHASE_ID, "name": "No phase"})
    rows = []
    for phase in phases:
        own = [c for c in cards if (c["phase"] or NO_PHASE_ID) == phase["id"]]
        total = sum(1 for a in data["activities"] if (a["phase"] or NO_PHASE_ID) == phase["id"])
        rows.append({"phase": phase, "total": total, "focused": phase["id"] == focus,
                     "collapsed": total == 0 or (focus is not None and phase["id"] != focus),
                     "cells": [[c for c in own if c["workflow"] == w["id"]] for w in columns]})
    return {"columns": columns, "rows": rows}


def _planning_sheet(data: dict, focus: int) -> dict:
    """Build the Do / Create / Bring sheet for one phase.

    :param data: Indexed fixture.
    :param focus: Phase id. Example: 7
    :return: {"do": [...], "create": [...], "bring": [...]}
    """
    inside = [a for a in data["activities"] if (a["phase"] or NO_PHASE_ID) == focus]
    ids, rank = {a["id"] for a in inside}, data["phase_rank"]
    do = [{"workflow": w, "activities": [a for a in inside if a["workflow"] == w["id"]]} for w in data["workflows"]]
    create = [{**x, "by": data["act"][x["producer"]]["code"]} for x in data["artifacts"] if x["producer"] in ids]
    bring = [{**x, "by": data["act"][x["producer"]]["code"]} for x in data["artifacts"]
             if any(use["activity"] in ids for use in x["consumers"])
             and rank.get(data["act"][x["producer"]]["phase"], len(rank)) < rank.get(focus, -1)]
    return {"do": [g for g in do if g["activities"]], "do_count": len(inside), "create": create, "bring": bring}


def _parse_focus(raw: str | None, data: dict) -> int | None:
    """Validate the ``phase`` query parameter.

    :param raw: Query value. Example: "7"
    :param data: Indexed fixture.
    :return: Known phase id or None. Example: 7
    """
    known = {p["id"] for p in data["phases"]} | {NO_PHASE_ID}
    if raw is None or not raw.isdigit() or int(raw) not in known:
        return None
    return int(raw)


def _carried_query(request: HttpRequest) -> str:
    """Keep the demo parameters when switching view or phase.

    :param request: Example: GET /mockups/playbook-map/?sample=spanning&guest=1
    :return: Query suffix. Example: "&sample=spanning&guest=1"
    """
    kept = {key: request.GET[key] for key in ("sample", "guest") if request.GET.get(key)}
    return f"&{urlencode(kept)}" if kept else ""


def playbook_map_view(request: HttpRequest) -> HttpResponse:
    """Render the Playbook Map prototype.

    :param request: Example: GET /mockups/playbook-map/?view=artifacts&phase=7
    :return: HTTP 200 mockup page.
    """
    sample = request.GET.get("sample", SAMPLE_DEFAULT)
    view = VIEW_ARTIFACTS if request.GET.get("view") == VIEW_ARTIFACTS else VIEW_ACTIVITIES
    data = _index(_load_sample(sample))
    focus = _parse_focus(request.GET.get("phase"), data)
    activity_links = _activity_links(data)
    findings = _findings(data, activity_links)
    flagged = {item.get("art" if view == VIEW_ARTIFACTS else "node", item["node"])
               for group in findings for item in group["entries"]}
    logger.info("Mockup: playbook_map_view | sample=%s view=%s focus=%s", sample, view, focus)
    context = {
        "screen_id": SCREEN_ID, "playbook": data, "view": view, "focus": focus,
        "extra_query": _carried_query(request),
        "nav_section": "playbooks",
        "is_guest_browse": request.GET.get("guest") == "1",
        "grid": _grid(data, _cards(data, view, flagged), focus),
        "sheet": _planning_sheet(data, focus) if focus is not None else None,
        "findings": findings, "finding_count": sum(len(g["entries"]) for g in findings),
        "feedback": _later_inputs(data, False),
        "links": _artifact_links(data) if view == VIEW_ARTIFACTS else activity_links,
        "names": {card["key"]: f"{card['code']} · {card['name']}" for card in _cards(data, view, flagged)},
        "state": request.GET.get("state", ""),
    }
    return render(request, "mockups/playbook_map/view.html", context)
