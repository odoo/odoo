# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class HrWorkSite(models.Model):
    _name = 'hr.work.site'
    _description = 'Work Site'
    _order = 'name'

    name = fields.Char(required=True)
    description = fields.Text()
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    address_id = fields.Many2one(
        "res.partner",
        string="Work Address",
        check_company=True,
        default=lambda self: self.env.company.partner_id,
        index="btree_not_null",
    )
    active = fields.Boolean(default=True)
    latitude = fields.Float(string="Latitude", digits=(10, 7))
    longitude = fields.Float(string="Longitude", digits=(10, 7))

    _latitude_range = models.Constraint(
        'CHECK(latitude IS NULL OR (latitude >= -90 AND latitude <= 90))',
        'Latitude must be between -90 and 90 degrees.',
    )
    _longitude_range = models.Constraint(
        'CHECK(longitude IS NULL OR (longitude >= -180 AND longitude <= 180))',
        'Longitude must be between -180 and 180 degrees.',
    )

    def open_location_map(self):
        return {
            "type": "ir.actions.client",
            "tag": "open_location_map",
            "target": "new",
            "name": self.env._("Set Location Coordinates"),
            "context": {
                "location_res_id": self.id,
                "location_latitude": self.latitude,
                "location_longitude": self.longitude,
                "footer": False,
            },
        }
