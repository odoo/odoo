# بيئة تطوير المخازن على Odoo 19

الفرع `19.0-warehouse` مبني على مصدر Odoo الرسمي `19.0` عند
`8459f3cab2dd086f65a89813cc9dae128788750d`، مع إضافات OCA مثبتة إلى commits محددة
عبر Git submodules. الفرع الافتراضي `20.0` في مستودعك إصدار مختلف.

تشغّل البيئة `odoo-bin` من هذا المستودع مباشرة داخل Python venv محلي، مع
PostgreSQL 16 في Docker. تصل تعديلات Python فورًا ويعيد `--dev=reload` تحميل الخادم.

المتطلبات: Python 3.12 و`uv` وGit وDocker مع Docker Compose v2. من جذر المستودع:

```sh
git submodule update --init --recursive
./dev/warehouse/dev setup
./dev/warehouse/dev install
```

يجهز `setup` بيئة `.local/warehouse/venv` دون تعديل متطلبات Odoo الأصلية:
يستخدم `psycopg2-binary` للتطوير، ويستثني `python-ldap` الذي تحتاجه مصادقة LDAP
الاختيارية فقط. يثبت `install` إضافات المخازن الـ26 واعتمادياتها. للبدء بوحدات محددة:

```sh
./dev/warehouse/dev install stock_inventory stock_inventory_discrepancy stock_inventory_justification
```

قاعدة التطوير `warehouse_dev`؛ Odoo على المنفذ `8069` وPostgreSQL على
`127.0.0.1:54329`. اسم الدخول `admin`، وكلمة المرور المولّدة في
`.local/warehouse/admin_password`. يحفظ المجلد نفسه `master_password` و`db_password`،
والإعداد الخاص `odoo.conf`. الملفات محلية وغير متتبعة، ولا يطبعها المشغّل.
يضبط حساب المدير عند إنشاء قاعدة التطوير أول مرة؛ إعادة `install` تحدّث الوحدات
وتحفظ البيانات وكلمة المرور الحالية.

```sh
./dev/warehouse/dev up       # تشغيل الخدمات بعد التثبيت
./dev/warehouse/dev test     # اختبارات stock_inventory في قاعدة مؤقتة مستقلة
./dev/warehouse/dev logs     # متابعة السجل؛ Ctrl+C للخروج
./dev/warehouse/dev down     # إيقاف الخدمات مع الاحتفاظ بالبيانات
```

يحذف أمر الاختبار قاعدته المؤقتة بعد انتهائه. تبقى قاعدة التطوير في Docker volume،
وملفات Odoo في `.local/warehouse/data`. عند تعديل الحقول أو XML، أعد `install` للوحدات
المعدلة لتحديثها. ابحث في Apps بعد إزالة فلتر Apps إن لم تظهر الإضافات.

يشمل `addons_path` مجلدَي Odoo الأساسيين، ومستودعات `stock-logistics-warehouse` و
`product-attribute` و`server-ux` و`web` تحت `custom_addons`. لا تحتاج حزمة البداية إلى
Enterprise. هذه بيئة تطوير وليست إعداد نشر إنتاجي.
