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

At the candidate below, the deterministic script runs `make test`, `make schema-check`, `make typecheck`, `make build`, single-worker Playwright, and a tracked-file/bundle marker scan. It does **not** run frontend unit tests, the evaluation suites, the Docker quickstart, or replay previously downloaded ZIPs; run those separately. Explicitly disable all live switches when running provider-free QA.

The preliminary deterministic pass ran:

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

These are historical results, not candidate test counts or fresh provider evidence.

### Candidate verification — 2026-12-20 (Brasília)

**GO for the release candidate and public deployment; remaining items are human submission tasks, not release blockers.** Candidate: `e982578844ff19582fa6857e2d992c1527565b35`. Fresh-session clean-checkout QA with Eduardo and Codex; Heitor was unavailable. This was not independent human QA or a fresh live inference rehearsal. No inference/provider calls or Nexus consumption analysis were performed. The public Render URL initially timed out during this pass and was confirmed recovered afterward; the original timeout and recovery are recorded below.

#### Clean checkout and observed results

Inspected `scripts/release_qa.sh` and its opt-in live entry points before execution. It is appropriate for deterministic QA with live switches disabled: it creates its own disposable clone, checks initial cleanliness, installs locked dependencies, and deletes only its own temporary checkout on exit. Its `git diff --check HEAD` checks working-tree differences, not all committed lines; the supplemental audit checked the whole candidate tree. No source, test, solver, schema or benchmark edits were used.

Used an anonymous HTTPS `git clone --no-hardlinks` into a separate directory for supplemental checks and explicitly verified `git rev-parse HEAD` and empty `git status --porcelain --untracked-files=all` before setup. The release script made a second disposable clone of the same exact SHA. Used a minimal environment without runtime credentials or Git user config for the script; keep runtime environment files unloaded for all commands below. For the script, `COUNTERSPEC_RELEASE_LIVE=0`, `COUNTERSPEC_LIVE_SMOKE=0`, and `COUNTERSPEC_WORKFLOW_LIVE=0`. uv **0.13.17**, CPython **3.12.16**, pytest **8.4.2**, Node **24.16.0**, npm **11.13.0**, Playwright **1.66.1**. Dependency caches and the installed matching Chromium shell were reused; neither clone reused a virtualenv or `node_modules`. Browser download itself was not rerun.

```bash
sha=e982578844ff19582fa6857e2d992c1527565b35
repo=https://github.com/Edupizzol/fireworks-buildathon.git
git clone --no-hardlinks "$repo" "$checkout"
git -C "$checkout" checkout --detach "$sha"
test "$(git -C "$checkout" rev-parse HEAD)" = "$sha"
test -z "$(git -C "$checkout" status --porcelain --untracked-files=all)"
export COUNTERSPEC_RELEASE_LIVE=0 COUNTERSPEC_LIVE_SMOKE=0 COUNTERSPEC_WORKFLOW_LIVE=0
# On a fresh host, omit SKIP_BROWSER_INSTALL or install the pinned shell first.
RELEASE_QA_REPO_URL="$repo" SKIP_BROWSER_INSTALL=1 bash scripts/release_qa.sh "$sha"

cd "$checkout"
uv sync --locked --offline --all-packages
npm ci --offline --no-audit --no-fund
(cd evaluation/datasets/holdout && sha256sum -c SHA256SUMS)
.venv/bin/python -m pytest -q tests/evaluation/test_holdout.py
.venv/bin/python -m pytest -q tests/evaluation/test_cs16_benchmark.py \
  tests/evaluation/test_cs26_pt_br.py tests/evaluation/test_cs28_coding_agents.py \
  tests/evaluation/test_cs34_unseen.py
node --test --test-isolation=none apps/frontend/src/{exploration,prototype,components}/*.test.ts
git diff --check "$(git hash-object -t tree /dev/null)" HEAD
```

