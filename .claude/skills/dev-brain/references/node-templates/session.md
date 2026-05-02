---
type: session
date: YYYY-MM-DD
area: <area-slug>
slug: kebab-case-slug
title: "One-line title in sentence case"
tags: [tag1, tag2]
status: done
related: []
commits: []
sources: []
superseded_by: null
---

## Context

_Why did this work happen? What problem did it solve? 2-4 sentences._

## Decisions

_What was chosen and why, with brief rationale._

- Decision 1 — one-line rationale. Source: `commit-sha` or `file:line`
- Decision 2 — one-line rationale.

## Output

_What was produced. Concrete artifacts, not general descriptions._

- Files: `path/to/file.ts` — what changed
- Endpoints: `POST /api/...` — created / updated / removed
- Commits: `abc1234`, `def5678`
- PRs: `#123`

## Pending

_What remains. Each item actionable and short._

- [ ] Specific next step with a concrete trigger
- [ ] Another specific next step

## Cross-refs

_Wikilinks to related nodes with a short reason. Skip the section if empty._

- [[components/auth-service]] — this session modified the public API
- [[sessions/2026-04-10-auth-bootstrap]] — prior work in this area

## Sources

_Every claim in this node must be traceable._

- `repo:src/modules/auth/refresh.ts:42-78` — implementation
- `commit:abc1234` — baseline before change
- [Linear AUTH-42](URL) — ticket context
