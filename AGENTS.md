# Repository Guidelines

## Project Structure & Module Organization

The platform is implemented and running; `PRD.md` defines product scope, `Task.md` tracks per-module completion, and `docs/` holds design notes, runbooks and quarterly plans. Actual layout:

- `backend/` — FastAPI app (`app/api`, `app/core`, `app/models`, `app/schemas`, `app/services`, `app/middleware`), Celery workers and executors (`app/worker`), Alembic migrations (`alembic/`), tests (`tests/`).
- `frontend/` — Vue 3 + TypeScript UI (`src/views` by feature, `src/api`, `src/stores`, `src/locales`), Playwright specs in `e2e/`.
- `docker/`, `docker-compose*.yml`, `deploy/` — container resources, compose variants and the Helm chart.
- `scripts/` — operational scripts (postgres backup/restore, Android network doctor, evidence tooling, Windows local run).
- `docs/` — architecture, migrations, CI, SLO, security and quarterly acceptance documents.

Keep module boundaries aligned with the PRD domains (case management, scheduling, execution, reporting); see `docs/domain-boundaries.md`.

Executors live in `backend/app/worker/executors/`, one module per test type — there is no top-level `workers/` directory, and backend tests live under `backend/tests/`, not a root `tests/`.

## Build, Test, and Development Commands

`Makefile` is the canonical entry point and wraps exactly what CI runs. Override the interpreter with `make PYTHON=/path/to/python ...` and the compose binary with `make COMPOSE="docker compose" ...`.

- `make setup` — install backend requirements (runtime + dev tooling), install both the `pre-commit` and `pre-push` hooks, and run `npm ci`.
- `make dev` / `make dev-down` — full stack via Docker Compose.
- `make infra-up` / `make infra-down` — postgres + redis + minio only.
- `make migrate` — `alembic upgrade head`.
- `make backend` / `make worker` / `make beat` / `make frontend` — run each process locally.
- `make test` — `test-backend` + `test-frontend-build`.
- `make lint` / `make format` / `make format-check` / `make mypy` — Python quality gates.
- `make pre-commit` — run all hooks over all files.

`main` has no required status checks (private repo on a free plan — `branches/main/protection` and `rulesets` both return 403). CI red does not block a push, so the installed pre-commit and pre-push hooks are the only local enforcement. `docs/ci-workflows.md` records the measurement and the two ways to restore real enforcement.

Python 3.12 is required. Node 22 for the frontend (`frontend/.nvmrc`, `engines` in `frontend/package.json`; CI and the frontend image use the same version).

## Coding Style & Naming Conventions

- Python: 4 spaces, `snake_case` for functions/files, `PascalCase` for classes. Enforced by `ruff` (line length 120, double quotes, `target-version = py312`); `backend/alembic/versions` is excluded. `mypy` runs on a progressive baseline — `app/core`, `app/schemas`, `app/services` only.
- TypeScript/Vue: 2 spaces, `camelCase` for variables/functions, `PascalCase` for components. There is no eslint/prettier config — `vue-tsc --noEmit` plus `vite build` are the gates.
- YAML/JSON/Markdown: 2-space indentation.
- Comments and user-facing copy are predominantly Chinese; match the file being edited. New frontend strings go through `vue-i18n` keys where the surrounding page already does.
- Prefer small, single-responsibility modules by feature area.

## Design System

- Follow `DESIGN.md` at the repository root (plus `docs/ui-design-theme-spec.md` for ATP-specific workbench and motion rules) for all UI work: layout, color, type, spacing and components.
- Use exported tokens from `frontend/src/styles/design-tokens.css` (`--ds-*`) and semantic variables in `frontend/src/styles/theme.css` (`--c-*`, `--space-*`, `--radius-*`). Never hard-code hex, px or font values where a token applies.
- Keep `frontend/src/styles/theme.css`, `frontend/src/App.vue`, and `frontend/src/utils/chartTheme.ts` synchronized when updating theme tokens, and check the result against `DESIGN.md` before finishing UI work.

## Testing Guidelines

