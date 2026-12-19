# Agent Development Instructions

This file is the canonical instruction set for all AI coding assistants working in this repository.

## Required Reading Before Making Changes

1. Read this file (`AGENTS.md`) completely before modifying any file.
2. Read the relevant documentation for your task:
   - [Product Specification](docs/product/PRODUCT.md)
   - [Roadmap](docs/product/ROADMAP.md)
   - [System Architecture](docs/architecture/ARCHITECTURE.md)
   - [Shared Contracts](docs/architecture/CONTRACTS.md)
   - [Architectural Decisions](docs/architecture/decisions/README.md)
   - [Development Guide](docs/engineering/DEVELOPMENT.md)
   - [Testing Guide](docs/engineering/TESTING.md)
   - [Evaluation Guide](docs/engineering/EVALUATION.md)
   - [Contributing Guidelines](CONTRIBUTING.md)

## Development Principles

- **Work within the assigned issue scope.** Do not expand scope beyond the linked issue or task specification.
- **Avoid unrelated refactoring.** Leave code outside your task untouched unless explicitly required.
- **Do not silently change shared interfaces.** Any change to API endpoints, schemas, or shared types must be coordinated and documented in [CONTRACTS.md](docs/architecture/CONTRACTS.md).
- **Respect existing architectural decisions.** Review [docs/architecture/decisions/](docs/architecture/decisions/README.md) before proposing structural changes.
- **Do not modify another contributor's work unnecessarily.** Keep diffs focused and reviewable.
- **Add appropriate tests for implemented functionality.** New behavior and bug fixes should include corresponding tests.
- **Run relevant tests before reporting completion.** Verify changes locally before opening or updating a pull request.
- **Never fabricate test results or performance measurements.** Report only observed outputs; if a check was not run, state that explicitly.
- **Never commit secrets or credentials.** Keep all sensitive values out of tracked files, commit messages, logs, and documentation.
- **Prefer simple, maintainable solutions.** Optimize for clarity and reliability under hackathon time constraints.
- **Avoid unnecessary dependencies and abstractions.** Add libraries or layers only when clearly justified.
- **Document significant architectural changes.** Record important decisions in [docs/architecture/decisions/](docs/architecture/decisions/README.md) and update relevant docs.
- **Report clearly upon completion.** Always summarize assumptions, changes made, tests executed, and remaining limitations.

## Git and Pull Request Rules

- **Do not push directly to `main`** after repository initialization.
- **Do not merge pull requests without explicit authorization** from a project maintainer.
- Use short-lived feature branches from `main` following the naming convention in [CONTRIBUTING.md](CONTRIBUTING.md).
- Use Conventional Commits (`feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `ci`, `perf`).
- Record AI tool usage transparently in [AI_DISCLOSURE.md](docs/hackathon/AI_DISCLOSURE.md) and, when applicable, public-safe Nexus evidence in [NEXUS_USAGE.md](docs/hackathon/NEXUS_USAGE.md).

## Hackathon Rules Reminder

For work on an issue or pull request, and before preparing the demo or submission, read the project-local [Fireworks Buildathon rules skill](.agents/skills/fireworks-buildathon-rules/SKILL.md). It distinguishes official event requirements from this repository's PR evidence practice.
