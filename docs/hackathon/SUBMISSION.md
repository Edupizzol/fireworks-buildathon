# Hackathon Submission Checklist

Use this checklist to verify readiness before submitting the HackatonBug entry for Fireworks Ultra-fast Buildathon 2026.

## Checklist

- [ ] **Public repository:** Repository is public, clean, and has an accurate README and project title.
- [ ] **Working demonstration:** Application runs reliably end-to-end on the target demo environment.
- [ ] **Human-narrated demo video:** Recorded, audible, clear, and within submission time limits.
- [ ] **Team information:** Team name (`HackatonBug`) and all contributor details verified.
- [ ] **Project description:** Accurate summary of problem, solution, architecture, and measured results.
- [ ] **Nexus usage evidence for each contributor:** Public-safe entries completed in [NEXUS_USAGE.md](NEXUS_USAGE.md) for every team member.
- [ ] **AI assistance disclosure:** Up to date and accurate in [AI_DISCLOSURE.md](AI_DISCLOSURE.md).
- [ ] **Reproducibility:** Setup and run instructions verified from a clean environment; `.env.example` is complete and no secrets are committed.
- [ ] **Known limitations:** Honest summary of current constraints and unimplemented scope documented.
- [ ] **Final submission confirmation:** Submission form completed, links verified in an incognito session, and confirmation saved.

## CS-23 clean-checkout release verification

Use the repository's clean-checkout script against the final candidate SHA. It clones the public repository into a temporary directory, checks out the exact commit, installs locked dependencies, and runs the release checks without relying on local state.

```bash
# Deterministic clean-checkout pass:
bash scripts/release_qa.sh <candidate-sha>

# Full clean-checkout pass with live inference (load the runtime environment first):
COUNTERSPEC_RELEASE_LIVE=1 bash scripts/release_qa.sh <candidate-sha>
```

The deterministic pass runs:

- `make test` — contracts (154 tests), backend (419 passed, 2 live-smoke skips), and CS-17 differential tests (79 passed);
- `make schema-check`, `make typecheck`, and `make build`;
- `npx playwright test --workers=1` — 26 browser tests, including checkout and grade clarification → ZIP → exported Pytest (`correct=pass wrong=fail`), missing-fact/provider-failure controls, and `UNKNOWN`/`UNSUPPORTED` state samples;
- `git diff --check` and a secret audit across tracked files and the built frontend bundle.

When `COUNTERSPEC_RELEASE_LIVE=1` is set, it also runs the live checkout/education extraction smoke, the live multi-domain browser workflow, and `scripts/release_qa_live.py`, which checks an unseen inventory-domain prompt (24 units → reorder, 25 units → no reorder) through the production factory and prints only sanitized status.

### Preliminary pass (not the final release candidate)

Recorded on 2026-12-19 against `0163d81` with uv 0.13.17, Node 24.16.0, and npm 11.13.0:

| Check | Observed result |
| --- | --- |
| Contracts | 154 passed (49.40 s) |
| Backend | 419 passed, 2 skipped (38.88 s) |
| CS-17 differential | 79 passed (31.98 s) |
| Schema / typecheck / build | Passed; schemas up to date |
| Browser smoke (`--workers=1`) | 26 passed (1.1 m); checkout and grade exported Pytest both `correct=pass wrong=fail (witness)` |
| Whitespace / secret audit | Passed across 280 tracked files and the built frontend bundle |
| Live unseen inventory prompt (separate branch run) | `inventory: live CSL v1 accepted; 2 grounded spans; boundary outputs verified` |

This is a preliminary pass only. The final CS-23 record must be appended here after the release candidate is frozen (after the remaining M4 items such as #19 and #21), with the exact SHA, observed outputs, and fresh-session public-link check. Do not block release verification on unshipped M5 optional experiments.
