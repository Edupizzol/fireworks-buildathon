# Testing Guide

> Status: Pending technology stack selection.

## Test Structure

- Unit tests: Co-located with application or package code (convention to be finalized with stack selection).
- Integration tests: `tests/integration/`
- End-to-end tests: `tests/e2e/`
- Shared fixtures: `tests/fixtures/`

## Running Tests

*Pending: Commands for unit, integration, and end-to-end test suites.*

## Testing Expectations

- Add tests for new functionality and bug fixes.
- Run relevant tests locally before opening or updating a pull request.
- Report observed test execution results honestly; never fabricate passing results.
- Keep tests deterministic and independent of external secrets when possible.
