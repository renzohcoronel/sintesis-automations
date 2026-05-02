---
description: Operate the {{PROJECT_NAME}} dev-brain. Subcommands: ingest, query, document, explore.
---

# /{{COMMAND_NAME}}

Operate the markdown knowledge base at `{{WIKI_DIR}}/`.

Read `{{WIKI_DIR}}/CLAUDE.md` **before any operation** — it contains the schema and rules.

---

## Subcommand dispatch

Parse the first argument:

| Arg | Operation |
|---|---|
| `ingest` | Capture the current session: new session node + updates to affected components |
| `query <question>` | Answer from the brain with citations |
| `document <subsystem>` | Create or update a component node; optionally verify inline |
| `explore [--docs <path>...]` | Read-only repo scan; reports subsystem candidates. Writes nothing. |

If no argument: list subcommands and ask which one.

---

## ingest

End-of-session capture. **Plan first, write after confirmation.**

### Step 1 — Read state

Read `{{WIKI_DIR}}/CLAUDE.md` (schema) and `{{WIKI_DIR}}/index.md` (catalog).

### Step 2 — Reconstruct from conversation

From the conversation so far, extract:
- Problem worked on
- Decisions made
- What was produced (files, commits, endpoints)
- What remains pending
- **Lessons that look reusable** — patterns that could trip future work, not just one-off fixes

Determine `area` from the work's nature.

### Step 3 — Classify into buckets

Each piece of extracted content goes into one of three buckets:

| Bucket | Lands as |
|---|---|
| Session content (what was done, decisions, output, pending) | New `sessions/YYYY-MM-DD-<slug>.md` |
| Reusable trap on a component that exists in `components/` | New Quirk subsection in that component |
| Changed understanding of a component that exists | Edit to that component's body |

If a lesson refers to a component that doesn't exist yet:
- If the lesson is critical: suggest the user run `/{{COMMAND_NAME}} document <subsystem>` first, then re-run `ingest`.
- If minor: capture it in the session's Pending or Cross-refs as a note for future documentation.

### Step 4 — Show plan, get confirmation

Before writing anything, show the user:

```
I will:
- Create session: sessions/2026-04-23-auth-refresh.md (area: backend)
- Add Quirk to components/auth-service.md: "JWT refresh race on slow clients"
- Edit components/auth-service.md Public API: added /refresh endpoint

Confirm? [y/n/edit]
```

If `edit`: ask which item to change, apply the change, re-show the plan.
If `n`: abort, no writes.
If `y`: proceed.

### Step 5 — Apply

Write each piece per the schema in `{{WIKI_DIR}}/CLAUDE.md`:

**Session node** — all six fixed sections filled, every claim cited (commit SHA / file path / URL).

**Quirk subsection** added to a component — format:
```markdown
### <short-quirk-name>

**Symptom:** <what you observe>
**Root cause:** <why it happens>
**Workaround:** <fix or avoid now>
**Prevention:** <how to avoid in future>
**Source:** <commit/file/issue>
```

**Component edit** — surgical change to Purpose, Public API, or Dependencies. Adjust `confidence` only if a human verified the change in this conversation; otherwise leave it.

### Step 6 — Health checks on what was touched

Run these checks on the new/edited nodes:

1. **Broken wikilinks** — every `[[...]]` resolves to an existing file
2. **Dead paths** — for any component touched, `path:` exists in the repo (`test -e <path>`)
3. **Missing commits** — if the session's Output section mentions code changes but `commits:` is empty, flag it

Report issues at the end. Do not block the write.

### Step 7 — Update index and log

Update `{{WIKI_DIR}}/index.md`:
- New session line under the right `### <area>` section
- Update component counter and any new component line if applicable

Append to `{{WIKI_DIR}}/log.md`:
```
## [YYYY-MM-DD HH:MM] ingest | <slug> [+N quirks, M edits]
```

If health checks found issues, append them as warnings under the log entry.

---

## query

Answer a question using the brain as primary source.

Arg: the question (rest of the line).

1. Read `{{WIKI_DIR}}/index.md` first
2. Identify candidate nodes related to the question
3. Open only the relevant nodes
4. {{BACKEND_QUERY_STEP}}
5. Answer
6. End with a **Sources consulted** block:
   ```
   ### Sources consulted
   - [[components/auth-service]] — API contract
   - `src/auth/refresh.ts:42` — current implementation
   - [Notion: Auth Strategy](URL) — product context
   ```

Never answer without citing.

If the brain has nothing relevant for the question:
- Greenfield mode: say so, suggest building knowledge via `ingest` after future sessions.
- Legacy mode: say so, suggest running `/{{COMMAND_NAME}} document <subsystem>` to bootstrap the relevant component.

