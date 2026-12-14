# Repository Guidelines

## Project Overview

The workspace was empty before this file was added. Project purpose is not documented; do not infer requirements or technology choices from the directory name.

## Architecture & Data Flow

No application source, entry points, modules, or data flow exist in the inspected workspace. Architecture is not established. When implementation is added, update this section with its actual boundaries and how data moves between them.

## Key Directories

`docs/agents/` contains issue-tracker, triage-label, and domain-documentation rules. No application source or test directories exist yet.

## Development Commands

No build, test, lint, install, or run commands are defined. No manifests or automation scripts were found. Before running development commands, inspect any newly added manifests and use their declared scripts; do not assume commands such as `npm test` exist.

## Code Conventions & Common Patterns

Formatting, naming, error handling, async behavior, dependency injection, and state management patterns are not established. Follow actual neighboring code and tool configuration once available. Avoid introducing a framework or architectural layer solely to fill these gaps.

## Important Files

- `AGENTS.md`: repository guidance for AI assistants.
- No application entry points, key modules, configuration files, README, or other agent instruction files were found.

## Runtime/Tooling Preferences

No runtime version, package manager, lockfile, or tooling constraints are declared. There is no evidence for preferring Bun, Node.js, or another runtime. Establish tooling from project requirements and record the chosen versions and commands when configuration is added.

## Testing & QA

No tests, fixtures, test framework, CI configuration, or coverage targets were found. There is currently no repository-defined verification command. For documentation-only changes, check referenced paths and command claims against available files. When executable code is added, document its actual focused checks and coverage expectations here.

## Agent skills

### Issue tracker

Issues and specs use local Markdown under `.scratch/<feature-slug>/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Use the five default triage roles as local issue status strings. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: root `GLOSSARY.md` and `docs/adr/`. See `docs/agents/domain.md`.
