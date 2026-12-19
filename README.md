# CounterSpec

- **Hackathon:** Fireworks Ultra-fast Buildathon 2026
- **Team:** HackatonBug
- **Status:** CSL v1 contracts, runnable backend/frontend foundations, and single-origin container deployment.

Start with the [clean-checkout setup](docs/engineering/DEVELOPMENT.md#clean-checkout-setup) or [container deployment](docs/engineering/DEVELOPMENT.md#container-deployment-single-origin). No credentials are needed for the local health check, fixture demo, or CI.

## Repository Structure

```text
.
├── .github/            # Issue templates, PR template, and CI workflows
├── apps/
│   ├── backend/        # FastAPI application
│   └── frontend/       # React / TypeScript / Vite application
├── packages/
│   ├── shared/         # Shared utilities and libraries
│   └── contracts/      # Shared API and schema definitions
├── infrastructure/
│   ├── docker/         # Container definitions (pending)
│   └── deployment/     # Deployment configuration (pending)
├── tests/
│   ├── integration/    # Integration tests
│   ├── e2e/            # End-to-end tests
│   └── fixtures/       # Shared test fixtures
├── evaluation/
│   ├── benchmarks/     # Benchmark scripts and definitions
│   ├── datasets/       # Evaluation datasets
│   └── results/        # Recorded evaluation outputs
├── docs/
│   ├── architecture/   # System architecture, contracts, and ADRs
│   ├── product/        # Product specification and roadmap
│   ├── engineering/    # Development, testing, and evaluation guides
│   └── hackathon/      # Nexus usage, AI disclosure, submission, and demo docs
├── scripts/            # Repository automation and helper scripts
└── assets/             # Static assets and diagrams
```

## Documentation

### Collaboration and Agent Instructions

- [AGENTS.md](AGENTS.md) — Canonical instructions for AI coding assistants
- [CONTRIBUTING.md](CONTRIBUTING.md) — Branching, commits, labels, and PR workflow

### Product

- [Product Specification](docs/product/PRODUCT.md)
- [Roadmap](docs/product/ROADMAP.md)

### Architecture

- [System Architecture](docs/architecture/ARCHITECTURE.md)
- [Shared Contracts](docs/architecture/CONTRACTS.md)
- [Architectural Decisions (ADRs)](docs/architecture/decisions/README.md)

### Engineering

- [Development Guide](docs/engineering/DEVELOPMENT.md)
- [Testing Guide](docs/engineering/TESTING.md)
- [Evaluation Guide](docs/engineering/EVALUATION.md)

### Hackathon

- [Nexus Usage Log](docs/hackathon/NEXUS_USAGE.md)
- [AI Assistance Disclosure](docs/hackathon/AI_DISCLOSURE.md)
- [Submission Checklist](docs/hackathon/SUBMISSION.md)
- [Demo Plan](docs/hackathon/DEMO.md)
