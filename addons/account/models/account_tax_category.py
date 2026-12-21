from odoo import api, fields, models
from odoo.exceptions import ValidationError


class AccountTaxCategory(models.Model):
    _name = 'account.tax.category'
    _description = "Tax Category"
    _rec_names_search = ['name', 'code']

    name = fields.Char(string="Name", required=True, translate=True)
    country_id = fields.Many2one(comodel_name='res.country', string="Country", required=True, index=True)
    code = fields.Char(string="Code", required=True, help="Code of the category, as used by the localization of its country.")
    parent_id = fields.Many2one(
        comodel_name='account.tax.category',
        string="Parent Category",
        index=True,
        ondelete='cascade',
        ui_domain="[('country_id', '=', country_id)]",
    )
    child_ids = fields.One2many(comodel_name='account.tax.category', inverse_name='parent_id', string="Sub Categories")

    _country_code_uniq = models.Constraint(
        'unique(country_id, code)',
        "A tax category with the same code already exists in this country.",
    )

    @api.constrains('parent_id', 'country_id')
    def _check_parent_id(self):
        if self._has_cycle():
            raise ValidationError(self.env._("You cannot create recursive tax categories."))
        for category in self:
            if (category.parent_id | category.child_ids).country_id - category.country_id:
                raise ValidationError(self.env._(
                    "The tax category %(category)s must belong to the same country as its parent and child categories.",
                    category=category.display_name,
                ))
