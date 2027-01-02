# MG-MMS Maritime Governance Foundation

MG-SP01 delivers the twenty job-title groups in the approved project brief and
explicit Maritime Operator / Maritime Configurator functional bundles. Titles
alone grant internal-user membership, not financial or administration authority.
The native Odoo Users / Access Rights UI controls assignments.

This addon reuses the existing company rules, server-enforced approval mixin and
append-only audit model. No accounting authority, monetary threshold, legal
entity, ship assignment or production policy is installed.

MG-SP02 adds versioned contextual policies, immutable submission/decision history,
parallel quorum, sequential and exclusive routes, scoped temporary delegation,
expiry, escalation, emergency routes and state-preserving ongoing reapproval.
The suite installs `mg_maritime_security` for explicit vessel assignments and
`mg_maritime_audit` for native permission-change history. A Vessel Master title
alone does not activate vessel restriction. No monetary policy is seeded.

Tests cover actual accumulated privileges, company isolation, linked attachment
access, functional configuration permissions and preservation of model IDs.
Enterprise/Odoo.sh verification requires the licensed target environment.

See `docs/sp02_design.md` and `docs/26_IMPLEMENTATION_STATUS.md` for actual
verification and limits. Later procurement/payment consumers and budget balances
are separate vertical slices, not implied by the shared approval engine.
