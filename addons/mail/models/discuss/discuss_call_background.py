# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class DiscussCallBackground(models.Model):
    _name = 'discuss.call.background'
    _description = "Video Call Background"
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    image = fields.Image(required=True, max_width=1920, max_height=1080)
    company_id = fields.Many2one(
        'res.company', default=lambda self: self.env.company, index='btree_not_null',
        help="Leave empty to offer this background in every company.",
    )

    def _get_store_data(self):
        """Backgrounds offered in video calls of the current company, as sent to the client."""
        backgrounds = self.search([
            '|', ('company_id', '=', False), ('company_id', '=', self.env.company.id),
        ])
        return [
            {
                'id': background.id,
                'name': background.name,
                'url': f'/web/image/discuss.call.background/{background.id}/image?unique={int(background.write_date.timestamp())}',
            }
            for background in backgrounds
        ]
