# MG-MMS Maritime Control Center

Native Odoo 19 OWL foundation workspace. Depends on the maritime foundation,
uses the existing vessel/voyage/certificate/location models and preserves their
ACLs and record rules. It neither reads financial records nor creates balances.

Five live counters, a recorded fleet-status summary, upcoming planned departures
and working native drilldowns are provided. Every counter is scoped to the
current enabled companies. Certificate alerts use each company's configurable
calendar-day horizon; settings require a Settings Administrator. No ship,
company, currency or authority threshold is seeded.

This is the MG-SP01 foundation workspace, not the eight completed commercial,
technical and financial dashboards described for MG-SP18. Financial data,
live maps, provider connections and AI predictions are not represented here.

The supplied SCSS is namespaced, supports logical RTL spacing, visible keyboard
focus, reduced motion and responsive grids. It uses Odoo's installed font stack
without downloading or redistributing external fonts. Functional UI and backend
test results must be recorded in the release evidence; source existence alone
does not establish successful browser or Enterprise verification.
