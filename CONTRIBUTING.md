# Contributing to CineBox

Thanks for helping improve CineBox. Bug reports, feature proposals, fixes, and documentation improvements are welcome. By participating, you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Report an issue

Search [existing issues](https://github.com/0-x-joseph/cinebox.dev/issues) first. For a bug, include the affected service or page, steps to reproduce, expected and actual behavior, and your environment. Share relevant logs or screenshots with credentials and user data removed. For a feature, explain the problem and who would benefit.

For a suspected security vulnerability or a report that contains private information, use the email listed on the [repository maintainer’s GitHub profile](https://github.com/0-x-joseph) instead of a public issue. For conduct concerns, follow the [private reporting instructions](CODE_OF_CONDUCT.md#enforcement).

## Set up locally

1. Fork the repository, clone your fork, and create a branch from `main`, for example `git switch -c fix/watchlist-empty-state`.
2. For work across services, follow the [root setup instructions](README.md#instructions) and run `make up`. Open `https://localhost` once the stack is ready. The default catalog is enough for most development.
3. For a focused change, use the relevant service guide:

   | Area | Where to start |
   | --- | --- |
   | Frontend | [Next.js development and checks](front-end/README.md#run-and-verify) |
   | Backend | [Django development setup](backend/README.md#development-setup) |
   | AI | [FastAPI service setup](apps/ai/README.md) |
   | Infrastructure | [Infrastructure and monitoring guide](infrastructure/docs/README.md) |

Keep `.env` files, webhook URLs, API keys, and private data out of commits. If your change adds a configuration variable, document it in the relevant `.env.example`.

## Run checks

Run the checks for the area you changed and note any that you could not run.

| Change | Checks |
| --- | --- |
| Frontend | In `front-end/`, run `npm ci`, `npm run lint`, `npm run typecheck`, and `npm run test:unit`. Run `npm run build` for routing or build changes. |
| Backend | In `backend/`, run `poetry install --with dev --no-root`, `poetry run ruff check .`, and `poetry run ruff format --check .`. See the [isolated test runner](backend/README.md#isolated-local-backend-tests) for prerequisites and run `bash scripts/test-backend.sh` there. |
| AI | Follow the [AI test setup](apps/ai/README.md#11-automated-testing) and run `make -C apps/ai test` from the root against the local AI stack. |
| Cross-service or Compose | From the configured repository root, run `docker compose config --quiet`, verify the affected flow through `https://localhost`, and run `make test` for the backend and AI suites against your local stack. |

## Open a pull request

- Keep each PR focused on one change. For a substantial feature or an API, schema, or deployment change, discuss it in an issue first.
- Open the PR against `main`. Describe what changed and why, link the related issue, and list the checks you ran. Include before-and-after screenshots for a visible UI change.
- Call out any migrations, new settings, or steps a reviewer needs to reproduce your result. Include tests for changed behavior where appropriate.
- Review the [CI results](https://github.com/0-x-joseph/cinebox.dev/actions/workflows/ci.yml) and respond to reviewer feedback on the PR.
