# 03 — Maritime benchmarking and source review

**Product:** MG-MMS 19 — Majestic Global Maritime Management System
**Review date:** 2026-12-02 UTC
**Phase:** MG-SP00; informs MG-SP01 and later vertical slices
**Status:** Verified — public-source research only. Product equivalence, regulatory compliance and Enterprise deployment are not verified by this review.

## Method and evidence boundary

This review uses public primary material from the named vendors, IMO, ILO, BIMCO, the European Commission, DCSA and Odoo. It studies functional boundaries and integration practices. It does not inspect vendor source code, private implementation guides, licensed contract text or signed customer configurations. No vendor screen, artwork, schema or protected clause has been copied into MG-MMS.

The evidence register is [benchmark_sources.json](benchmark_sources.json). An **Opened** entry means the public page was fetched and read. **Indexed excerpt** means only the search service's official-page excerpt was available; that is narrower evidence than reading the page. An **Unavailable** entry records a failed attempt rather than a claim about the product. A source statement and an MG-MMS design inference are deliberately separated below.

This document describes a target architecture. It does not promote any MG-SP02–MG-SP20 feature to implemented or accepted status. Implementation and acceptance are recorded separately in [26_IMPLEMENTATION_STATUS.md](26_IMPLEMENTATION_STATUS.md) and [27_REQUIREMENTS_TRACEABILITY.md](27_REQUIREMENTS_TRACEABILITY.md).

## Commercial benchmark — Veson IMOS

