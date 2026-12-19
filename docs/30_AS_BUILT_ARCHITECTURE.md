# Source / As-Built Architecture — MG-SP07 In Progress

**Brief:** maritime-only MG-MMS19, 2026-12-02. **Repository:** public fork
`yalnajjar2/odoo1`. **Current feature branch:**
`feature/mg-mms19-sp07-port-agency-documents`, based on owner-merged SP06 and
current target6e90cf7ccdc26623fbbe9b0894df340c31d502f3. SP07 is In Progress.
**Vendor source:** actual Community19 at
`6e90cf7ccdc26623fbbe9b0894df340c31d502f3` includes the owner upstream merge.
Custom development does not modify vendor/core files or deploy production.

## Preserved domain identities

Earlier logistics addons remain on disk and retain their records. `mg.vessel`,
`mg.voyage`, `mg.shipment`, `mg.location`, shared policy/audit/history and analytic
links remain the same models/tables/IDs. New maritime wrappers use `_inherit`
and add necessary specialized models. Legacy land/container/land-dependent
accounting bundles remain outside the18-addon SP07 maritime manifest profile. The16-addon description
below records the retained SP06 baseline; SP07 adds the two modules described in
`sp07_design.md`.

| Physical addon | Delivered responsibility |
|---|---|
| `mg_logistics_core` | Company mixin, shared locations/classifications, native access/audit anchors |
| `mg_logistics_approval` | Shared explicit policy baseline, protected approval mixin, immutable request/decision evidence, company exposure synchronization |
| `mg_vessel` | Retained vessel/identity/history/certificates/crew and standard equipment/readiness links |
| `mg_shipment` | Retained unified shipment source and cargo references |
| `mg_voyage` | Retained voyage/legs/cargo/noon reports, controlled execution and reservations |
| `mg_maritime_core` | Maritime company/contact/port/General Cargo master extensions, holds/hatches/cranes and smart actions |
| `mg_maritime_governance` | Explicit functional roles, policy versions/conditions, scoped delegation, voyage material snapshot/reapproval extensions and native views |
| `mg_maritime_security` | Static vessel scope, global accumulated-role rules, guarded assignments, private source evidence/native binary checks |
| `mg_maritime_audit` | Native permission mutation metadata with original actor, IDs and secret omission |
| `mg_maritime_dashboard` | Native OWL foundation workspace and scoped design tokens, actual authorized counts/drilldowns |
| `mg_vessel_management` | Contract versions, explicit party/cost responsibility, amendments, multi-vessel authority/evidence bridge and real Vessel360 native navigation |
| `mg_chartering` | Native CRM/Sales fixture binding, independent approval, guarded fixing and native invoicing boundary; SP04 Verified for the stated SP04 common-code slice |
| `mg_voyage_estimation` | Commercial studies, captured FX, TCE policies, versioned forecasts/scenarios and accessible posted analytic actuals; SP04 Verified for the stated SP04 common-code slice |
| `mg_voyage_control` | SP05 voyage/leg/port execution, versioned daily reports and immutable operational/planning evidence; local common-code verification in document26 |
| `mg_general_cargo` | SP06 shipment/line/package, retained hold allocation, filed tally/survey lineage and complete cargo-source scope; source implementation under native verification |
| `mg_maritime_suite` | Installation composition of these domains; no future placeholder capability modules |

Actual manifests and the installed registry are authoritative. The generated
[dependency graph](08_MODULE_DEPENDENCIES.md), [dictionary](09_DATA_DICTIONARY.md)
and [ERD](10_ENTITY_RELATIONSHIPS.md) describe the current structure. Planned
M01–M26 capabilities are distinguished from installed physical packages.

## Runtime and trust boundaries

Native Odoo Web Client/XML/OWL/SCSS and ORM operate over the same PostgreSQL and
private filestore. Standard Companies/Contacts/Currencies/CRM/Sales/HR/Maintenance/Stock/
Accounting/Analytic sources remain authoritative. No parallel identity, general ledger,
budget balance, inventory registry or enterprise database is introduced.

