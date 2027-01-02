# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    l10n_mc_rounding_difference_loss_account_id = fields.Many2one('account.account', check_company=True)
    l10n_mc_rounding_difference_profit_account_id = fields.Many2one('account.account', check_company=True)

    def _get_default_vat_disabled_tax(self):
        # EXTENDS account: small business exemption (Code des taxes, Art. 87)
        self.ensure_one()
        if self.account_fiscal_country_id.code != 'MC':
            return super()._get_default_vat_disabled_tax()
        return self._get_or_create_chart_template_record('account.tax', 'tva_sale_non_assujetti_0_biens')

    def _inverse_vat_disabled(self):
        # EXTENDS account: a company not subject to VAT only uses the fiscal position and the taxes of the small
        # business exemption (Code des taxes, Art. 87)
        super()._inverse_vat_disabled()
        Tax = self.env['account.tax'].with_context(active_test=False)
        FiscalPosition = self.env['account.fiscal.position'].with_context(active_test=False)
        for company in self.filtered(lambda c: c.vat_disabled_available and c.account_fiscal_country_id.code == 'MC' and c.chart_template):
            chart_template_data = company.env['account.chart.template'].with_company(company)._get_chart_template_data(company.chart_template)

            no_vat_fp = company._get_or_create_chart_template_record('account.fiscal.position', 'fiscal_position_template_no_vat', chart_template_data)
            FiscalPosition.search([*FiscalPosition._check_company_domain(company), ('id', '!=', no_vat_fp.id)]).active = not company.vat_disabled
            no_vat_fp.active = company.vat_disabled
            no_vat_fp.tax_ids.active = company.vat_disabled

            original_taxes = {
                (type_tax_use, tax_scope, amount): Tax.browse(tax_ids)
                for type_tax_use, tax_scope, amount, tax_ids in Tax.read_group(
                    [*Tax._check_company_domain(company), ('amount', 'in', (20, 10, 5.5, 2.1))],
                    groupby=['type_tax_use', 'tax_scope', 'amount'],
                    aggregates=['id:recordset'],
                )
            }
            vat_disabled_taxes = Tax
            for xmlid in (
                'tva_sale_non_assujetti_0',
                'tva_purchase_na_normale', 'tva_purchase_na_normale_biens',
                'tva_purchase_na_intermediaire', 'tva_purchase_na_intermediaire_biens',
                'tva_purchase_na_reduite', 'tva_purchase_na_reduite_biens',
                'tva_purchase_na_super_reduite', 'tva_purchase_na_super_reduite_biens',
            ):
                tax = company._get_or_create_chart_template_record('account.tax', xmlid, chart_template_data)
                tax.original_tax_ids = original_taxes.get((tax.type_tax_use, tax.tax_scope, tax.amount), Tax) - tax
                vat_disabled_taxes += tax
            vat_disabled_taxes.active = company.vat_disabled
            company.account_purchase_tax_id = company._get_or_create_chart_template_record(
                'account.tax',
                'tva_purchase_na_normale_biens' if company.vat_disabled else chart_template_data['res.company'][company.id]['account_purchase_tax_id'],
                chart_template_data,
            )
