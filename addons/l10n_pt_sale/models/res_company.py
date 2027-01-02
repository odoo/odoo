from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    l10n_pt_down_payment_product_id = fields.Many2one(
        comodel_name='product.product',
        string="Down Payment Product (PT)",
        help="Product of the down payment lines of Portuguese invoices: the SAF-T (PT) needs a product on every line.",
    )

    def _l10n_pt_get_down_payment_product(self):
        """
        The product of the down payment lines, created when first needed: core leaves them without one, but
        the SAF-T (PT) needs it (ProductCode and UnitOfMeasure are mandatory).
        """
        self.ensure_one()
        # sudo: a salesman invoicing a down payment may neither create products nor write the company.
        company = self.sudo()
        product = company.l10n_pt_down_payment_product_id
        if not product:
            product = self.env['product.product'].sudo().create({
                'name': 'Adiantamento',
                'default_code': 'ADIANTAMENTO',
                'type': 'service',
                'sale_ok': False,
                'purchase_ok': False,
                'taxes_id': [],
                'supplier_taxes_id': [],
                'company_id': company.id,
            })
            company.l10n_pt_down_payment_product_id = product
        return product.sudo(False)

    def _l10n_pt_sale_action_check_hash_integrity(self):
        return self.env.ref('l10n_pt_sale.action_l10n_pt_sale_report_hash_integrity').report_action(self.id)
