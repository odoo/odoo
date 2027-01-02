# 28 · Known limitations and acceptance boundaries

## Platform and delivery

The provided checkout contains Community Odoo19, not licensed Enterprise apps.
Common foundation tests cannot verify proprietary Assets, Documents, Sign,
Payroll, Studio or Enterprise-specific screens. Actual Odoo.sh builds, staging
UAT and production deployment have not occurred. No production database or
provider credentials were accessed. The current public fork and local feature
branch are verified; project hosting and protected-release configuration still
need owner setup.

## Business capability

This cumulative release implements the MG-SP00/SP01 foundation, SP02 governance/security, SP03 vessel agreements the stated SP04 chartering/estimation slice and SP05 operational voyage/report slice. It preserves earlier models
but does not claim parity with Veson, DNV or AMOS. Benchmark research supplies
public functional patterns only; no proprietary code/design has been copied.

General Cargo hold/hatch/crane data are source-referenced configured limits.
There is no certified loading/stability/stress calculator, lift plan or class
approval. Assignment and cargo handling remain subject to approved ship plans
and the master's professional responsibilities.

The inherited voyage `action_close` in the maritime profile records an
administrative workflow review. The land-coupled legacy accounting bridge is
excluded. Therefore this action is **not** complete voyage financial closing,
revenue recognition, liability completeness or settlement certification.
MG-SP15 must supply the maritime-only financial integration/closing slice.

No tanks/ROB engine, scheduled PMS generator, statutory applicability matrix,
full crew/payroll, QHSE/SMS, environmental filing, insurance claims, budget
commitment control or treasury execution engine is delivered by this phase.

## Security and governance

Company and assigned-vessel isolation, immutable approval evidence, conditional
routes, dated delegation, escalation and deterministic related-request
aggregation are now implemented. Final executed verification is recorded in
`26_IMPLEMENTATION_STATUS.md`. Job-title groups alone do not confer an approved
DoA. Governance configuration, settings administration and superuser powers
remain administrative trust boundaries.

Sequential routing retains ascending principal user-ID order; arbitrary stage
order is not implemented. Budget reference is a scope key, not a budget engine.
Amounts are normalized to company currency; independent source-currency route
bands are not implemented. Anti-splitting covers recorded pending/approved
requests with the same company, model, beneficiary and configured lookback;
it is not fuzzy collusion detection or a cross-system fraud service.

Legacy approved records receive no invented historical approval. They fail
closed when new authority checks consume them and require explicit reapproval;
operational state is preserved by the ongoing-record reapproval action. Test
upgrade/preservation evidence must be reviewed before an actual rollout.

Vessel scope covers the implemented models/attachments and tested native
consumers; future report/export/API consumers must apply the same authorization
contract. Comprehensive medical privacy, native JSON-2 external client coverage,
penetration testing and production security acceptance remain later assurance
work. Audit immutability protects against ordinary users, not a PostgreSQL
administrator or trusted malicious addon. No new provider/bank integration or
payment execution is implied.

## User experience and data

The foundation overview reads accessible Odoo records. It is not the complete
eight-dashboard BI product. Future financial KPIs are documented, not filled
with dummy amounts. A zero count reflects an empty accessible dataset.
Four foundation Chromium language/viewport scenarios passed. This is distinct from complete cross-browser,
screen-reader, mobile and PDF certification; evidence names the screens actually
checked. No paid-font/map service or external font dependency is embedded.

Corporate Kuala Lumpur and Turkish maritime entity facts are not used to seed
legal registrations, functional currencies or financial policies. Operators
must configure actual entities, accounts, roles and technical limits.

## Integration and operations

No AIS, weather, customs, banking, MSW or official IMO submission connection is
represented as tested. Standard JSON-2 remains subject to Odoo credentials and
ACLs. Preserved mock outbox capability does not constitute offline mode.
No financial approval or payment can be treated as safe offline execution.

Development PostgreSQL settings, fixture users and test-only data are not
production setup. Backup/restore evidence applies only to the named disposable
database and filestore in its report; a production recovery drill still requires
company-specific RPO/RTO, secure storage and authorized operators.

## MG-SP03 boundaries

Current source implements versioned ownership/management agreements and current
native Vessel360 sources. It does not implement complete Chartering, commercial
fixtures/estimation, statutory contract execution, financial posting/costing or
full Vessel P&L. Multiple overlapping agreements are retained; the resolver
requires an explicit series when otherwise ambiguous and never silently chooses
a visible contract over hidden terms. Agreement approval uses explicit company/
model policies; a single-vessel policy is not expanded to a multi-vessel source.

