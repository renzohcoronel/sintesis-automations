<!-- dev-brain:start -->

## Knowledge base — `{{WIKI_DIR}}/`

This project has a structured wiki at `{{WIKI_DIR}}/`. **It captures the current state of the project** — subsystems, their public API, dependencies, and known quirks. History (chronology, who-did-what) lives in `git log` and the issue tracker, not here.

**Before starting any non-trivial work on this codebase:**

1. Read `{{WIKI_DIR}}/CLAUDE.md` for the brain's schema and rules.
2. Read `{{WIKI_DIR}}/index.md` to see what's already documented.
3. For any component being modified, read `{{WIKI_DIR}}/components/<name>.md` if it exists — pay special attention to the **Quirks** section.

**Slash command:** `/{{COMMAND_NAME}}` operates the brain.

| Subcommand | Use it to |
|---|---|
| `/{{COMMAND_NAME}} query <input>` | Read the brain — answer a question (input contains `?` or starts with an interrogative) or get a briefing for upcoming work on an area/feature (any other input). Briefing combines components + recent git activity. |
| `/{{COMMAND_NAME}} ingest` | Update components based on recent work — Quirks, Purpose refresh, `last_verified` bump. Does not create new files. |
| `/{{COMMAND_NAME}} document <subsystem>` | Build a component node for a single subsystem |
| `/{{COMMAND_NAME}} explore [--docs <path>]` | Read-only repo scan listing subsystem candidates |

**Provenance rule:** any claim written to the brain must have a source — commit SHA, file path, or external URL. No exceptions.

<!-- dev-brain:end -->
