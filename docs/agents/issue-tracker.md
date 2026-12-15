# Issue tracker: Local Markdown

Issues and specs live as Markdown files under `.scratch/`.

## Conventions

- One feature per directory: `.scratch/<feature-slug>/`.
- Specs: `.scratch/<feature-slug>/spec.md`.
- Implementation tickets: `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01`, one file per ticket.
- Record triage state in a `Status:` line near the top of each issue. Use the strings in `triage-labels.md`.
- Keep triage `Status:` for triage only. After implementation, add an **Implemented:** line with the short commit SHA in backticks near the top and record validation notes or follow-up fixes under `## Comments`.
- Append conversation under `## Comments` at the bottom of the issue.

## Publishing and fetching

When a skill says to publish, create the appropriate file under `.scratch/<feature-slug>/`, creating directories as needed. When fetching a ticket, read the referenced file; resolve a supplied number within its feature directory.

## Wayfinding operations

- Map: `.scratch/<effort>/map.md`, with Notes, Decisions so far, and Fog sections.
- Child tickets: `.scratch/<effort>/issues/NN-<slug>.md`, numbered from `01`, with the question in the body.
- Record `Type:` as `research`, `prototype`, `grilling`, or `task`. Wayfinding tickets use `Status: claimed` or `Status: resolved` once claimed or resolved, rather than triage role strings.
- Record dependencies as `Blocked by: NN, NN`. A ticket is unblocked when all listed tickets are resolved.
- Frontier: select the first numbered open, unblocked, unclaimed ticket.
- Claim: save `Status: claimed` before starting work.
- Resolve: append the answer under `## Answer`, save `Status: resolved`, then add a gist and ticket link under `## Decisions so far` in the map.
