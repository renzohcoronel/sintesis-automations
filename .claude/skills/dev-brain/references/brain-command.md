---
description: Operate the {{PROJECT_NAME}} dev-brain. Subcommands: ingest, query, document, explore.
---

# /{{COMMAND_NAME}}

Operate the markdown knowledge base at `{{WIKI_DIR}}/`. **The brain captures the current state of the project, not its history** — work history lives in `git log` and the issue tracker.

Read `{{WIKI_DIR}}/CLAUDE.md` **before any operation** — it contains the schema and rules.

---

## Subcommand dispatch

Parse the first argument:

| Arg | Operation |
|---|---|
| `ingest` | Update components based on recent work — add/edit Quirks, refresh Purpose, bump `last_verified`. |
| `query <input>` | Answer a question or provide a context briefing. Mode auto-detected from input shape. |
| `document <subsystem>` | Create or update a component node; optionally verify inline. |
| `explore [--docs <path>...]` | Read-only repo scan; reports subsystem candidates. Writes nothing. |

If no argument: list subcommands and ask which one.

---

## ingest

End-of-work-unit capture. **Updates existing components only — does not create new files.** Plan first, write after confirmation.

### Step 1 — Read state

Read `{{WIKI_DIR}}/CLAUDE.md` (schema) and `{{WIKI_DIR}}/index.md` (catalog).

### Step 2 — Reconstruct from conversation

From the conversation so far, extract what affects **current state of the project**:

- Components that were touched (code path → component name)
- New Quirks surfaced (traps that future work would hit if ignored)
- Changed understanding of components (Purpose drift, new Public API, new Dependencies)

**What does NOT belong in ingest:**

- "What I did this work unit" → that's git log
- "Decisions chronology" → that's the commit message body
- "Pending items" → that's the issue tracker
- "Plan/brainstorm context" → if it changed current state, the change goes into the affected component (Purpose update or Quirk); otherwise it lives in the commit body or evaporates

### Step 3 — Classify into buckets

Each piece of extracted content goes into one of these buckets:

| Bucket | Lands as |
|---|---|
| Reusable trap on a component that exists in `components/` | New Quirk subsection in that component |
| Changed understanding of a component (Purpose, Public API, Dependencies) | Edit to that component's body |
| Standalone-worthy pattern (rare — ~1 in every 5-15 work units; only if `docs/solutions/` exists) | Recommend `/ce:compound` at the end of ingest; do not write it from here. If the user already ran it, the brain Quirk should be a short pointer to the compound doc. |

**Pocket heuristic for the 4th bucket:** apply the test "If I started a brand-new project from scratch in 3 months, would this learning still help me?" — only if **yes**, recommend `/ce:compound`. **Do NOT recommend** for: trivial bug fixes, routine features following established patterns, refactors that don't teach anything new, or "I did what the plan said and it worked" cases. Most ingests should fire **zero** compound recommendations. If `docs/solutions/` does not exist at the repo root, skip this bucket entirely — the project does not use compound-engineering.

If a Quirk or change refers to a component that doesn't exist yet:
- If the component is critical: suggest the user run `/{{COMMAND_NAME}} document <subsystem>` first, then re-run `ingest`.
- If minor: skip it — the user can `document` later if it matters.

### Step 4 — Show plan, get confirmation

Before writing anything, show the user:

```
I will:
- Add Quirk to components/auth-service.md: "JWT refresh race on slow clients"
- Edit components/auth-service.md Public API: added /refresh endpoint
- Bump last_verified on components/{auth-service,session-store}.md to <today>

Confirm? [y/n/edit]
```

If `edit`: ask which item to change, apply the change, re-show the plan.
If `n`: abort, no writes.
If `y`: proceed.

### Step 5 — Apply

Write each piece per the schema in `{{WIKI_DIR}}/CLAUDE.md`:

**Quirk subsection** added to a component — format:
```markdown
### <short-quirk-name>

**Symptom:** <what you observe>
**Root cause:** <why it happens>
**Workaround:** <fix or avoid now>
**Prevention:** <how to avoid in future>
**Source:** <commit/file/issue>
```

**Component edit** — surgical change to Purpose, Public API, or Dependencies. Bump `last_verified: <today>` whenever the body or quirks are touched. Adjust `confidence` only if a human verified the change in this conversation; otherwise leave it.

### Step 6 — Health checks on what was touched

Run these checks on the new/edited content:

1. **Broken wikilinks** — every `[[components/...]]` resolves to an existing file
2. **Dead paths** — for any component touched, `path:` exists in the repo (`test -e <path>`)
3. **Commits do not exist in git** — for each SHA cited in a Quirk's Source line or component Sources, run `git cat-file -e <sha>` (or `git rev-parse --verify <sha>^{commit}`); flag any that fail. Catches truncated hashes (e.g. 6 chars instead of 7) and typos. The flag is informational — a SHA on an unmerged branch will fail the same way; the operator decides.
4. **`docs/solutions/` paths cited do not exist** — for each `repo:docs/solutions/...` reference, run `test -e <path>`; flag missing files. Catches paths written before `/ce:compound` ran or typos. Skip silently if `docs/solutions/` does not exist at all (the project does not use compound-engineering).
5. **Glossary candidates** — if the new/edited content uses domain terms that look project-specific (capitalized nouns repeated across nodes, jargon, acronyms) and `{{WIKI_DIR}}/glossary.md` does not define them, surface them as a recommendation to add. Never auto-add. Skip silently when the glossary is empty by design and the terms are common.