| Check | Observed result |
| --- | --- |
| `make test-contracts` | **154 passed** (12.18 s). |
| `make test-backend` | **508 passed**, **2 skipped** (10.50 s); both skips require the real provider. |
| `make test-differential` | **79 passed** (6.79 s), including forced inconclusive outcomes. |
| `make schema-check`, `make typecheck`, `make build` | All passed; schemas up to date; Vite built 52 modules. |
| `npx playwright test --workers=1` | **30 passed** (30.8 s); checkout and grade browser downloads each gave `correct=pass wrong=fail (witness)`. |
| Frontend Node unit tests | **37 passed**, 0 skipped or failed. |
| Frozen holdout integrity and pytest | `holdout.json: OK`; **9 passed** (0.52 s). |
| Offline benchmark/runner tests (CS-16/26/28/34) | **16 passed** (0.64 s). No benchmark rerun against a provider; historical results are unchanged. |
| Docker quickstart | `docker build --no-cache -t counterspec:cs23-e982578 .` succeeded (image `18f954f60dbd`). `docker run -d --rm --name counterspec-cs23-e982578 -p 127.0.0.1:18223:8000 counterspec:cs23-e982578` ran as `10001:10001`, without credentials or mounts. `curl -fsS http://127.0.0.1:18223/health` gave `{"status":"ok"}`; Chromium loaded the root and all three static domains at 1366×768 and 390×844 without page errors or horizontal overflow. Local no-key `POST /analyze` returned `503 unavailable_dependency` for `extraction`; no fixture substitution. Stopped the QA container. Port 8000 was already occupied; the first launch failed to bind, then passed on 18223. |

One supplemental offline npm setup initially selected the host Node/npm and default empty cache; it failed with `ENOTCACHED`. Reran with the pinned Node/npm and the populated package cache, and install and unit tests passed. The release-script run used the pinned tools throughout. The supplemental ASGI probe also did not finish inside the sandbox; the credential-free rerun outside it passed. None of these setup issues reproduced as a candidate failure.

#### Flow coverage

