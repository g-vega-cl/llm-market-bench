# Wayfinder Playbook & Templates

Full issue-tracker operations, templates, and rules moved out of `.agents/skills/wayfinder/SKILL.md`.

## GitHub CLI (`gh`) operations

- **Map**: single issue labelled `wayfinder:map` (`gh issue create --label wayfinder:map`). Index only: never restate answers that live on child tickets.
- **Child ticket**: linked as GitHub sub-issue (`gh api` sub-issues endpoint; fallback: task list in map + `Part of #<map>`). Labels: `wayfinder:research|prototype|grilling|task`.
- **Blocking**: native GitHub issue dependencies (`gh api --method POST repos/<owner>/<repo>/issues/<child>/dependencies/blocked_by -F issue_id=<blocker-db-id>`); fallback `Blocked by: #<n>` at top of child body.
- **Frontier**: open child issues (`gh issue list --state open`) with zero open blockers and no assignee; first in map order wins.
- **Claim**: `gh issue edit <n> --add-assignee @me` before starting work.
- **Resolve**: `gh issue comment <n> --body "<answer>"`, `gh issue close <n>`, then append `- [<ticket title>](link): <one-line gist>` to the map's `## Decisions so far`.

## Map & ticket templates

Map body sections:
- `## Destination` (1 to 2 lines: spec, decision, or change this map reaches)
- `## Notes` (domain, skills every session consults, standing preferences)
- `## Decisions so far` (one-line gist + link per closed ticket)
- `## Not yet specified` (fog of war: in-scope areas too coarse to ticket yet; graduates as frontier advances)
- `## Out of scope` (ruled beyond destination; closed tickets never graduate)

Ticket body: `## Question` sized to one 100K-token session. Always refer to maps and tickets by **title** (wrapped in link), never bare `#42`.

## Ticket types

- **Research (AFK)**: subagent with `research` skill for external docs/APIs/knowledge bases; capture on `research/<name>` branch with context pointer.
- **Prototype (HITL)**: rough concrete artifact (`prototype` skill) to react to; link as asset.
- **Grilling (HITL)**: default live conversation (`grilling` + `domain-modeling` skills); agent never answers for the human.
- **Task (HITL or AFK)**: manual prerequisite work that unblocks a decision (signups, access, data shape).

## Fog vs ticket vs out of scope

- **Ticket** when the question is sharp now (even if blocked).
- **Not yet specified** when too coarse to state sharply; never pre-slice fog.
- **Out of scope**: close mis-scoped tickets and log one line with rationale under `## Out of scope` (never under `## Decisions so far`).