The shared approval service records normalized transaction/policy JSON and
digests, revision/route/deadline and actual principal/actor decisions. Live
consumers recheck policy/material/expiry and source access. Policy edits preserve
old immutable evidence but revoke its authority. Row locks, protected shared-row
revisions and uniqueness guard transitions; configured company/beneficiary
exposure includes hidden related vessels through restricted metadata only.

Dated delegation is independently activated and non-transitive. One actual
actor cannot fill two route seats or launder creator/submitter/beneficiary
conflicts. Escalation changes no authority, and emergency routing never waives
mandatory readiness. Legacy ongoing records obtain explicit new approval
without fabricated history or resetting execution/safety suspension.

Company isolation and global assigned-vessel rules intersect native functional
roles. Static assignments and explicit restricted/fleet-wide groups are
configuration, not job-title defaults. Source/target relation checks and native
attachment/binary hooks prevent moving hidden records or using old public/token
paths to bypass source access. Certificate-bound evidence bytes remain immutable.

The audit hooks follow successful native user/group/ACL/rule/API-key operations;
they record original actors and permission metadata, never credential payloads.
Reviewed narrow elevation purposes are enumerated in [SP02 design](sp02_design.md).
Settings administrators, superuser, trusted addon code and database administrators
remain explicit trust boundaries; this is not externally anchored audit storage.

## SP03 agreement/operational boundary

A `mg.vessel.agreement` row is an immutable approved contract version, with a
stable company/reference series, predecessor, covered vessels and applicability
dates. Party and cost responsibility children are explicit standard contacts and
classifications. The existing approval engine snapshots their material fields;
only an explicitly authorized manager activates a currently approved version.
A new amendment creates a new draft and records a cutover without changing the
old version's dates/snapshot. Series row revisions and uniqueness guard concurrent
numbering and activation. No type-based cost party rule is inferred.

Resolution receives an authorized company/vessel/category/date scope and optional
agreement series. It fails on missing, multiple or hidden competing candidates.
Only fixed-scope metadata is elevated to detect hidden ambiguity, followed by the
original caller's read authorization. The result consists of source identifiers;
standard Accounting remains the only ledger. Activation is not payment execution
or a statutory/legal certification. Approval expiry controls administrative
activation, not automatic retroactive cancellation of an active contract.

Shared agreements require every covered vessel under global asset/company rules.
A typed `mg.approval.request.mg_vessel_agreement_id` bridge prevents generic
single-vessel metadata exposing multi-vessel history. The security layer exposes
an overridable maritime-model classification hook so this domain can protect its
own private evidence without shared security depending on the higher module.

The retained vessel record offers actual native model navigation for current
agreements and existing voyages/cargo, crew/certificates, equipment/maintenance,
inventory and analytic references. Destination rights apply and missing later
financial domains are not represented as completed P&L. Existing card contact and
history fields are preserved; they are not rewritten silently from an agreement.
See [SP03 design](sp03_design.md) for the domain contract and reviewed boundaries.

## Validation boundary

Current Odoo TransactionCase/HttpCase tests cover the implemented invariants;
independent physical-connection scripts test vote and exposure contention;
SP01-source preservation and native bilingual form smoke are release rehearsals.
`scripts/sp03_validate.sh` derives the closure, runs actual install/upgrade/tests
and compares before/after custom-source fingerprints. The evidence package
requires both clean-install and upgrade evidence and refuses source changes
after validation. Final executed outcomes are in
[implementation status](26_IMPLEMENTATION_STATUS.md), never inferred from file
counts or source declarations.

## Outside the as-built scope

Licensed Enterprise integrations and Odoo.sh staging remain unavailable in this
checkout. Broader charter-party administration, hire/freight schedules and laytime, cargo
stowage/tally, agency accounts, bunker/PMS/hull/drydock, crew/QHSE/environment/
insurance, maritime finance/budget/treasury/intercompany, tested encrypted offline
ship-shore and eight full dashboards remain future requirements. Broader
report/export/JSON-2/privacy/penetration acceptance needs consumer-specific
verification. Administrative voyage close is not complete financial settlement.

