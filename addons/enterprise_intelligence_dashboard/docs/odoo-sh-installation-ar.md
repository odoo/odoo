# تثبيت الإضافة على Odoo.sh ومعالجة خطأ الاستيراد

## السبب المؤكد للرسالة

ملف `data/files/executive_en.json` موجود في الحزمة. لكن أداة «استيراد التطبيق» تفك فقط ملفات البيانات XML/CSV/SQL المعلنة، والملفات داخل `static` وملفات الترجمة. لا تفك JSON الموجود في `data/files`، لذا يفشل تحميل الحقل `spreadsheet_binary_data` بالرسالة المعروضة.

الأداة نفسها لا تحمّل ملفات Python. نقل JSON إلى `static` وحده سيزيل الخطأ الأول ثم يترك حقول الإضافة وصلاحياتها وتقييم المخزون دون تنفيذ. لذلك لا تقدَّم هذه الحزمة كإضافة قابلة للاستيراد من الواجهة.

## الخطوات الصحيحة

1. افتح مشروع Odoo.sh وحدد مستودع GitHub المرتبط به وفرع تطوير أو Staging. ابدأ بالبيئة التجريبية.
2. فك حزمة المصدر **خارج أودو**. ارفع المجلد المستخرج نفسه إلى المستودع، لا ملف ZIP أو TAR كملف واحد. يجب أن يظهر المسار `enterprise_intelligence_dashboard/__manifest__.py` في جذر المستودع، ومعه ملفات Python وJSON وSCSS وXML كاملة.
3. احفظ التغييرات في Git وارفعها إلى فرع التطوير، ثم انتظر اكتمال Build في Odoo.sh. عالج أي خطأ Dependencies أو Python قبل فتح التطبيق.
4. من قاعدة الفرع التجريبي: فعّل وضع المطوّر، ثم **التطبيقات ← تحديث قائمة التطبيقات**. ابحث بالاسم التقني `enterprise_intelligence_dashboard` مع إزالة فلتر البحث الافتراضي عند الحاجة.
5. اضغط **تثبيت**. إذا كانت نسخة خادم مثبتة بالفعل، استخدم **ترقية** بعد أخذ نقطة استعادة مناسبة. لا تستخدم زر «استيراد التطبيق» لهذه الحزمة.
6. امنح المستخدم الدور المناسب ضمن Enterprise Intelligence، ثم افتح التطبيق وتحقق من الشركة والصلاحيات والبيانات قبل الإنتاج.

البنية الصحيحة عند استخراج الحزمة في مستودع المشروع:

```text
project-repository/
└── enterprise_intelligence_dashboard/
    ├── __init__.py
    ├── __manifest__.py
    ├── models/
    ├── data/files/executive_en.json
    ├── data/files/executive_ar.json
    ├── security/
    ├── static/
    └── ...
```

## المستودع الحالي الذي يحتوي شفرة Odoo كاملة

المصدر الحالي يحتفظ بالإضافة داخل `addons/enterprise_intelligence_dashboard`. أضيف مدخل رابط رمزي في الجذر:

```text
enterprise_intelligence_dashboard -> addons/enterprise_intelligence_dashboard
```

تتبّع Git لهذا الرابط يتيح اكتشاف الإضافة من مسار مستودع المستخدم في Odoo.sh، دون رفع جميع إضافات Odoo المنسوخة إلى أولوية مسارات البحث. في مستودع مشروع آخر يمكن وضع المجلد الفعلي في الجذر بدلاً من الرابط. لا تفترض أن البحث في المجلدات الفرعية عودي؛ افحص سطر `odoo: addons paths` في سجل Build.

## الفحص قبل التثبيت

من Shell الفرع التجريبي، شغّل فاحص الحزمة المرفق من مجلد المستودع:

```sh
python3 enterprise_intelligence_dashboard/tools/check_deployment.py --addon-dir enterprise_intelligence_dashboard --addons-path .
```

يتحقق من وجود ملفات الموارد والنماذج، وصلاحية JSON ومراجع XML، وقابلية اكتشاف المجلد. نجاحه فحص للمصدر، وليس بديلاً عن نجاح Build وتثبيت أودو واختبارات الصلاحيات.

إذا لم يظهر التطبيق رغم نجاح Build، افحص أن الملفات مفكوكة ومتتبعة في Git، وأن `__manifest__.py` يقع مباشرة تحت مجلد يحمل الاسم التقني نفسه ضمن أحد مسارات الإضافات في سجل الخادم. لا تحذف بيانات تجارية لمحاولة إصلاح خطأ ملف الاستيراد.

## نطاق التحقق

التثبيت والاختبارات المحلية لا يثبتان نجاح نشر مشروع Odoo.sh الخاص قبل تنفيذ Build هناك. تفاصيل نتائج فحص المصدر والتثبيت المحلي تسجل في تقرير التحقق المرفق. لا تتم ترقية الإنتاج تلقائياً بهذه الخطوات.

مراجع Odoo 19 الرسمية:

- https://www.odoo.com/documentation/19.0/administration/odoo_sh/first_module.html
- https://www.odoo.com/documentation/19.0/administration/odoo_sh/getting_started/branches.html
- https://www.odoo.com/documentation/19.0/administration/odoo_sh/advanced/containers.html