- Backend tests live in `backend/tests/{api,core,services,worker,migrations,plans,scripts,integration,frontend}`, named `test_<behavior>.py`. Frontend unit tests are `*.spec.ts` under `frontend/src` (Vitest); end-to-end specs are `frontend/e2e/*.spec.ts` (Playwright).
- `make test-backend` skips `backend/tests/integration`. Integration tests need real PostgreSQL/Redis/MinIO and run via `make test-integration` (`ATP_INTEGRATION_TESTS=1`, `integration` marker).
- The root `backend/tests/conftest.py` stubs optional heavy dependencies with a fill-missing-only strategy — extend its defaults rather than adding blanket `sys.modules` overwrites. `PytestCollectionWarning` is escalated to an error, so keep collection clean.
- The `flaky` marker requires an entry in `docs/flaky-governance.md` with cause, evidence and exit criteria.
- Coverage gate: `make test-backend-coverage` enforces `--cov-fail-under=82`.
- Every test file must also pass on its own — `make test-backend-standalone` sweeps non-integration files individually and CI runs it after the main pytest job. The root conftest puts `backend/` on `sys.path`, so new files need no `sys.path.insert`; a file that only passes inside the full suite is depending on another file's side effect.
- Cover critical flows from `PRD.md`: case execution, scheduling, reporting, role permissions. Add a regression test for every bug fix.

## Working in a Shared Checkout

This working directory is not exclusive. On 2026-11-11 another agent session operated on the same checkout while a task was in progress: at 14:50 it ran a blanket stage that swept someone else's uncommitted Android Agent changes into a commit labelled `fix(backend): resolve bundled assets inside container image layout`. Nothing was lost — the mixed commit was later split and the tree hash verified identical — but the history had to be rewritten and force-pushed.

Assume a second writer may exist. Before touching git state:

- **Never blanket-stage.** Use `git add -- <explicit paths>`; avoid `git add -A`, `git add .`, and `git commit -a`. A blanket stage silently adopts whatever another session left in the tree.
- **Check `git status` before committing.** If you see modified files you did not touch, stop and report instead of committing them under your message.
- **Do not discard other work.** `git reset --hard`, `git checkout -- .`, `git clean -fd` and `git stash` can destroy an in-flight change from another session.
- **Prefer an isolated worktree for parallel work:** `git worktree add ../ATP-<name> -b <branch>` and do everything there. `git worktree list` shows the existing ones.
- **Never rewrite pushed history silently.** If a commit needs splitting or relabelling, take a backup branch first, confirm `git rev-parse HEAD^{tree}` is unchanged after the rewrite, and push with `git push --force-with-lease`. Tell the user, because other clones must re-sync.

When one session must hand the checkout to another, the handoff point is a clean tree: commit or stash nothing — commit real work, leave the tree empty.

## Commit & Pull Request Guidelines

The repository follows Conventional Commits:

- `feat: add case scheduling API`
- `fix: handle websocket reconnect timeout`
- `docs: update execution engine design`

PR requirements:

- Clear summary and scope, linked issue or `PRD.md` requirement section.
- Test evidence (`make test` output, or screenshots for UI changes).
- Notes on config, migration or rollout impact. Model changes require an Alembic migration — see `docs/alembic-migration-guidelines.md`.
- CI (`.github/workflows/ci.yml`) runs empty-database migration verification, backend pytest, and frontend type-check + build weekly or by manual dispatch; it no longer runs on push/PR. Integration, E2E and release readiness are manual; see `docs/ci-workflows.md` for current triggers and security scanning.

## Security & Configuration Tips

- Never commit secrets; `.env.example` lists the required variables. Gitleaks runs both as a pre-commit hook and in CI, with the allowlist in `.gitleaks.toml`.
- Keep environment-specific endpoints and keys outside source control. Secrets stored in the database (global variables, notification/bug-tracker/LLM credentials) are encrypted with Fernet.
- Validate API inputs and apply role-based access checks at service boundaries via `app/api/deps.py` (`get_current_user`, `require_roles`, `require_admin`).
- Dependency and code scanning: `make security-bandit`, `make security-deps` (pip-audit + npm audit), plus Trivy and Dependabot in CI — see `docs/security-scanning.md`.