No production deployment, owner acceptance or certified maritime engineering/
legal/regulatory result follows from this implementation. Continue through the
existing backlog and requirement IDs; do not reconstruct valid models next session.

## SP04 commercial slice — Verified for the stated SP04 common-code slice

`mg_chartering` adds fixtures over native CRM/Sales and activated management
agreement versions. It consumes existing shared approvals and complete-vessel
security instead of replacing their models. A permanent unique quote binding,
authoritative derived totals, guarded native confirmation/cancellation and a
current material approval protect fixing. Sales remains the only invoice path.
Linked final invoicing fails closed for stale/expired approval and changed master
terms; post-fix downpayment generation is blocked until a typed bridge is tested.

`mg_voyage_estimation` adds explicit operational/revenue/cost/bunker assumptions,
captured native FX, configured dated TCE methodologies, immutable originals and
new forecast/scenario versions. A shared root revision and native row lock protect
series numbering. Submitted studies return through the explicit revise-draft
workflow; approved sources are never reset into mutable drafts. TCE is a commercial
method, not net accounting profit or automatically recognized revenue.

Read-only actuals project accessible posted native analytic entries in company
currency. Source journal-item rules intersect analytic rules, and the action drills
to native entries without financial elevation. This projection does not establish
complete voyage financial closing, full M21 accounting, cost allocation, payment
execution or eight operational dashboards. Those future boundaries remain tracked.

The SP04 suite closure had fourteen custom addons; standard `sale_management` and
`sale_crm` add the real quotation/opportunity paths. Native Sales/CRM records retain
ordinary behavior when unbound; restricted maritime actors also require complete
fixture/agreement/opportunity asset scope. Typed fixture/estimate request links
extend immutable history scope. Enterprise source, Odoo.sh, owner UAT and production
deployment remain separate gates. Root-coordinated actual test results supersede
this provisional implementation label in [status](26_IMPLEMENTATION_STATUS.md).

## MG-SP05 bridge and evidence flow

`mg_voyage_control` is the fifteenth custom addon in the actual maritime suite closure. It depends on commercial estimation and inherits the same retained `mg.voyage`, leg/event/cargo/noon identities. New port calls and immutable readiness/close/budget-basis/forecast models sit above those anchors. Standard Odoo remains the single company/contact/currency/inventory/financial store.

Planned terms → shared approval snapshot; typed actual/report changes → separate locked operations revision; configured readiness → immutable facts/hash; approved study → immutable versioned planning evidence; administrative review → immutable close/reopen evidence. Report draft → filed bytes/facts → reasoned linked correction. UUID replay authorizes the source before returning the existing identity. Global company/vessel/current-parent scope applies, and planning retains the original source-estimate scope.

Native view/actions use scoped maritime design tokens and real records. The package adds no independent ledger, fuel balance, provider service or offline database. Current verification is the root-coordinated release record in document26; later-domain and target-platform acceptance remain explicit requirements.

## MG-SP06 cargo source and effective facts

The sixteenth custom addon, `mg_general_cargo`, extends retained shipment/line/voyage-allocation identities and existing vessel holds/hatches. Native stock package type is a reference master, not permission to record customer-carried cargo as company inventory. New physical-package detail remains attached to a source line; planned allocation weights are tonnes while source/package weights are kg.

Plan edits lock connected voyage first, then shipment/vessel sources, and preserve committed material terms. Typed tally/survey facts use the operational revision. Filed observation snapshots and private binary bindings are immutable; a reasoned successor remains draft until filing. Effective tally projections select filed correction-chain heads only, replacing one old contribution exactly once. They introduce no stock quant, valuation, journal entry or settlement.

Global complete-source visibility joins company, voyage/vessel, shipment and optional commercial scope without recursive domain expansion. A shared A+B shipment cannot disclose its combined terms or observation/file history to an A-only actor. Source helper metadata elevation never supplies hidden quantities or file bytes. The manifest-derived 16-addon graph is acyclic; installation/upgrade, security, preservation, races and bilingual workflow outcomes remain separate root evidence. Future port/document/claims/technical/finance/integration modules remain tracked capability boundaries, not delivered empty addons.