**Special case — exploratory query about repo structure:**
If the question is "what subsystems are in this repo?" or similar, the agent may walk the repo tree to answer, but **does not write any nodes**. The user can then decide which subsystems are worth `document`-ing.

---

## document

Create or update a `component` node. Used for legacy bootstrap or to explicitly document a subsystem outside of a working session.

Arg: subsystem name (kebab-case).

### Part 1 — Detect or create

If `{{WIKI_DIR}}/components/<subsystem>.md` exists: skip to Part 2.

Otherwise:

1. Read the `component` schema in `{{WIKI_DIR}}/CLAUDE.md`
2. Locate the subsystem in the repo. Try common patterns:
   - `src/modules/<subsystem>`, `src/<subsystem>`, `app/<subsystem>`, `lib/<subsystem>`, `packages/<subsystem>`
   - If none match, ask the user for the path.
3. Read the subsystem's files:
   - README if present
   - Main entry points (`index.ts`, `Program.cs`, `main.py`, etc.)
   - Primary config files
4. Read the public API surface (exports, route definitions, controller actions)
5. Resolve dependencies:
   - Imports / `using` statements → `depends_on`
   - Reverse grep for imports of this subsystem → `depended_by`
6. Write `{{WIKI_DIR}}/components/<subsystem>.md`:
   - Frontmatter with `confidence: inferred`, `last_verified: <today>`
   - All sections filled
   - Uncertain claims marked `_(unclear — needs verification)_`
   - File paths with line numbers for non-trivial claims
   - Quirks section: `_(none documented yet)_`
7. Update `{{WIKI_DIR}}/index.md` under `## Components`
8. Append to `{{WIKI_DIR}}/log.md`: `## [YYYY-MM-DD HH:MM] document | <subsystem>`

### Part 2 — Verify (offered at the end)

Ask: **"Review this component now to mark it `verified`, or leave as `inferred`?"**

If verify:

1. Show each section (Purpose, Public API, Dependencies) one at a time
2. For each: "Accurate, edit, or remove?"
3. Apply corrections per the responses
4. Remove `_(unclear — needs verification)_` markers the user confirmed
5. Set `confidence: verified`, `last_verified: <today>`
6. Append to `log.md`: `## [YYYY-MM-DD HH:MM] document+verify | <subsystem>`

If leave: done. User can verify later by re-running `document <subsystem>` — will detect existing node and go straight to Part 2.

### Note on bulk legacy bootstrap

To document multiple subsystems on a fresh legacy install, run `/{{COMMAND_NAME}} explore` first to get a candidate map (read-only), then `/{{COMMAND_NAME}} document <name>` for each one you want to capture.

---

## explore

Read-only repo scan. **Writes nothing.** Produces a markdown table of subsystem candidates so the user can decide which ones to `document`.

Args:
- `--docs <path>` (optional, repeatable) — additional folders to read for documentation context. When omitted, exploration is purely code-driven.

Example invocations:
- `/{{COMMAND_NAME}} explore` — code-only scan
- `/{{COMMAND_NAME}} explore --docs docs/architecture` — also read that folder
- `/{{COMMAND_NAME}} explore --docs docs --docs README.md` — multiple paths

### Step 1 — Stack detection

Inspect the repo root for marker files. Detect one or more of: Node, .NET, Python, Go, Rust, Java/JVM, Ruby, PHP, Elixir. If polyglot, report all detected stacks. If no marker is recognized, continue with universal heuristics only.

### Step 2 — Universal exploration (works in any language)

1. Walk the repo tree (depth ≤ 4):
   ```bash
   find . -maxdepth 4 -type d \
     -not -path "*/node_modules/*" -not -path "*/.git/*" \
     -not -path "*/bin/*" -not -path "*/obj/*" \
     -not -path "*/dist/*" -not -path "*/build/*" -not -path "*/out/*" \
     -not -path "*/target/*" -not -path "*/vendor/*" \
     -not -path "*/.next/*" -not -path "*/.nuxt/*" -not -path "*/.svelte-kit/*" \
     -not -path "*/__pycache__/*" -not -path "*/.venv/*" -not -path "*/venv/*" \
     -not -path "*/.gradle/*" -not -path "*/.idea/*" -not -path "*/.vs/*" \
     -not -path "*/.vscode/*" -not -path "*/coverage/*"
   ```

2. **Git activity hotspots** (last 6 months):
   ```bash
   git log --format="%H" --since="6 months ago" \
     | xargs -I {} git show --stat {} 2>/dev/null \
     | grep -E "^\s*[a-zA-Z]" \
     | awk '{print $NF}' | xargs -n1 dirname 2>/dev/null \
     | sort | uniq -c | sort -rn | head -30
   ```

