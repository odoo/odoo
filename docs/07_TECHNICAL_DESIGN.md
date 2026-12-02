# Technical Design

All application changes live in custom_addons. Existing technical names/XML IDs survive. Native Odoo 19 models.Constraint and lock_for_update() were inspected. New views use list rather than deprecated tree/attrs/states patterns.

| Concern | Implementation contract |
|---|---|
| Company domain | Required company, global rule, automatic/explicit relation consistency |
| Vessel children | Required parent; protected derived company; unique vessel/code; guarded reparenting |
| Maritime partners | Attributes on standard res.partner, no parallel party registry |
| Ports | Extend mg.location and retain company/code uniqueness and country link |
| Capacities | Explicit measurement units; reject NaN/Infinity/negative; no safety certification |
| History | Keep prior audit/history IDs; archive used assets |
| Workflow | Deny direct writes/import/context forgery of state/approval internals |
| Finance/stock | Standard account.move.line, analytic_distribution, stock.move; no balances replica |

## Concurrency/idempotency

Search-before-create does not protect allocation races. Voyage reservations lock and bump the shared vessel row so stale repeatable-read snapshots retry. Later budget reservations need one locked bucket and source-unique stage transition. Maintenance scheduling needs a unique plan/due occurrence key, not only a cron search.

Ship/shore events require company-scoped idempotency keys and canonical payload digests. Same key/payload returns the prior result; changed payload fails. Event, capture and receipt times differ. No financial approval/payment command belongs in the offline allowlist.

## Access/audit

ACLs grant model operations, rules scope records, field groups protect sensitive information, and actions recheck state/role/source. Shared audit append uses narrow documented server elevation; operators cannot modify/delete it. Existing shipment attachment-reference existence checks are separately scoped; they do not grant general content access.

## UI

Native forms/list/kanban/calendar are default. OWL composes the control center. Navigation points only to installed permitted actions. Tokens use prescribed maritime colors and logical start/end layout for RTL. Empty datasets show honest empty states, never fabricated financial/operational KPIs.

## Upgrade

Add fields without destructive identifier changes. Populate old records before upgrade and verify IDs/links afterward. Do not provision actual companies, fleets or account values automatically. Optional Enterprise hooks wait for inspected licensed source. See [migration](20_DATA_MIGRATION.md) and [as-built](30_AS_BUILT_ARCHITECTURE.md).