SP06 compatibility hardening captures whole-cargo vessel scope on new approval
and evidence histories, retains archived assigned assets in authorization,
serializes both ends of source rebinding and validates chronological tally
prefixes. Native web_save creates new observations through protected server
identity/receipt generation and accepts only an empty evidence-list no-op.
The final native browser rehearsal passed24 EN/AR desktop/mobile forms,
8 correction dialogs and2 actual-record Kanban views, plus real independent
approval, private evidence upload/download/freeze, loading correction,
discharge creation and operational completion. Four physical PostgreSQL races
passed against the same final16-addon hash. Full installation/upgrade,
mixed-profile and preservation results remain in document26; those gates are
not inferred from the browser evidence.


## MG-SP07 source-bound verification

Application6b673901 retains the18-addon native closure. Clean/upgrade393/393,
compatibility424/424, four physical races, actual SP06 preservation, bilingual
native PDF workflows and seven GitHub workflows passed on identical bytes.
See [verification](sp07_verification.md). No Enterprise/Odoo.sh, owner UAT or production release is implied.


## MG-SP08 actual source-bound delivery

Reviewed contractual calculations retain actual fixed fixtures and filed port facts.
First source bindings touch shared voyage/port integrity rows; original authorized
source writes cannot bypass historical statements, including archives. Exact
interval snapshots are independently sealed and revised without overwriting.
Native420/420 maritime and451/451 mixed clean/upgrade methods, five physical
races, released-SP07 PDF preservation and four bilingual browser workflows passed.
No calculation recognizes income or creates Accounting/Stock transactions.
Full claim dispute/agreement/recognition/settlement remains pending.
See sp08_verification.md for source hashes and evidence.

## SP08 claim recovery extension — implementation awaiting full verification

Retains the existing 19-addon maritime closure and M11 identifiers. Four specialized claim models inherit native shared approval/company/audit capabilities and bind retained voyage/laytime sources. Global company, original vessel and native invoice rules intersect access. The adapter extends `account.move`, `account.move.line`, `account.partial.reconcile` and `account.full.reconcile` to preserve reviewed facts and publish physical invoice revisions for concurrent child edits. Accounting remains the sole ledger. No Enterprise bridge, bank connector, transmission service or offline feature is added.

Verification artifacts are source-bound: 25 new native TransactionCase methods, six new physical claim/accounting races and eight new native EN/AR desktop/mobile browser scenarios. Added race/UI scripts are not successful evidence until execution completes. Historical calculation-subset proof remains unchanged; Enterprise/Odoo.sh and owner UAT remain external gates.


## التحقق النهائي المحلي للمرحلة الثامنة

اجتازت الشيفرة المشتركة الفعلية في Odoo 19 اختبارات التثبيت والترقية: 445/445 للحزمة البحرية و476/476 للحزمة المشتركة، دون إخفاقات. اجتازت مسارات المطالبات الثمانية بالعربية والإنجليزية على الهاتف والحاسوب، وستة اختبارات تزامن باتصالات PostgreSQL مستقلة، وحفظ السجلات السابقة من الإصدار المرجعي (350 ملفًا مرجعيًا).

الأدلة القابلة للمراجعة في `docs/evidence/sp08-final-common/`. بصمة الإضافات البحرية: `0ee8a820833cf4c0d586d07882cf626faf25ebbbae9e1f7de8be72646f067678`. لا تعني هذه النتائج قبول Enterprise أو Odoo.sh أو قبول المستخدم النهائي. القيود التجارية الأوسع غير المشمولة تظل في سجل المتطلبات؛ المرحلة التاسعة قيد التنفيذ، ولا توجد موافقة نشر إنتاجي.


## تحديث المرحلة التاسعة

بدأ تنفيذ سجل خزانات الوقود `mg_bunker`. النطاق والاختبارات والمتبقي موثقة في [سجل تنفيذ المرحلة التاسعة](sp09_execution_ar.md). المرحلة التاسعة In Progress؛ لا توجد أرصدة ROB أو حركات وقود أو تكامل محاسبي مكتمل في هذه الشريحة.
