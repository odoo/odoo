# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models

_IMPERIAL_COUNTRY_CODES = {"US", "GB", "MM", "LR"}  # Countries measuring distances in miles


class ResCompany(models.Model):
    _inherit = "res.company"

    product_weight_in_lbs = fields.Selection([
        ('0', 'Kilograms (kg)'),
        ('1', 'Pounds (lb)'),
    ], string="Weight unit of measure", default='0', required=True)

    product_volume_volume_in_cubic_feet = fields.Selection([
        ('0', 'Cubic Meters (m³)'),
        ('1', 'Cubic Feet (ft³)'),
    ], string="Volume unit of measure", default='0', required=True)

    distance_unit = fields.Selection(
        string="Distance Unit",
        selection=[("km", "km"), ("mi", "mi")],
        compute="_compute_distance_unit",
        store=True,
        readonly=False,
    )

    @api.depends("country_id")
    def _compute_distance_unit(self):
        for company in self:
            if not company.distance_unit:
                company.distance_unit = (
                    "mi" if company.country_id.code in _IMPERIAL_COUNTRY_CODES else "km"
                )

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
            companies_without_pricelist = companies.filtered(
                lambda c: c.id not in default_pricelists_sudo.company_id.ids
            )
            # Create missing default pricelists
            ProductPricelist.create([
                company._get_default_pricelist_vals() for company in companies_without_pricelist
            ])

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