Amendment dates and cost-party allocations are explicit approved business inputs;
no legal applicability or retrospective accounting restatement is inferred.
Activated terms do not become void just because administrative approval expires.
Only uploaded stored binary evidence is frozen; external URL evidence is rejected.
Existing owner/operator card contacts are retained as master facts, without
automatically overwriting them when an agreement is activated. Added MMSI
uniqueness requires existing-data duplicate preflight; no automatic data deletion
or identity rewriting is performed. Broader statutory/privacy/financial-domain
assurance and Enterprise/Odoo.sh/UAT remain separate gates.

## SP04 commercial boundaries

Implemented chartering is a controlled fixture/native quote path, not the entire market desk, vessel availability optimizer, freight/hire instalment scheduler, brokerage settlement or commercial commitment engine. Contract versions support multiple fixture/vessel references; full voyage/cargo contractual allocations remain later slices.

Native final and partial service invoicing is the billing path. Creating a post-fix downpayment line is deliberately denied because it alters frozen commercial lines. No financial amendment or renewed authority workflow for an already fixed fixture is delivered; changed master terms or expired approval block billing pending that workflow. Native quotation portal/report sharing remains native Sales; private fixtures/estimates and their evidence use maritime access controls. Full portal/export penetration assurance remains future work.

Sensitivity uses explicit scenario factors and stored linked records; no automatic matrix sweep, market forecast or route optimization is claimed. Actuals cover the selected native analytic account and accessible posted income/expense lines. They do not prove complete allocation, period cut-off, revenue recognition, vessel/voyage P&L or financial closing. Enterprise optional bridges and real Odoo.sh remain Blocked.

Native Sales-generated refunds on bound fixed fixtures are blocked pending a typed financial/refund workflow. Native Accounting credit notes retain their standard accounting permissions; fixture approval is not a substitute for accounting authorization.

## MG-SP05 operational boundaries

The implemented source covers connected voyage control, independent passage/port facts, immutable configured-readiness/administrative review and approved-estimate planning evidence, and versioned reports with source-authorized UUID retries. Final release verification is recorded in document26; Enterprise/Odoo.sh and owner UAT are separate.

Readiness is the configured certificate/crew/critical-maintenance/itinerary/cargo subset, not a full flag/GT/area/cargo statutory applicability engine. Existing unstarted itinerary records are not assigned invented actual times. Factual reports do not automatically produce bunker stock/valuation, PMS work orders or regulatory submissions. Report ROB and position are observations with explicit provenance.

Budget-basis/forecast histories do not reserve/consume available funds, create commitments or recognize actual accounting. Administrative close is not the SP15 financial close wizard. Port calls do not implement PDA/FDA, agent settlement, legal documentation or official FAL exchange. Full cargo/stowage/tally remains SP06; bunker reconciliation SP09; technical/PMS SP10; statutory matrix SP13; financial close SP15; financial budgets SP16; encrypted offline capture/providers SP17.

New reports/corrections and attachment edits stop at financial handover/closure; a closed-voyage correction gateway is not delivered. Exact authorized replay returns an existing ID, including an existing manual draft without changing its state. No offline support, external provider certification, route optimization, electronic Bill of Lading or complete accessibility/penetration assurance is claimed.

### SP05 observed presentation limits

The retained native report model has no human display-name field, so breadcrumbs may show its technical model/ID; the form heading is localized. The inherited voyage statusbar follows native selection order, placing the appended Planned label after Approved even though guarded workflow actions require planning before submission. These presentation items do not change state-transition authorization and remain UX followups.

## MG-SP06 cargo scope and pending acceptance

The stated General Cargo operational common-code slice is Verified by actual native install/upgrade, mixed-profile, security, preservation, concurrency, bilingual workflow and six CI results. This is not complete-product or owner acceptance.

Physical-package, planned hold-allocation and effective tally quantities describe customer-carried cargo. They are not company inventory ownership, a certified stability/stress/lashing calculation, a claim recognition engine or a second financial/stock ledger. Technical master limits are configured references; unknown/zero limits do not imply unlimited certified capacity. Legacy shipments are not automatically converted to explicit managed cargo or assigned invented package/hold/actual observations.

Complete document issuance/eBL, PDA/FDA/agency settlement, laytime, insurance claims recognition, bunker valuation, scheduled PMS, full maritime costing/close and encrypted offline capture remain their later tracked phases. Native Enterprise/Odoo.sh, actual providers and owner UAT remain separate gates.

### Remaining cargo capabilities

Time-phased hold reuse across sequential port calls and operational re-stow
optimization are **Not Implemented**. Current planning applies source/hold/ship
limits to aggregate allocations within one voyage; actual observations remain
bound to their authorized allocation. Certified stability/stress/lashing and
specialist dangerous-goods approval remain external authorities. Legal document
issuance and complete financial cargo profitability belong to later tracked
phases; no test result promotes those capabilities to Verified or Accepted.

