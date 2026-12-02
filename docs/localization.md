# العربية والإنجليزية / Arabic and English

English is the default source language. Every one of the ten custom addons has
an `i18n/ar.po` catalog. The catalogs merge the existing translations and add
Arabic navigation, action names, principal field labels, workflow selections,
buttons, tabs and selected explanatory text. They contain 541 translated entries
across the ten modules, with 801 Odoo translation references.

## تفعيل العربية

1. من إعدادات Odoo، افتح قسم الترجمات/اللغات وثبّت **Arabic / الْعَرَبيّة**.
   رمز هذه اللغة في Odoo 19 هو `ar_001`، وملف الترجمة المقابل هو `ar.po`.
2. من تفضيلات المستخدم، اختر العربية واحفظ ثم أعد تحميل الواجهة.
3. إذا كانت العربية مثبتة قبل إضافة هذه الملفات، حدّث وحدات MG أو حمّل
   ترجماتها من واجهة إدارة الترجمات. تجنّب استبدال ترجمات المؤسسة المعدّلة
   دون حفظ نسخة منها.
4. يمكن لكل مستخدم اختيار الإنجليزية من تفضيلاته دون تغيير بيانات الشركة
   أو عملتها أو سياساتها المحاسبية.

Odoo's Arabic language metadata selects right-to-left direction. These addons use
native Odoo views and inherit the standard framework's RTL behavior. Names, document
references, IMO numbers and container identifiers remain stored in their original
logical order. The catalogs do not reverse Arabic text or change operational data.

## Verification and limits

- All ten files were parsed with Odoo 19's `PoFileReader` and `polib`: no duplicate
  message IDs, missing translated values or malformed translation references.
- Arabic was activated in the isolated PostgreSQL database `mg_integration_test`.
  Core and integration catalogs were imported through Odoo's actual
  `TranslationImporter`. Assertions verified RTL language metadata, an Arabic root
  menu, an Arabic action, the idempotency field label and the mock-delivered state
  selection. Import completed successfully without a warning or error in
  `.runtime/localization-import-check.log`.
- This is localization coverage for the implemented screens, not a claim that
  every server validation message or all standard Odoo dependencies are translated.
  Standard applications use their own upstream Arabic catalogs. Reference data
  created by a company needs its own translations where the field supports them.
- A complete visual review of RTL layouts, mixed Arabic/Latin identifiers, narrow
  mobile widths, accessibility, exports and future QWeb legal documents remains
  pending. Activating an RTL language does not by itself prove those checks.
- The catalogs do not implement additional legal, tax, payroll or jurisdictional
  localization. Those settings require the relevant standard Odoo localization and
  company configuration.
