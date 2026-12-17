from odoo import api, fields, models

# Purchase taxes whose VAT is deducted, which only a company subject to VAT can do (CDI art. 06.01.17)
DEDUCTIBLE_PURCHASE_TAXES = (
    "mg_tax_purchase_20",
    "mg_tax_purchase_10",
    "mg_tax_purchase_20_fixed",
    "mg_tax_purchase_20_import",
    "mg_tax_purchase_20_rc",
)
# The intermittent VAT is due whatever the status of the customer, who deducts it only if subject to VAT
# (CDI art. 06.01.04 and 06.01.09 bis)
NOT_SUBJECT_PURCHASE_TAXES = ("mg_tax_purchase_20_rc_nondeductible",)


class ResCompany(models.Model):
    _inherit = "res.company"

    # A view of vat_disabled: the Impôt Synthétique replaces the VAT (CDI art. 01.02.01)
    l10n_mg_tax_regime = fields.Selection(
        selection=[
            ("ir", "Impôt sur les Revenus (IR) & TVA"),
            ("is", "Impôt Synthétique (IS)"),
        ],
        string="Tax Regime",
        compute="_compute_l10n_mg_tax_regime",
        inverse="_inverse_l10n_mg_tax_regime",
        help="Malagasy tax regime, which determines the returns to file. The Impôt Synthétique replaces the "
        "income tax and the VAT for annual turnovers below Ar 400 000 000 (CDI art. 01.02.01 and 01.02.02).",
    )

    @api.depends("vat_disabled")
    def _compute_l10n_mg_tax_regime(self) -> None:
        for company in self:
            company.l10n_mg_tax_regime = "is" if company.vat_disabled else "ir"

    def _inverse_l10n_mg_tax_regime(self) -> None:
        for company in self:
            company.vat_disabled = company.l10n_mg_tax_regime == "is"

    @api.depends("country_id")
    def _compute_vat_disabled_available(self) -> None:
        super()._compute_vat_disabled_available()
        for company in self.filtered(lambda c: c.country_code == "MG"):
            company.vat_disabled_available = True

    def _get_default_vat_disabled_tax(self):
        self.ensure_one()
        if self.account_fiscal_country_id.code != "MG":
            return super()._get_default_vat_disabled_tax()
        return self._get_or_create_chart_template_record(
            "account.tax",
            "mg_tax_sale_not_subject",
            {},
        )

    def _inverse_vat_disabled(self) -> None:
        # EXTENDS 'account': the VAT paid on purchases can't be deducted either
        super()._inverse_vat_disabled()
        for company in self.filtered(
            lambda c: (
                c.vat_disabled_available
                and c.account_fiscal_country_id.code == "MG"
                and c.chart_template
                and not c.parent_id
            ),
        ):
            ChartTemplate = company.env["account.chart.template"].with_company(company)
            chart_template_data = ChartTemplate._get_chart_template_data(
                company.chart_template,
            )
            company._l10n_mg_toggle_purchase_taxes(chart_template_data)
            default_purchase_tax = chart_template_data["res.company"][company.id][
                "account_purchase_tax_id"
            ]
            company.account_purchase_tax_id = (
                company._get_or_create_chart_template_record(
                    "account.tax",
                    "mg_tax_purchase_20_nondeductible"
                    if company.vat_disabled
                    else default_purchase_tax,
                    chart_template_data,
                )
            )

    def _l10n_mg_toggle_purchase_taxes(self, chart_template_data: dict) -> None:
        """Archive the purchase taxes that deduct VAT when the company is not subject to VAT, so that no bill puts VAT
        on accounts that no return closes. Subject to VAT again, the taxes active by default are restored."""
        self.ensure_one()
        tax_data = chart_template_data["account.tax"]
        for xmlid in DEDUCTIBLE_PURCHASE_TAXES:
            if tax := self._get_or_create_chart_template_record(
                "account.tax",
                xmlid,
                chart_template_data,
            ):
                tax.active = not self.vat_disabled and tax_data.get(xmlid, {}).get(
                    "active",
                    True,
                )
        for xmlid in NOT_SUBJECT_PURCHASE_TAXES:
            if tax := self._get_or_create_chart_template_record(
                "account.tax",
                xmlid,
                chart_template_data,
            ):
                tax.active = self.vat_disabled
