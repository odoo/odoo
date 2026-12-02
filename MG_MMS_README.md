# MAJESTIC GLOBAL — MG-MMS 19

**Majestic Global Maritime Management System · Odoo 19 Enterprise target · Odoo.sh target**

المرجع المعتمد هو طلب النظام البحري بتاريخ 2 ديسمبر 2026. العمل الحالي هو
**MG-SP00 وMG-SP01**: تقييم المستودع والبيئة، معمارية قابلة للاستئناف، بيانات
أساسية بحرية، وواجهة Maritime Control Center أصلية. مراحل المنتج الكاملة
MG-SP02–MG-SP20 مدرجة بمتطلباتها ومعايير قبولها؛ ليست وظائف مكتملة تلقائيًا.

## ما تغيّر

- الاحتفاظ بمعرّفات `mg.vessel` و`mg.voyage` و`mg.shipment` و`mg.location`،
  والسياسات والتدقيق القائمين، دون نسخها أو تغيير هوياتها.
- إضافة `mg_maritime_core` لتهيئة الشركات وجهات التعامل والموانئ وملف
  General Cargo والعنابر والفتحات والرافعات بوصفها بيانات فنية مرجعية.
- إضافة `mg_maritime_governance` لأدوار تأسيسية ذات صلاحيات صريحة؛ لا تمثل
  المسميات الوظيفية حدود تفويض مالي معتمدة.
- إضافة `mg_maritime_dashboard` لمساحة عمل OWL متجاوبة بأعداد فعلية وروابط
  انتقال عاملة تخضع للصلاحيات والشركات، دون مؤشرات مالية افتراضية.
- إضافة `mg_maritime_suite` لتثبيت النطاق البحري؛ لا يعتمد على النقل البري
  أو الحاويات أو حزمة المحاسبة اللوجستية السابقة.

لا تُنشأ كيانات ماليزيا وتركيا أو السفن أو العملات أو الحسابات أو حدود
التفويض تلقائيًا. هذه بيانات تشغيلية يهيئها المسؤولون وفق السجل القانوني
والسياسات المعتمدة. لا يوجد محرك اتزان أو إجهادات هندسية في هذه المرحلة.

## حالة المنصة

المستودع المتحقق منه: `yalnajjar2/odoo1`، fork عام لأودو، وفرعه الافتراضي
`19.0`. الفرع المحلي: `feature/mg-mms19-sp00-sp01`.
شيفرة أودو المتاحة فعليًا هي Community 19.0 عند المرجع
`aa255c890a231708f4b16a467edf9a8235b0020a`.

شيفرة Enterprise، والاشتراك، واتصال مشروع Odoo.sh لم تقدم في البيئة.
لذلك تختلف **اختبارات الأساس المشتركة المنفذة محليًا** عن **تحقق Enterprise
والنشر على Odoo.sh**، المصنفين Blocked إلى حين توفرهما. تكاملات Assets
وDocuments وSign وPayroll المتخصصة تتطلب فحص الشيفرة المرخصة، وستبقى
وحدات ربط مستقلة عند تنفيذها. لا تتضمن الحزمة شيفرة Enterprise مملوكة.

## التثبيت والتشغيل

في خادم Odoo 19 تطويري، أضف `custom_addons` إلى `addons_path`، وحدّث قائمة
التطبيقات وثبّت **MG-MMS 19 — Majestic Global Maritime**.

```bash
python odoo-bin -c /path/to/development.conf -d mms_development \
  -i mg_maritime_suite --without-demo=True --stop-after-init
```

في مساحة العمل الحالية، استخدم أدوات بيئة التطوير الموثقة في
[دليل النشر](docs/21_DEPLOYMENT_GUIDE.md). إعداد PostgreSQL المحلي خاص
بالاختبار، وليس إعدادًا للإنتاج.

```bash
MG_DB_NAME=mg_mms_foundation_test bash scripts/runtime_odoo.sh \
  -i mg_maritime_suite --without-demo=True --test-enable \
  --test-tags '/mg_maritime_core,/mg_maritime_governance,/mg_maritime_dashboard,/mg_maritime_suite,/mg_vessel,/mg_voyage,/mg_shipment' \
  --http-port=18071 --no-http --stop-after-init
```

لاختبار الترقية حدّث جميع الإضافات المتغيرة باستخدام `-u`، وعلى نسخة
تطوير/اختبار فقط. لا تستخدم قاعدة الإنتاج لهذا الأمر.

## الوثائق ومتابعة العمل

- [دليل الوثائق](docs/INDEX.md)
- [تقييم البيئة](docs/00_ENVIRONMENT_ASSESSMENT.md)
- [الدراسة المرجعية](docs/03_MARITIME_BENCHMARKING.md)
- [معمارية الحل](docs/06_SOLUTION_ARCHITECTURE.md)
- [حالة التنفيذ](docs/26_IMPLEMENTATION_STATUS.md)
- [ربط المتطلبات والاختبارات](docs/27_REQUIREMENTS_TRACEABILITY.md)
- [الحدود المعروفة](docs/28_KNOWN_LIMITATIONS.md)
- [ملاحظات الإصدار](docs/29_RELEASE_NOTES.md)

الوثائق القديمة الخاصة بـ MG Logistics Suite محفوظة كمرجع تاريخي. المصدر
الحالي للنطاق هو الوثائق المرقمة و`docs/requirements.json` و`BACKLOG.md`.
تسليم مرحلتي التأسيس لا يعني اكتمال دورة الأعمال البحرية أو القبول الإنتاجي.