The public [IMOS Core Solutions](https://help.veson.com/imos/core-solutions) overview separates chartering, operations, financials, analytics and master-data administration. Chartering covers estimates and fixtures; operations covers scheduling and execution; financial processing has approval and audit concerns; the data center controls shared reference data. This is evidence of functional separation, not documentation of Veson's internal database or software architecture.

**MG-MMS inference:** keep a shared vessel identity, but separate commercial estimates, operative voyages and posted accounting results. A revised forecast must not overwrite the original approved estimate. Commercial events may propose accounting documents; Odoo's posted journal remains the actual financial source. Restrict master-data stewardship instead of duplicating ports, partners or units in each module. Trace to M01, M05–M07, M11, M21 and M25; acceptance belongs to the corresponding later phase tests.

## Technical benchmark — DNV ShipManager

DNV's [ShipManager overview](https://www.dnv.com/services/marine-fleet-management-software-and-ship-management-systems-shipmanager-114260/) describes connected technical, procurement and QHSE capabilities, with modules for crew, hull, drydock and analytics. It also identifies data capture, equipment registers and migration as implementation work. The official [module catalogue](https://www.dnv.com/services/shipmanager-modules-1468/) was available through indexed excerpts; no private DNV implementation material was used.

**MG-MMS inference:** build the equipment hierarchy and identifiers before scheduling maintenance. Link defects to equipment, structural location, inspection and repair rather than to unstructured text alone. Reuse Odoo Maintenance, Project, Purchase and Inventory, adding marine rules at their boundaries. Hull findings and readiness checks must retain the competent person's evidence and cannot themselves constitute class approval. Trace to M03, M12–M19 and M25. Supplier claims of compliance or class approval are not inherited by MG-MMS.

## Maritime asset benchmark — SpecTec AMOS

The opened [AMOS Maintenance](https://spectec.net/amos-software/amos-maintenance/) page describes maintenance scheduling by elapsed time, running hours or condition, structured defects, and connections to inventory/procurement. The opened [AMOS Inventory](https://spectec.net/amos-software/amos-inventory/) page describes fleet/shore stores, replacement parts and controlled stock thresholds. The official [AMOS Procurement](https://spectec.net/amos-software/amos-procurement/) page was reviewed through an indexed excerpt describing central purchasing linked to operational demand. A search excerpt for the vendor's [maintenance page on the AMOS subdomain](https://amos.spectec.net/amos-software/amos-maintenance/) mentions operation in poor connectivity; that excerpt does not expose the synchronization protocol.

**MG-MMS inference:** make each maintenance occurrence uniquely identifiable, connect its material demand to standard stock moves, and avoid producing duplicate scheduled work orders. Separate company-owned stores from customer cargo. Future ship-to-shore synchronization needs independently tested encrypted drafts, replay protection, conflict handling and event/receipt times. It must not be described as implemented merely because an outbox exists. Trace to M12–M16 and M24.

## Comparison and resulting boundaries

| Dimension | Public evidence | MG-MMS decision/inference | Implementation/acceptance gate |
|---|---|---|---|
| Commercial lifecycle | IMOS separates estimating, operations and financials | Contract, estimate, forecast and actual remain distinct records | MG-SP04/05/08/15: approved estimate immutable; journal drill-down |
| Technical lifecycle | ShipManager links PMS, procurement and QHSE | Equipment/defect/repair lineage; standard Odoo technical applications | MG-SP09/10/11/13: due-work and completion controls |
| Stores and maintenance | AMOS connects demand, spares and buying | Standard stock is authoritative; job occurrence IDs prevent duplication | MG-SP10/11: scheduled-job idempotency and stock traceability |
| Fleet data | Vendors emphasize centralized reference/equipment data | Reuse current technical IDs and native Odoo masters | MG-SP00/01: registry, company and duplicate checks |
| Financial integrity | IMOS exposes financial approval separation | Operations do not create an independent ledger | MG-SP15/16: source allocation, posting and budget tests |
| Ship/shore execution | AMOS public material addresses connectivity | Offline is a separately secured channel with allowlisted effects | MG-SP17: replay/conflict/access/encryption tests before claim |

The modular-monolith choice and Odoo implementation details are project decisions, not claims that the three vendors use the same architecture. There is no feature-parity score: publicly available documentation cannot establish contractual equivalence or completeness.

## Regulatory and interoperability references

The following are source-review outcomes and **future design requirements**, not a legal applicability determination for a Majestic vessel. The actual flag, tonnage, route, cargo, dates, contract and competent authority must be configured and reviewed. No legal entities, ship particulars, regulatory thresholds or financial authorities are seeded as approved production policy.

| Source and observed scope | MG-MMS design consequence | Trace / required verification |
|---|---|---|
| [IMO FAL Convention](https://www.imo.org/en/ourwork/facilitation/pages/falconvention-default.aspx): arrival/stay/departure information and electronic exchange | Port-call data should have reusable identity, timestamps and document status. A local PDF is not a Single Window submission. | M09/M10/M24; adapter conformance and authority acceptance required |
| [IMO Compendium](https://www.imo.org/en/ourwork/facilitation/pages/imocompendium.aspx): common semantics; page records a version approved by FAL 50 in March 2026 | Pin dataset/reference-model version and map each exchanged field; do not assume an older schema remains current. | M01/M09/M24; versioned schema fixtures and mapping review |
| [IMO DCS](https://www.imo.org/en/ourwork/environment/pages/data-collection-system.aspx): fuel reporting, verification and authorized submission path | Preserve source measurements, verification status and reporting period. An MG export does not itself submit to IMO or make MG an authorized filer. | M12/M20/M24; reconciliation and competent review |
| [IMO energy-efficiency overview](https://www.imo.org/en/ourwork/environment/pages/improving%20the%20energy%20efficiency%20of%20ships.aspx): technical and operational efficiency measures including SEEMP | Version fuel/emission factors and distinguish operational estimates from verified environmental records. Applicability is vessel-specific. | M20; validated formula, factors, dates, classification and verifier evidence |
| [IMO SOLAS overview](https://www.imo.org/en/about/conventions/pages/international-convention-for-the-safety-of-life-at-sea-%28solas%29%2C-1974.aspx), [ISM](https://www.imo.org/en/ourwork/humanelement/pages/ismcode.aspx), [ISPS framework](https://www.imo.org/en/ourwork/security/pages/solas-xi-2%20isps%20code.aspx) — indexed official excerpts | Certificate/readiness requirements need effective dates and source authority; safety reporting must remain available independently of a financial approval. | M18; regulatory matrix and emergency reporting acceptance |
| [IMO CSS Code](https://www.imo.org/en/ourwork/safety/pages/css-code.aspx): cargo stowage/securing and the Master's responsibilities | Store approved hold/crane limits, securing evidence and technical review. Do not offer an ERP calculation as a stability/stress approval. | M03/M08; quantity/capacity checks plus responsible-person approval |
| [IMO STCW](https://www.imo.org/en/ourwork/humanelement/pages/stcw-convention.aspx): certification, competence and work/rest provisions | Crew qualification evidence and applicability rules require versions; no universal certificate list is asserted for every vessel/role. | M17/M18; role/flag/operation qualifications and assignment tests |
| [ILO MLC portal](https://www.ilo.org/international-labour-standards/maritime-labour-convention-2006): employment, working/rest arrangements, wages, health and amendment history | Protect medical/pay data separately; retain employment/agency distinction, effective rules and evidence. Payroll depends on actual localization. | M17; privacy, work/rest and localization acceptance |
| [BIMCO Laytime Definitions](https://www.bimco.org/contractual-affairs/bimco-contracts/contracts/laytime-definitions-for-charter-parties-2013/): provisions developed for charter incorporation; supporting notes are member-access material | Count time according to the actual agreed contract and amendments. Preserve NOR/SOF intervals, exclusions and calculation explanations; do not ship protected forms or universal clause meanings as legal advice. | M04/M05/M11; contract-specific interval fixtures and review |
| [European Commission FuelEU Maritime](https://transport.ec.europa.eu/transport-modes/maritime/decarbonising-maritime-transport-fueleu-maritime_en) — indexed official excerpt | Treat EU scheme applicability and reporting versions as a separate configured review; no automatic assertion that all General Cargo voyages fall under the same scheme. | M20; qualified applicability review and scheme-specific verification |
| [DCSA Bill of Lading](https://dcsa.org/standards/bill-of-lading) and [public reference](https://reference.dcsa.org/content/standards/releases/bill-of-lading/v3) — indexed official excerpts | Container-data exchange is optional. Pin standard version and separate document workflow, digital signature and legally transferable eBL status. | M10/M24; licensed/provider interoperability and legal framework acceptance |

Full conventions, class rules, flag circulars, applicable amendments and licensed contractual material must be checked when their corresponding vertical slices are implemented. Public overviews are not substitutes for those sources. MRV/ETS, EEXI, emissions-factor schedules and national requirements have not been converted into production calculation rules in MG-SP00/01.

## Odoo 19 and Odoo.sh reference review

Official indexed [architecture documentation](https://www.odoo.com/documentation/19.0/developer/tutorials/server_framework_101/01_architecture.html) describes Odoo's presentation/business/storage separation and addon mechanism. The official indexed [security documentation](https://www.odoo.com/documentation/19.0/developer/reference/backend/security.html) identifies record-rule behavior and warns that parameters of public methods cannot be trusted. The official indexed [multi-company guidance](https://www.odoo.com/documentation/19.0/developer/howtos/company.html) and [ORM reference](https://www.odoo.com/documentation/19.0/developer/reference/backend/orm.html) identify company consistency mechanisms. These support native addons with server checks; exact symbols still require review of the checked-out 19.0 source.

The official indexed [JSON-2 reference](https://www.odoo.com/documentation/19.0/developer/reference/external_api.html) describes the version-19 external interface and standard Odoo security. The official indexed [Odoo.sh overview](https://www.odoo.com/documentation/19.0/administration/odoo_sh.html), [project setup](https://www.odoo.com/documentation/19.0/administration/odoo_sh/getting_started/create.html) and [builds](https://www.odoo.com/documentation/19.0/administration/odoo_sh/getting_started/builds.html) describe GitHub-connected hosting/builds and subscription requirements.

**MG-MMS inference:** no alternate corporate database or API identity model; use addon manifests, ORM, ACLs, record rules and native analytic accounting. Keep Enterprise-dependent Assets/Documents/Sign/Payroll bridges separable until their licensed 19.0 source is available. Local shared-source/core tests do not establish Odoo Enterprise or Odoo.sh acceptance. The latter requires the appropriate subscription, project access, build logs and staging/UAT evidence.

## Source availability and follow-up

- The user-supplied AMOS landing URL and an initial guessed DNV service slug were not fetchable in the parent assessment. Accessible official `spectec.net` pages and the canonical DNV overview were used instead; this is not evidence that the products are unavailable.
- Several direct `odoo.com` documentation opens timed out in this session. The register labels their official indexed excerpts accordingly. Local source inspection and runtime evidence are independently documented by MG-SP00.
- No member login, vendor account, production database, paid document purchase, licensing action or external integration was performed.
- Recheck the source register at the start of each affected phase and after material regulatory/standard changes. Record the reviewed publication version, effective date, competent reviewer and company/vessel applicability before turning a reference into an enforceable rule.
