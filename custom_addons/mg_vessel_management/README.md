# MG-MMS 19 · Vessel 360° and Management Agreements

Native Odoo19 addon for MG-SP03. It extends the retained `mg.vessel` and
approval models; it does not replace Accounting, Inventory, HR or Maintenance.

Each `mg.vessel.agreement` record is one contract version. A permanent company
reference groups its versions. Independent approval precedes activation by an
explicit Vessel Agreement Manager. The amendment wizard creates a new draft,
copies the stated parties and responsibility rules, and retains the original
version and its evidence. An activated amendment establishes an exclusive
cutover date; the prior version's original contractual dates remain unchanged.

The responsibility matrix explicitly records the responsible party, cost bearer,
payer, revenue beneficiary and any rebill recipient for each covered vessel and
cost category. Agreement type supplies no default allocation. Date-based
resolution requires exactly one effective matching responsibility; missing,
ambiguous or unauthorized candidates stop resolution. This creates no invoice,
payment, stock valuation or parallel financial ledger.

Vessel 360° opens the actual accessible agreement versions, voyages, cargo
allocations, equipment, maintenance, crew, vessel store locations, analytic
entries and operating history. Existing certificates and General Cargo master
registers remain in their native views. Counts and actions use the original
user's rights. These links do not imply complete chartering, bunker, PMS,
payroll, profitability, insurance or other future maritime applications.

Global company and vessel rules also cover approvals and attachments. A user
restricted to assigned vessels must have the complete covered vessel set to
access a shared agreement; an A+B contract is not exposed to an A-only user.
Submitted evidence is protected from replacement and deletion. No operational
financial policy, legal entity, fleet or personnel data is seeded.

Install through `mg_maritime_suite`, then configure explicit approval policies,
agreement-manager membership and vessel assignments. See
[`docs/sp03_design.md`](../../docs/sp03_design.md) and
[`docs/26_IMPLEMENTATION_STATUS.md`](../../docs/26_IMPLEMENTATION_STATUS.md)
for the actual verification results and limitations. Community-source tests do
not establish Enterprise/Odoo.sh verification or business-owner acceptance.

## العربية

تضيف الوحدة سجلًا لإصدارات اتفاقيات السفن ومصفوفة صريحة للمسؤوليات، مع شاشة
السفينة 360° وروابط إلى السجلات التشغيلية الفعلية. لا يُستنتج تحمّل التكلفة
أو تنفيذ الدفع من نوع العقد، ولا تُنشأ قيود محاسبية أو مدفوعات تلقائية.

يتطلب التفعيل اعتمادًا مستقلًا وصلاحية صريحة لمدير اتفاقيات السفن. يُنشأ
التعديل من معالج الملحق في إصدار مسودة جديد، مع حفظ الإصدار السابق وأدلته
وتواريخه الأصلية. يحدّد تاريخ الحدث الإصدار النافذ، وتتوقف العملية للمراجعة
إذا كانت المسؤولية مفقودة أو متعددة أو خارج صلاحيات المستخدم.

تُعزل الشركات والسفن والمرفقات على الخادم. ويتطلب الاطلاع على اتفاقية مشتركة
صلاحية الوصول إلى جميع السفن المشمولة بها. تتوفر الواجهات بالعربية والإنجليزية؛
وتبقى معايير التحقق من Enterprise وOdoo.sh وقبول المالك مستقلة.
