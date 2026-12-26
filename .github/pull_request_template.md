## Why

<!-- Describe the problem and the outcome. Link a related issue with `Closes #123` if this PR resolves it. -->

## Scope

<!-- Summarize the changes and any relevant work left out of scope. -->

## Acceptance criteria

<!-- For each criterion, link the test, code or manual check that demonstrates it. -->

## Verification

<!-- Record the results for this revision. Link CI runs where available. Explain skipped checks and identify pending ones. Remove credentials and personal data from evidence. -->

| Check | Result or reason skipped |
| --- | --- |
| Local lint (`poetry run ruff check .`) | |
| Import contracts (`poetry run lint-imports --no-cache`) | |
| PostgreSQL pytest (`current`) | |
| PostgreSQL pytest (`historical_unique_indexes`) | |

<!-- For local database tests, follow the isolated test database procedure in docs/onboarding.md. Include any focused tests or manual checks below. -->

## API compatibility

<!-- Describe changes to routes, authentication, status codes, headers or response bodies. Include the previous behavior and any client changes needed. Write “None” if unaffected. -->

## Data, configuration and rollback

<!-- List Alembic revisions, environment changes and deployment steps. Explain how to roll back safely, including any effects on existing data. -->

## Risks and open questions

<!-- Identify remaining risks and anything that needs reviewer attention. -->
