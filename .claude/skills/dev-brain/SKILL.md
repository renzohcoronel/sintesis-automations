---
name: dev-brain
description: Installs a structured project wiki (dev-brain) inside any codebase. Creates a markdown knowledge base of components (subsystems, their public API, dependencies, and known quirks) plus a /brain slash command with four operations - ingest, query, document, and explore. The brain captures the current state of the project, not its history (history lives in git and the issue tracker). Use when the user says "install the brain", "set up dev-brain", "add the project wiki", "set up project knowledge base", "I need a wiki for this codebase", "document this legacy codebase", "explore an existing codebase", or "map subsystems of this project". Works for greenfield and legacy projects. Language-agnostic. Asks 3 setup questions and generates the structure automatically.
---

# dev-brain

Installs a structured project wiki inside a codebase. **Captures the current state of the project, not its history** — what subsystems exist, what each does, their known quirks. History (chronology, who-did-what) lives in `git log` and the issue tracker; the brain does not duplicate it.

The wiki lives at `<wiki_dir>/` (default `brain/`) and is operated through a single slash command (`/brain` by default).

---

## What this skill does

When executed:

1. Detects project context automatically (stack, repo maturity)
2. Asks 3 setup questions
3. Generates the brain structure inside the repo
4. Installs the `/brain` slash command
5. Configures Foam for VSCode wikilink visualization
6. Creates or updates root `CLAUDE.md` so agents read the brain automatically in future invocations

One node type (`component`) and four operations:

| Operation | Use it to |
|---|---|
| `/brain query <input>` | **Read** the brain — answer a question OR get a briefing for upcoming work. Mode auto-detected: a question (contains `?` or interrogative) → focused answer; a topic/area → structured briefing of components, quirks, recent git activity, and related learnings. |
| `/brain ingest` | **Update components** based on recent work — add/edit Quirks, refresh Purpose, bump `last_verified`. Does not create new files. |
| `/brain document <subsystem>` | **Bootstrap** a single subsystem — builds a component node, useful for new modules or targeted legacy onboarding |
| `/brain explore [--docs <path>]` | **Map** the repo — read-only scan that lists subsystem candidates so you can decide what to `document` |

---

## Phase 1: Context detection (silent)

Run these checks. Findings drive defaults.

```bash
# Stack detection
ls package.json pyproject.toml requirements.txt Cargo.toml pom.xml *.csproj *.sln go.mod 2>/dev/null

# Repo maturity
git log --oneline 2>/dev/null | wc -l
git log --format="%ae" 2>/dev/null | sort -u | wc -l
```

Classify:
- **Mode:** `legacy` if commits ≥ 100 OR authors ≥ 2; otherwise `greenfield`
- **Stack:** inferred from package files

Mode is auto-detected, not asked. Recorded in `log.md` for later reference.

If `brain/` already exists: stop and ask "Found existing brain. Abort, or continue (will refuse to overwrite individual files)?"

---

## Phase 2: Setup questions (3 total)

Ask in one block.

### Q1 — Project name

> "Project or organization name?"

### Q2 — Project areas

> "Areas of the project? Comma-separated (e.g., `backend, frontend, infra, data`). Used as categories in the index."

Convert to kebab-case for frontmatter enum, keep original casing for display.

### Q3 — External source backend

> "External source of truth for project knowledge?"

- `A` — **Notion** (brain stores IDs, agents fetch via MCP)
- `B` — **Local files only** (truth = the repo)
- `C` — **Other tool** (Linear / Azure DevOps / Jira / Confluence — specify)
- `D` — **None**

Defaults applied without asking:
- Wiki dir: `brain`
- Slash command: `brain`
- Mode: from Phase 1 detection
- Root `CLAUDE.md`: created or merged via idempotent markers

---

## Phase 3: Variable resolution

```
WIKI_DIR          = "brain"
COMMAND_NAME      = "brain"
PROJECT_NAME      = Q1 answer
PROJECT_MODE      = from Phase 1 (greenfield | legacy)
AREAS_KEBAB       = pipe-separated kebab-case (e.g., "backend | frontend | infra")
AREAS_DISPLAY     = original casing list
BACKEND_TYPE      = Q3 answer (A | B | C | D)
BACKEND_NAME      = for C, the specific tool (ask follow-up)
DETECTED_STACK    = from Phase 1
HAS_SOURCES_FILE  = true if BACKEND_TYPE in (A, C)
```

