# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, models


class ResCompany(models.Model):
    _inherit = "res.company"

    @api.model_create_multi
    def create(self, vals_list):
        companies = super().create(vals_list)
        companies._activate_or_create_pricelists()
        return companies

    def _activate_or_create_pricelists(self):
        """ Manage the default pricelists for needed companies. """
        if self.env.user.has_group('product.group_product_pricelist'):
            companies = self or self.env['res.company'].search([])
            ProductPricelist = self.env['product.pricelist'].sudo()
            # Activate existing default pricelists
            default_pricelists_sudo = ProductPricelist.with_context(active_test=False).search(
                [('item_ids', '=', False), ('company_id', 'in', companies.ids)]
            ).filtered(lambda pl: pl.currency_id == pl.company_id.currency_id)
            default_pricelists_sudo.action_unarchive()
            companies_without_pricelist = companies.sudo().filtered(
                lambda c: not c._get_available_pricelists(),
            )
            # Create missing default pricelists, skipping the companies whose parent will get one
            ProductPricelist.create([
                company._get_default_pricelist_vals()
                for company in companies_without_pricelist
                if not (company.parent_ids - company) & companies_without_pricelist
            ])

    def _get_available_pricelists(self):
        """Return the active pricelists of the company or of one of its parent companies.

        Note: self.ensure_one()

        :rtype: product.pricelist
        """
        self.ensure_one()
        return self.env['product.pricelist'].search([('company_id', 'parent_of', self.id)])

    def _get_default_pricelist_vals(self):
        """Add values to the default pricelist at company creation or activation of the pricelist

        Note: self.ensure_one()

        :rtype: dict
        """
        self.ensure_one()
        values = {}
        values.update({
            'name': _("Default"),
            'currency_id': self.currency_id.id,
            'company_id': self.id,
            'sequence': 10,
        })
        return values
