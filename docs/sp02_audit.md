# MG-SP02 — native security-change audit

Status: **Implemented — Not Verified** pending the coordinated Odoo19 installer,
upgrade and test execution. This addon does not claim externally anchored or
administrator-proof audit storage.

## Delivered boundary

`mg_maritime_audit` depends on the existing maritime governance stack. It extends
native Odoo19 models; it adds no parallel user, group, ledger or access-control
registry. Existing `mg.audit.event` remains append-only, company scoped, readable
only by the previously configured audit/manager permissions.

| Native source | Captured successful mutations | Retained metadata |
|---|---|---|
| `res.users` | Create/delete; explicit/effective groups, company membership/current company, active flag, role, and `mg_allowed_vessel_ids` where installed | Source ID; original actor ID; changed field names; old/new group/company/vessel IDs, booleans and role code |
| `res.users` credential fields | Successful writes naming login/password/new_password/totp_secret | Changed field names only; none of those values are read or copied |
| `res.groups` | Create/delete; direct/all-user membership, implied/implying groups, API-key duration and native ACL/rule relationships | Numeric relationship IDs and configured permission metadata |
| `ir.model.access` | Create/write/delete | Model/group IDs, permission bits and active flag |
| `ir.rule` | Create/write/delete | Model/group IDs, permission bits, active flag and old/new SHA256 of the domain text; domain text itself is excluded |
| `res.users.apikeys` | Private native generation and native ORM deletion | User ID and operation; deletion also retains deleted row ID. Key value, description, scope and stored key hash are excluded |

API-key generation returns the native secret unchanged to its legitimate caller.
The audit hook never serializes or logs that value. The native generator does not
return a row ID, so generation is associated with `res.users` and the creating
user ID; removal is associated with the deleted native key-row ID.

## Authorization, company routing and transaction behavior

The original model's create/write/unlink runs with its original environment and
permissions. Audit code does not elevate the source mutation or read business payloads. Narrow
`sudo()` reads assignment relationship IDs when needed and appends reviewed
metadata to `mg.audit.event`, with the
original `env.uid` explicitly recorded as actor. Under ordinary native internal
`sudo()` the UID is still the caller; an explicit trusted `with_user(...)` changes
the execution identity and is recorded as that identity.

User permission changes are copied into every company affected by old/new user
membership. Group changes are copied into companies of affected users. ACL/rule
and credential-generation metadata is associated with the actor's selected
company. These are security-administration events, not vessel/cargo business
payloads. The existing global company record rule filters the audit rows.

Native self-preference and permitted current-company writes remain native Odoo
behavior. Fields the caller cannot read are generally omitted. The explicit exception is
`mg_allowed_vessel_ids`: only relationship IDs are read under narrow elevation,
so a native user administrator needs no vessel business-record ACL merely to
record an authorized permission change. A rejected source operation produces no successful-change event. A
subsequent audit failure rolls back the transaction rather than silently accepting
an unaudited change. A no-op permission write is not reported as a change.

There is no user-controlled `skip_audit` context switch. The only bootstrap guard
checks whether the actual audit model and native table exist, using Odoo's table
inspection helper. It does not depend on RPC/import context and is not a way for
ordinary users to disable logging. This accommodates base initialization before
the dependency has created its table.

## Inspection UI

**MAJESTIC GLOBAL → Security Audit History** reuses native list/form views and
provides source, actor and company filters. The screen does not grant audit access;
ACLs and company rules still decide access. Existing authorized Odoo export
remains subject to those permissions. No public audit API or unauthenticated
export controller is added.

## Tests

`TestSecurityAudit` contains eight post-install TransactionCase methods covering:

- User grant/revoke, old/new IDs and original actor preservation.
- Group-side membership and transitive implied-permission changes.
- Affected-company routing and auditor company isolation.
- Credential-write redaction without reading passwords or login values.
- Direct event creation/edit/delete denial and forged skip-context resistance.
- Native unauthorized-write rejection and harmless self-preference compatibility.
- ACL/rule configuration history, rule-text hashing and deleted source IDs.
- API-key generation/removal metadata without copying key material or labels.

The parent installer records actual execution results independently of source
presence. No shared test database was modified by this implementation task.

## Explicit limitations

This is ORM/security-administration mutation history, not database change-data
capture. Direct SQL, DBA access, backups, raw external integrations bypassing ORM,
trusted code deliberately changing user identity, session/device revocation,
failed-login attempts and third-party models outside the reviewed hooks are not
represented as covered. Database administrators remain a trust boundary. Full
session telemetry or externally immutable archival requires a separate design.

The audit does not claim that each title has approved financial delegation, that
all privacy/retention policies have been accepted, or that the full maritime
product is complete. Source-record authorization and per-vessel access enforcement
remain responsibilities of the governance/security modules, not audit elevation.
