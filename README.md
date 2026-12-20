# CounterSpec

CounterSpec turns ambiguous software requirements into bounded, competing formal readings, verifies exactly where those readings disagree, asks a person to choose, and exports a Pytest acceptance suite. It is designed for product engineers, API integrators, QA engineers, and technical reviewers who need to turn phrases such as “over $100”, “rounded to one decimal place”, or “10% off” into behavior without silently choosing one interpretation.

It was built by Team HackatonBug — Eduardo Dal Pizzol (`Edupizzol`) and Heitor Ricardo (`HeitorM50`) — for the Fireworks Ultra-fast Buildathon 2026. The language-understanding step is deliberately separate from proof: an LLM may propose readings and evidence, but only validated CSL, a Z3 comparison, and independent concrete replay can produce a reported witness.

## The problem in one example

A policy says: “Students pass with a minimum grade of 7.0. Grades are rounded to one decimal place.” Two qualified implementers can disagree:

- **A — round first:** `6.97` becomes `7.0`, then meets the cutoff, so the student passes.
- **B — compare first:** `6.97` is below `7.0`, so the student fails. The displayed grade is still `7.0`.

The committed education oracle records both outputs at grade ticks `697` (that is, `6.97` at scale 2):

| Reading | Displayed | Passed |
| --- | ---: | --- |
| A (`round_first`) | `700` ticks (`7.00`) | `true` |
| B (`compare_first`) | `700` ticks (`7.00`) | `false` |

Across the declared `0.00`–`10.00` domain (1,001 possible hundredth-grade values), the oracle records exactly five disagreements (`695`–`699` ticks) and 996 agreements. If only the displayed grade is observable, the readings are equivalent across that domain; with `passed` observable, they are not. CounterSpec’s comparison is therefore scoped to declared inputs, bounds, and observables—not a claim about unspecified intent.

A checkout variant is just as concrete. For a member with a `11000`-cent subtotal, the committed checkout oracle records `$77.00` for additive discounts with shipping assessed before discounts, `$87.00` for additive discounts with shipping assessed after discounts, `$79.20` for the corresponding sequential reading, and `$89.20` for sequential-after.

## What CounterSpec does

1. **Extract and ground.** With optional live inference configured, the requirement, evidence quotes, assumptions, missing facts, unsupported boundaries, and candidate interpretations are returned as CounterSpec Language (CSL) v1. The server inserts source quotes and validates structure, provenance, types, units, and candidate behavior.
2. **Compare within bounds.** The symbolic solver checks domain-wide numerical safety and asks whether candidate observables can differ. A `DIVERGENT` result is accepted only after independent concrete replay produces a witness. `EQUIVALENT_WITHIN_DOMAIN` means no observable disagreement exists within the declared domain—not that either natural-language reading is “correct.”
3. **Clarify with a human.** The workbench ranks a useful question when a verified disagreement remains, preserves an ordered and reversible decision history, and does not invent missing facts.
4. **Export acceptance tests.** After an explicit choice, the service revalidates and replays the selected candidate, generates boundary/nominal/witness cases, and returns a ZIP containing JSON data and a standalone Pytest suite. The exported tests run against an `implementation.evaluate(inputs)` function without requiring CounterSpec or the service.

For the grade example, CounterSpec does not tell you whether “round first” or “compare first” was intended. It shows the five-value disagreement zone, asks which reading was meant, and exports a test that can fail an implementation using the wrong one.

## Credential-free quickstart

Build the committed single-origin image, run it, and open the bundled static example. These steps need no provider key:

```bash
docker build -t counterspec .
docker run --rm -p 8000:8000 --name counterspec counterspec
curl --fail http://127.0.0.1:8000/health
```

