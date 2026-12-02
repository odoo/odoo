# MG-MMS deployment boundary

Target: Odoo 19 Enterprise on Odoo.sh. This repository currently supplies
Community-source local verification and additive custom addons. Enterprise
installation, optional proprietary application hooks and an Odoo.sh build are
**Blocked**, pending the licensed environment and project access.

Use `docs/21_DEPLOYMENT_GUIDE.md` for development → staging → UAT → production.
Never push the feature branch directly over production. Do not commit a database,
filestore, subscription token, API key, production configuration or employee data.

Odoo.sh discovers addon manifests in repository subdirectories; keep the project
addons under `custom_addons/`. Odoo.sh supplies the Odoo runtime and licensed
Enterprise checkout. The existing fork also contains upstream Community source;
it is preserved here and is not an instruction to replace the platform runtime.

The workflow `mg-mms.yml` validates this checkout's actual 19.0 source. It does not
copy proprietary source into a public GitHub Actions job or automatically deploy.
