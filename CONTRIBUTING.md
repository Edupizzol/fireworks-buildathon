# Contributing Guide

This repository supports collaborative development between two software engineers and AI coding assistants for the Fireworks Ultra-fast Buildathon 2026 (Team HackatonBug).

All AI coding assistants must follow [AGENTS.md](AGENTS.md).

## Branching Strategy

We use `main` plus short-lived feature branches. Do not create a `develop` branch.

- `main` must remain clean and deployable.
- Do not push directly to `main` after initial repository setup.
- Create a short-lived branch from `main` for each issue and open a pull request when ready.

### Branch Naming Convention

```text
feat/<issue-number>-<short-description>
fix/<issue-number>-<short-description>
chore/<issue-number>-<short-description>
docs/<issue-number>-<short-description>
```

Example: `feat/12-add-evaluation-runner`

## Commit Messages

Use [Conventional Commits](https://www.conventionalcommits.org/).

Supported prefixes:

- `feat`: New functionality
- `fix`: Bug fix
- `refactor`: Code restructuring without behavior change
- `test`: Adding or updating tests
- `docs`: Documentation changes
- `chore`: Maintenance tasks and repository hygiene
- `ci`: Continuous integration and workflow changes
- `perf`: Performance improvements

Format:

```text
<type>: <concise imperative summary>
```

## Issues and Labels

Use the repository issue templates in `.github/ISSUE_TEMPLATE/` for features, bugs, and engineering tasks.

Standard repository labels:

- **Priority:** `priority:critical`, `priority:high`, `priority:medium`, `priority:low`
- **Area:** `area:backend`, `area:frontend`, `area:ai`, `area:infra`, `area:evaluation`, `area:documentation`
- **Type:** `type:feature`, `type:bug`, `type:refactor`, `type:research`, `type:testing`
- **Status:** `status:blocked`, `status:needs-review`

## Pull Requests

1. Link the related issue in the pull request description.
2. Fill out all sections of `.github/pull_request_template.md`.
3. Document any shared interface updates in [CONTRACTS.md](docs/architecture/CONTRACTS.md).
4. Ensure CI checks pass before requesting review.
5. Do not merge pull requests without explicit review or maintainer authorization.

## Security and Hygiene

- Never commit `.env` files, API keys, tokens, credentials, or private hackathon evidence.
- Keep `.env.example` updated when new environment variables are introduced.
- Keep documentation links valid and avoid trailing whitespace.
