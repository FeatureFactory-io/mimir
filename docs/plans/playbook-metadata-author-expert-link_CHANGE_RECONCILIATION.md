# Change Reconciliation — Playbook metadata Author → Experts profile

## Trigger

Playbook detail **Metadata** card shows Author as plain text. When the author is a **public** Experts contributor (`show_on_experts` and Karma > 0, same gate as `ExpertsService.public_detail`), Author should link to `/experts/<username>/`.

## Reconciliation matrix

| Layer | Current state | Drift? | Notes |
|-------|---------------|--------|-------|
| User journey | Mentions playbook authors; no Metadata→Experts link | Y | Add cross-surface navigation expectation |
| Feature (`playbooks-view.feature`) | Author in metadata table; no Experts link | Y | New scenario |
| Mockups | N/A for this slice | — | |
| SAO | Experts public eligibility documented on `public_detail` | N | Reuse same rule |
| As-built | Plain `{{ playbook.author.username }}` in `detail.html` | Y | Implement link |

## Target state

- `ExpertsService.is_publicly_linkable(user_id)` — listed + positive Karma.
- `playbook_detail` passes `author_expert_url` when linkable.
- Template: link with `data-testid="playbook-metadata-author-link"`; else plain text `playbook-metadata-author-text`.
- Integration tests with Cedar `apatel` / `nberg` / unlisted `mrodriguez`.

## Open questions

None — eligibility matches existing Experts public profile contract.