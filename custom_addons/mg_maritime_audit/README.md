# MG-MMS Maritime Audit

Extends native user, group, ACL, record-rule and API-key mutations with append-only
metadata events in the retained `mg.audit.event`. Source operations keep their
native permissions. Events record original actor and permission identifiers,
omit secrets and hash arbitrary rule text.

Install through `mg_maritime_suite`. No cron exports production data or connects
to an external provider. Ordinary users cannot rewrite or delete audit history;
database administrators and trusted addon code remain a separate trust boundary.

See `docs/sp02_audit.md` and `docs/26_IMPLEMENTATION_STATUS.md` for exact coverage
and actual verification results.
