# Odoo.sh deployment-path fix verification

The reported `FileNotFoundError` is reproduced by the importer's extraction policy: a valid release archive contains `data/files/executive_en.json`, while Apps ZIP import extracts only declared XML/CSV/SQL, static files and translations. The same importer does not load custom Python models. This addon is a Git/server addon and is not released as an importable data module.

Changes:

- The full-source `odoo1` repository now exposes `enterprise_intelligence_dashboard -> addons/enterprise_intelligence_dashboard` at its root for immediate-child addon discovery.
- Release 19.0.1.1.1 explicitly identifies the server installation route.
- The offline preflight checks referenced JSON, XML, Python and assets, exact ZIP resources and nonrecursive discovery before installation.
- The Arabic guide gives the Odoo.sh Build → update Apps List → Install workflow.

Executed locally on Odoo 19:

| Check | Result | Evidence |
|---|---|---|
| Fresh installation on a new database with repository root in addons paths | Passed | `evidence/odoo-sh-fresh-install.log` |
| Full integration suite after initial install | 20 methods, 0 failures/errors | Same log |
| Upgrade to 19.0.1.1.1 via the root entry | Passed; 20 methods, 0 failures/errors | `evidence/odoo-sh-upgrade.log` |
| Loaded Python package path | `/workspace/odoo1/enterprise_intelligence_dashboard` | `evidence/odoo-sh-root-discovery.log` |
| Opening the exact previously missing JSON and serializing the dashboard | Passed | Same log |
| Deployment-package regression suite | 7 passed | `evidence/deployment-package-tests.log` |

These are local fresh-install and upgrade results, not evidence that a private Odoo.sh build has completed. Select the development branch in Odoo.sh and inspect its Build result before staging acceptance. Production promotion remains a separate step.