---

## Phase 4: File generation

Generate in order. Never overwrite existing files (warn and skip), except where merge logic is defined.

### 4.1 — `<WIKI_DIR>/CLAUDE.md`

Use `references/brain-claude-md.md`. Replace placeholders:

- `{{WIKI_DIR}}`, `{{COMMAND_NAME}}`, `{{PROJECT_NAME}}`, `{{PROJECT_MODE}}`
- `{{AREAS_ENUM}}` — pipe-separated kebab-case
- `{{BACKEND_RULE}}` — see mapping below
- `{{SOURCES_REFERENCE}}` — `See sources.md for registered external sources.` if HAS_SOURCES_FILE, else empty

**Backend rule mapping** (must read both as a declarative rule in `<WIKI_DIR>/CLAUDE.md` and as a procedural step in `.claude/commands/<COMMAND_NAME>.md`):

- **A:** "If the question needs fresh Notion content, fetch the URL from `sources.md` via `mcp__notion__notion-fetch` before answering. Cached node summaries are a directory, not the content."
- **B:** "If the question needs current file content, read the file directly before answering. Brain nodes store pointers, not copies."
- **C:** "If the question needs fresh {{BACKEND_NAME}} content, access it directly via {{BACKEND_NAME}} tooling before answering. Brain nodes store pointers, not copies."
- **D:** "Answer only from brain nodes and the repo. If the answer isn't there, say so explicitly — don't fabricate."

### 4.2 — `<WIKI_DIR>/index.md`

```markdown
# <WIKI_DIR> — Index

> Dense catalog of all brain nodes. One line per node.
> Read this first in any brain operation.
> To operate the brain, read `CLAUDE.md` in this directory.

**Last updated:** <today>
**Total nodes:** 0 components

---

## Components

*(empty — emerge as `/<COMMAND_NAME> document` is run)*
```

### 4.3 — `<WIKI_DIR>/log.md`

```markdown
# <WIKI_DIR> — Operations Log

> Append-only audit of brain operations. Most recent at the bottom.
> Format: `## [YYYY-MM-DD HH:MM] <operation> | <target>`
> Operations: `bootstrap`, `ingest`, `document`, `deprecate`.
> This file is not consulted by brain operations — it's purely a human/git audit trail.

---

## [<today> <now>] bootstrap | brain-initialized
- Mode: <PROJECT_MODE> (auto-detected: <evidence>)
- Created: CLAUDE.md, index.md, log.md, glossary.md<SOURCES_IF_PRESENT>, components/
- Areas: <AREAS_DISPLAY>
- Backend: <BACKEND_TYPE description>
- Stack: <DETECTED_STACK>
- Generated by: skill dev-brain
```

### 4.4 — `<WIKI_DIR>/sources.md` (conditional)

Only if HAS_SOURCES_FILE = true. Use the matching template from `references/sources-templates.md`.

For BACKEND_TYPE = B or D: skip. `sources:` frontmatter uses `repo:<path>` directly.

### 4.5 — `<WIKI_DIR>/glossary.md` (always created, optional content)

Always created with the policy embedded in the header and an empty content area. The brain operates with or without content here — populating it is at the project's discretion. Operations that benefit from it (`query`, `ingest`, `document`) check whether it has content beyond the policy header before reading it (detection rule: ≥1 `### Term` heading after the `---` separator).

```markdown
# <WIKI_DIR> — Glossary

> Project vocabulary. Optional file, always present.
> The brain reads this file when it has content; if it only contains this header it is skipped.

## Policy

Populate this file when the project uses domain-specific terms that:

- Have project-specific meaning that differs from common usage (e.g. a `Workspace` that means something different than the generic concept).
- Are easy to confuse with adjacent terms (e.g. `Order` the entity vs `Order` the UI step).
- Span multiple components and have one canonical definition.
- Are acronyms or jargon a new contributor or agent would need to learn.

If a project has no such vocabulary, leave it empty.

The glossary is **not a node**: no frontmatter, no cross-reference format, not listed in `index.md`. Flat reference document.

## Entry format

```markdown
### Term
One-line definition. Optional clarification of confusable adjacent terms.
```

Keep entries terse. The glossary is for disambiguation, not for full documentation — that lives in components.

## How brain operations use this file

- `query`: when the input contains domain-specific terms, reads this file first to disambiguate before searching nodes.
- `ingest`: at the end of a write, scans new/edited content for terms that look domain-specific and aren't yet defined; surfaces them as a recommendation, never auto-adds.
- `document`: when a component's `Purpose` paragraph uses terms that look like vocabulary and aren't defined here, flags them at the end.

## Detection rule

This file is treated as **non-empty** when it contains at least one `### Term` heading beyond this policy header. The policy alone is treated as empty.

