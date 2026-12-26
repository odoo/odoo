# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models

from odoo.addons.l10n_pa_postal_code.tools.postal_code import boundary_contains, get_bounding_box


class L10n_PaBoundaryMixin(models.AbstractModel):
    _name = 'l10n_pa.boundary.mixin'
    _description = 'Panama Area Boundary'

    boundary = fields.Text(
        prefetch=False,
        help='GeoJSON geometry ({"type": ..., "coordinates": ...}) of the area, from the official geodata, '
             'used to find the area of a postal code.',
    )
    # Bounding box of the boundary, so that only the few areas around a point
    # have their boundary loaded and tested.
    boundary_lat_min = fields.Float(compute='_compute_boundary_bounding_box', store=True)
    boundary_lat_max = fields.Float(compute='_compute_boundary_bounding_box', store=True)
    boundary_lng_min = fields.Float(compute='_compute_boundary_bounding_box', store=True)
    boundary_lng_max = fields.Float(compute='_compute_boundary_bounding_box', store=True)

    @api.depends('boundary')
    def _compute_boundary_bounding_box(self):
        for record in self:
            bounding_box = record.boundary and get_bounding_box(record.boundary)
            (
                record.boundary_lat_min,
                record.boundary_lat_max,
                record.boundary_lng_min,
                record.boundary_lng_max,
            ) = bounding_box or (0.0, 0.0, 0.0, 0.0)

    @api.model
    def _l10n_pa_find_by_point(self, lat, lng, domain=()):
        """Return the record whose boundary contains the point, among the records of ``domain``."""
        candidates = self.search([
            *domain,
            ('boundary_lat_min', '<=', lat),
            ('boundary_lat_max', '>=', lat),
            ('boundary_lng_min', '<=', lng),
            ('boundary_lng_max', '>=', lng),
        ])
        return next((record for record in candidates if boundary_contains(record.boundary, lat, lng)), self.browse())
