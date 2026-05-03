# brain — Glossary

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
