# EXPERT-KARMA-RADAR implementation plan

Public expert profile and My profile show Karma as two radar charts. The mockup is a picture that was copied. Production does not include or import it.

Headings: **How they contribute** and **Where they contribute** on the public profile. **How you contribute** and **Where you contribute** on My profile. Each spoke shows its name with its amount. Public source labels stay Released playbooks, PIP contributions, Consumption, and Learning. My profile source labels stay Released, PIP, Consumption, and Learning.

## A. Context map

- `templates/experts/_breakdown.html` includes `templates/experts/_karma_radar.html` twice.
- `methodology/karma_radar.py` builds the plot for production.
- `methodology/expert_views.py` passes the public charts beside the unchanged person payload.
- `accounts/views.py` passes the profile charts beside the unchanged contributions payload.
- `tests/support/experts_html.py` reads spoke name-and-amount lines.

## B. Do not do

- Do not change the ledger, the four source kinds, or the spoke label strings.
- Do not show the charts on the experts list.
- Do not include `templates/mockups/` or import `mockups` from production.
- Do not point the mockup view at `radar_chart`.

## C. SAO sections

Experts and Karma delivery, web delivery. No new route, mail, or award write.

## D. Tests

- `tests/unit/test_karma_radar.py` — outer ring, floor, empty rows, two categories.
- `assert_karma_source_rows` reads the four spokes and the separate total.
- Public and profile integration tests, plus the existing log stories.
- Playwright viewport tests read `.karma-radar-name` and `.karma-radar-value`.

## E. Log story

- `ExpertsService.public_detail` processing includes `source_spokes=` and `category_spokes=`.
- Profile contribution exit includes `category_count=` next to `source_count=`.

## F. MCP

Not applicable.

## H. Mockup graduation

Copied into `templates/experts/_karma_radar.html` and `static/css/design-system.css`. Mockup files and `/mockups/experts/` routes stay.

## Lessons learned

A line of names under the chart did not say which amount belonged to which spoke. The production chart keeps the name on the spoke. Public and My profile already used different source label strings, and those strings stay different.
