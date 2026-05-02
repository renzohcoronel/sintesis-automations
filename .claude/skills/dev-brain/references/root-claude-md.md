<!-- dev-brain:start -->

## Knowledge base — `{{WIKI_DIR}}/`

This project has a structured wiki at `{{WIKI_DIR}}/`. It contains session notes from past work and component documentation (with known quirks of each subsystem).

**Before starting any non-trivial work on this codebase:**

1. Read `{{WIKI_DIR}}/CLAUDE.md` for the brain's schema and rules.
2. Read `{{WIKI_DIR}}/index.md` to see what's already documented.
3. For any component being modified, read `{{WIKI_DIR}}/components/<n>.md` if it exists — pay special attention to the **Quirks** section.

**Slash command:** `/{{COMMAND_NAME}}` operates the brain.

| Subcommand | Use it to |
|---|---|
| `/{{COMMAND_NAME}} query <q>` | Read the brain — answer a question with citations from the wiki and the repo |
| `/{{COMMAND_NAME}} ingest` | Update the brain after a session — capture what was done and the lessons learned |
| `/{{COMMAND_NAME}} document <subsystem>` | Build a component node for a single subsystem |
| `/{{COMMAND_NAME}} explore [--docs <path>]` | Read-only repo scan listing subsystem candidates |

**Provenance rule:** any claim written to the brain must have a source — commit SHA, file path, or external URL. No exceptions.

<!-- dev-brain:end -->