3. **Co-edition patterns** — group commits by files touched together to surface coupled subsystems. Top 5 pairs by frequency.

4. **Top-level subsystem candidates** — folders directly under any of: `src/`, `lib/`, `app/`, `packages/`, `apps/`, `services/`, `modules/`, `cmd/`, `internal/`. If the repo has none of those, candidates are top-level folders that aren't excluded.

5. **Owner per candidate** — git blame majority email:
   ```bash
   git log --format="%ae" -- <path> | sort | uniq -c | sort -rn | head -1
   ```

6. **README detection** — for each candidate, check if `README.md` (or `README.txt`, `README.rst`) exists at the candidate root.

If the repo has zero git history (`git log` empty), skip steps 2, 3 and 5 — proceed with filesystem walk only.

### Step 3 — Stack-specific refinement (moderate)

For each detected stack, add one short factual note per candidate when applicable. Skip silently if the stack is unknown.

| Stack | What to extract |
|---|---|
| Node | Routes (Express, Fastify, Next.js `app/` and `pages/api/`), workspace members from `pnpm-workspace.yaml` / `lerna.json` / `nx.json` / `turbo.json` |
| Python | `__init__.py` packages, Django apps in `INSTALLED_APPS`, FastAPI routers |
| Go | Modules in `go.mod`, packages per folder |
| Rust | Workspace members in `Cargo.toml` |
| .NET | Projects in `*.sln`. WebForms: `.aspx` count per folder. Core: entry points from `Program.cs` / `appsettings.json` |
| Java/JVM | Maven modules in `pom.xml`, Gradle subprojects |
| Ruby | Rails engines, namespaced controllers |
| PHP | Laravel modules, Symfony bundles |
| Elixir | OTP applications in `mix.exs` |

Notes are short (one line each, max): `"12 .aspx pages"`, `"3 Express routers"`, `"Maven module"`, `"Django app with 4 views"`. These go in the report's "Notes" column.

### Step 4 — Optional documentation read (only if `--docs` was passed)

Skip this step entirely if no `--docs` argument was given.

For each `--docs <path>`:

1. List files inside (recursive). Supported extensions: `.md`, `.txt`, `.rst`, `.adoc`, `.docx`, `.pdf`, `.html`.
2. For each file:
   - Markdown / text / rst / adoc / html → read directly
   - `.docx` → use the `docx` skill to extract text
   - `.pdf` → use the `pdf-reading` skill to extract text
3. For each document, extract title, top-level headings, and a short summary.
4. Match each document to a subsystem candidate by keyword overlap (subsystem name in headings, in the file path, in the body text).
5. Add a "Docs found" column to the report listing matches per candidate.
6. Note explicitly: which candidates have documentation, which don't.

### Step 5 — Report

Produce a markdown table in chat. Columns adapt to whether `--docs` was used:

**Without `--docs`:**

```
| Subsystem | Path | Files | Recent commits | Suggested owner | Has README | Notes |
|---|---|---|---|---|---|---|
| sales | src/modules/sales | 47 | 23 | renzo@ | yes | 12 .aspx pages |
| billing | src/modules/billing | 31 | 8 | ana@ | no | 8 .aspx pages |
| ...
```

**With `--docs`:**

```
| Subsystem | Path | Files | Recent commits | Suggested owner | Has README | Docs found | Notes |
|---|---|---|---|---|---|---|---|
| sales | src/modules/sales | 47 | 23 | renzo@ | yes | 3 docs in docs/architecture | 12 .aspx pages |
| ...
```

Below the table, optionally add:

**Coupling** — top 5 co-edition pairs from Step 2.3:
```
- src/modules/sales ↔ src/modules/billing (12 shared commits)
- src/modules/reports ↔ src/modules/sales (8 shared commits)
- ...
```

Useful for spotting subsystems that should be considered together when documenting.

### Step 6 — User decision

End the report with:

> **Found N subsystem candidates. What now?**
> - `all` — run `/{{COMMAND_NAME}} document` for all candidates
> - `<name1>, <name2>` — run `document` for the ones you pick
> - `none` — keep the report as reference; you can run `document` later

If the user chooses `all` or specific names, dispatch `/{{COMMAND_NAME}} document <name>` for each one in sequence.

### Hard rules for explore

- **Never write any file.** No node creation, no log entry, no edits.
- Never modify the repo.
- If a candidate folder has fewer than 3 files, list it but flag it as `low-confidence candidate`.
- If the user passes `--docs <path>` and the path doesn't exist or is empty, warn and continue without that path.