Report issues at the end. Do not block the write.

### Step 7 — Update index and log

Update `{{WIKI_DIR}}/index.md`:
- If a new component was implicitly created during ingest (rare — ingest does not create components, but if it edits a component's `last_verified`, no index change needed)
- Update the component's line if its Purpose-summary changed

Append to `{{WIKI_DIR}}/log.md`:
```
## [YYYY-MM-DD HH:MM] ingest | <component-1>, <component-2> [+N quirks, M edits]
```

If health checks found issues, append them as warnings under the log entry.

---

## query

Answer a question OR provide a context briefing using the brain as primary source. Mode is auto-detected from the input shape.

Arg: the input (rest of the line) — either a question or a topic/area/feature name.

### Step 0 — Intent detection

| Input shape | Mode |
|---|---|
| Contains `?` OR starts with an interrogative (`qué`, `cómo`, `por qué`, `dónde`, `cuándo`, `cuál`, `how`, `why`, `what`, `where`, `when`, `which`) | **Answer** |
| Plain noun, area name, feature description, or anything else | **Briefing** |

When ambiguous, default to **Briefing** (additive, never destructive). Briefing opens with a one-line summary, so a vague input still gets a useful first line.

### Mode A — Answer (focused Q&A)

1. Read `{{WIKI_DIR}}/index.md` first
2. If `{{WIKI_DIR}}/glossary.md` is non-empty (≥1 `### Term` heading beyond the placeholder) and the question uses domain-specific terms, read it to disambiguate
3. Identify candidate components related to the question
4. Open only the relevant components
5. If `docs/solutions/` exists at repo root, glob `docs/solutions/**/*.md` and check filename + first heading/frontmatter title for keyword overlap with the question. Open up to 2-3 best matches and use them as additional sources. List remaining matches (without opening) as candidates in `Related context`. If the directory does not exist, skip silently — never warn or suggest installing compound-engineering.
6. {{BACKEND_RULE}}
7. Answer the question directly
8. End with two blocks:
   ```
   ### Sources consulted
   - [[components/auth-service]] — API contract
   - `src/auth/refresh.ts:42` — current implementation
   - `docs/solutions/best-practices/jwt-refresh-race-2026-04-12.md` — pattern doc
   - [Notion: Auth Strategy](URL) — product context

   ### Related context
   - [[components/session-store]] — listed as `depended_by` in auth-service
   - `docs/solutions/best-practices/fastapi-background-tasks-own-db-session-2026-05-02.md` — adjacent pattern
   ```
   "Related context" is 2-3 entries max (wikilinks or solutions paths) — pointers for follow-up, no prose.

Never answer without citing.

### Mode B — Briefing (context for upcoming work)

The briefing combines **current state** (components) with **recent activity** (git log) — the brain's perspective plus what changed lately, so an agent or human starting work has both.

1. Read `{{WIKI_DIR}}/index.md` first
2. If `{{WIKI_DIR}}/glossary.md` is non-empty, scan it for matching terms
3. Identify components likely to be touched: match input keywords against component names, areas, tags, and Purpose summaries in `index.md`
4. For each matching component, load its **Quirks section in full** — this is what hurts most when ignored. Also note its `last_verified` date (freshness signal).
5. **Recent git activity** (hybrid step): for the matching components' `path:` values, run `git log --since="1 month" --oneline -- <path>` to surface recent commits in those areas. Limit to 5-10 most recent per area.
6. If `docs/solutions/` exists at repo root, glob filenames and list those with keyword overlap. If the directory does not exist, skip silently.
7. {{BACKEND_RULE}}
8. Output a structured briefing in chat:
   ```
   ## Briefing: <input>

   **One-line summary:** <if input matches a single component, its Purpose first sentence>

   ### Components likely to touch
   - [[components/X]] — <one-line Purpose> · N quirks · last_verified YYYY-MM-DD
   - [[components/Y]] — ...

   ### Quirks to watch for
   <full quirk subsections from the components above, copied verbatim with provenance>

   ### Recent activity (git, last month)
   <component X path>:
   - abc1234 — commit subject
   - def5678 — commit subject
   <component Y path>:
   - ...
   _(omit this block if no recent commits in any area)_

   ### Related learnings (docs/solutions/)
   - <filename> — <short description>
   _(omit this block if directory absent or no matches)_

   ### Sources consulted
   - [[index]] · [[components/X]] · [[components/Y]] · git log
   ```

Briefing is a map, not prose. Don't summarize components — point to them. The git activity adds chronology that the brain itself does not store.

### Empty-brain fallback (both modes)

If the brain has no relevant components:
- Greenfield mode: say so; suggest `/{{COMMAND_NAME}} document <subsystem>` to start populating.
- Legacy mode: say so; suggest `/{{COMMAND_NAME}} document <subsystem>` to bootstrap.

### Special case — exploratory query about repo structure

If the input asks "what subsystems are in this repo?" or similar, the agent may walk the repo tree to answer (Mode A), but **does not write any nodes**. The user can then decide which subsystems are worth `document`-ing.

---

## document

Create or update a `component` node. Used for legacy bootstrap or to explicitly document a subsystem outside of `ingest`.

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