## MG-SP07 implementation boundary

SP07 is In Progress until its complete native release gates are recorded. The
controlled document catalog classifies all required maritime kinds, but uses
one approved-content QWeb template; jurisdiction-specific typed legal forms
and official port/FAL exchanges are Not Implemented. Enterprise Documents/Sign
are Blocked pending licensed source/access. No digital signature, negotiable
eBL, official clearance or provider integration is claimed. Port-service facts
append observations; automatic legal laytime interpretation is SP08.

Agency finance uses whole-bill/payment references only. Partial allocations,
refund/credit-note settlement amendments, global treasury authorization, budget
control and full voyage financial closing are Not Implemented here. A closed
case is an internal reviewed association, not bank execution or a second ledger.
New retained source facts and files must be included in native DB plus matching
filestore backup/restore rehearsal before release acceptance.


## MG-SP08 verified counting subset and remaining claims scope

Full claim submission/dispute/agreement/recognition/settlement, time-bar
escalation, deadfreight/off-hire/cargo/bunker dispute subtypes and financial
recognition bridge remain Not Implemented. The delivered subset is an
independently reviewed contractual calculation, not recognized receivables.
One loading/discharging interval per port is supported; inter-port gaps and
extra shifts are not implicitly counted. Notice hours are elapsed hours.
Shared inherited workflow status labels may still appear in English in Arabic
views; linguistic/editorial UAT and full Enterprise UI acceptance are pending.
No owner UAT, Enterprise/Odoo.sh or production release is inferred.

## SP08 reconstruction boundary

The lifecycle reconstruction is unverified until new-source CI evidence is recorded. Cloud execution is unavailable; GitHub Actions is the native test fallback. Recognition supports a single positive whole posted invoice/bill per claim, not partial invoice allocation, credit/replacement workflows, provider integrations or automatic posting. External filing is recorded, not transmitted. Deadline scheduling is inactive by default and needs a scoped service user. Bank execution is never inferred from native reconciliation. Physical claim races, bilingual browser, exact released-SP08 preservation and Enterprise/Odoo.sh/UAT remain outstanding.


## التحقق النهائي المحلي للمرحلة الثامنة

اجتازت الشيفرة المشتركة الفعلية في Odoo 19 اختبارات التثبيت والترقية: 445/445 للحزمة البحرية و476/476 للحزمة المشتركة، دون إخفاقات. اجتازت مسارات المطالبات الثمانية بالعربية والإنجليزية على الهاتف والحاسوب، وستة اختبارات تزامن باتصالات PostgreSQL مستقلة، وحفظ السجلات السابقة من الإصدار المرجعي (350 ملفًا مرجعيًا).

الأدلة القابلة للمراجعة في `docs/evidence/sp08-final-common/`. بصمة الإضافات البحرية: `0ee8a820833cf4c0d586d07882cf626faf25ebbbae9e1f7de8be72646f067678`. لا تعني هذه النتائج قبول Enterprise أو Odoo.sh أو قبول المستخدم النهائي. القيود التجارية الأوسع غير المشمولة تظل في سجل المتطلبات؛ المرحلة التاسعة قيد التنفيذ، ولا توجد موافقة نشر إنتاجي.


## تحديث المرحلة التاسعة

بدأ تنفيذ سجل خزانات الوقود `mg_bunker`. النطاق والاختبارات والمتبقي موثقة في [سجل تنفيذ المرحلة التاسعة](sp09_execution_ar.md). المرحلة التاسعة In Progress؛ لا توجد أرصدة ROB أو حركات وقود أو تكامل محاسبي مكتمل في هذه الشريحة.


## حالة المطالبة الشاملة

راجع [حالة المراحل الـ21](31_FULL_BRIEF_STATUS_AR.md). شريحة قراءات الوقود منفذة وقيد التحقق؛ مقارنة ROB بالمخزون وحركات الوقود والتقييم المحاسبي والعمل دون اتصال لم تكتمل.


## حزمة التثبيت المرحلي وربط الوقود بالرحلات

أضيف ربط القراءات بالرحلات وحماية إعادة إسناد السفينة، مع نجاح 15 اختبار تثبيت و15 ترقية و128 اختبار انحدار مشترك. الأدلة في evidence/sp09-voyage/native-results.json. حزمة الإضافات المرحلية تتضمن دليل نشر عربيًا وبيان الملفات والبصمات؛ لا تمثل اكتمال المرحلة التاسعة أو اعتماد الإنتاج أو Enterprise/Odoo.sh.