---

*(empty — fill in when the project has terms worth documenting)*
```

### 4.6 — Empty directories

- `<WIKI_DIR>/components/.gitkeep`

### 4.7 — `.claude/commands/<COMMAND_NAME>.md`

Use `references/brain-command.md`. Replace placeholders:

- `{{WIKI_DIR}}`, `{{COMMAND_NAME}}`, `{{PROJECT_NAME}}`
- `{{BACKEND_RULE}}` — same value used in 4.1 (the rule reads as both a declarative policy and a procedural step in `query`)

### 4.8 — Root `CLAUDE.md` (idempotent merge)

Use `references/root-claude-md.md`.

1. If root `CLAUDE.md` doesn't exist → create with template content
2. If exists without markers `<!-- dev-brain:start -->` / `<!-- dev-brain:end -->` → append the template
3. If markers exist → replace content between them (re-runs are safe)

### 4.9 — `.vscode/settings.json` (Foam config)

If doesn't exist:
```json
{
  "foam.files.ignore": ["**/.claude/**", "**/node_modules/**", "**/.git/**"]
}
```

If exists: read, merge `foam.files.ignore` array (append missing paths) with surgical Edit. Never overwrite.

---

## Phase 5: Post-install summary

```
## dev-brain installed

Brain at: <WIKI_DIR>/
Command: /<COMMAND_NAME>
Operations: ingest · query · document · explore
Mode: <PROJECT_MODE> (auto-detected)

### Files generated
<WIKI_DIR>/CLAUDE.md                 ← schema (read before any brain op)
<WIKI_DIR>/index.md                  ← node catalog
<WIKI_DIR>/log.md                    ← operations log
<WIKI_DIR>/glossary.md               ← domain vocabulary (optional, empty by default)
<IF HAS_SOURCES_FILE><WIKI_DIR>/sources.md  ← external sources</IF>
<WIKI_DIR>/components/               ← component docs (with Quirks)
.claude/commands/<COMMAND_NAME>.md   ← /<COMMAND_NAME> slash command
CLAUDE.md                            ← root (auto-loads the brain)
.vscode/settings.json                ← Foam config

### Next steps

1. Install the Foam VSCode extension for wikilinks and graph view.

<IF BACKEND=A>2. Fill brain/sources.md with Notion URLs. Ensure Notion MCP is configured.</IF>
<IF BACKEND=C>2. Fill brain/sources.md with {{BACKEND_NAME}} entries.</IF>

<IF PROJECT_MODE=legacy>
3. To bootstrap knowledge of this codebase, run `/<COMMAND_NAME> explore` first (read-only) to get a map of subsystem candidates. Then run `/<COMMAND_NAME> document <subsystem>` for each one you want to capture. If you have existing documentation in `docs/` or similar, pass it to explore: `/<COMMAND_NAME> explore --docs docs/architecture`.
</IF>
<IF PROJECT_MODE=greenfield>
3. After your first work unit that surfaces a quirk or changes a component's understanding, run `/<COMMAND_NAME> ingest` to capture it. (Most trivial work just needs a commit, no ingest.)
</IF>
```

---

## Rules for the installer

- Replace every `{{PLACEHOLDER}}` before writing.
- Areas: kebab-case lowercase in frontmatter; original casing in display.
- Never overwrite existing files (warn and skip), except `.vscode/settings.json` and root `CLAUDE.md` (merge logic).
- Root `CLAUDE.md` markers make merges idempotent — re-runs of the skill update the brain section without duplicating.
- If something is ambiguous, re-ask. Don't guess.

---

## Uninstall

Manual cleanup (no automated path):

1. Remove `<WIKI_DIR>/` (the entire wiki directory).
2. Remove `.claude/commands/<COMMAND_NAME>.md`.
3. In root `CLAUDE.md`, delete the block between `<!-- dev-brain:start -->` and `<!-- dev-brain:end -->` (markers included).
4. In `.vscode/settings.json`, remove the entries you don't want from `foam.files.ignore` (the skill only adds to it; nothing is dev-brain-specific).
