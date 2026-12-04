# Enterprise Intelligence Command Center — Odoo 19 Spreadsheet

مركز القيادة الذكية للأعمال باستخدام **Odoo Spreadsheet** الأصلي.

**تثبيت Odoo.sh:** هذه إضافة خادم تحتوي Python. فك الحزمة وضع مجلد `enterprise_intelligence_dashboard` في مستودع Git المتصل بالمشروع، ثم انتظر نجاح Build وحدّث قائمة التطبيقات وثبّت التطبيق. زر «استيراد التطبيق» لملفات ZIP لا يثبّت هذه الإضافة. راجع [دليل معالجة خطأ الاستيراد](docs/odoo-sh-installation-ar.md).

Seven bilingual live-data dashboard templates: executive, sales orders, collections/current receivables, current inventory, warehouse/replenishment, procurement, and ledger profitability. Native OWL dashboard rendering, native pivots and charts, filtered record drill-through, company-currency boundaries and functional role gates. No demo business data or core changes.

This is the implemented baseline, **not completion of all 26 dashboards or a production certification**. Advanced historical, predictive, operational measurement and configuration capabilities require the work explicitly tracked in [scope](docs/scope.md). The three supplied visual references now drive the compact default executive, inventory and warehouse presentations. They use the same native Spreadsheet model and figure components; the original worksheet view remains accessible.

## Use

Install `enterprise_intelligence_dashboard` from Apps on a staging database with the dependencies available. Explicitly assign an Enterprise Intelligence role to a user; the executive role implies the other four roles and their native privileges. Open **Enterprise Intelligence** from the Odoo app launcher. Switch the active company through Odoo's company switcher. Select native filters; the period applies only to mapped flows. Open chart points or native pivot values to inspect records. Current balances remain current.

Arabic content is selected for Arabic users, English otherwise. The shell follows Odoo language direction and Arabic cells align right. The installed native Spreadsheet canvas itself does not support a fully mirrored RTL grid. The workbooks are code-owned templates; they are not a completed end-user dashboard builder.

## Documentation

- [Requirements, functional scope and fit-gap](docs/scope.md)
- [Technical architecture and logical ERD](docs/architecture.md)
- [Data grains, KPI policies and source mapping](docs/data-and-kpis.md)
- [Security and manager-role grants](docs/security.md)
- [Staging installation and rollback](docs/installation.md)
- [Validation evidence and outstanding acceptance](docs/validation.md)
- [Implementation report and actual screenshots](docs/implementation-report.md)
- [Implemented design system](docs/design-system.md)
- [Visual reference comparison](docs/visual-comparison.md)
- [User and administration notes](docs/README.md)

## Development

```sh
python addons/enterprise_intelligence_dashboard/tools/build_dashboards.py
python addons/enterprise_intelligence_dashboard/tests/validate_workbooks.py
odoo-bin -d STAGING -u enterprise_intelligence_dashboard --test-enable \
  --test-tags=/enterprise_intelligence_dashboard --stop-after-init
```

The deterministic generator owns the 14 JSON files (7 dashboards × 2 languages). It centralizes sources, grains, definitions, units and direction. Server serialization adds current-company domains to every independent source, resolves current-date cutoffs and chooses language. Native user ACLs, record rules and field restrictions remain authoritative. Public frozen snapshot sharing is blocked. Refresh is a 60-second active-dashboard fallback and manual refresh; transaction-event selective invalidation is not implemented.
