---
name: dev-brain
description: Installs a structured project wiki (dev-brain) inside any codebase. Creates a markdown knowledge base of session notes and component documentation, plus a /brain slash command with four operations - ingest, query, document, and explore. Use when the user says "install the brain", "set up dev-brain", "add the project wiki", "set up project knowledge base", "I need a wiki for this codebase", "document this legacy codebase", "explore an existing codebase", or "map subsystems of this project". Works for greenfield and legacy projects. Language-agnostic. Asks 3 setup questions and generates the structure automatically.
---

# dev-brain

Installs a structured project wiki inside a codebase. Holds the information teams and AI agents need to build features faster: what subsystems exist, what each does, their known quirks, and what was done in past sessions.

The wiki lives at `<wiki_dir>/` (default `brain/`) and is operated through a single slash command (`/brain` by default).

---

## What this skill does

When executed:

1. Detects project context automatically (stack, repo maturity)
2. Asks 3 setup questions
3. Generates the brain structure inside the repo
4. Installs the `/brain` slash command
5. Configures Foam for VSCode wikilink visualization
6. Creates or updates root `CLAUDE.md` so agents read the brain automatically in future sessions

Two node types (`session` and `component`) and four operations:

| Operation | Use it to |
|---|---|
| `/brain query <q>` | **Read** the brain — answers questions with citations from the wiki and the repo |
| `/brain ingest` | **Update** the brain after a working session — captures what was done and the lessons learned |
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

**Backend rule mapping:**

- **A:** "When a query needs fresh Notion content, use `mcp__notion__notion-fetch` with the URL from `sources.md`. Don't answer from cached summaries — they are a directory."
- **B:** "When a query needs current file content, read the file directly. The brain stores pointers, not copies."
- **C:** "When a query needs fresh {{BACKEND_NAME}} content, access it directly. Register pointers in `sources.md`."
- **D:** "Answer only from brain nodes and the repo. If knowledge isn't in the brain, say so explicitly."

### 4.2 — `<WIKI_DIR>/index.md`

```markdown
# <WIKI_DIR> — Index

> Dense catalog of all brain nodes. One line per node.
> Read this first in any brain operation.
> To operate the brain, read `CLAUDE.md` in this directory.

**Last updated:** <today>
**Total nodes:** 0 sessions · 0 components

---

## Sessions

<one H3 per area in AREAS_DISPLAY, alphabetical>

### <area-1>

*(empty)*

---

## Components

*(empty — emerge as `/<COMMAND_NAME> document` is run, or as `/<COMMAND_NAME> ingest` touches them)*
```

### 4.3 — `<WIKI_DIR>/log.md`

```markdown
# <WIKI_DIR> — Operations Log

> Append-only. Most recent at the bottom.
> Format: `## [YYYY-MM-DD HH:MM] <operation> | <target>`
> Operations: `bootstrap`, `ingest`, `document`, `deprecate`.

---

## [<today> <now>] bootstrap | brain-initialized
- Mode: <PROJECT_MODE> (auto-detected: <evidence>)
- Created: CLAUDE.md, index.md, log.md<SOURCES_IF_PRESENT>, sessions/, components/
- Areas: <AREAS_DISPLAY>
- Backend: <BACKEND_TYPE description>
- Stack: <DETECTED_STACK>
- Generated by: skill dev-brain
```

### 4.4 — `<WIKI_DIR>/sources.md` (conditional)

Only if HAS_SOURCES_FILE = true. Use the matching template from `references/sources-templates.md`.

For BACKEND_TYPE = B or D: skip. `sources:` frontmatter uses `repo:<path>` directly.

### 4.5 — Empty directories

- `<WIKI_DIR>/sessions/.gitkeep`
- `<WIKI_DIR>/components/.gitkeep`

### 4.6 — `.claude/commands/<COMMAND_NAME>.md`

Use `references/brain-command.md`. Replace placeholders.

### 4.7 — Root `CLAUDE.md` (idempotent merge)

Use `references/root-claude-md.md`.

1. If root `CLAUDE.md` doesn't exist → create with template content
2. If exists without markers `<!-- dev-brain:start -->` / `<!-- dev-brain:end -->` → append the template
3. If markers exist → replace content between them (re-runs are safe)

### 4.8 — `.vscode/settings.json` (Foam config)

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
<IF HAS_SOURCES_FILE><WIKI_DIR>/sources.md  ← external sources</IF>
<WIKI_DIR>/sessions/                 ← session notes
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
3. At the end of your first working session, run `/<COMMAND_NAME> ingest` to capture it.
</IF>
```

---

## Rules for the installer

- Replace every `{{PLACEHOLDER}}` before writing.
- Areas: kebab-case lowercase in frontmatter; original casing in display.
- Never overwrite existing files (warn and skip), except `.vscode/settings.json` and root `CLAUDE.md` (merge logic).
- Root `CLAUDE.md` markers make merges idempotent — re-runs of the skill update the brain section without duplicating.
- If something is ambiguous, re-ask. Don't guess.
