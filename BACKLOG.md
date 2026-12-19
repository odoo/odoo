# MG-MMS 19 delivery backlog

Controlling scope: maritime brief of 2026-12-02. Existing logistics functionality
is retained, with independent maritime installation. Status vocabulary:
Not Implemented, In Progress, Blocked, Implemented — Not Verified, Verified,
Accepted. No item is Accepted without named owner UAT evidence.

| Phase | Deliverable / completion gate | Current work |
|---|---|---|
| MG-SP00 | Repository identity, source audit, benchmarks, dependency and Enterprise gap assessment | Verified locally — Enterprise/Odoo.sh gates remain Blocked; final evidence in numbered docs |
| MG-SP01 | Native maritime masters, company boundaries, General Cargo vessel structures, responsive control center, clean install and upgrade | Verified locally — Enterprise/Odoo.sh gates remain Blocked; final evidence in numbered docs |
| MG-SP02 | Effective/versioned DoA, transaction snapshots, delegation/escalation, conditional and vessel-specific access with accumulated-role tests | Verified for current common-code slice — 85 clean/upgrade methods, 115 mixed regression, actual races/source upgrade/UI passed; Enterprise/owner acceptance and wider later-domain assurance remain separate gates |
| MG-SP03 | Complete Vessel360 operational/technical/commercial links and ownership responsibility matrix | Verified for current common-code slice — 119 clean/upgrade and149 mixed methods, prior-source preservation, amendment concurrency and8 bilingual/responsive native forms passed; future-domain360 links and Enterprise/owner acceptance remain separate |
| MG-SP04 | Chartering, versioned estimates, sensitivity, original/forecast/actual separation | Verified for stated common-code slice — clean225/upgrade225, mixed255, real source preservation/race/UI/CI; broader freight/hire schedules and financial amendments remain In Progress |
| MG-SP05 | Voyage control, report/event clocks, readiness, forecasts and documented exceptions | Verified local operational slice —281 clean/281 upgrade/311 mixed methods, preservation/races/36 bilingual forms; remote CI tracked in26; broader financial/technical integration remains separate |
| MG-SP06 | Cargo packages, stowage/tally/damage and technical capacity allocation | Verified for stated common-code slice —346 clean/346 upgrade/377 mixed methods; actual source preservation, four races,24 bilingual forms/8 dialogs and six CI workflows passed; Enterprise/UAT and time-phased re-stow remain separate |
| MG-SP07 | Port agency PDA/FDA and authorized immutable maritime documents | Not Implemented |
| MG-SP08 | Auditable contract-specific laytime and claims lifecycle | Not Implemented |
| MG-SP09 | سجل الخزانات وأرصدة الوقود وحركات المخزون والأداء | In Progress — سجل الخزانات منفذ؛ دورة الوقود المتكاملة لم تكتمل |
| MG-SP10 | PMS scheduling, material usage, hull surveys and Project drydock | Not Implemented beyond standard equipment/readiness references |
| MG-SP11 | Marine requisition-to-pay and vessel inventory with channel-wide gates | Not Implemented |
| MG-SP12 | Protected crew profile, qualifications, work/rest, agency/direct employment and localized payroll | Not Implemented beyond existing assignments |
| MG-SP13 | QHSE/SMS, versioned applicability, statutory readiness and insurance | Not Implemented beyond existing vessel certificate checks |
| MG-SP14 | Versioned environmental factors and applicable verified reporting | Not Implemented |
| MG-SP15 | Maritime-only standard accounting dimensions, P&L and financial close | Not Implemented; legacy land-coupled accounting is not pulled into new suite |
| MG-SP16 | Budget lifecycle/concurrency, treasury separation and intercompany controls | Not Implemented |
| MG-SP17 | Authenticated adapters and encrypted tested ship/shore offline synchronization | Not Implemented beyond preserved mock outbox subset |
| MG-SP18 | Eight real-data dashboards, KPI formulas and drilldown/export | Not Implemented beyond foundation overview and native lists |
| MG-SP19 | Enterprise UAT, asset authorization, migration, load/security/restore acceptance | Blocked in part by Enterprise/Odoo.sh access; local foundation tests proceed |
| MG-SP20 | Reviewed PR, Odoo.sh development/staging, owner UAT, signed production release | Blocked for remote hosting/production; local delivery is independently reviewable |

For each future slice, first refine its requirement IDs in `docs/requirements.json`,
then implement models, rules, workflows, native views, integration, meaningful
tests and documentation. Do not mark a capability complete because its module
name appears in the planned dependency graph.

## MG-SP07 verified common-code delivery

Verified within [documented scope](docs/sp07_verification.md): independent
appointment/PDA/FDA approvals, existing native financial references and immutable
review, filed port facts, configured PDF authority and canonical private artifacts.
Clean/upgrade393/393 and mixed424/424, four physical races, exact SP06 source
preservation, bilingual desktop/mobile workflows and seven CI workflows passed.
Broader treasury settlement, legal template catalogs, digital Sign, official FAL,
Enterprise/Odoo.sh and owner UAT remain pending. PR10 was owner-merged; source-bound evidence is retained.

## Next: MG-SP08

In Progress in an isolated feature worktree. Pure laytime calculation has13 standalone tests. A targeted native27-method
run passed; frozen-source full-suite clean420/upgrade420 and mixed451/451 passed, together with five physical races and four bilingual native browser scenarios. Prior-source preservation passed from334 checked SP07 blobs and a real issued PDF; all eight followup CI workflows passed.
Do not treat this as a verified or complete commercial claims phase.


Next remaining SP08 work: full commercial claim submission/dispute/agreement,
explicit authorized native accounting recognition and settlement links, time-bar
escalation and non-laytime claim subtypes. Preserve reviewed counting snapshots;
calculated amounts must never become an implicit ledger or automatic invoice.


Before the full claims financial slice, expose the inherited department/risk/
budget review context in native statement forms and retain explicit governance
context when preparing revised versions. This additional UI/context coverage
is outside the currently verified calculation acceptance.

## SP08 claim lifecycle recovery — In Progress

Reconstruct the unpublished lifecycle after execution workspace loss. New native claim tests and CI must pass on the new source. Then run physical claim/accounting races, bilingual workflows and released-SP08 upgrade preservation. Historical SP08 calculation-subset proofs remain scoped to their original fingerprints. Do not advance SP09 implementation or mark full SP08 accepted from this reconstruction checkpoint.

SP08 native claim tests now pass: 445/445 maritime and 476/476 mixed on d649dfba; retained races/preservation passed. Finish new six claim races, eight bilingual native browser workflows and exact SP08 upgrade preservation on the followup application source. Then proceed to MG-SP09 bunker/vessel performance after reviewing actual Odoo19 valuation code. Enterprise/UAT gates stay explicit.


## تحديث المرحلة التاسعة

بدأ تنفيذ سجل خزانات الوقود `mg_bunker`. النطاق والاختبارات والمتبقي موثقة في [سجل تنفيذ المرحلة التاسعة](docs/sp09_execution_ar.md). المرحلة التاسعة In Progress؛ لا توجد أرصدة ROB أو حركات وقود أو تكامل محاسبي مكتمل في هذه الشريحة.
