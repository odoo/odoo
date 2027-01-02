# Integration delivery status

`mg_logistics_integration` implements a transactional outbox and **mock adapter only**.
It makes no external network request and stores no credentials. A `done` status is
labelled **Mock delivered** and is not evidence of delivery to a shipping line, GPS
provider, bank or customs authority.

## Implemented

- Company-scoped connector configuration, retries, correlation IDs and dead letters.
- Immutable version-1 JSON envelopes bounded to 64 KiB, canonical SHA-256 digest and
  a database uniqueness constraint for `(company_id, idempotency_key)`.
- `mg.integration.message.enqueue(connector_id, idempotency_key, payload,
  correlation_id=None)` returns the original record ID for an identical replay;
  changed content or connector under the same key is rejected.
- Enqueue, delivery attempt history and mock receipt updates are part of the caller's
  Odoo database transaction; no independent commit occurs.
- Odoo 19 native ORM row locks serialize deduplication and skip a worker's locked
  messages. Deduplication uses a company-row lock; concurrent enqueue callers may
  receive `LockError` and must retry the entire transaction. This deliberately favors
  correctness over high-volume enqueue throughput.
- Worker processing via a private scheduled method or an integration-manager action.
  Raw `write`, `unlink`, payload replacement and forged worker fields are rejected on
  the server. No context flag grants worker authority. The scheduler runs as Odoo's
  root scheduler user to service companies; it does not use `sudo()` in application code.
- Manual dead-letter release preserves the immutable attempt history and authorizes
  another attempt. Inactive connectors pause queued messages.
- Global company rules apply alongside ACLs. Ordinary logistics users can enqueue
  and read accessible messages; the dedicated integration-manager role configures
  connectors and processes/retries messages.

Example envelope:

```json
{"schema_version": 1, "event_type": "shipment.created", "data": {"reference": "S-1"}}
```

Use standard authenticated Odoo JSON-2 model access with a dedicated least-privilege
user. No anonymous endpoint, webhook or alternative authentication system is added.

## Deliberately pending

Real adapters need authenticated transport, provider-specific schema validation,
remote idempotency, reconciliation, request signatures, rate limiting and tests
against the actual provider before activation. The present generic envelope does not
validate provider data or execute business commands.

Offline capture, local encryption, device identity, conflict handling, deferred
synchronization, portals and webhook receivers are not implemented. The supplied
master prompt ends midway through its offline requirement. No approval or payment
can be performed through this outbox. No real integration is claimed.

Tests cover replay/conflict, immutable records, worker authorization, retries,
dead-letter release, schema failures, forged states and defaults, company isolation
and transaction rollback. Native row locks and SQL uniqueness are used; these tests
do not substitute for a separate two-connection concurrency/load test.

Verified on 2026-12-01 against the checked-out Odoo 19.0 source and an isolated
PostgreSQL database `mg_integration_test`: fresh installation and subsequent module
upgrade both completed with **0 failed, 0 errors across 7 post-install tests**.
Logs: `.runtime/integration-tests.log` and `.runtime/integration-tests-update.log`.
The final upgrade log contains no integration-specific warning or error.
