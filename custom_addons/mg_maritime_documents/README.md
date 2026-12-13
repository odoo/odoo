# MG-MMS Controlled Maritime Documents — MG-SP07

In Progress. Native source-bound preparation, shared independent approval,
dated company issuing-authority versions and permanent QWeb PDF artifacts.
Vessel, voyage, optional port call and shipment identities are retained.

The issuer must be explicitly configured and differ from the version maker.
Approval freezes content; issuance stores one checksum-protected PDF. Download
returns those same bytes. Corrections create a linked draft and preserve the
still-issued predecessor until the independently approved successor is issued.
Cancellation records retain the original artifact and its issuing evidence.

When a shipment is supplied, its existing `mg.shipment.document` model receives
one immutable projection pointing to the same artifact, without duplicating
bytes or creating a second editable shipment-document identity. Legacy uploaded
shipment document behavior is retained. Source, projection, approval and native
file delivery enforce original-actor company and whole-source vessel access.

No authority, legal entity, approved wording or signature is seeded. Configure
actual policies and authorized issuers before use. A generated PDF does not
implement electronic negotiability, an eBL framework or digital signing.
Licensed Enterprise Documents/Sign bridges remain blocked pending source/access.

Real wkhtmltopdf is required: issuance rejects HTML-only test rendering. Local
native PDF, upgrade, concurrency, security and bilingual UI gates are recorded
separately; installation alone is not product acceptance.
