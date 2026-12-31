---
name: wayfinder
description: Chart multi-session work as GitHub decision tickets and resolve one at a time. Invoke with /wayfinder.
disable-model-invocation: true
---

# Wayfinder

Chart work too big for one session as a GitHub issue map (`wayfinder:map`) of **decision tickets** (not build slices) and resolve one per session until the route is clear. Full `gh` commands, templates, and fog rules: `references/playbook.md`.

## Core rules

- **Plan, do not execute**: produce decisions unless `## Notes` explicitly overrides.
- **Refer by title**: wrap issue links in titles, never bare `#42`.
- **Single source of truth**: the map indexes closed tickets (one-line gist + link); answers live on the closed ticket.
- **Max one ticket per session** (except parallel `research` subagents).

## Modes

### 1. Chart the map (loose idea)
1. Pin down `## Destination` (grilling + domain-modeling) to fix scope.
2. Breadth-first grill to map open decisions; if no fog remains and it fits one session, skip the map and ask how to proceed.
3. Create the `wayfinder:map` issue with Destination, Notes, empty Decisions-so-far, and fog in `## Not yet specified`.
4. Create sharp child tickets (`wayfinder:research|prototype|grilling|task`), then wire blocking edges in a second pass.
5. Spawn parallel `research` subagents for `research` tickets, then stop (charting resolves nothing by hand).

### 2. Work through the map (map URL or number)
1. Load the map body (low-res index only).
2. Pick the named ticket or first unblocked, unclaimed frontier ticket; **claim it** (`gh issue edit <n> --add-assignee @me`) first.
3. Zoom into related tickets on demand and resolve (HITL tickets require live human input).
4. Post resolution comment, close the ticket, append gist + link to `## Decisions so far`, graduate cleared fog into new tickets, and close out-of-scope tickets into `## Out of scope`.
