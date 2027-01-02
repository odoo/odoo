import json

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Domain
from odoo.tools import file_open
from werkzeug.exceptions import Forbidden


ROLE_BY_KEY = {
    "executive": "group_eid_executive",
    "sales": "group_eid_sales",
    "collections": "group_eid_finance",
    "inventory": "group_eid_inventory",
    "warehouse": "group_eid_inventory",
    "procurement": "group_eid_procurement",
    "profitability": "group_eid_finance",
}


class SpreadsheetDashboard(models.Model):
    _inherit = "spreadsheet.dashboard"

    eid_dashboard_key = fields.Selection(
        [(key, key.title()) for key in ROLE_BY_KEY], copy=True, readonly=True,
    )
    eid_required_group_xmlid = fields.Char(readonly=True, copy=True)

    def write(self, vals):
        protected = {"eid_dashboard_key", "eid_required_group_xmlid"}
        if protected.intersection(vals) and not self.env.su and not self.env.user.has_group("base.group_system"):
            raise AccessError(_("Only a system administrator can change Command Center governance metadata."))
        return super().write(vals)

    def copy_data(self, default=None):
        vals_list = super().copy_data(default=default)
        for dashboard, vals in zip(self, vals_list):
            if dashboard.eid_dashboard_key:
                # Native copy(default=...) can override copy=True. A supported
                # duplicate must retain governance even with explicit defaults.
                vals["eid_dashboard_key"] = dashboard.eid_dashboard_key
                vals["eid_required_group_xmlid"] = dashboard.eid_required_group_xmlid
        return vals_list

    def _eid_check_access(self):
        """Native dashboard-manager rules must not bypass our functional role gate.

        This gate grants no source-model permissions. All queries still use the
        native user's ACLs, field restrictions and record rules.
        """
        self.ensure_one()
        self.check_access("read")
        key = self.eid_dashboard_key
        if key and not self.env.su:
            group = "enterprise_intelligence_dashboard." + ROLE_BY_KEY[key]
            if not self.env.user.has_group(group):
                raise AccessError(_("You do not have the Command Center role required for this dashboard."))

    @api.constrains("eid_dashboard_key", "sample_dashboard_file_path")
    def _eid_no_samples(self):
        if any(d.eid_dashboard_key and d.sample_dashboard_file_path for d in self):
            raise ValidationError(_("Command Center dashboards cannot use sample data."))

    def _eid_scope_snapshot(self, snapshot):
        """Scope each independently queried grain; never join operational facts.

        We intentionally use one current company, hence one company currency.
        This is a semantic currency boundary, not a replacement for ORM security.
        Current balances have no date-filter mapping; only flows have one.
        """
        company = self.env.company
        today = fields.Date.context_today(self).isoformat()

        def resolve(value):
            if value == "__EID_TODAY__":
                return today
            if value == "__EID_COMPANY__":
                return company.name
            if value == "__EID_CURRENCY__":
                return company.currency_id.name
            if isinstance(value, list):
                return [resolve(item) for item in value]
            if isinstance(value, dict):
                return {key: resolve(item) for key, item in value.items()}
            return value

        snapshot = resolve(snapshot)

        def scope(source, model_key="model"):
            model_name = source.get(model_key)
            if not model_name or model_name not in self.env:
                raise ValidationError(_("A Command Center source model is unavailable: %s", model_name))
            if "company_id" not in self.env[model_name]._fields:
                raise ValidationError(_("Command Center sources must have an explicit company dimension."))
            source["domain"] = list(Domain.AND([
                source.get("domain", []), [("company_id", "=", company.id)],
            ]))
            # Avoid carrying another company's reporting/currency context.
            source["context"] = dict(
                source.get("context", {}), allowed_company_ids=[company.id],
            )

        for source in snapshot.get("pivots", {}).values():
            scope(source)
        for source in snapshot.get("lists", {}).values():
            scope(source)
        for sheet in snapshot.get("sheets", []):
            for figure in sheet.get("figures", []):
                chart = figure.get("data", {})
                if chart.get("type", "").startswith("odoo_"):
                    search = chart.setdefault("searchParams", {})
                    search["model"] = chart.get("metaData", {}).get("resModel")
                    scope(search)
                    del search["model"]
        return snapshot

    def _get_serialized_readonly_dashboard(self):
        self.ensure_one()
        if not self.eid_dashboard_key:
            return super()._get_serialized_readonly_dashboard()
        self._eid_check_access()
        # Templates have no cached business values. Choose translated native
        # content on each request; do not mutate the stored shared workbook.
        lang = "ar" if (self.env.context.get("lang") or self.env.user.lang or "").startswith("ar") else "en"
        path = f"enterprise_intelligence_dashboard/data/files/{self.eid_dashboard_key}_{lang}.json"
        with file_open(path, "r") as stream:
            snapshot = self._eid_scope_snapshot(json.load(stream))
        snapshot.setdefault("settings", {})["locale"] = self.env["res.lang"]._get_user_spreadsheet_locale()
        return json.dumps({
            "snapshot": snapshot,
            "revisions": [],
            "default_currency": self.env["res.currency"].get_company_currency_for_spreadsheet(),
            "translation_namespace": self._get_dashboard_translation_namespace(),
            "is_sample": False,
        })


class SpreadsheetDashboardShare(models.Model):
    _inherit = "spreadsheet.dashboard.share"

    @api.model_create_multi
    def create(self, vals_list):
        # Frozen public-link snapshots bypass future native source ACL changes.
        # Keep this internal financial application authenticated only.
        for vals in vals_list:
            dashboard = self.env["spreadsheet.dashboard"].browse(vals.get("dashboard_id"))
            if dashboard.eid_dashboard_key:
                raise AccessError(_("Public snapshot sharing is disabled for the Command Center."))
        return super().create(vals_list)

    def write(self, vals):
        dashboard = self.env["spreadsheet.dashboard"].browse(vals.get("dashboard_id"))
        if dashboard.eid_dashboard_key or any(self.mapped("dashboard_id.eid_dashboard_key")):
            raise AccessError(_("Public snapshot sharing is disabled for the Command Center."))
        return super().write(vals)

    def _check_dashboard_access(self, access_token):
        # Also deny legacy or previously reassigned records on every public
        # serving route, independently of the share's token or creator's roles.
        self.ensure_one()
        if self.dashboard_id.eid_dashboard_key:
            raise Forbidden(_("Public snapshot sharing is disabled for the Command Center."))
        return super()._check_dashboard_access(access_token)
