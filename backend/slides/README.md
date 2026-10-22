# Cinebox backend evaluation slides

An ASCII-only, backend-focused deck for presenting.vim.

## Start the presentation

From the repository root:

```sh
vim backend/slides/evaluation.md
```

From backend/:

```sh
vim slides/evaluation.md
```

In Vim, run these commands before starting:

```vim
:setlocal filetype=markdown
:let g:presenting_figlets = 0
:let g:presenting_top_margin = 0
:PresentingStart
```

Disabling figlet headings keeps the deck compact even if figlet is
installed. These commands do not require changes to your vimrc.

Navigation:

```text
n    Next slide
p    Previous slide
q    Quit presentation
```

Use :help presenting for the plugin's configuration options.
The plugin must already be installed; this folder does not install it.

## Format

- evaluation.md contains 14 slides.
- Each level-one Markdown heading starts a new slide.
- Do not add a separate title heading before slide 01.
- Each slide is at most 20 source lines, excluding trailing blanks.
- Lines are at most 72 columns, with spaces rather than tabs.
- Use an 80-column, 24-row terminal or larger.
- All text and diagrams use printable ASCII and LF newlines only.
- Keep notes in this README, not inside the presented deck.

## Evaluation preparation

Review the deck against the final deployed version before presenting.
It describes source-code features, not a successful live deployment.
WAF and Vault are explicitly planned, not completed or claimed modules.

Prepare a disposable evaluation environment and two test accounts.
Confirm OAuth callbacks, email delivery, storage URLs, the AI service,
worker, and scheduler work before attempting their live demonstrations.

Run the commands on slide 12 from backend/ with isolated test settings.
The Django test runner creates a test database; use a dedicated database
account and test infrastructure, never production credentials.
Tests mock many integrations, so also exercise the real deployed flows.
No fresh application test results are asserted by this documentation.

Do not display .env files, raw cookie values, authorization headers,
Vault credentials, or personal data from real users. Inspect cookie
flags without revealing their values. Use redacted logs and demo data.

Do not run cleanup commands against shared infrastructure during a demo.
Decide which optional flows to show based on available evaluation time.

## Presenter notes and source references

Paths below are relative to backend/ unless stated otherwise.

01 - Explain the product and your backend contribution. Do not claim
     ownership of another team member's frontend or AI implementation.
     Sources: README.md, ARCHITECTURE.txt.

02 - Explain why the three Redis instances have different roles and
     eviction policies. The backend is a modular application, not one
     independent microservice per Django app.
     Sources: pyproject.toml, docker-compose.yml, core/asgi.py.

03 - Explain the logical request and task paths. Service names and
     routing differ between backend-local and root Compose files.
     Sources: ARCHITECTURE.txt, core/urls.py, core/asgi.py.

04 - The diagram is a simplified relationship sketch, not a full ERD.
     Explain one database constraint and the ordered chat row locks.
     Sources: apps/watchlists/models.py, apps/chat/services.py.

05 - Distinguish the Django OAuth session from the JWT cookies.
     Explain why HttpOnly cookies still require CSRF protection and
     why the readable CSRF cookie is not itself an access token.
     Sources: core/settings.py, apps/authentication/urls.py,
     apps/authentication/views/session.py,
     apps/authentication/views/refresh.py.

06 - Describe supported notification events rather than claiming every
     possible model change produces a notification. Notifications here
     are persisted and exposed over REST, not a claimed push channel.
     Sources: apps/notifications/signals.py,
     apps/notifications/services.py, apps/notifications/tasks.py.

07 - The JWT travels in the WebSocket upgrade's Cookie header.
     Authorization checks still apply after identity is resolved.
     Sources: apps/chat/middleware.py, apps/chat/consumers.py,
     apps/chat/services.py, core/asgi.py.

08 - Explain the outbox's delivered flag and bounded retries.
     Duplicate delivery remains possible across failure windows;
     do not describe this as guaranteed exactly-once processing.
     Sources: apps/ai_gateway/tasks.py, apps/ai_gateway/views.py,
     apps/ai_gateway/token.py, core/settings.py.

09 - Public assets and private exports share a bucket but not the
     same access policy. An emailed signed URL grants temporary access
     to anyone holding it, so do not reveal it during the presentation.
     Sources: core/storage.py, apps/users/avatar.py,
     apps/users/management/commands/bootstrap_bucket_policy.py,
     apps/gdpr/views.py, apps/gdpr/tasks.py.

10 - Readiness inspects the database, cache, and migration state. In
     the current implementation, pending migrations alone are reported
     as healthy; do not claim it requires zero pending migrations.
     Log redaction is not universal: paths and exception messages may
     still contain sensitive information. Inspect logs before showing.
     Sources: apps/health/services.py, apps/health/views.py,
     core/logging.py, core/beat.py, docker-compose.yml.

11 - Distinguish the reusable workflow from the parent workflow's
     existing inline jobs. Verify wiring before claiming these exact
     reusable jobs execute on each PR. Review scanner exceptions.
     Sources: ../.github/workflows/backend.ci.yml,
     ../.github/workflows/ci.yml, core/cache.py, core/beat.py.

12 - Use the deployed frontend or API documentation for writes so
     cookies and CSRF are handled correctly. Demonstrate an actual
     access-denied response, not only a successful owner request.
     Health: GET /api/v1/health/ready/
     API documentation: /api/v1/docs/
     Export requests: GET/POST /api/v1/gdpr/

13 - This is the agreed future design, not implemented behavior.
     It uses ModSecurity/CRS, not the paid F5 WAF product.
     Vault Agent process supervision injects child-process environment
     variables without rendering application password files. Bootstrap
     identities still need secure provisioning. A separate docker exec
     process does not inherit those injected variables automatically.
     Sources: en.subject.pdf, section IV.5 (printed page 16).

14 - Reconcile the root stack before making deployment claims. Keep
     limitations visible rather than presenting unverified guarantees.
     Sources: ../docker-compose.yml, docker-compose.yml,
     ../infrastructure/nginx/nginx.conf, docker/nginx/nginx.conf.

## Plugin reference

https://github.com/sotte/presenting.vim

The existing plugin supports these Markdown separators and navigation
commands. No plugin migration is necessary for this deck.