Open [`http://127.0.0.1:8000/`](http://127.0.0.1:8000/) for the workbench, or [`http://127.0.0.1:8000/?view=fixtures`](http://127.0.0.1:8000/?view=fixtures) for the explicitly labelled **Static example mode (not live)**. Without inference credentials, `/analyze` returns a structured `503 unavailable_dependency`; it never silently substitutes fixture output. Submitted-CSL routes, health, evaluation, comparison, clarification, and export remain available.

## Optional live inference

Live extraction uses a dedicated, server-side runtime credential. Do not put the key in a build argument, frontend variable, repository file, screenshot, or command-line argument. In a private shell:

```bash
export COUNTERSPEC_INFERENCE_MODEL='YOUR_MODEL_ID'
read -rs -p 'Runtime inference key: ' COUNTERSPEC_INFERENCE_API_KEY; printf '\n'
export COUNTERSPEC_INFERENCE_API_KEY
# Optional: export COUNTERSPEC_INFERENCE_BASE_URL='https://api.fireworks.ai/inference/v1'
# Optional for Fireworks reasoning models: export COUNTERSPEC_INFERENCE_REASONING_EFFORT=none
# Optional: export COUNTERSPEC_INFERENCE_SEED=0
docker run --rm -p 8000:8000 \
  -e COUNTERSPEC_INFERENCE_MODEL \
  -e COUNTERSPEC_INFERENCE_API_KEY \
  -e COUNTERSPEC_INFERENCE_BASE_URL \
  -e COUNTERSPEC_INFERENCE_REASONING_EFFORT \
  -e COUNTERSPEC_INFERENCE_SEED \
  counterspec
unset COUNTERSPEC_INFERENCE_API_KEY
```

The provider must support Fireworks-style recursive JSON Schema structured output. The server enforces a 10,000-code-point requirement, at most two provider calls per `/analyze` (one possible repair), a 20-second cap per call, and a 45-second total analysis budget. Provider failures do not become fixture data. See [extraction details](docs/engineering/EXTRACTION.md).

## Architecture

```mermaid
flowchart LR
    req["Natural-language requirement"] --> extract["Grounded extraction<br/>(optional live LLM)"]
    extract --> csl["CSL v1 candidates,<br/>evidence, missing facts"]
    csl --> validate["CS-01 structure +<br/>CS-04 semantic validation"]
    validate --> compare["CS-05 Z3 comparison<br/>and numerical safety"]
    compare --> replay["CS-03 independent<br/>concrete replay"]
    replay --> witness["Verified witness or<br/>bounded equivalence"]
    witness --> clarify["CS-10 human clarification<br/>with reversible history"]
    clarify --> export["CS-12 acceptance-test ZIP"]
    witness --> ui["React analysis workbench,<br/>traces and sampled impact"]
    export --> pytest["Standalone Pytest suite"]
```

The runtime is stateless and single-origin. The FastAPI backend serves the compiled React frontend and API. Detailed boundaries and decisions are in the [system architecture](docs/architecture/ARCHITECTURE.md), [shared contracts](docs/architecture/CONTRACTS.md), and [architecture decision records](docs/architecture/decisions/README.md).

## CSL v1 support

CSL is a versioned JSON envelope, not a free-text programming language. It supports:

- **Types:** exact `int`; fixed-point `decimal` as integer ticks with scale 1–6; and `bool`. JSON floats, numeric strings, NaN/Infinity, and booleans-as-integers are rejected.
- **Operators (26 total):** `const`, `var`, `ref`, `add`, `sub`, `mul_const`, `div_const`, `neg`, `abs`, `min`, `max`, `and`, `or`, `not`, `implies`, `xor`, `eq`, `neq`, `gt`, `gte`, `lt`, `lte`, `ite`, `round`, `floor`, and `ceil`.
- **Definitions:** ordered, acyclic named expressions with forward references and cycles rejected.
- **Candidates:** every interpretation assigns every declared ambiguity and produces every declared output. At most 8 inputs, outputs, interpretations, ambiguities, and concrete input values are accepted; at most 28 solver pair attempts are attempted.
- **Bounds:** literal/input/computed AST results are bounded to `±(2^53 - 1)`. Numeric input domains are inclusive and use raw integers or decimal ticks. Expression bundles are limited to 256 nodes and reference-expanded depth 24.
- **Units and scales:** no implicit unit or scale conversion. `div_const` specifies an exact target scale and rounding mode.
- **Rounding:** `HALF_UP` (ties away from zero), `HALF_EVEN` (ties to even), `FLOOR` (negative infinity), `CEIL` (positive infinity), and `TRUNCATE` (toward zero). All arithmetic uses integer/rational semantics, never binary floating point.
- **Deliberate exclusions:** variable multiplication or divisors, nonlinear arithmetic, loops, recursion, mutable state, external calls, implicit conversions, and executable model code.

The full grammar and generated schemas are in [CONTRACTS.md](docs/architecture/CONTRACTS.md).

## Exact development and verification commands

For local development, use GNU Make, uv 0.13.17, Python 3.12, and Node.js 24.16.0:

```bash
nvm install
nvm use
make setup
make browser
make check
```

In separate terminals, launch the development servers with `make backend` and `make frontend`, then open `http://127.0.0.1:5173`.

Focused and full checks:

```bash
make test-contracts     # CSL contract suite and schema generation
make test-backend       # interpreter, solver, API, replay, and integration suites
make test-differential  # CS-03 / CS-05 / exhaustive small-domain checks
make test               # all three Python suites
make schema-check
make typecheck
make build
make smoke
make check              # core Python, schema, TypeScript, build, and browser checks
```

For the browser export workflow, resolve clarification in the workbench, select **Confirm and download ZIP**, then verify the downloaded artifact:

```bash
uv run --locked --package counterspec-backend python tests/e2e/verify_workflow_zip.py \
  checkout /path/to/counterspec-acceptance.zip <confirmed-interpretation-id>
```

This checker intentionally accepts only the checkout and grade artifacts produced by this repository’s workflow, not arbitrary downloaded ZIPs. The deterministic browser equivalent is `npm run smoke -- workflow.spec.ts`.

## Recorded benchmarks

The numbers below are copied from committed sanitized reports and checked against this branch’s files. They are descriptive results from small synthetic datasets on 2026-12-19—not population estimates, production measurements, or universal correctness claims.

### CS-16 frozen 30-example holdout

The same recorded model (`accounts/fireworks/models/deepseek-v4p1-flash`, temperature 0, seed 0, non-reasoning mode) was used for CounterSpec and for a direct-annotation baseline:

| Metric | CounterSpec | Direct baseline |
| --- | ---: | ---: |
| Interpretation-set accuracy | 15/30 (0.500) | 4/30 (0.133) |
| Category accuracy | 15/30 (0.500) | 7/30 (0.233) |
| Abstention accuracy | 11/12 (0.917) | 2/12 (0.167) |
| Witness validity on divergent pairs | 11/11 (1.000) | N/A (0 pairs) |
| Solver completion on attempted pairs | 11/11 (1.000) | N/A (0 pairs) |
| Latency median / p95 | 3653.18 / 11527.74 ms | 2400.22 / 3490.23 ms |

CounterSpec statuses were `ok: 5`, `missing_facts: 7`, `unsupported: 8`, `provider_error: 9`, and `timeout: 1`. The 10 provider errors/timeouts materially reduced language coverage; only the five validated `ok` specifications produced the 11 divergent solver pairs. The direct baseline had `ok: 28`, `missing_facts: 1`, and `unsupported: 1`. Raw prompts, completions, and credentials were not stored. See the full [evaluation guide](docs/engineering/EVALUATION.md#live-benchmark-run-2026-12-19) and [CS-16 summary](evaluation/results/cs16_summary.json).

### CS-17 bounded differential testing

The committed report records 262 generated/deterministic programs, 264 interpretation pairs, 9,118 enumerated inputs, and 18,250 symbolic checks. It observed 136 divergent pairs, 109 bounded equivalences, and 19 path-sensitive unsafe evaluations. All 136 witnesses replayed independently. No contradiction among concrete execution, symbolic execution, and exhaustive enumeration was observed in those suites; 5 dedicated forced-timeout tests observed `UNKNOWN` and were never treated as agreement. See [CS-17 differential report](evaluation/benchmarks/cs17_differential_report.md).

### CS-34 unseen-domain probes

Eight new synthetic probes across subscription billing, loyalty points, delivery fees, and inventory thresholds produced:

| Metric | Observed |
| --- | ---: |
| Interpretation-set accuracy | 7/8 (0.875) |
| Category accuracy | 7/8 (0.875) |
| Abstention accuracy | 2/2 (1.000) |
| Witness validity / solver completion | 2/2 (1.000) each |
| Status counts | `ok: 5`, `missing_facts: 1`, `unsupported: 1`, `provider_error: 1` |

The provider failure was a loyalty explicit probe after bounded repair; it was not a manufactured ambiguity on a successful extraction. See [CS-34 results](evaluation/results/cs34_unseen.json).

Reproduce offline integrity and deterministic scoring without inference:

```bash
(cd evaluation/datasets/holdout && sha256sum -c SHA256SUMS)
.venv/bin/python -m pytest -q tests/evaluation/test_holdout.py
uv run --locked --package counterspec-backend pytest -q tests/evaluation/test_cs16_benchmark.py
uv run --locked --package counterspec-backend pytest -q tests/evaluation/test_cs34_unseen.py
```

Live evaluation requires credits and will make provider calls. The recorded CS-16 command is:

```bash
uv run --locked --package counterspec-backend python evaluation/benchmarks/cs16_runner.py --system both --subset full
```

The recorded CS-34 command is:

```bash
uv run --locked --package counterspec-backend python evaluation/benchmarks/cs34_unseen.py
```

Set the model and runtime key as shown in [Optional live inference](#optional-live-inference).

## Limitations

- **Extraction can fail.** In the recorded CS-16 run, 9 of 30 records ended in provider errors and one timed out; only 5 succeeded as complete CSL. The same model as a less-constrained direct baseline completed 28 of 30. Do not extrapolate the benchmark advantage as universal reliability.
- **Grounded is not certified intent.** Verbatim evidence and semantic validation reduce fabrication, but a model can still omit a plausible reading, misunderstand intent, or encode the wrong interpretation. Human review remains necessary.
- **Verification is bounded.** Equivalence and disagreement apply only to declared inputs, inclusive bounds, and observables. `UNKNOWN` is not agreement. The CS-17 result is not universal correctness, and witness minimality is proven only when separately reported.
- **Export probes are not exhaustive.** The exporter reuses verified witnesses and adds boundary/nominal probes, but composed expressions can have untested boundaries.
- **The evidence is synthetic and small.** CS-16 has 30 examples; CS-34 has 8. The holdout is public. There is no independent blind annotation or inter-annotator agreement result; Eduardo approved the frozen holdout without corrections.
- **CSL is intentionally narrow.** It cannot call external APIs, process strings as numeric inputs, express nonlinear behavior, or infer missing facts. CS-34 includes an intentional unsupported supplier-lookup case.
- **Release verification is separate from live extraction.** See the [CS-23 candidate results](docs/hackathon/SUBMISSION.md#candidate-verification--2026-12-20-brasília) for the clean-checkout regression, Docker quickstart, archived export replay, and public deployment status. No new live inference was used in that pass.

## Buildathon and AI contribution

The CS-01 CSL contract was implemented in a Nexus-assisted Codex session. Public-safe telemetry records 66 requests across DeepSeek V4.1 Flash Ultra-fast (62) and GPT-6.2 Sol (4), 217,196 input tokens, 145,306 output tokens, and 7,840,599 cached tokens read, with an estimated session cost of $0.1816—an estimate, not an invoice. Telemetry does not attribute responsibility between model families. Other sessions used AI assistants with routing pending verification or outside Nexus; human review and local tests are documented task by task.

Do not expose or submit private Nexus dashboards, account IDs, billing data, keys, or raw prompts. Public-safe records are in [Nexus usage](docs/hackathon/NEXUS_USAGE.md) and [AI disclosure](docs/hackathon/AI_DISCLOSURE.md).

## Documentation

- [Product specification](docs/product/PRODUCT.md)
- [Roadmap](docs/product/ROADMAP.md)
- [System architecture](docs/architecture/ARCHITECTURE.md)
- [Shared contracts](docs/architecture/CONTRACTS.md)
- [Architecture decision records](docs/architecture/decisions/README.md)
- [Development guide](docs/engineering/DEVELOPMENT.md)
- [Testing guide](docs/engineering/TESTING.md)
- [Evaluation guide](docs/engineering/EVALUATION.md)
- [Contributing guide](CONTRIBUTING.md)
- [Agent instructions](AGENTS.md)
- [Nexus usage log](docs/hackathon/NEXUS_USAGE.md)
- [AI assistance disclosure](docs/hackathon/AI_DISCLOSURE.md)
- [Submission checklist](docs/hackathon/SUBMISSION.md)
- [Demo plan](docs/hackathon/DEMO.md)
