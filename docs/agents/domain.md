# Domain Docs

## Layout and reading rules

This repository uses a single context: `GLOSSARY.md` at the root and ADRs under `docs/adr/`.

Before exploring code, read the root glossary and ADRs relevant to the area being changed. If a root `GLOSSARY-MAP.md` exists later, follow it to the relevant context glossaries and also check `src/<context>/docs/adr/` for context-specific decisions.

If these files are absent, proceed silently. Do not flag their absence or suggest creating them upfront. The `/domain-modeling` skill creates them lazily when terms or decisions are resolved.

## Vocabulary

Use glossary terms in issue titles, proposals, hypotheses, and test names. Avoid synonyms the glossary explicitly rejects. For a missing concept, reconsider whether it belongs to the domain; note genuine vocabulary gaps for `/domain-modeling`.

## ADR conflicts

Explicitly identify any existing ADR your proposal contradicts and explain why reopening that decision is justified.
