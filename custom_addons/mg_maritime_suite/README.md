# MG-MMS 19 — Majestic Global Maritime Management System

This is the maritime installation profile for MG-SP00 and MG-SP01. It reuses
existing `mg.vessel`, `mg.voyage`, `mg.shipment`, company, approval and audit
models without renaming their technical identities. Land transport, container
and legacy logistics accounting modules are preserved but not installed by
this profile.

The target platform is Odoo 19 Enterprise on Odoo.sh. Common foundation code
can be verified on the available Odoo 19 Community source. Enterprise-only
applications, actual Enterprise installation, and Odoo.sh deployment require
licensed source and project access and remain separate verification gates.

Install `mg_maritime_suite` on a new development database or upgrade it on a
backup/staging copy after reading the migration guide. No legal entities,
vessels, financial authority limits or production credentials are provisioned.

The root `MG_MMS_README.md` and numbered `docs/` describe actual scope,
requirements, tests, deferred phases and known limitations. In particular the
inherited voyage administrative close is not a complete financial closing
engine. No production acceptance is implied by installing this profile.
