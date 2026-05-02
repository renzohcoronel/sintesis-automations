# Sources templates — choose one based on BACKEND_TYPE

**Note:** `sources.md` is only generated when `BACKEND_TYPE` is `A` (Notion) or `C` (other tool). For `B` (local files only) and `D` (none), no file is created — `sources:` frontmatter uses `repo:<path>` directly.

---

## TEMPLATE A — Notion (BACKEND_TYPE=A)

```markdown
# {{WIKI_DIR}} — External Sources

> Registry of external sources referenced by brain nodes.
> Short IDs on the left are used in `sources:` frontmatter fields like `notion:onboarding`.
>
> **Notion is the source of truth for product context.**
> Brain nodes point to Notion pages with short IDs. When a query needs fresh content,
> Claude uses `mcp__notion__notion-fetch` with the URL below — never the cached summaries here.

## Notion

| ID | Title | URL | Last seen |
|---|---|---|---|
| `notion:example` | Example page title | https://www.notion.so/... | YYYY-MM-DD |

_Add entries as Claude references new Notion pages._

## Repo (optional shortcuts)

| ID | Path | Purpose |
|---|---|---|

_Optional. `repo:<path>` works inline in node frontmatter without needing a shortcut here._
```

---

## TEMPLATE C — Other tool (BACKEND_TYPE=C, e.g., Linear, Azure DevOps, Jira, Confluence)

```markdown
# {{WIKI_DIR}} — External Sources

> Registry of external sources referenced by brain nodes.
> Short IDs on the left are used in `sources:` frontmatter fields like `{{BACKEND_NAME_LOWER}}:TICKET-42`.
>
> **{{BACKEND_NAME}} is the source of truth for [product context / tickets / specs — edit].**
> When a query needs fresh {{BACKEND_NAME}} content, Claude [access instructions — describe how: MCP, CLI, manual fetch].
> Don't answer from cached summaries here — they are a directory.

## {{BACKEND_NAME}}

| ID | Title | URL | Type | Last seen |
|---|---|---|---|---|
| `{{BACKEND_NAME_LOWER}}:example` | Example entry | https://... | ticket / page / spec | YYYY-MM-DD |

_Add entries as Claude references new {{BACKEND_NAME}} items._

## Repo (optional shortcuts)

| ID | Path | Purpose |
|---|---|---|

_Optional. `repo:<path>` works inline._
```