| Requirement | Observed verification |
| --- | --- |
| Checkout and second domain | Fresh scripted checkout and grade passed from requirements through grounding, verified comparison, clarification, and downloaded ZIP execution (`workflow.spec.ts`). Employment additionally passed fixture/API replay and browser rendering; no new live employment test. |
| Explicit and unseen input | The committed single-reading inventory tests passed (UI shows one reading, not agreement). A separate fresh, scripted ASGI probe used an archive-humidity alarm at strictly above 73 percent (`0..100`): HTTP 200, exact grounded source/provenance, one reading, zero pairs, all **101/101** concrete outputs matched `humidity > 73`. Only the completion was scripted; this checks the pipeline, not unseen model extraction. CS-34 unseen-domain integrity/scoring also passed offline. |
| Missing, unsupported, outage, inconclusive | Backend and browser exercised structured missing information rather than invented facts, unsupported status without fabricated output, simulated provider outage distinct from missing facts, and solver `UNKNOWN` that does not imply equivalence or permit unresolved export. Docker separately exercised the unconfigured provider. |
| CS-29 equivalence and CS-30 minimization | Scoped displayed-grade equivalence groups; comparison including pass/fail diverges. Solver/API and browser tested original versus replayed minimized witnesses, proof labels, and timeout fallback to the original witness without claiming minimality. |
| Clarification and export | Ranked clarification, choice history and undo, no silent selection, and confirmation gate before download. Fresh browser exports and existing Render ZIPs were executed separately. |
| CS-15 simulation, CS-31 transformations, CS-33 explorer | Deterministic bounded impact sampling and API/UI rendering; evidence-backed transformation and explicit-rule suppression tests; synchronized trace explorer, first differing step, and witness switching. The full CS-31 rules are not all automatic live rewrites (see [extraction limits](../engineering/EXTRACTION.md#live-reliability-correction-2026-12-20)). No unshipped M5 experiment is a gate. |

#### Historical Render evidence; new offline ZIP execution

The supplied `verification-log.json` recorded **two prior** live analyses: checkout HTTP 200 in **3,207 ms**, $43.75 → inclusive yes / strict no; grade HTTP 200 in **7,799 ms**, 8.36 → compare rounded yes / compare original no. It recorded same-origin traffic, no analysis on opening or static fixtures, and successful clarification/download evidence. The log and screenshots do not independently identify the deployed Git SHA; current public reachability was confirmed separately after recovery. No live analysis, clarification or download was repeated in this QA.

Both supplied ZIPs passed `unzip -t`. Checked the five expected members, source/preset equality, chosen option against the clarified specification, candidate ID against the historical log, and byte equality of the executable test to the candidate's generated test source before execution. In the following command, `<candidate-id>` means the clarified specification's sole interpretation ID, **not** the option slug in the adjacent `*-confirmed.txt` file:

```bash
.venv/bin/python tests/e2e/verify_workflow_zip.py <checkout-or-grade> <zip> <candidate-id>
```

Also reran the standalone suite per archive in a temporary directory using separately written correct/wrong `implementation.evaluate` functions and `python -I -B -m pytest -c /dev/null -q --junitxml=result.xml test_acceptance.py` (plugin autoload disabled). Compared the archived CSL against direct policy oracles over the full declared one-input domains. These exhaustive comparisons apply to the two **selected** readings, not to export coverage in general.

| Previously downloaded ZIP | New corrected run | New wrong run | Direct oracle against archived CSL |
| --- | --- | --- | --- |
| `checkout-acceptance.zip` (strict) | **8 passed**, exit 0 | **7 passed, 1 failed**, exit 1 at the 4,375-cent witness | **12,741/12,741** |
| `grade-acceptance.zip` (compare rounded) | **22 passed**, exit 0 | **19 passed, 3 failed**, exit 1 including the 836-tick witness | **1,201/1,201** |

Archive SHA-256: checkout `6749846081a92b975795170a18c4859831528f44007cc29e87aa02d46fa34d76`; grade `2495e937f766f3f78f1d4e5aa38801c4a737f8e87d7ddfbd27350933b2314345`. Raw evidence and downloads remain outside Git.

#### Acceptance checklist and release gate

- [x] Exact candidate SHA and observed commands/results recorded here.
- [x] All core multi-domain flows, exported Pytest checks **and public links** pass. Deterministic flows and both historical ZIPs passed. Anonymous Git clone and GETs of the GitHub repo, commit, #23, submission doc, and the official rules/submission/rubric pages succeeded (HTTP 200). The [Render deployment](https://fireworks-buildathon.onrender.com/) initially returned no HTTP response within 90 seconds, then recovered; recovery evidence is recorded below. Live unseen/model evaluation and fresh live ZIP download were intentionally not run.
- [x] No credential or private-evidence findings in the inspected release scope: 307 tracked files, the local Vite build and the Docker same-origin frontend bundle, observed QA logs, provided Render verification log, both archives, and 13 Render screenshots (visual review, metadata and OCR-assisted checks). Whole-tree whitespace and 170 relative Markdown references across 37 files passed. This is a scoped audit, not proof about all history, private service logs or an unprovided final recording. No final demo video was available for inspection.

**Public deployment timeout and recovery (separate from candidate code):** During the initial QA pass, DNS and certificate-verified TLS completed, but the service sent no HTTP response bytes even for `/health`. `/`, `/?view=fixtures`, and `/health` each timed out after 90 seconds; a 35-second IPv4 `/health` retry and a 22-second HTTP/1.1 retry through the other DNS address also timed out. The local same-origin image passed and the Render corporate site responded, isolating the observed failure to availability of the public service path from this session, not to a confirmed application defect or provider outage. The blocker was subsequently resolved. Eduardo confirmed `GET /health` returned HTTP 200 with `{"status":"ok"}` in 0.209641 seconds. Render logs confirmed successful application startup, Uvicorn listening on `0.0.0.0:10000`, successful health checks, and HTTP 200 for the root and frontend assets. An additional external browser verification confirmed the public homepage, healthy backend indicator, correct default checkout preset, and all three offline domains. A follow-up anonymous GET from this QA session returned `/health` HTTP 200 in 0.205911 seconds with `{"status":"ok"}` and `/` HTTP 200 in 0.190302 seconds. The deployed Git SHA was not independently identified from the public response or the historical log, and no fresh live inference or live ZIP download was performed. The initial timeout's underlying Render cause was not established.

**Known limitations:** Render cold-start latency remains an operational limitation: the initial timeout and the subsequent sub-second warm responses do not establish first-visit latency after an idle period. Complex checkout extraction still rejects or can miss intended readings; valid/replayed CSL is not proof of faithful natural-language capture. Do not generalize the two rehearsed live examples or advertise general extraction reliability. See [extraction follow-up](../engineering/EXTRACTION.md#source-consistency-gate-2026-12-20). The deterministic and historical evidence remains separate from live provider performance.

**Human handoff:** Eduardo/Heitor should review this record; independent human QA was not performed. The submitting builder must record and review the human-narrated video (label any replay), inspect the actual cut for credentials/private evidence, verify final links incognito, and coordinate per-builder private Nexus evidence/readiness before submitting once and retaining confirmation. The official pages checked on December 20 list the cutoff as **December 20, 2026, 8:59 p.m. PST / December 21, 2026, 01:59 Brasília**. No new Nexus figures are claimed here.
