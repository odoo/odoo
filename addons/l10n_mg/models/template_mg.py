from odoo import models

from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = "account.chart.template"

    @template("mg")
    def _get_mg_template_data(self):
        return {
            "code_digits": "6",
        }

    @template("mg", "res.company")
    def _get_mg_res_company(self):
        return {
            self.env.company.id: {
                "account_fiscal_country_id": "base.mg",
                "bank_account_code_prefix": "512",
                "cash_account_code_prefix": "530",
                "transfer_account_code_prefix": "581",
                "income_account_id": "mg_account_707",
                "expense_account_id": "mg_account_607",
                "receivable_account_id": "mg_account_411",
                "payable_account_id": "mg_account_401",
                "account_default_pos_receivable_account_id": "mg_account_4111",
                "income_currency_exchange_account_id": "mg_account_766",
                "expense_currency_exchange_account_id": "mg_account_666",
                "account_journal_early_pay_discount_gain_account_id": "mg_account_609",
                "account_journal_early_pay_discount_loss_account_id": "mg_account_709",
                "default_cash_difference_income_account_id": "mg_account_758",
                "default_cash_difference_expense_account_id": "mg_account_658",
                "deferred_expense_account_id": "mg_account_486",
                "deferred_revenue_account_id": "mg_account_487",
                "account_stock_valuation_id": "mg_account_37",
                "account_sale_tax_id": "mg_tax_sale_20",
                "account_purchase_tax_id": "mg_tax_purchase_20",
                # CPF art. IV-21: the total is written in figures and in words
                "display_invoice_amount_total_words": True,
            },
        }

    def _post_load_data(self, template_code, company, template_data):
        company = company or self.env.company
        if template_code == "mg" and company.vat_disabled:
            # The regime may be set before the chart is loaded, when the taxes to switch don't exist yet. Switch them
            # before super(), which puts the default taxes of the company on the products.
            company._inverse_vat_disabled()
        super()._post_load_data(template_code, company, template_data)

    @template("mg", "account.account")
    def _get_mg_account_account(self) -> dict[str, dict[str, str]]:
        # PCG 2005, account 28: the amortisation accounts follow the subdivision of the asset accounts,
        # and the yearly charge goes to 681 "Dotations - actifs non courants"
        depreciation_accounts = {
            "20": "mg_account_280",
            "21": "mg_account_281",
            "22": "mg_account_282",
        }
        return {
            # PCG 2005: the goods for resale are bought on 607, and their stock changes go to 603
            "mg_account_37": {
                "account_stock_expense_id": "mg_account_607",
                "account_stock_variation_id": "mg_account_603",
            },
            **{
                f"mg_account_{code}": {
                    "asset_depreciation_account_id": depreciation_accounts[code[:2]],
                    "asset_expense_account_id": "mg_account_681",
                }
                for code in (
                    "203",
                    "204",
                    "205",
                    "207",
                    "208",
                    "212",
                    "213",
                    "215",
                    "218",
                    "222",
                    "223",
                    "225",
                    "228",
                )
            },
        }
