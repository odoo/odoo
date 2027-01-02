from odoo import api, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    @api.depends('country_id')
    def _compute_vat_disabled_available(self):
        super()._compute_vat_disabled_available()
        for company in self.filtered(lambda c: c.country_code == 'MG'):
            company.vat_disabled_available = True

    def _inverse_vat_disabled(self):
        # EXTENDS 'account': a company not subject to VAT cannot deduct the VAT on its purchases either
        super()._inverse_vat_disabled()
        for company in self.filtered(lambda c: c.vat_disabled_available and c.chart_template == 'mg' and not c.parent_id):
            ChartTemplate = self.env['account.chart.template'].with_company(company)
            template_data = ChartTemplate._get_chart_template_data('mg')
            for xmlid in (
                'mg_tax_purchase_20',
                'mg_tax_purchase_20_services',
                'mg_tax_purchase_10',
                'mg_tax_purchase_20_fixed',
                'mg_tax_purchase_20_import',
                'mg_tax_purchase_20_rc',
            ):
                if tax := ChartTemplate.ref(xmlid, raise_if_not_found=False):
                    tax.active = not company.vat_disabled and template_data['account.tax'][xmlid].get('active', True)
            if tax := ChartTemplate.ref('mg_tax_purchase_20_rc_nondeductible', raise_if_not_found=False):
                tax.active = company.vat_disabled
            default_tax = template_data['res.company'][company.id]['account_purchase_tax_id']
            company.account_purchase_tax_id = ChartTemplate.ref(
                'mg_tax_purchase_20_nondeductible' if company.vat_disabled else default_tax, raise_if_not_found=False,
            )

    def _get_default_vat_disabled_tax(self):
        self.ensure_one()
        if self.account_fiscal_country_id.code != 'MG':
            return super()._get_default_vat_disabled_tax()
        return self._get_or_create_chart_template_record('account.tax', 'mg_tax_sale_not_subject', {})
