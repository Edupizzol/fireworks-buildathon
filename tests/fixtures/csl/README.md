# CSL v1 fixtures

All fixtures use the same CSL v1 contract (`csl_version: "csl/1"`). Expected outcomes are frozen test oracles at this stage; CS-01 does not implement an evaluator.

## Layout

```text
tests/fixtures/csl/
├── valid/
│   ├── education_grade_rounding.json
│   ├── checkout_discount_shipping.json
│   ├── employment_overtime_weekend.json
│   └── all_nodes.json
├── oracles/
│   ├── education_grade_rounding.json
│   ├── checkout_discount_shipping.json
│   └── employment_overtime_weekend.json
└── invalid/
    ├── manifest.json
    └── *.json
```

## Valid fixtures

- `valid/education_grade_rounding.json` — grade in hundredths (`scale: 2`), domain `0..1000`, threshold `700` (`7.00`), display rounding step `10` (`0.10`), and two competing branches: round before compare vs compare before round.
- `valid/checkout_discount_shipping.json` — four interpretations combining additive vs sequential member discounts with shipping assessed before vs after discounts. Subtotals are `USD_cent` in `0..100000`.
- `valid/employment_overtime_weekend.json` — one paid hour, base pay in `USD_cent` over `1..10000`, 50% overtime premium, and 20% weekend premium applied to base pay vs pay including overtime.
- `valid/all_nodes.json` — coverage fixture exercising every CSL v1 node type and all five rounding modes.

## Oracles

Each oracle JSON file names its fixture and records `cases` with `inputs` and `expected` output maps keyed by interpretation ID. It also records the approved canonical examples and notes. These are data-only oracles for CS-03/CS-05 and future acceptance tests; they must not be computed by importing an evaluator in CS-01.

## Invalid fixtures

`invalid/manifest.json` maps each malformed payload to the expected `ErrorCode` value. Run `validate_spec` on each file; every payload must fail with the expected structured code.

## Commands

```bash
packages/contracts/.venv/bin/python -m counterspec_contracts --check
packages/contracts/.venv/bin/pytest packages/contracts/tests
```
