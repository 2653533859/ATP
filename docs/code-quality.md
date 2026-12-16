# ATP Code Quality Gates

> Last updated: 2026-12-14

## Current Gate

Use Python 3.12 and Node 22. Run `make setup` from the repository root to install runtime and development dependencies, both Git hooks, and frontend dependencies. The [Makefile](../Makefile) provides the local commands. [CI](ci-workflows.md) runs weekly and on manual dispatch.

Run `make lint`, `make format-check`, and `make mypy` from the root. `make format` writes changes. Ruff uses the include and exclusion patterns in [pyproject.toml](../pyproject.toml). The same file defines the progressive mypy baseline.

The current rule set is:

- `E9`: syntax / IO errors that break imports
- `F811`: redefinition of an unused name (duplicate import blocks)
- `F401`: unused import (package re-exports and Alembic env imports excluded)
- `F821`: undefined name
- `F822`: undefined name in `__all__`
- `F823`: local variable referenced before assignment
- `F841`: unused local variable
- `ASYNC2xx`: blocking file / process calls inside async functions

`B023` (loop closure) and the broader `I` / `UP` / `SIM` sets still carry a
historical baseline and are outside the active rule set.

The mypy baseline now enables `check_untyped_defs` for `backend/app/core`,
`backend/app/schemas`, and `backend/app/services`, so unannotated function bodies
are type-checked too.

## Tests and coverage

| Local command | Scope |
| --- | --- |
| `make test` | Backend non-integration tests and frontend type-check plus production build |
| `make test-backend-coverage` | Backend non-integration tests with `--cov-fail-under=82` and `coverage.xml` |
| `make test-backend-standalone` | Each non-integration file in its own pytest process |
| `make test-integration` | Integration tests with PostgreSQL, Redis and MinIO |
| `make test-frontend-build` | `npm run build` in `frontend/`, including type-check and asset build |
| `make test-frontend-e2e` | Playwright browser tests |
| `make pre-commit` | All configured hooks over the repository |

Run `npm run test:coverage` in `frontend/` to check the [Vitest thresholds](../frontend/vitest.config.ts). Statements require 31.5%, branches 26.5%, functions 24.5%, and lines 32.5%. CI runs `npm run type-check` and `npm run build:assets` as independent steps and reports coverage separately.

The [coverage history](coverage-baseline-2026-q13.md) records the measured values and interpreter differences for each earlier milestone. Use [the CI workflow](../.github/workflows/ci.yml) and [gate consistency tests](../backend/tests/test_quality_gate_consistency.py) when changing a threshold.
